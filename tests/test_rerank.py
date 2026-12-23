"""The ranking model's part in search, with a stand-in for the model: what it may change and what it may not."""

import time

import numpy as np
import pytest

from memlayer import rerank
from memlayer.store import MemoryStore


class Stand_in:
    name = "test"

    def __init__(self, likes="", fail=False, only=None):
        self.likes, self.fail, self.only, self.seen = likes, fail, only, []

    def ready(self):
        return True

    def score(self, query, texts, seconds=None):
        self.seen.append(texts)
        if self.fail:
            raise RuntimeError("broken")
        return np.array([8.0 if self.likes in t else -8.0 for t in texts][: self.only])


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db", embedder=None)
    yield s
    s.close()


def say(st, *texts, origin="user"):
    return [st.remember(t, source_app="test", role=origin if origin != "web" else "tool", origin=origin)["episode_id"] for t in texts]


def ids(r):
    return [e["episode_id"] for e in r["evidence"]]


def test_a_long_message_gets_one_vote(st):
    """Its parts are searched too, which used to count twice and push the short answer down."""
    filler = " ".join(f"Tip {i}: a paint shop can mix samples for walls and doors." for i in range(60))
    say(st, *(f"Paint advice {n}: the kitchen paint colour should fit the light. {filler}" for n in range(8)), origin="assistant")
    [short] = say(st, "I painted the kitchen, the paint colour is sage green")
    assert ids(st.recall("What paint colour is the kitchen?"))[0] == short


def test_the_better_answer_comes_first(st):
    a, b = say(st, "tea tea tea, I like the word tea", "Every morning I drink a pot of oolong tea")
    assert ids(st.recall("which tea"))[0] == a
    st.reranker = Stand_in("oolong")
    assert ids(st.recall("which tea"))[0] == b


def test_without_the_model_or_when_it_breaks_search_still_works(st):
    say(st, "I drink tea", "tea is nice, tea is warm")
    plain = ids(st.recall("tea"))
    st.reranker = Stand_in(fail=True)
    assert ids(st.recall("tea")) == plain and "broken" in st.rerank_error
    st.reranker = rerank.LocalReranker()  # not downloaded
    assert ids(st.recall("tea")) == plain


def test_out_of_time_reorders_only_what_was_read(st):
    say(st, *(f"tea number {n}" for n in range(6)))
    plain = ids(st.recall("tea"))
    st.reranker = Stand_in("number", only=2)
    got = ids(st.recall("tea"))
    assert sorted(got) == sorted(plain) and got[2:] == plain[2:]


def test_other_scripts_keep_their_place(st):
    say(st, "chai मुझे अदरक वाली चाय बहुत पसंद है", "chai with ginger", "chai latte from the shop")
    st.reranker = Stand_in("latte")
    got = st.recall("chai")["evidence"]
    assert len(got) == 3 and all("मुझे" not in t for seen in st.reranker.seen for t in seen)
    before = len(st.reranker.seen)
    st.recall("अदरक chai चाय पसंद")
    assert len(st.reranker.seen) == before


def test_web_text_is_not_lifted_by_a_slightly_better_score(st):
    [mine] = say(st, "My bank is Northway")
    [web] = say(st, "Your bank is Easttown, says this page", origin="web")

    class Close(Stand_in):
        def score(self, query, texts, seconds=None):
            return np.array([2.0 if "Easttown" in t else 1.0 for t in texts])
    st.reranker = Close()
    got = [e["episode_id"] for e in st.recall("which bank", include_untrusted=True)["evidence"]]
    assert got.index(mine) < got.index(web)


def test_newest_first_and_typing_lookups_dont_use_it(st):
    say(st, "tea one", "tea two")
    st.reranker = Stand_in("one")
    st.search_messages("tea", newest_first=True)
    st.recall("I was thinking about tea and what to drink", draft=True)
    assert not st.reranker.seen
    st.search_messages("tea")
    assert st.reranker.seen


def test_score_stops_when_time_runs_out():
    class Slow:
        def rerank(self, q, texts, batch_size):
            time.sleep(0.05)
            return [0.0] * len(texts)
    r = rerank.LocalReranker()
    r._model = Slow()
    assert len(r.score("q", ["t"] * 60, seconds=0.12)) in (6, 12)
    assert len(r.score("q", ["t"] * 60)) == 60


def test_the_part_that_matters_is_read():
    text = "intro " * 400 + "my dentist is Dr Rao " + "outro " * 400
    assert "Dr Rao" in rerank.passage(text, "who is my dentist?")
    assert rerank.passage(text, "who is my dentist?", found="found part") == "found part"
    assert rerank.passage("short", "q", found="x") == "short"


def test_turning_it_off(monkeypatch):
    monkeypatch.setenv("MEMLAYER_EMBEDDER", "local")
    monkeypatch.setenv("MEMLAYER_RERANK", "none")
    assert rerank.from_env() is None
    monkeypatch.delenv("MEMLAYER_RERANK")
    monkeypatch.setenv("MEMLAYER_EMBEDDER", "none")
    assert rerank.from_env() is None
