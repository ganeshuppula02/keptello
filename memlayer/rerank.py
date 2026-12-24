"""A second look at search results: a small model on this computer reads the question together with each of the
best matches, and puts the ones that really answer it first.

Search finds candidates quickly, by comparing words and general meaning. That is good at not missing things and
poor at order. This model (ms-marco-MiniLM-L-6-v2, 23 MB, Apache-2.0) is slower but reads both texts at once, so
it only sees the first few dozen. It knows English; other scripts keep the order search gave them.

MEMLAYER_RERANK=none turns it off.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import threading
import time
from typing import Protocol

import numpy as np

from . import hindi, model as local_model
from .words import words

log = logging.getLogger("memlayer.rerank")

MODEL = "memlayer/ms-marco-MiniLM-L-6-v2-int8"
SOURCE = "Xenova/ms-marco-MiniLM-L-6-v2"
SIZE_MB = 24
BATCH = 6


class Reranker(Protocol):
    name: str

    def ready(self) -> bool:
        ...

    def score(self, query: str, texts: list[str], seconds: float | None = None) -> np.ndarray:
        ...  # higher: answers the question better; may cover only the first texts if time is short


def cross_encoder(**kw):
    """The library's reranking class, with our compressed model made known to it."""
    from fastembed.common.model_description import ModelSource
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    if not any(m["model"] == MODEL for m in TextCrossEncoder.list_supported_models()):
        TextCrossEncoder.add_custom_model(MODEL, sources=ModelSource(hf=SOURCE), model_file="onnx/model_int8.onnx",
                                          license="apache-2.0", size_in_gb=SIZE_MB / 1000)
    return TextCrossEncoder(MODEL, **kw)


def readable(text: str) -> bool:
    """Mostly Latin letters and not Hinglish: this model knows English."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c < "\u0250" for c in letters) >= 0.7 * len(letters) and not hindi.is_hinglish(text)


class LocalReranker:
    name = MODEL

    def __init__(self, **options) -> None:
        self._options = options
        self._model = None
        self._lock = threading.Lock()

    def ready(self) -> bool:
        return self._model is not None or local_model.ready(MODEL)

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    self._model = cross_encoder(cache_dir=str(local_model.folder()), local_files_only=True, **self._options)
                except Exception as e:
                    local_model.forget_ready(MODEL)  # damaged or deleted files: fetch them again
                    raise RuntimeError(f"could not load the ranking model: {e}"[:200]) from e
            return self._model

    def score(self, query: str, texts: list[str], seconds: float | None = None) -> np.ndarray:
        """Scores for the texts in turn. After that many seconds it stops: the result then covers only the first
        ones, which search thought best."""
        m, out = self._load(), []
        start = time.monotonic()
        for i in range(0, len(texts), BATCH):
            if out and seconds and (time.monotonic() - start) * (i + BATCH) / i > seconds:
                break  # the next batch would end too late
            out += m.rerank(query[:1000], texts[i:i + BATCH], batch_size=BATCH)
        return np.array(out, dtype=np.float32)


def from_env() -> LocalReranker | None:
    """Used together with search by meaning. Someone who chose keywords only gets no model at all."""
    choice = os.environ.get("MEMLAYER_RERANK", "auto").strip().lower()
    if choice in ("none", "off", "0", "false") or os.environ.get("MEMLAYER_EMBEDDER", "auto").strip().lower() == "none":
        return None
    if importlib.util.find_spec("fastembed") is None:
        return None
    return LocalReranker()


def passage(text: str, query: str, found: str | None = None, size: int = 1200) -> str:
    """What the model reads of a message: all of a short one, else the part search matched, or the part sharing
    most words with the question."""
    if len(text) <= size:
        return text
    if found:
        return found[:size]
    asked = {w[:5] for w in words(query) if len(w) > 2}
    starts = range(0, max(1, len(text) - size // 2), size // 2)
    best = max(starts, key=lambda s: len(asked & {w[:5] for w in words(text[s:s + size])}))
    return text[best:best + size]
