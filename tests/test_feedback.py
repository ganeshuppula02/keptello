"""Feedback: which memories helped, and how that changes what's recalled."""

import json
import os
import sys

import anyio
import pytest

from memlayer import sync
from memlayer.native_host import Handler
from memlayer.store import MemoryStore


def fact(subject, predicate, value, **kw):
    return {"subject": subject, "predicate": predicate, "value": value, **kw}


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    yield s
    s.close()


def ids(r):
    return [f["fact_id"] for f in r["facts"]] + [e["episode_id"] for e in r["evidence"]]


def test_recording_and_validation(st):
    fid = st.remember("I use vim", facts=[fact("user", "editor", "vim")])["facts"][0]["fact_id"]
    r = st.recall("editor")
    out = st.feedback([{"id": fid, "verdict": "helpful"}, {"id": fid, "verdict": "great"},
                       {"id": "fa_nope", "verdict": "helpful"}], recall_id=r["recall_id"], app="test")
    assert [s["verdict"] for s in out["saved"]] == ["helpful"] and len(out["errors"]) == 2
    terms = st.db.execute("SELECT query_terms FROM feedback").fetchone()[0]
    assert "editor" not in terms and len(json.loads(terms)) == 1  # hashed, not the question's words


def test_helpful_lifts_a_memory_for_similar_questions_only(st):
    a = st.remember("Lisbon trip notes: trams and pastries.")["episode_id"]
    b = st.remember("Lisbon budget notes: 1500 euros.")["episode_id"]
    first = ids(st.recall("Lisbon notes"))
    loser = b if first[0] == a else a
    for _ in range(3):
        r = st.recall("Lisbon notes")
        st.feedback([{"id": loser, "verdict": "helpful"}], recall_id=r["recall_id"])
    assert ids(st.recall("my Lisbon notes"))[0] == loser
    assert st.utility(loser, terms=None)["factor"] == 1.0  # an unrelated question isn't affected


def test_not_relevant_doesnt_spill_over_to_other_questions(st):
    city = st.remember("I live in Pune", facts=[fact("user", "lives in", "Pune")])["facts"][0]["fact_id"]
    st.remember("I work at Lumen Bank", facts=[fact("user", "works at", "Lumen Bank")])
    for _ in range(4):
        r = st.recall("where does the user work, which bank")
        st.feedback([{"id": city, "verdict": "not_relevant"}], recall_id=r["recall_id"])
    assert st.recall("where does the user live")["facts"][0]["fact_id"] == city


def test_outdated_is_global_flagged_and_ignored_for_past_dates(st):
    old = st.remember("I live in Pune", facts=[fact("user", "lives in", "Pune")], occurred_at="2024-01-01")["facts"][0]["fact_id"]
    ep = st.db.execute("SELECT source_episode_id FROM facts WHERE id=?", (old,)).fetchone()[0]
    st.feedback([{"id": ep, "verdict": "outdated"}])
    hit = next(e for e in st.recall("Pune")["evidence"] if e["episode_id"] == ep)
    assert hit["flagged"].startswith("outdated") and st.utility(ep)["factor"] < 1
    assert st.utility(ep, historical=True)["factor"] == 1.0
    assert "flagged" not in next(e for e in st.recall("Pune", as_of="2024-06-01")["evidence"] if e["episode_id"] == ep)


def test_flag_shows_in_inbox_and_clears_when_confirmed(st):
    fid = st.remember("I drive a Kia", facts=[fact("user", "car", "Kia")])["facts"][0]["fact_id"]
    st.feedback([{"id": fid, "verdict": "wrong"}], app="cursor")
    inbox = st.inbox()
    assert inbox["flagged"][0]["fact_id"] == fid and "cursor" in inbox["flagged"][0]["flag"]
    assert st.recall("car")["facts"][0]["flagged"].startswith("wrong")
    st.feedback([{"id": fid, "verdict": "helpful"}])
    assert "flagged" not in st.inbox() and "flagged" not in st.recall("car")["facts"][0]


def test_correcting_a_just_recalled_fact_counts_against_it(st):
    fid = st.remember("I use vim", facts=[fact("user", "editor", "vim")])["facts"][0]["fact_id"]
    st.recall("editor", client_app="claude-code")
    st.correct(fid, "neovim")
    rows = st.db.execute("SELECT verdict, source, app FROM feedback WHERE memory_id=?", (fid,)).fetchall()
    assert [tuple(r) for r in rows] == [("wrong", "implicit", "claude-code")]


def test_a_new_value_replacing_a_just_recalled_fact_marks_it_outdated(st):
    old = st.remember("I live in Pune", facts=[fact("user", "lives in", "Pune")])["facts"][0]["fact_id"]
    st.recall("where do I live")
    st.remember("Moved to Goa", facts=[fact("user", "lives in", "Goa")])
    assert [tuple(r) for r in st.db.execute("SELECT verdict, source FROM feedback WHERE memory_id=?", (old,))] == [
        ("outdated", "implicit")]


def test_no_implicit_signal_without_a_recent_recall(st):
    fid = st.remember("I use vim", facts=[fact("user", "editor", "vim")])["facts"][0]["fact_id"]
    st.recall("editor")
    st.db.execute("UPDATE recall_log SET at='2020-01-01T00:00:00Z'")
    st.db.commit()
    st.correct(fid, "helix")
    other = st.remember("I use tabs", facts=[fact("user", "indent", "tabs")])["facts"][0]["fact_id"]
    st.correct(other, "spaces")  # never recalled
    assert st.db.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0


def test_forgetting_removes_feedback(st):
    fid = st.remember("Codename Bluebird is my project", facts=[fact("user", "codename", "Bluebird")])["facts"][0]["fact_id"]
    r = st.recall("Bluebird codename")
    st.feedback([{"id": fid, "verdict": "helpful"}], recall_id=r["recall_id"])
    st.forget(query="Bluebird", dry_run=False)
    assert st.db.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0
    assert not st.verify_deleted("Bluebird")["found_anywhere"]


def test_feedback_syncs_and_dies_with_its_memory(tmp_path):
    share = tmp_path / "share"
    sync.SyncFolder(share, "pw", create=True)
    a, b = MemoryStore(tmp_path / "a.db"), MemoryStore(tmp_path / "b.db")
    fid = a.remember("I drive a Kia", facts=[fact("user", "car", "Kia")])["facts"][0]["fact_id"]
    a.feedback([{"id": fid, "verdict": "wrong"}], app="laptop")
    for s in (a, b):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    assert b.utility(fid)["flag"].startswith("wrong (laptop")
    b.forget(ids=[fid], dry_run=False)
    for s in (b, a, b):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    for s in (a, b):
        assert s.db.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0
        assert s.db.execute("SELECT count(*) FROM oplog WHERE type='fb_add'").fetchone()[0] == 0
    a.close(), b.close()


def test_browser_helper(st):
    h = Handler(lambda: st)
    ep = st.remember("Alfama hotel booked for May")["episode_id"]
    r = st.recall("Alfama hotel")
    out = h.handle({"id": 1, "method": "feedback", "params": {"site": "chatgpt", "recall_id": r["recall_id"],
                                                               "items": [{"id": ep, "verdict": "helpful"}]}})
    assert out["ok"] and st.db.execute("SELECT app FROM feedback").fetchone()[0] == "chatgpt-web"
    assert not h.handle({"id": 2, "method": "feedback", "params": {"items": "all"}})["ok"]


def test_mcp_tool(tmp_path):
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from tests.test_mcp_e2e import _data

    db = tmp_path / "m.db"
    s = MemoryStore(db)
    s.remember("I use pnpm", facts=[fact("user", "package manager", "pnpm")])
    s.close()
    params = StdioServerParameters(command=sys.executable, args=["-m", "memlayer.server"],
                                   env={**os.environ, "MEMLAYER_DB": str(db), "MEMLAYER_EMBEDDER": "none", "MEMLAYER_TOOLS": "all",
                                        "MEMLAYER_APP": "cursor"})

    async def run():
        async with Client(params) as c:
            r = _data(await c.call_tool("recall", {"query": "package manager"}))
            fid = r["facts"][0]["fact_id"]
            out = _data(await c.call_tool("memory_feedback", {"recall_id": r["recall_id"],
                                                               "items": [{"id": fid, "verdict": "outdated"}]}))
            assert out["saved"][0]["flag"].startswith("outdated (cursor")

    anyio.run(run)


def test_benchmark_suite_small():
    from memlayer.bench import data, suites

    r = suites.feedback_suite(data.generate(3, seed=2))
    mo = r["memlayer (messages only)"]["same questions"]
    assert mo["after"]["answer_first"] >= mo["before"]["answer_first"]
    fx = r["memlayer (facts + messages)"]
    for k in ("same questions", "past dates", "several values"):
        assert fx[k]["after"]["answer_first"] >= fx[k]["before"]["answer_first"] - 0.02, k
