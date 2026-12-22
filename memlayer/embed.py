"""Embedders turn text into vectors so recall can match by meaning, not just shared words.

Choose with MEMLAYER_EMBEDDER:
  auto   (default) local model if fastembed is installed, else keyword search only
  local  on-device model via fastembed; text never leaves the machine
  gemini Google Gemini API; sends memory text to Google, so it is opt-in only (needs GEMINI_API_KEY)
  none   keyword search only
"""

from __future__ import annotations

import json
import logging
import os
import urllib.request
from typing import Literal, Protocol

import numpy as np

log = logging.getLogger("memlayer.embed")

Kind = Literal["document", "query"]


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
    """On-device embeddings with fastembed (ONNX). The model downloads once, then runs offline."""

    min_similarity = 0.62  # bge-small v1.5 cosine; tune with MEMLAYER_MIN_SIMILARITY
    # Reworded questions often score 0.5-0.6 against the right memory, and so do some unrelated ones. When
    # few memories pass min_similarity, the best few above this are returned too, marked as weak matches.
    weak_similarity = 0.50

    def __init__(self, model: str | None = None):
        self.model_name = model or os.environ.get("MEMLAYER_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
        self.name = f"local:{self.model_name}"
        self._model = None
        self._load_error: str | None = None

    def _load(self):
        if self._load_error:  # don't retry a failed download on every call
            raise RuntimeError(self._load_error)
        if self._model is None:
            from fastembed import TextEmbedding

            try:
                self._model = TextEmbedding(self.model_name)
            except Exception as e:
                self._load_error = f"could not load local model {self.model_name}: {e}"[:200]
                raise RuntimeError(self._load_error) from e
        return self._model

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        m = self._load()
        vecs = list(m.query_embed(texts) if kind == "query" else m.passage_embed(texts))
        return _normalise(np.vstack(vecs))


class GeminiEmbedder:
    """Google Gemini embeddings. Opt-in: memory text is sent to Google's API."""

    min_similarity = 0.64  # measured: related 0.66-0.72, unrelated up to 0.62

    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"

    def __init__(self, model: str | None = None, dim: int = 768, api_key: str | None = None):
        self.model = model or os.environ.get("MEMLAYER_EMBED_MODEL", "gemini-embedding-001")
        self.dim = dim
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise RuntimeError("MEMLAYER_EMBEDDER=gemini needs GEMINI_API_KEY")
        self.name = f"gemini:{self.model}:{dim}"

    def _post(self, req: urllib.request.Request) -> dict:
        return post_json(req)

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


def post_json(req: urllib.request.Request, timeout: float = 60) -> dict:
    """POST and parse JSON, retrying on rate limits, server errors and network failures."""
    import time

    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            wait = _retry_wait(e, attempt)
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
        try:
            import fastembed  # noqa: F401
        except ImportError:
            if choice == "local":
                raise RuntimeError("MEMLAYER_EMBEDDER=local needs: pip install 'memlayer[local]'")
            log.info("fastembed not installed; using keyword search only")
            return None
        return LocalEmbedder()
    raise RuntimeError(f"Unknown MEMLAYER_EMBEDDER '{choice}': use auto, local, gemini or none")
