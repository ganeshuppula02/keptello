"""Conflicts: one kind of fact under two names, and facts reported as contradicting each other."""

import os
import sys

import anyio
import pytest

from memlayer import conflicts, maintenance, sync
from memlayer.store import MemoryStore
from tests.test_meaning import FakeEmbedder


def fact(subject, predicate, value, **kw):
    return {"subject": subject, "predicate": predicate, "value": value, **kw}


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    yield s
    s.close()


def add(st, text, subject, predicate, value, at=None, **kw):
    return st.remember(text, facts=[fact(subject, predicate, value, **kw)], occurred_at=at)["facts"][0]["fact_id"]


def current(st, q):
    return sorted(f["text"] for f in st.recall(q)["facts"])


def test_same_value_under_two_names_is_unified_and_merged(st):
    a = add(st, "We host atlas on fly.io", "project atlas", "deploy target", "fly.io")
    b = add(st, "atlas runs on fly.io", "project atlas", "hosted on", "fly.io")
    r = maintenance.run(st)
    assert r["relations"] == {"names_unified": 1, "conflicts_found": 0} and len(r["merged"]) == 1
    assert current(st, "where is atlas deployed") == ["project atlas deploy target fly.io"]
    tl = st.explain(b)["timeline"]
    assert {t["status"] for t in tl} == {"active", "merged"}
    assert any("renamed from 'hosted on'" in (t.get("note") or "") for t in tl)
    assert st.conflict_count() == 0 and a in [t["fact_id"] for t in tl]


def test_different_values_go_to_the_inbox(st):
    add(st, "I live in Pune", "user", "lives in", "Pune", at="2024-01-01")
    add(st, "My home city is Goa", "user", "home city", "Goa", at="2026-01-01")
    maintenance.run(st)
    (c,) = conflicts.open_conflicts(st)
    assert c["kind"] == "same_relation" and "same kind of fact under two names" in c["why"]
    assert {c["first"]["value"], c["second"]["value"]} == {"Pune", "Goa"}
    assert st.stats()["conflicts"] == 1
    maintenance.run(st)  # running again doesn't add it twice
    assert len(conflicts.open_conflicts(st)) == 1


def test_keep_one(st):
    add(st, "I live in Pune", "user", "lives in", "Pune")
    add(st, "My home city is Goa", "user", "home city", "Goa")
    maintenance.run(st)
    (c,) = conflicts.open_conflicts(st)
    pick = "keep_first" if c["first"]["value"] == "Goa" else "keep_second"
    conflicts.resolve(st, c["conflict_id"], pick)
    assert current(st, "where does user live home city") == ["user home city Goa"]
    maintenance.run(st)
    assert conflicts.open_conflicts(st) == []


def test_same_thing_keeps_history_and_newest_wins(st):
    add(st, "I live in Pune", "user", "lives in", "Pune", at="2024-01-01")
    add(st, "My home city is Goa now", "user", "home city", "Goa", at="2026-01-01")
    maintenance.run(st)
    (c,) = conflicts.open_conflicts(st)
    out = conflicts.resolve(st, c["conflict_id"], "same_thing")
    assert out["current"] == "Goa" and out["name"] == "lives in"  # the standard name is kept
    assert [f["text"] for f in st.recall("where does user live", as_of="2025-01-01")["facts"]] == ["user lives in Pune"]
    assert st.db.execute("SELECT count(DISTINCT predicate) FROM facts").fetchone()[0] == 1


def test_both_true_is_never_asked_again(st):
    add(st, "I live in Pune", "user", "lives in", "Pune")
    add(st, "Work is based in Mumbai", "user", "based in", "Mumbai")
    maintenance.run(st)
    (c,) = conflicts.open_conflicts(st)
    conflicts.resolve(st, c["conflict_id"], "both_true")
    maintenance.run(st)
    assert conflicts.open_conflicts(st) == [] and len(current(st, "Pune Mumbai")) == 2
    with pytest.raises(ValueError):
        conflicts.resolve(st, c["conflict_id"], "flip a coin")


def test_no_pairing_across_subjects_or_scopes(st):
    add(st, "I live in Pune", "user", "lives in", "Pune")
    add(st, "My sister's home city is Delhi", "user's sister", "home city", "Delhi")
    st.remember("work office city", scope="work", facts=[fact("user", "home city", "Mumbai")])
    maintenance.run(st)
    assert conflicts.open_conflicts(st) == []


def test_meaning_matches_are_asked_not_merged(tmp_path):
    st = MemoryStore(tmp_path / "m.db", embedder=FakeEmbedder())
    add(st, "My automobile is a Tesla", "user", "automobile model", "Tesla")
    add(st, "Vehicle brand: Tesla", "user", "vehicle brand", "Tesla")
    r = maintenance.run(st)
    assert r["relations"]["names_unified"] == 0
    (c,) = conflicts.open_conflicts(st)
    assert "mean nearly the same thing" in c["why"]
    st.close()


def test_reported_contradiction(st):
    a = add(st, "I use a Mac", "user", "computer", "Mac")
    b = add(st, "I switched to Linux", "user", "operating system", "Linux")
    out = conflicts.report(st, a, b, app="claude-code")
    assert out["status"] == "sent to the user's inbox"
    (c,) = conflicts.open_conflicts(st)
    assert c["kind"] == "contradiction" and "(claude-code)" in c["why"]
    conflicts.resolve(st, c["conflict_id"], "keep_second")
    assert conflicts.report(st, a, b)["status"] == "already decided"
    with pytest.raises(ValueError):
        conflicts.report(st, a, "fa_missing")


def test_conflicts_hold_no_text_and_go_with_their_facts(st):
    add(st, "Codename Bluebird", "user", "lives in", "Bluebird Lane")
    add(st, "home city Redwood", "user", "home city", "Redwood")
    maintenance.run(st)
    row = st.db.execute("SELECT * FROM conflicts").fetchone()
    assert "Bluebird" not in " ".join(str(v) for v in tuple(row))
    st.forget(query="Bluebird", dry_run=False)  # the fact and the message it came from
    assert st.db.execute("SELECT count(*) FROM conflicts").fetchone()[0] == 0
    assert not st.verify_deleted("Bluebird")["found_anywhere"]


def test_renames_conflicts_and_decisions_sync(tmp_path):
    share = tmp_path / "share"
    sync.SyncFolder(share, "pw", create=True)
    a, b = MemoryStore(tmp_path / "a.db"), MemoryStore(tmp_path / "b.db")
    add(a, "atlas on fly.io", "project atlas", "hosted on", "fly.io")
    add(a, "atlas deploy target fly.io", "project atlas", "deploy target", "fly.io")
    add(a, "I live in Pune", "user", "lives in", "Pune")
    add(a, "home city Goa", "user", "home city", "Goa")
    maintenance.run(a)
    for s in (a, b):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    assert b.db.execute("SELECT count(DISTINCT predicate) FROM facts WHERE subject='project atlas'").fetchone()[0] == 1
    hits = b.db.execute("SELECT text FROM facts_fts WHERE facts_fts MATCH 'hosted'").fetchall()
    assert hits == [] and b.recall("atlas deploy target")["facts"][0]["text"] == "project atlas deploy target fly.io"
    (c,) = conflicts.open_conflicts(b)
    conflicts.resolve(b, c["conflict_id"], "both_true")
    for s in (b, a):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    assert conflicts.open_conflicts(a) == []
    a.close(), b.close()


def test_mcp_tools(tmp_path):
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from tests.test_mcp_e2e import _data

    db = tmp_path / "m.db"
    s = MemoryStore(db)
    ids = [add(s, "I use a Mac", "user", "computer", "Mac"), add(s, "I use Linux", "user", "operating system", "Linux")]
    s.close()
    params = StdioServerParameters(command=sys.executable, args=["-m", "memlayer.server"],
                                   env={**os.environ, "MEMLAYER_DB": str(db), "MEMLAYER_EMBEDDER": "none", "MEMLAYER_TOOLS": "all",
                                        "MEMLAYER_APP": "cursor", "MEMLAYER_AUTO_CLEANUP": "0"})

    async def run():
        async with Client(params) as c:
            await c.call_tool("memory_report_conflict", {"fact_id_a": ids[0], "fact_id_b": ids[1]})
            lst = _data(await c.call_tool("memory_conflicts", {}))["conflicts"]
            assert len(lst) == 1
            prof = _data(await c.call_tool("memory_profile", {}))
            assert prof["conflicts"] == 1
            done = _data(await c.call_tool("memory_resolve_conflict", {"conflict_id": lst[0]["conflict_id"],
                                                                        "resolution": "keep_second"}))
            assert done["resolution"] == "keep_second"

    anyio.run(run)
