"""Browsing the full history: filtered message search, reading a conversation, long messages."""

import os
import sys

import anyio
import pytest

from keptello import importers, sync
from keptello.store import MemoryStore, split_text
from tests.test_import import chatgpt_zip
from tests.test_meaning import FakeEmbedder


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    yield s
    s.close()


def chat(st, app, conv, msgs, title=None, day="2025-03-0"):
    ids = []
    for i, (role, text) in enumerate(msgs):
        ids.append(st.remember(text, source_app=app, role=role, origin=role, occurred_at=f"{day}{1 + i // 4}T10:{i:02d}:00",
                               conversation_id=f"{app}:{conv}", turn=i, conversation_title=title)["episode_id"])
    return ids


TRIP = [("user", "Planning a trip to Lisbon in May"), ("assistant", "Great! Trams and pastel de nata."),
        ("user", "Budget is about 1500 euros for the week"), ("assistant", "That's doable with a central hotel."),
        ("user", "Book the Alfama hotel then"), ("assistant", "Noted, Alfama it is.")]


def test_filters(st):
    chat(st, "chatgpt-web", "c1", TRIP, "Lisbon trip")
    chat(st, "claude-web", "c2", [("user", "Budget review for project atlas"), ("assistant", "Here is the budget.")],
         "Atlas budget", day="2025-06-0")
    assert {m["app"] for m in st.search_messages("budget")["messages"]} == {"chatgpt-web", "claude-web"}
    only = st.search_messages("budget", app="claude")["messages"]
    assert {m["app"] for m in only} == {"claude-web"} and only[0]["conversation_title"] == "Atlas budget"
    assert all(m["said_by"] == "assistant" for m in st.search_messages("budget", said_by="assistant")["messages"])
    assert [m["at"][:7] for m in st.search_messages("budget", date_from="2025-05-01")["messages"]] == ["2025-06"] * 2
    assert len(st.search_messages("", conversation_id="chatgpt-web:c1", limit=50)["messages"]) == 6
    newest = st.search_messages("", limit=3)["messages"]
    assert [m["at"] for m in newest] == sorted([m["at"] for m in newest], reverse=True)
    assert st.search_messages("submarine")["note"] == "No matching messages."
    with pytest.raises(ValueError):
        st.search_messages("x", said_by="robot")


def test_open_around_a_message(st):
    ids = chat(st, "chatgpt-web", "c1", TRIP, "Lisbon trip")
    hit = st.search_messages("Alfama hotel")["messages"][0]
    assert hit["conversation"] == "chatgpt-web:c1" and hit["position"] in (4, 5)
    view = st.open_conversation(ids[2], before=1, after=1)
    assert view["conversation"]["title"] == "Lisbon trip" and view["conversation"]["messages"] == 6
    assert [m["text"] for m in view["messages"]] == [TRIP[1][1], TRIP[2][1], TRIP[3][1]]
    assert [m.get("match", False) for m in view["messages"]] == [False, True, False]
    assert (view["more_before"], view["more_after"]) == (1, 2)
    page = st.open_conversation(conversation_id="chatgpt-web:c1", start=3, before=0, after=1)
    assert [m["position"] for m in page["messages"]] == [3, 4]


def test_browser_chats_without_positions_are_ordered_by_time(st):
    for i, text in enumerate(["second message", "first message", "third message"]):
        st.remember(text, source_app="claude-web", conversation_id="claude-web:x",
                    occurred_at=["2025-01-02", "2025-01-01", "2025-01-03"][i])
    view = st.open_conversation(conversation_id="claude-web:x")
    assert [m["text"] for m in view["messages"]] == ["first message", "second message", "third message"]


def test_message_without_conversation(st):
    ep = st.remember("A loose note about tea")["episode_id"]
    out = st.open_conversation(ep)
    assert out["conversation"] is None and out["messages"][0]["text"] == "A loose note about tea"
    with pytest.raises(ValueError):
        st.open_conversation("ep_missing")


def test_recall_points_to_the_conversation(tmp_path, st):
    importers.import_parsed(st, importers.parse(chatgpt_zip(tmp_path)))
    ev = st.recall("where does the user work")["evidence"][0]
    assert ev["conversation"] == "chatgpt-web:conv-1" and ev["position"] == 0
    assert st.open_conversation(ev["episode_id"])["conversation"]["title"] == "Moving"


LONG = ("Quarterly planning notes. " + "We discussed hiring, roadmap and the office move in general terms. " * 60
        + "Decision: the staging database password rotation happens every 30 days via Vault. "
        + "More general discussion about offsites and snacks follows here. " * 30)


def test_split_text_overlaps_and_covers_everything():
    parts = split_text(LONG)
    assert len(parts) >= 5 and all(len(p) <= 1200 for _, p in parts)
    joined = " ".join(p for _, p in parts)
    assert "rotation happens every 30 days via Vault" in joined
    for (s1, p1), (s2, _) in zip(parts, parts[1:]):
        assert s2 < s1 + len(p1)  # consecutive parts overlap


def test_detail_deep_in_a_long_message(st):
    st.remember(LONG)
    for i in range(5):
        st.remember(f"Short note {i} about staging servers and Vault basics.")
    hits = st.search_messages("staging database rotation Vault")["messages"]
    long_hit = next(h for h in hits if "Quarterly" in st.db.execute("SELECT content FROM episodes WHERE id=?",
                                                                     (h["episode_id"],)).fetchone()[0])
    assert "rotation" in long_hit["excerpt"] and len(long_hit["excerpt"]) < 600
    assert st.db.execute("SELECT count(*) FROM chunks").fetchone()[0] >= 5


def test_meaning_search_reaches_inside_long_messages(tmp_path):
    st = MemoryStore(tmp_path / "m.db", embedder=FakeEmbedder())
    long_text = "General notes about the week. " * 80 + "Also: I finally bought a Tesla, the car is great. " + "Filler. " * 200
    st.remember(long_text)
    hits = st.search_messages("which automobile did I get")["messages"]
    assert hits and "Tesla" in hits[0]["excerpt"] and "meaning" in hits[0]["matched_by"]
    st.close()


def test_forgetting_removes_parts_and_the_title(st):
    ep = st.remember(LONG + " Codename Bluebird.", conversation_id="chatgpt-web:secret", conversation_title="Bluebird plans",
                     source_app="chatgpt-web")["episode_id"]
    st.search_messages("Bluebird")
    st.forget(ids=[ep], dry_run=False)
    for text in ("Bluebird", "rotation happens every 30 days"):
        assert not st.verify_deleted(text)["found_anywhere"], st.verify_deleted(text)
    assert st.db.execute("SELECT count(*) FROM conversations").fetchone()[0] == 0


def test_titles_sync_and_are_deleted_everywhere(tmp_path):
    share = tmp_path / "share"
    sync.SyncFolder(share, "pw", create=True)
    a, b = MemoryStore(tmp_path / "a.db"), MemoryStore(tmp_path / "b.db")
    ids = chat(a, "chatgpt-web", "c9", TRIP[:2], "Lisbon trip")
    for s in (a, b):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    assert b.open_conversation(conversation_id="chatgpt-web:c9")["conversation"]["title"] == "Lisbon trip"
    a.forget(ids=ids, dry_run=False)
    for s in (a, b, a):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    for s in (a, b):
        assert not s.verify_deleted("Lisbon trip")["found_anywhere"]
    a.close(), b.close()


def test_mcp_tools(tmp_path):
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from tests.test_mcp_e2e import _data

    db = tmp_path / "m.db"
    s = MemoryStore(db)
    chat(s, "chatgpt-web", "c1", TRIP, "Lisbon trip")
    s.close()
    params = StdioServerParameters(command=sys.executable, args=["-m", "keptello.server"],
                                   env={**os.environ, "KEPTELLO_DB": str(db), "KEPTELLO_EMBEDDER": "none"})

    async def run():
        async with Client(params) as c:
            found = _data(await c.call_tool("memory_search", {"query": "hotel", "app": "chatgpt"}))
            ep = found["messages"][0]["episode_id"]
            view = _data(await c.call_tool("memory_open", {"episode_id": ep, "before": 2, "after": 0}))
            assert view["conversation"]["title"] == "Lisbon trip"
            assert "1500 euros" in " ".join(m["text"] for m in view["messages"])

    anyio.run(run)
