"""The six tools every app gets: small, and still able to do what the other fourteen did."""

import json
import os
import sys

import anyio
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from keptello import backup, inbox, server
from keptello.store import MemoryStore

SIX = {"remember", "recall", "memory_search", "memory_open", "correct", "forget"}


def with_server(db, steps, **env):
    """Run steps(call, client) against the real server, as an app would."""
    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "keptello.server"], env={
            **os.environ, "KEPTELLO_DB": str(db), "KEPTELLO_EMBEDDER": "none", "KEPTELLO_APP": "cursor",
            "KEPTELLO_AUTO_CLEANUP": "0", "KEPTELLO_AUTO_BACKUP": "0", **env})
        async with Client(params) as c:
            async def call(name, **args):
                r = await c.call_tool(name, args)
                assert len(r.content) == 1 and r.structured_content is None  # sent once, not twice
                return r.content[0].text if r.is_error else json.loads(r.content[0].text)
            await steps(call, c)
    anyio.run(run)


def fact(value, predicate="lives in", **kw):
    return {"subject": "user", "predicate": predicate, "value": value, **kw}


def test_six_tools_in_few_tokens(tmp_path):
    async def steps(call, c):
        tools = (await c.list_tools()).tools
        assert {t.name for t in tools} == SIX
        assert server.cost(tools, c.instructions) < 1500  # every user pays this in every chat
        text = json.dumps([t.input_schema for t in tools])
        assert "$ref" not in text and '"null"' not in text and '"title"' not in text
        for name in ("memory_feedback", "memory_profile", "memory_pending"):
            assert name not in json.dumps([t.description for t in tools]) + c.instructions
        # An app that says null instead of leaving a value out still works.
        assert "facts" in await call("recall", query="x", scope=None, as_of=None, used=None)
    with_server(tmp_path / "m.db", steps)


def test_all_tools_on_request(tmp_path):
    async def steps(call, c):
        names = {t.name for t in (await c.list_tools()).tools}
        assert SIX < names and len(names) == 20
        assert "awaiting_extraction" in await call("memory_profile")
    with_server(tmp_path / "m.db", steps, KEPTELLO_TOOLS="all")


def test_waiting_messages_become_facts(tmp_path):
    db = tmp_path / "m.db"
    st = MemoryStore(db)
    a = st.remember("I live in Pune", extract_later=True, occurred_at="2024-01-01")["episode_id"]
    b = st.remember("I moved to Goa", extract_later=True, occurred_at="2025-01-01")["episode_id"]
    c_ = st.remember("Write me a haiku", extract_later=True, occurred_at="2025-02-01")["episode_id"]
    st.close()

    async def steps(call, c):
        assert "3 saved messages" in (await call("recall"))["waiting"]
        got = await call("memory_search", waiting=True)
        assert {m["episode_id"] for m in got["messages"]} == {a, b, c_} and "messages_read" in got["how"]
        # Mistakes save nothing, so no message is marked as read with its facts lost.
        for bad in ({"messages_read": [a], "facts": [fact("Pune")]},
                    {"messages_read": [a], "facts": [fact("Goa", episode_id=b)]},
                    {"messages_read": [a, "ep_nope"], "facts": []},
                    {"messages_read": [a], "content": "I live in Pune"},
                    {"content": "I live in Pune", "facts": [fact("Pune", episode_id=a)]}):
            assert "Nothing was saved" in await call("remember", **bad)
        assert (await call("memory_search", waiting=True))["more_after_these"] == 0
        out = await call("remember", messages_read=[b, c_, a],
                         facts=[fact("Goa", episode_id=b), fact("Pune", episode_id=a), fact("Tesla", "car", episode_id=c_)])
        assert out["messages_read"] == 3 and out["still_waiting"] == 0
        assert [f["status"] for f in out["facts"]].count("proposed") == 1  # "Tesla" isn't in the haiku message
        now = await call("recall", query="where do I live")
        assert [f["text"] for f in now["facts"]] == ["user lives in Goa"] and "waiting" not in await call("recall")
        then = await call("recall", query="where do I live", as_of="2024-06-01")
        assert then["facts"][0]["text"] == "user lives in Pune"
        again = await call("remember", messages_read=[a], facts=[])
        assert again["messages_read"] == 0 and again["already_read_before"] == [a]
    with_server(db, steps)


def test_history_doubts_conflicts_and_what_helped(tmp_path):
    db = tmp_path / "m.db"

    async def steps(call, c):
        await call("remember", content="I use a Mac", facts=[fact("Mac", "computer")])
        await call("remember", content="I live in Pune", facts=[fact("Pune")])
        await call("remember", content="I live in Goa now", facts=[fact("Goa")])
        await call("remember", content="I use Linux", facts=[fact("Linux", "operating system")])
        got = await call("recall", query="live Goa")
        assert "recall_id" not in got
        goa = got["facts"][0]["fact_id"]
        mac = (await call("recall", query="Mac computer"))["facts"][0]["fact_id"]
        linux = (await call("recall", query="Linux operating system", used=[mac, "fa_nope"]))["facts"][0]["fact_id"]
        assert "Pune" in json.dumps(await call("memory_open", episode_id=goa))

        flagged = await call("correct", fact_id=goa, unsure=True, note="they mentioned Delhi")
        assert "nothing changed" in flagged["status"]
        assert "new_value" in await call("correct", fact_id=goa, unsure=True, new_value="Delhi")
        assert "no such memory" in await call("correct", fact_id="fa_nope", unsure=True)
        await call("correct", fact_id=mac, conflicts_with=linux)
        assert "1 possible conflict" in (await call("recall"))["conflicts"]
        assert (await call("recall", query="live Goa"))["facts"][0]["text"] == "user lives in Goa"
        assert (await call("correct", fact_id=goa, new_value="User lives in Delhi"))["status"] == "active"
        assert (await call("recall", query="live Delhi"))["facts"][0]["text"] == "user lives in Delhi"
    with_server(db, steps)
    st = MemoryStore(db)
    verdicts = [(r[0], r[1]) for r in st.db.execute("SELECT verdict, app FROM feedback WHERE source='explicit' ORDER BY rowid")]
    assert verdicts == [("helpful", "cursor"), ("wrong", "cursor")]
    rows = [r[0] for r in st.db.execute("SELECT tokens FROM recall_log")]
    assert rows and all(20 < n < 1000 for n in rows)
    act = inbox.Api(st).activity({})
    assert act["cost"]["lookups"] == len(rows) and act["cost"]["tokens"] == sum(rows) and 0 < act["cost"]["tools"] < 1500
    st.close()


def test_export_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KEPTELLO_DB", str(tmp_path / "m.db"))
    with pytest.raises(SystemExit, match="no memory file"):
        backup.export_main([])
    st = MemoryStore(tmp_path / "m.db")
    st.remember("I live in Goa")
    st.close()
    out = tmp_path / "mine.json"
    backup.export_main([str(out)])
    assert "I live in Goa" in out.read_text() and "not encrypted" in capsys.readouterr().err
    assert out.stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit, match="already exists"):
        backup.export_main([str(out)])
