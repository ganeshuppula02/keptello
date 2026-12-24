"""The memory systems being compared. Each one ingests a persona's history and answers a question with a
ranked bundle of text that would be given to the AI model."""

from __future__ import annotations

import re
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..store import MemoryStore
from .data import Message, Question

K = 5  # results per question, for every system


@dataclass
class Bundle:
    items: list[str]          # ranked, best first
    tokens: int


class CachedEmbedder:
    """Wraps an embedder so identical texts (template questions recur across personas) are embedded once."""

    def __init__(self, inner):
        self.inner = inner
        self.name = inner.name
        self.min_similarity = getattr(inner, "min_similarity", 0.5)
        self._cache: dict[tuple[str, str], np.ndarray] = {}
        self.calls = 0

    def warm(self, texts: list[str], kind: str = "query", batch: int = 100) -> None:
        """Embed many texts up front in large batches (one request per 100 texts, not one each)."""
        todo = [t for t in dict.fromkeys(texts) if (kind, t) not in self._cache]
        for i in range(0, len(todo), batch):
            self.embed(todo[i : i + batch], kind)

    def embed(self, texts, kind):
        missing = [t for t in dict.fromkeys(texts) if (kind, t) not in self._cache]
        if missing:
            self.calls += 1
            for t, v in zip(missing, self.inner.embed(missing, kind)):
                self._cache[(kind, t)] = v
        return np.vstack([self._cache[(kind, t)] for t in texts])


def _toks(items: list[str]) -> int:
    return sum(len(i) for i in items) // 4


class Keptello:
    """Keptello as an MCP-connected AI app uses it: messages plus the facts extracted from them."""

    label = "Keptello (facts + messages)"
    with_facts = True
    reranker = None  # keptello-bench --ranking

    def __init__(self, embedder=None, workdir: str | None = None):
        self._dir = tempfile.TemporaryDirectory(dir=workdir)
        self.store = MemoryStore(Path(self._dir.name) / "m.db", embedder=None, key=None)
        self.store.reranker = self.reranker
        self.embedder = embedder
        self.ids: list[str] = []

    def ingest(self, messages: list[Message]) -> None:
        for m in messages:
            facts = [m.fact] if (m.fact and self.with_facts) else []
            out = self.store.remember(m.text, source_app="bench", role=m.role, origin=m.origin, scope=m.scope,
                                      facts=facts, occurred_at=m.at.isoformat())
            self.ids.append(out["episode_id"])
        if self.embedder:  # embed in batches after ingest: much faster than one call per message
            self.store.embedder = self.embedder
            self.store.min_similarity = self.embedder.min_similarity
            res = self.store.reindex()
            if "error" in res:  # never report keyword results under a meaning-search label
                raise RuntimeError(f"Search by meaning failed while embedding: {res['error']}")

    def ask(self, q: Question) -> Bundle:
        r = self.store.recall(q.text, as_of=q.as_of, limit=K, max_tokens=2000)
        if self.embedder and r["search"] != "keyword + meaning":
            raise RuntimeError(f"Search by meaning failed for a question: {r.get('search_note')}")
        items = [f["text"] for f in r["facts"]] + [e["excerpt"] for e in r["evidence"]]
        return Bundle(items, r["approx_tokens"])

    def close(self):
        self.store.close()
        self._dir.cleanup()


class KeptelloMessagesOnly(Keptello):
    """Keptello as the browser extension uses it: messages only, no extracted facts."""

    label = "Keptello (messages only)"
    with_facts = False


class KeptelloExtractedLater(Keptello):
    """Keptello as the browser extension uses it once facts are extracted afterwards: messages are saved
    without facts, then an extractor adds them. With no extractor given, the facts an ideal extractor
    would produce are applied in random order, which tests the deferred pipeline itself (dating facts to
    their message, rebuilding history). With a real extractor, it measures that extractor."""

    label = "Keptello (browser chats, facts extracted later)"
    extractor = None  # set by the benchmark CLI for a real extractor
    seed = 5

    def ingest(self, messages: list[Message]) -> None:
        import random

        from .. import extract

        oracle = {}
        for m in messages:
            out = self.store.remember(m.text, source_app="bench-web", role=m.role, origin=m.origin, scope=m.scope,
                                      occurred_at=m.at.isoformat(), extract_later=m.role == "user")
            self.ids.append(out["episode_id"])
            oracle[out["episode_id"]] = [m.fact] if m.fact else []
        if self.extractor is None:
            pending = self.store.pending_extraction(limit=200)
            while pending:
                random.Random(self.seed).shuffle(pending)
                for item in pending:
                    self.store.save_extraction(item["episode_id"], oracle[item["episode_id"]], "oracle")
                pending = self.store.pending_extraction(limit=200)
        else:
            res = extract.run(self.store, self.extractor, max_messages=10**6)
            if "error" in res:
                raise RuntimeError(f"Fact extraction failed: {res['error']}")
        if self.embedder:
            self.store.embedder = self.embedder
            self.store.min_similarity = self.embedder.min_similarity
            res = self.store.reindex()
            if "error" in res:
                raise RuntimeError(f"Search by meaning failed while embedding: {res['error']}")


class KeywordSearch:
    """Plain keyword search (BM25) over every message, no time, trust or facts: a typical simple RAG."""

    label = "keyword search baseline"

    def __init__(self, embedder=None, workdir: str | None = None):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE m USING fts5(text, tokenize='porter unicode61')")

    def ingest(self, messages: list[Message]) -> None:
        self.db.executemany("INSERT INTO m(text) VALUES(?)", [(m.text,) for m in messages])

    def ask(self, q: Question) -> Bundle:
        words = [w for w in re.findall(r"[\w']+", q.text.lower()) if len(w) > 2]
        if not words:
            return Bundle([], 0)
        query = " OR ".join(f'"{w}"' for w in words)
        items = [r[0] for r in self.db.execute("SELECT text FROM m WHERE m MATCH ? ORDER BY bm25(m) LIMIT ?", (query, K))]
        return Bundle(items, _toks(items))

    def close(self):
        self.db.close()


class RecentMessages:
    """No memory store: just the most recent messages, as a chat app's context window would hold."""

    label = "recent messages baseline"
    N = 20

    def __init__(self, embedder=None, workdir: str | None = None):
        self.msgs: list[str] = []

    def ingest(self, messages: list[Message]) -> None:
        self.msgs = [m.text for m in sorted(messages, key=lambda m: m.at)]

    def ask(self, q: Question) -> Bundle:
        items = list(reversed(self.msgs[-self.N:]))
        return Bundle(items, _toks(items))

    def close(self):
        pass


SYSTEMS = [Keptello, KeptelloExtractedLater, KeptelloMessagesOnly, KeywordSearch, RecentMessages]
