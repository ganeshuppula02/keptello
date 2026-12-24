"""Embedders turn text into vectors so recall can match by meaning, not just shared words.

Choose with MEMLAYER_EMBEDDER:
  auto   (default) local model if fastembed is installed, else keyword search only
  local  on-device model via fastembed; text never leaves the machine
  gemini Google Gemini API; sends memory text to Google, so it is opt-in only (needs GEMINI_API_KEY)
  none   keyword search only
"""

from __future__ import annotations

import contextlib
import contextvars
import importlib.util
import json
import logging
import os
import threading
import time
import urllib.request
from typing import Literal, Protocol

import numpy as np

from . import config, hindi, model as local_model

log = logging.getLogger("memlayer.embed")

Kind = Literal["document", "query"]


# Set while an app is waiting for an answer: a slow provider then gets one short try instead of many.
_hurry: contextvars.ContextVar[bool] = contextvars.ContextVar("memlayer_hurry", default=False)


@contextlib.contextmanager
def hurry(on: bool = True):
    token = _hurry.set(on)
    try:
        yield
    finally:
        _hurry.reset(token)


class Embedder(Protocol):
    name: str  # stored with each vector; changing model triggers re-embedding
    min_similarity: float  # below this, a meaning-only match is treated as unrelated

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:  # shape (n, dim), rows L2-normalised
        ...


def _normalise(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


class LocalEmbedder:
    """On-device embeddings with fastembed (ONNX). Never downloads: memlayer.model does that beforehand."""

    min_similarity = 0.62  # bge-small v1.5 cosine; tune with MEMLAYER_MIN_SIMILARITY
    # Reworded questions often score 0.5-0.6 against the right memory, and so do some unrelated ones. When
    # few memories pass min_similarity, the best few above this are returned too, marked as weak matches.
    weak_similarity = 0.50

    def __init__(self, model: str | None = None):
        self.model_name = model or os.environ.get("MEMLAYER_EMBED_MODEL", local_model.DEFAULT_MODEL)
        self.name = f"local:{self.model_name}"
        self._model = None
        self._lock = threading.Lock()

    @property
    def instant(self) -> bool:
        """Embedding a sentence now takes milliseconds (loading the model first takes a second or more)."""
        return self._model is not None

    def _load(self):
        with self._lock:
            if self._model is None:
                if not local_model.ready(self.model_name):
                    raise RuntimeError(local_model.describe(self.model_name))
                try:
                    self._model = local_model.text_model(self.model_name, str(local_model.folder()), local_files_only=True)
                except Exception as e:
                    local_model.forget_ready(self.model_name)  # damaged or deleted files: fetch them again
                    raise RuntimeError(f"could not load the search model {self.model_name}: {e}"[:200]) from e
            return self._model

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        m = self._load()
        vecs = list(m.query_embed(texts) if kind == "query" else m.passage_embed(texts))
        return _normalise(np.vstack(vecs))


class IndianEmbedder(LocalEmbedder):
    """Hindi, Hinglish and English in one space (indic-e5-small, MIT; also trained on 12 other Indian languages).

    Two things make it work on short chat messages. Hinglish is turned into Hindi script first. And half of what
    all texts of one language have in common is taken out of their vectors, because otherwise "is in Hindi" counts
    as a likeness, and a Hindi question finds any Hindi message before the right one in another language."""

    min_similarity = 0.40  # unrelated: 99% below 0.31; the right one: median 0.44, a quarter below 0.34
    weak_similarity = 0.25
    alias_similarity = 0.80  # relation names this close may mean the same (see conflicts.py)
    keyword_weight = 0.5   # a question and its answer are often in different languages, and share few words

    def __init__(self) -> None:
        super().__init__(local_model.INDIAN)
        self._centres: np.ndarray | None = None

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        m = self._load()
        if self._centres is None:
            own = np.load(hindi.DATA / "language_centres.npy", allow_pickle=False).astype(np.float32)
            self._centres = (own + own.mean(0)) / 2
        lang = [2 if hindi.is_hinglish(t) else 1 if hindi.is_hindi(t) else 0 for t in texts]
        said = [hindi.to_devanagari(t) if n == 2 else t for t, n in zip(texts, lang)]
        return _normalise(_normalise(np.vstack(list(m.embed([f"query: {t}" for t in said])))) - self._centres[lang])


class GeminiEmbedder:
    """Google Gemini embeddings. Opt-in: memory text is sent to Google's API."""

    min_similarity = 0.64  # measured: related 0.66-0.72, unrelated up to 0.62
    instant = False  # a network call
    _pause_until = 0.0

    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"

    def __init__(self, model: str | None = None, dim: int = 768, api_key: str | None = None):
        self.model = model or os.environ.get("MEMLAYER_EMBED_MODEL", "gemini-embedding-001")
        self.dim = dim
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise RuntimeError("MEMLAYER_EMBEDDER=gemini needs GEMINI_API_KEY")
        self.name = f"gemini:{self.model}:{dim}"

    def _post(self, req: urllib.request.Request) -> dict:
        if not _hurry.get():
            return post_json(req)
        if time.monotonic() < self._pause_until:
            raise RuntimeError("Gemini didn't answer a moment ago; trying again within a minute")
        try:
            return post_json(req, timeout=8, retry=False)
        except Exception:
            self._pause_until = time.monotonic() + 60
            raise

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        task = "RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
        out: list[list[float]] = []
        for i in range(0, len(texts), 100):  # API batch limit
            body = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": t[:8000]}]},
                        "taskType": task,
                        "outputDimensionality": self.dim,
                    }
                    for t in texts[i : i + 100]
                ]
            }
            req = urllib.request.Request(
                self.URL.format(model=self.model),
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            )
            out += [e["values"] for e in self._post(req)["embeddings"]]
        return _normalise(np.array(out))


def _retry_wait(err: Exception, attempt: int) -> float | None:
    """Seconds to wait before retrying a rate-limited or temporarily failing request, or None to give up."""
    import urllib.error

    if attempt >= int(os.environ.get("MEMLAYER_EMBED_RETRIES", "5")):
        return None
    if isinstance(err, urllib.error.HTTPError):
        if err.code not in (429, 500, 502, 503, 504):
            return None
        after = err.headers.get("Retry-After") if err.headers else None
        if after and after.isdigit():
            return min(float(after), 60.0)
    elif not isinstance(err, (urllib.error.URLError, TimeoutError)):
        return None
    return min(2.0 ** attempt, 60.0)


def post_json(req: urllib.request.Request, timeout: float = 60, retry: bool = True) -> dict:
    """POST and parse JSON, retrying on rate limits, server errors and network failures."""
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            wait = _retry_wait(e, attempt) if retry else None
            if wait is None:
                raise
            log.info("request to %s failed (%s); retrying in %.0fs", req.full_url.split("?")[0], e, wait)
            time.sleep(wait)
            attempt += 1


def from_env() -> Embedder | None:
    choice = os.environ.get("MEMLAYER_EMBEDDER", "auto").strip().lower()
    if choice == "none":
        return None
    if choice == "gemini":
        return GeminiEmbedder()
    if choice in ("local", "auto"):
        if importlib.util.find_spec("fastembed") is None:
            if choice == "local":
                raise RuntimeError(f"Search by meaning on this computer needs a part that isn't installed. Add it with: {config.INSTALL}")
            log.info("fastembed not installed; using keyword search only")
            return None
        model = os.environ.get("MEMLAYER_EMBED_MODEL") or local_model.chosen()
        return IndianEmbedder() if model == local_model.INDIAN else LocalEmbedder(model)
    raise RuntimeError(f"Unknown MEMLAYER_EMBEDDER '{choice}': use auto, local, gemini or none")
