"""Promises the README makes: the past stays past, secrets aren't kept, deleted means deleted."""

import json
import os
import stat
import sys

import anyio
import pytest

from memlayer import maintenance
from memlayer.native_host import Handler
from memlayer.safety import redact
from memlayer.store import MemoryStore


def F(p, v, **kw):
    return [{"subject": "user", "predicate": p, "value": v, **kw}]


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    yield s
    s.close()


def facts(st, q="where does user live", **kw):
    return [f["text"] for f in st.recall(q, **kw)["facts"]]


# --- the past stays past


@pytest.mark.parametrize("how", ["said then", "valid_from", "valid_to", "extracted later", "extracted as past"])
def test_mentioning_the_past_keeps_the_present(st, how):
    st.remember("I live in Bangalore", facts=F("lives in", "Bangalore"), occurred_at="2025-01-01")
    st.recall("where does user live")
    text = "In 2019 I lived in Chennai"
    if how == "said then":
        out = st.remember(text, facts=F("lives in", "Chennai"), occurred_at="2019-05-01")["facts"][0]
    elif how == "valid_from":
        out = st.remember(text, facts=F("lives in", "Chennai", valid_from="2019-01-01"))["facts"][0]
        assert "Bangalore" in out["why"]
    elif how == "valid_to":
        out = st.remember(text, facts=F("lives in", "Chennai", valid_from="2019-01-01", valid_to="2019-12-31"))["facts"][0]
    elif how == "extracted later":
        ep = st.remember(text, extract_later=True, occurred_at="2019-05-01")["episode_id"]
        out = st.save_extraction(ep, F("lives in", "Chennai"))["facts"][0]
    else:
        ep = st.remember(text, extract_later=True)["episode_id"]
        out = st.save_extraction(ep, F("lives in", "Chennai", past=True))["facts"][0]
    assert "replaced" not in out and out["status"] in ("superseded", "ended")
    assert facts(st) == ["user lives in Bangalore"]
    if how != "extracted as past":
        assert facts(st, as_of="2019-06-01") == ["user lives in Chennai"]
    assert facts(st, as_of="2025-06-01") == ["user lives in Bangalore"]
    # It wasn't contradicted, so the current fact isn't marked as doubtful.
    assert st.inbox().get("flagged") is None
    maintenance.run(st)
    assert facts(st) == ["user lives in Bangalore"]


def test_changes_told_in_order_still_replace(st):
    st.remember("a", facts=F("lives in", "Pune"), occurred_at="2024-01-01")
    out = st.remember("b", facts=F("lives in", "Goa"))["facts"][0]
    assert out["replaced"][0]["old_value"] == "Pune" and facts(st) == ["user lives in Goa"]


def test_approving_a_held_fact_makes_it_current(st):
    held = st.remember("page", facts=F("lives in", "Delhi"), origin="web", occurred_at="2025-01-01")["facts"][0]
    st.remember("b", facts=F("lives in", "Goa"), occurred_at="2025-06-01")
    st.review(held["fact_id"], True)
    assert facts(st) == ["user lives in Delhi"]


# --- secrets


@pytest.mark.parametrize("text", [
    "my hdfc netbanking password is Lotus#991", "password for netflix is Meera2023", "password hunter2",
    "my password: sunshine", "OTP is 482913", "upi pin 4821", "PAN ABCPE1234F", "ssn 123-45-6789",
    "sk_" + "live_" + "a1B2" * 6, "gsk_" + "a1B2" * 8, "hf_" + "a1B2" * 8, "aadhaar 2341 2341 2346",
])
def test_secrets_are_redacted(text):
    clean, kinds = redact(text)
    assert kinds and "[REDACTED" in clean
    assert not any(s in clean for s in ("Lotus", "Meera2023", "hunter2", "sunshine", "482913", "4821", "1234F", "6789", "a1B2", "2346"))


@pytest.mark.parametrize("text", [
    "the token is stored in the db", "password is required", "the secret is that we ship weekly",
    "reset the password flow", "a token budget of 2000", "PIN: 560001", "order 1234 5678 9012",
    "the api key for staging is missing", "write a password manager in Rust",
])
def test_ordinary_sentences_are_left_alone(text):
    assert redact(text) == (text, [])


def test_lookups_never_keep_secrets_or_drafts(st, tmp_path):
    st.remember("I live in Pune", facts=F("lives in", "Pune"))
    st.recall("my netbanking password is hunter2xyz")
    st.search_messages("password: hunter2xyz")
    Handler(lambda: st).handle({"id": 1, "method": "recall", "params": {"query": "draft about my divorce", "draft": True}})
    log = json.dumps([tuple(r) for r in st.db.execute("SELECT * FROM recall_log")])
    assert "hunter2" not in log and "divorce" not in log
    st.db.execute("UPDATE recall_log SET at='2020-01-01T00:00:00Z'")
    maintenance.run(st)
    assert st.db.execute("SELECT count(*) FROM recall_log").fetchone()[0] == 0  # old lookups expire


def test_files_are_private(tmp_path):
    old = os.umask(0o022)
    try:
        s = MemoryStore(tmp_path / ".memlayer" / "m.db")
        s.remember("hello")
        s.export(tmp_path / "e.json")
        for p in [*(tmp_path / ".memlayer").iterdir(), tmp_path / "e.json"]:
            assert stat.S_IMODE(p.stat().st_mode) == 0o600, p
        assert stat.S_IMODE((tmp_path / ".memlayer").stat().st_mode) == 0o700
        s.close()
    finally:
        os.umask(old)


# --- deletion


def raw(tmp_path, word):
    return sum(p.read_bytes().count(word.encode()) for p in tmp_path.iterdir() if p.is_file())


def test_deletion_reaches_reports_notes_and_the_sync_log(st, tmp_path):
    # merged duplicates (cleanup report), a correction, a replaced value, a rename, notes and empty lookups
    st.remember("x", facts=[*F("condition", "Zorbitis", exclusive=False), *F("condition", "the Zorbitis", exclusive=False)])
    fid = st.remember("y", facts=F("partner", "Zorbitis"))["facts"][0]["fact_id"]
    st.recall("user partner")
    st.correct(fid, "Sam", note="was Zorbitis before")
    st.feedback([{"id": st.recall("user partner")["facts"][0]["fact_id"], "verdict": "helpful", "note": "not Zorbitis"}])
    st.recall("anything on Zorbitis there?")
    maintenance.run(st)
    assert st.verify_deleted("Zorbitis")["found_anywhere"]
    st.forget(query="Zorbitis", dry_run=False)
    assert not st.verify_deleted("Zorbitis")["found_anywhere"], st.verify_deleted("Zorbitis")
    assert raw(tmp_path, "Zorbitis") == 0
    assert facts(st, "user partner") == ["user partner Sam"]


def test_the_check_covers_every_table(st):
    st.db.execute("CREATE TABLE something_new(a TEXT)")
    st.db.execute("INSERT INTO something_new VALUES('has Zorbitis inside')")
    assert st.verify_deleted("zorbitis")["found_anywhere"]


def test_data_from_older_versions_is_cleaned_once(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    fid = s.remember("y", facts=F("partner", "Sam"))["facts"][0]["fact_id"]
    with s.db:
        s.db.execute("UPDATE facts SET note='corrected by user (was: Quillon)' WHERE id=?", (fid,))
        s.db.execute("INSERT INTO recall_log(id,at,client_app,query,returned_ids) VALUES('rc_1','2026-12-01T00:00:00Z','x','password: Quillon','[]')")
        s.db.execute("INSERT INTO maintenance_runs VALUES('mt_1','2026-12-01T00:00:00Z',0,?)",
                     (json.dumps({"merged": [{"merged": "user partner Quillon", "into": "fa_1"}]}),))
        s.db.execute("DROP TRIGGER sync_ep_add")
        s.db.execute("CREATE TRIGGER sync_ep_add AFTER INSERT ON episodes BEGIN SELECT 1; END")  # an old one
        s.db.execute("PRAGMA user_version=0")
    s.close()
    s = MemoryStore(tmp_path / "m.db")
    assert not s.verify_deleted("Quillon")["found_anywhere"], s.verify_deleted("Quillon")
    ep = s.remember("new message", conversation_id="c1")["episode_id"]
    op = s.db.execute("SELECT payload FROM oplog WHERE row_id=? AND type='ep_add'", (ep,)).fetchone()
    assert op and json.loads(op[0])["conversation_id"] == "c1"
    s.close()


# --- errors and the browser helper


def test_the_ai_sees_what_went_wrong(tmp_path):
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    env = {**os.environ, "MEMLAYER_DB": str(tmp_path / "m.db"), "MEMLAYER_EMBEDDER": "none", "MEMLAYER_AUTO_CLEANUP": "0"}

    async def text(args, **extra):
        params = StdioServerParameters(command=sys.executable, args=["-m", "memlayer.server"], env={**env, **extra})
        async with Client(params) as c:
            r = await c.call_tool("recall", args)
            return r.content[0].text, r.is_error

    async def run():
        t, err = await text({"query": "x", "as_of": "last week"})
        assert err and "ISO format" in t
        (tmp_path / "bad.db").write_bytes(b"not a database" * 100)
        t, err = await text({"query": "x"}, MEMLAYER_DB=str(tmp_path / "bad.db"))
        assert err and "encrypted" in t

    anyio.run(run)


def test_helper_saves_a_resent_message_once_at_its_own_time(st):
    h = Handler(lambda: st)
    p = {"site": "chatgpt", "role": "user", "content": "x" * 200_000, "message_id": "m1", "at": "2026-12-20T10:00:00.000Z"}
    for i in range(2):
        assert h.handle({"id": i, "method": "remember", "params": p})["ok"]
    rows = st.db.execute("SELECT length(content), occurred_at FROM episodes").fetchall()
    assert [tuple(r) for r in rows] == [(200_000, "2026-12-20T10:00:00Z")]


# --- forgetting only what was meant; opposites


def test_forget_needs_every_word(st):
    st.remember("My manager is Farah", facts=F("manager", "Farah"))
    st.remember("Checkout uses Postgres", facts=[{"subject": "project checkout", "predicate": "database", "value": "Postgres"}])
    r = st.forget(query="my manager at checkout")
    assert r["episodes"] == r["facts"] == [] and "by id" in r["next"]
    assert len(st.forget(query="manager Farah")["facts"]) == 1


def test_opposites_end_the_earlier_fact(st):
    st.remember("a", facts=F("likes", "sushi", exclusive=False), occurred_at="2024-01-01")
    st.remember("b", facts=F("likes", "ramen", exclusive=False), occurred_at="2024-01-01")
    out = st.remember("c", facts=F("dislikes", "Sushi", exclusive=False), occurred_at="2025-01-01")["facts"][0]
    assert out["replaced"][0]["old_value"] == "likes sushi"
    assert sorted(facts(st, "what does user like: sushi ramen")) == ["user dislikes Sushi", "user likes ramen"]
    assert "user likes sushi" in facts(st, "sushi", as_of="2024-06-01")
    # An assistant's guess can't end something the user said, and an old statement can't end a newer one.
    st.remember("d", facts=F("dislikes", "ramen", exclusive=False), origin="assistant")
    st.remember("e", facts=F("likes", "sushi", exclusive=False), occurred_at="2023-01-01")
    assert {"user likes ramen", "user dislikes Sushi"} <= set(facts(st, "sushi ramen"))
