"""Search by meaning: a fake embedder with known synonyms makes the tests fast and deterministic."""

import os
import re

import numpy as np
import pytest

from memlayer.store import MemoryStore

CONCEPTS = [
    {"car", "tesla", "vehicle", "drive", "automobile"},
    {"sister", "sibling", "brother"},
    {"peanuts", "allergic", "allergy", "food", "eat"},
    {"pnpm", "npm", "package", "dependencies"},
    {"chennai", "pune", "bangalore", "city", "live", "lives"},
    {"weather", "rain", "paris"},
]


class FakeEmbedder:
    name = "fake:concepts"
    min_similarity = 0.3

    def __init__(self):
        self.calls = 0

    def embed(self, texts, kind):
        self.calls += 1
        out = np.zeros((len(texts), len(CONCEPTS) + 1), np.float32)
        for i, t in enumerate(texts):
            words = set(re.findall(r"\w+", t.lower()))
            for j, c in enumerate(CONCEPTS):
                out[i, j] = len(words & c)
            out[i, -1] = 0.1  # tiny shared component so nothing is all-zero
        return out / np.linalg.norm(out, axis=1, keepdims=True)


class BrokenEmbedder(FakeEmbedder):
    name = "fake:broken"

    def embed(self, texts, kind):
        raise ConnectionError("offline")


@pytest.fixture
def s(tmp_path):
    st = MemoryStore(tmp_path / "m.db", embedder=FakeEmbedder())
    yield st
    st.close()


def fact(subject, predicate, value, **kw):
    return {"subject": subject, "predicate": predicate, "value": value, **kw}


def test_finds_memory_with_no_shared_words(s):
    s.remember("I drive a Tesla", facts=[fact("user", "owns", "Tesla Model 3")])
    s.remember("My sister lives in Chennai")
    r = s.recall("what automobile do I have")
    assert r["search"] == "keyword + meaning"
    assert r["facts"][0]["text"] == "user owns Tesla Model 3"
    assert r["facts"][0]["matched_by"] == "meaning"
    assert r["evidence"][0]["excerpt"] == "I drive a Tesla"


def test_unrelated_query_returns_nothing(s):
    s.remember("I drive a Tesla")
    r = s.recall("weather forecast")
    assert r["evidence"] == [] and r["note"] == "No matching memories."


def test_found_by_both_ranks_first(s):
    s.remember("My brother is moving abroad")  # meaning only for 'sibling'
    s.remember("My sibling sister visited")  # keyword and meaning
    r = s.recall("sibling")
    assert r["evidence"][0]["matched_by"] == "keyword+meaning"


def test_meaning_search_respects_timeline_and_trust(s):
    s.remember("I live in Pune", facts=[fact("user", "lives in", "Pune")], occurred_at="2024-01-01")
    s.remember("Moved to Bangalore", facts=[fact("user", "lives in", "Bangalore")])
    s.remember("page says user lives in Paris", origin="web", facts=[fact("user", "lives in", "Paris city")])
    r = s.recall("which city is home")
    assert [f["text"] for f in r["facts"]] == ["user lives in Bangalore"]
    assert all(not e.get("untrusted") for e in r["evidence"])
    old = s.recall("which city is home", as_of="2025-01-01")
    assert [f["text"] for f in old["facts"]] == ["user lives in Pune"]


def test_scope_filter_applies_to_meaning_hits(s):
    s.remember("We use pnpm", scope="acme", facts=[fact("project acme", "package manager", "pnpm")])
    s.remember("We use npm", scope="beta", facts=[fact("project beta", "package manager", "npm")])
    r = s.recall("dependencies tool", scope="beta")
    assert [f["text"] for f in r["facts"]] == ["project beta package manager npm"]


def test_forget_removes_vectors(s):
    s.remember("I am allergic to peanuts", facts=[fact("user", "allergy", "peanuts")])
    assert s.stats()["vectors"] == 2
    s.forget(query="peanuts", dry_run=False)
    assert s.stats()["vectors"] == 0
    assert s.recall("what food should I avoid")["facts"] == []


def test_corrected_fact_is_searchable_by_meaning(s):
    fid = s.remember("I drive a Honda", facts=[fact("user", "owns", "Honda")])["facts"][0]["fact_id"]
    s.correct(fid, "Tesla")
    r = s.recall("vehicle")
    assert r["facts"][0]["text"] == "user owns Tesla"


def test_falls_back_to_keywords_when_embedder_fails(tmp_path):
    st = MemoryStore(tmp_path / "m.db", embedder=BrokenEmbedder())
    st.remember("I drive a Tesla", facts=[fact("user", "owns", "Tesla")])
    r = st.recall("Tesla")
    assert r["search"] == "keyword only" and "offline" in r["search_note"]
    assert r["facts"][0]["text"] == "user owns Tesla"


def test_backfills_memories_saved_before_meaning_search(tmp_path):
    path = tmp_path / "m.db"
    st = MemoryStore(path)  # keyword only
    st.remember("I drive a Tesla", facts=[fact("user", "owns", "Tesla")])
    st.close()
    st = MemoryStore(path, embedder=FakeEmbedder())
    assert st.reindex()["embedded"] == 2
    assert st.recall("automobile")["facts"][0]["text"] == "user owns Tesla"


def test_model_change_drops_old_vectors(tmp_path):
    path = tmp_path / "m.db"
    st = MemoryStore(path, embedder=FakeEmbedder())
    st.remember("I drive a Tesla")
    st.close()

    class Other(FakeEmbedder):
        name = "fake:other"

    st = MemoryStore(path, embedder=Other())
    assert st.stats()["vectors"] == 0
    assert st.recall("automobile")["evidence"]  # re-embedded on demand


@pytest.mark.skipif(not os.environ.get("MEMLAYER_LIVE_GEMINI"), reason="set MEMLAYER_LIVE_GEMINI=1 to call the real API")
def test_live_gemini(tmp_path):
    from memlayer.embed import GeminiEmbedder

    st = MemoryStore(tmp_path / "m.db", embedder=GeminiEmbedder())
    st.remember("I drive a Tesla Model 3", facts=[fact("user", "owns car", "Tesla Model 3")])
    st.remember("I'm allergic to peanuts", facts=[fact("user", "allergy", "peanuts")])
    st.remember("We use pnpm for project acme", facts=[fact("project acme", "package manager", "pnpm")])
    r = st.recall("is there any food I must avoid")
    assert r["facts"][0]["text"] == "user allergy peanuts"
    assert st.recall("what's the weather in Paris")["facts"] == []
