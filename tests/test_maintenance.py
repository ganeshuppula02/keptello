import json

import pytest

from memlayer import maintenance
from memlayer.store import MemoryStore
from tests.test_meaning import FakeEmbedder


def fact(subject, predicate, value, **kw):
    return {"subject": subject, "predicate": predicate, "value": value, **kw}


@pytest.fixture
def s(tmp_path):
    st = MemoryStore(tmp_path / "m.db")
    yield st
    st.close()


def backdate(s, fact_id, days, col="recorded_at"):
    s.db.execute(f"UPDATE facts SET {col}=datetime('now', ?) || 'Z' WHERE id=?", (f"-{days} days", fact_id))
    s.db.commit()


def test_aliases_are_canonical_on_write(s):
    s.remember("I'm vegetarian", facts=[fact("me", "diet", "vegetarian")])
    out = s.remember("the user eats only veg", facts=[fact("The User", "diet", "vegetarian")])
    assert out["facts"][0]["status"] == "confirmed"


def test_unify_old_alias_rows_and_resolve_clash(s):
    # Simulate rows written before aliases were unified.
    a = s.remember("I live in Pune", facts=[fact("user", "lives in", "Pune")], occurred_at="2024-01-01")["facts"][0]["fact_id"]
    b = s.remember("I live in Goa", facts=[fact("someone", "lives in", "Goa")])["facts"][0]["fact_id"]
    s.db.execute("UPDATE facts SET subject='me' WHERE id=?", (b,))
    s.db.commit()
    r = maintenance.run(s)
    assert r["subjects_unified"] == 1
    assert [f["text"] for f in s.recall("where does user live")["facts"]] == ["user lives in Goa"]
    assert s.explain(a)["timeline"][0]["status"] == "superseded"


def test_merges_duplicates_by_text_and_keeps_history(s):
    a = s.remember("I like Go", facts=[fact("user", "likes", "Go", exclusive=False)], occurred_at="2026-01-01")["facts"][0]["fact_id"]
    s.remember("I like the Go!", facts=[fact("user", "likes", "the Go!", exclusive=False)], occurred_at="2026-02-01")
    s.remember("I like Rust", facts=[fact("user", "likes", "Rust", exclusive=False)])
    r = maintenance.run(s)
    assert len(r["merged"]) == 1 and r["merged"][0]["into"] == a
    texts = sorted(f["text"] for f in s.recall("what does user like")["facts"])
    assert texts == ["user likes Go", "user likes Rust"]
    tl = s.explain(a)["timeline"]
    assert {t["status"] for t in tl if t["value"] in ("Go", "the Go!")} == {"active", "merged"}
    assert s.db.execute("SELECT confirmations FROM facts WHERE id=?", (a,)).fetchone()[0] == 2


def test_merges_duplicates_by_meaning(tmp_path):
    st = MemoryStore(tmp_path / "m.db", embedder=FakeEmbedder())
    st.remember("I drive a car", facts=[fact("user", "uses", "car", exclusive=False)])
    st.remember("I drive a tesla", facts=[fact("user", "uses", "tesla vehicle", exclusive=False)])
    st.remember("I use pnpm", facts=[fact("user", "uses", "pnpm", exclusive=False)])
    r = maintenance.run(st)
    assert len(r["merged"]) == 1
    assert st.stats()["facts_active"] == 2


def test_never_merges_across_scopes_or_subjects(s):
    s.remember("x", scope="work", facts=[fact("user", "likes", "tea", exclusive=False)])
    s.remember("x", scope="home", facts=[fact("user", "likes", "tea", exclusive=False)])
    s.remember("x", facts=[fact("user's sister", "likes", "tea", exclusive=False)])
    assert maintenance.run(s)["merged"] == []


def test_expires_old_proposals_only(s):
    old = s.remember("web says x", origin="web", facts=[fact("user", "theme", "light")])["facts"][0]["fact_id"]
    new = s.remember("web says y", origin="web", facts=[fact("user", "font", "mono")])["facts"][0]["fact_id"]
    backdate(s, old, 45)
    assert maintenance.run(s)["expired_proposals"] == 1
    st = dict(s.db.execute("SELECT id, status FROM facts").fetchall())
    assert st[old] == "expired" and st[new] == "proposed"


def test_unused_facts_fade_and_rank_lower(s):
    a = s.remember("note", facts=[fact("project x", "linter", "ruff", exclusive=False)])["facts"][0]["fact_id"]
    b = s.remember("note", facts=[fact("project x", "linter", "flake8", exclusive=False)])["facts"][0]["fact_id"]
    for fid in (a, b):
        backdate(s, fid, 400)
        backdate(s, fid, 400, "valid_from")
    for _ in range(5):  # b keeps getting used
        s.db.execute("UPDATE facts SET use_count=use_count+1, last_used=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (b,))
    s.db.commit()
    r = maintenance.run(s)
    sal = dict(s.db.execute("SELECT id, salience FROM facts").fetchall())
    assert sal[a] < 0.25 <= sal[b] and r["salience"]["fading"] == 1
    assert s.recall("project x linter")["facts"][0]["fact_id"] == b
    assert len(s.recall("project x linter")["facts"]) == 2  # faded, never hidden


def test_recall_tracks_usage(s):
    fid = s.remember("I use vim", facts=[fact("user", "editor", "vim")])["facts"][0]["fact_id"]
    s.recall("editor")
    s.recall("editor vim")
    assert s.db.execute("SELECT use_count FROM facts WHERE id=?", (fid,)).fetchone()[0] == 2


def test_profile_summary_with_recent_changes(s):
    s.remember("I live in Pune", facts=[fact("user", "lives in", "Pune")], occurred_at="2024-01-01")
    s.remember("Moved to Bangalore", facts=[fact("user", "lives in", "Bangalore")])
    s.remember("I prefer short answers", facts=[fact("user", "prefers", "short answers", exclusive=False)])
    s.remember("web junk", origin="web", facts=[fact("user", "likes", "spam")])
    maintenance.run(s)
    p = maintenance.profile(s, "personal")
    assert "lives in: Bangalore" in p["text"] and "Pune → Bangalore" in p["text"]
    assert "spam" not in p["text"] and p["awaiting_review"] == 1
    # A new fact makes the stored summary stale, so profile rebuilds it.
    s.remember("I use neovim", facts=[fact("user", "editor", "neovim")])
    assert "editor: neovim" in maintenance.profile(s, "personal")["text"]


def test_dry_run_changes_nothing(s):
    s.remember("a", facts=[fact("user", "likes", "Go", exclusive=False)])
    s.remember("b", facts=[fact("user", "likes", "the Go", exclusive=False)])
    before = s.db.execute("SELECT id, status, salience FROM facts ORDER BY id").fetchall()
    r = maintenance.run(s, dry_run=True)
    assert r["dry_run"] and len(r["merged"]) == 1
    after = s.db.execute("SELECT id, status, salience FROM facts ORDER BY id").fetchall()
    assert [tuple(x) for x in before] == [tuple(x) for x in after]
    assert s.db.execute("SELECT count(*) FROM summaries").fetchone()[0] == 0
    assert maintenance.due(s)  # a dry run does not count as the daily run


def test_due_once_a_day(s):
    s.remember("a", facts=[fact("user", "likes", "Go")])
    assert maintenance.due(s)
    maintenance.run(s)
    assert not maintenance.due(s)
    s.db.execute("UPDATE maintenance_runs SET at='2020-01-01T00:00:00Z'")
    s.db.commit()
    assert maintenance.due(s)


def test_forget_removes_merged_duplicates_and_summaries(s):
    a = s.remember("My doctor is Dr Sharma", facts=[fact("user", "doctor", "Dr Sharma", exclusive=False)])["facts"][0]["fact_id"]
    s.remember("doctor: Dr. Sharma", facts=[fact("user", "doctor", "dr sharma", exclusive=False)])
    maintenance.run(s)
    assert "Sharma" in maintenance.profile(s, "personal")["text"]
    s.forget(ids=[a], dry_run=False)
    assert s.db.execute("SELECT count(*) FROM facts WHERE value LIKE '%harma%'").fetchone()[0] == 0
    assert s.db.execute("SELECT count(*) FROM summaries").fetchone()[0] == 0


def test_cli(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("MEMLAYER_EMBEDDER", "none")
    path = tmp_path / "m.db"
    st = MemoryStore(path)
    st.remember("a", facts=[fact("user", "likes", "Go", exclusive=False)])
    st.close()
    maintenance.main(["--db", str(path), "--if-due"])
    assert json.loads(capsys.readouterr().out)["dry_run"] is False
    maintenance.main(["--db", str(path), "--if-due"])
    assert "skipped" in json.loads(capsys.readouterr().out)
