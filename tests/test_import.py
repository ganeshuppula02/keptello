"""Importing ChatGPT, Claude and Gemini exports. The samples follow the formats those exports use."""

import json
import zipfile

import pytest

from keptello import importers, sync
from keptello.native_host import Handler
from keptello.store import MemoryStore

T0 = 1_700_000_000  # 2023-11-14


def node(id_, parent, children, role=None, text=None, t=0, ctype="text", parts=None, hidden=False, extra=None):
    msg = None
    if role:
        content = {"content_type": ctype, "parts": parts if parts is not None else [text]}
        if extra:
            content.update(extra)
        msg = {"id": id_, "author": {"role": role}, "create_time": T0 + t, "content": content,
               "metadata": {"is_visually_hidden_from_conversation": True} if hidden else {}}
    return id_, {"id": id_, "message": msg, "parent": parent, "children": children}


def chatgpt_conversations():
    mapping = dict([
        node("root", None, ["sys"]),
        node("sys", "root", ["ci"], role="system", text="You are ChatGPT", hidden=True),
        node("ci", "sys", ["u1"], role="user", ctype="user_editable_context",
             extra={"user_profile": "I'm a backend engineer in Pune.", "user_instructions": "Be brief."}, parts=[]),
        node("u1", "ci", ["a1"], role="user", text="I live in Pune and work at Lumen Bank.", t=10),
        node("a1", "u1", ["u2-old", "u2-new"], role="assistant", text="Nice! How can I help?", t=20),
        # The first version of this message was edited; only the kept branch should be imported.
        node("u2-old", "a1", ["a2-old"], role="user", text="My dog is called Rex.", t=30),
        node("a2-old", "u2-old", [], role="assistant", text="Rex is a great name.", t=40),
        node("u2-new", "a1", ["tool"], role="user", ctype="multimodal_text",
             parts=[{"content_type": "image_asset_pointer"}, "My dog is called Max, here's a photo."], t=50),
        node("tool", "u2-new", ["a2-new"], role="tool", text="(image analysis)", t=55),
        node("a2-new", "tool", [], role="assistant", text="Max looks happy!", t=60),
    ])
    return [{"id": "conv-1", "conversation_id": "conv-1", "title": "Moving", "create_time": T0,
             "mapping": mapping, "current_node": "a2-new"}]


def chatgpt_zip(tmp_path, with_memory=True):
    z = tmp_path / "chatgpt-export.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("conversations.json", json.dumps(chatgpt_conversations()))
        f.writestr("user.json", json.dumps({"id": "user-x", "email": "someone@example.com"}))
        if with_memory:
            f.writestr("memory.json", json.dumps([
                {"content": "User is vegetarian.", "enabled": True, "timestamp": "2024-01-02T00:00:00Z"},
                {"content": "User likes sailing.", "enabled": False, "timestamp": "2024-01-03T00:00:00Z"},
            ]))
        f.writestr("chat.html", "<html></html>")
    return z


CLAUDE = [{
    "uuid": "c-1", "name": "Project atlas", "created_at": "2025-03-01T10:00:00Z",
    "chat_messages": [
        {"uuid": "m1", "sender": "human", "text": "For project atlas we picked Postgres because of JSONB.",
         "created_at": "2025-03-01T10:00:00Z"},
        {"uuid": "m2", "sender": "assistant", "text": "", "created_at": "2025-03-01T10:00:05Z",
         "content": [{"type": "text", "text": "Good choice for JSON queries."}]},
        {"uuid": "m3", "sender": "human", "text": "thanks", "created_at": "2025-03-01T10:01:00Z"},
    ],
}]

GEMINI = [  # Takeout lists newest first
    {"header": "Gemini Apps", "title": "Prompted My password is hunter22 please remember", "time": "2025-06-02T09:00:00.000Z",
     "products": ["Gemini Apps"], "safeHtmlItem": [{"html": "<p>I won&#39;t store passwords.</p>"}]},
    {"header": "Gemini Apps", "title": "Prompted What's a good name for my corgi puppy?", "time": "2025-06-01T09:00:00.000Z",
     "products": ["Gemini Apps"], "safeHtmlItem": [{"html": "<p>How about <b>Biscuit</b>?</p>"}]},
    {"header": "Search", "title": "Searched for weather", "time": "2025-06-01T08:00:00.000Z", "products": ["Search"]},
]


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    yield s
    s.close()


def rows(st, sql, *a):
    return [tuple(r) for r in st.db.execute(sql, a).fetchall()]


def test_chatgpt_keeps_only_the_branch_you_kept(tmp_path):
    p = importers.parse(chatgpt_zip(tmp_path))
    assert p.recognised == ["conversations.json (ChatGPT conversations)", "memory.json (saved memories)"]
    assert "user.json" in p.unrecognised
    (conv,) = p.conversations
    assert [(m.role, m.text) for m in conv.messages] == [
        ("user", "I live in Pune and work at Lumen Bank."),
        ("assistant", "Nice! How can I help?"),
        ("user", "My dog is called Max, here's a photo."),
        ("assistant", "Max looks happy!"),
    ]
    kinds = {(n.kind, n.text) for n in p.notes}
    assert ("saved memory", "User is vegetarian.") in kinds
    assert not any("sailing" in t for _, t in kinds)  # turned off in ChatGPT, so not imported
    assert any(k == "custom instructions" and "backend engineer" in t for k, t in kinds)


def test_import_keeps_dates_threads_and_queues_your_messages(tmp_path, st):
    r = importers.import_parsed(st, importers.parse(chatgpt_zip(tmp_path)))
    assert (r["conversations"], r["messages"], r["replies"], r["saved_memories"], r["custom_instructions"]) == (1, 2, 2, 1, 1)
    msgs = rows(st, "SELECT role, content, occurred_at, conversation_id, turn, source_app FROM episodes "
                    "WHERE conversation_id IS NOT NULL ORDER BY turn")
    assert [m[4] for m in msgs] == [0, 1, 2, 3]
    assert msgs[0][2].startswith("2023-11-14") and msgs[0][3] == "chatgpt-web:conv-1" and msgs[0][5] == "chatgpt-web"
    pending = [m["text"] for m in st.pending_extraction(50)]
    assert "I live in Pune and work at Lumen Bank." in pending and "Max looks happy!" not in pending
    assert "User is vegetarian." in pending
    # A saved memory is ChatGPT's note about you: trusted less than your own words.
    assert rows(st, "SELECT origin, source_app FROM episodes WHERE content='User is vegetarian.'") == [("assistant", "chatgpt-memory")]
    assert st.recall("where does the user work")["evidence"][0]["app"] == "chatgpt-web"


def test_importing_twice_adds_nothing(tmp_path, st):
    z = chatgpt_zip(tmp_path)
    importers.import_parsed(st, importers.parse(z))
    before = st.stats()["episodes"]
    r = importers.import_parsed(st, importers.parse(z))
    assert r["messages"] == r["replies"] == 0 and r["already_imported"] == 6
    assert st.stats()["episodes"] == before


def test_deleted_messages_stay_deleted_on_reimport(tmp_path, st):
    z = chatgpt_zip(tmp_path)
    importers.import_parsed(st, importers.parse(z))
    st.forget(query="Lumen", dry_run=False)
    r = importers.import_parsed(st, importers.parse(z))
    assert r["previously_deleted"] == 1
    assert not st.verify_deleted("Lumen Bank")["found_anywhere"]


def test_since_and_no_replies(tmp_path, st):
    r = importers.import_parsed(st, importers.parse(chatgpt_zip(tmp_path)),
                                replies=False, since=importers._ts("2024-01-01"))
    assert r["messages"] == 0 and r["replies"] == 0 and r["saved_memories"] == 1
    assert r["older_than_since"] >= 3


def test_claude_from_zip_folder_or_file(tmp_path, st):
    f = tmp_path / "conversations.json"
    f.write_text(json.dumps(CLAUDE))
    folder = tmp_path / "claude-export"
    folder.mkdir()
    (folder / "conversations.json").write_text(json.dumps(CLAUDE))
    z = tmp_path / "claude.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("data-2026/conversations.json", json.dumps(CLAUDE))
    for src in (f, folder, z):
        p = importers.parse(src)
        assert [m.text for m in p.conversations[0].messages] == [
            "For project atlas we picked Postgres because of JSONB.", "Good choice for JSON queries.", "thanks"]
    r = importers.import_parsed(st, importers.parse(z))
    assert r["messages"] == 2 and r["replies"] == 1
    assert [m["text"] for m in st.pending_extraction()] == ["For project atlas we picked Postgres because of JSONB."]


def test_gemini_takeout(tmp_path, st):
    f = tmp_path / "MyActivity.json"
    f.write_text(json.dumps(GEMINI))
    p = importers.parse(f)
    assert [(m.role, m.text) for m in p.conversations[0].messages] == [
        ("user", "What's a good name for my corgi puppy?"), ("assistant", "How about Biscuit?"),
        ("user", "My password is hunter22 please remember"), ("assistant", "I won't store passwords."),
    ]
    importers.import_parsed(st, p)
    # The password was redacted on the way in.
    assert rows(st, "SELECT count(*) FROM episodes WHERE content LIKE '%hunter22%'") == [(0,)]


def test_unrecognised_input(tmp_path):
    f = tmp_path / "random.json"
    f.write_text(json.dumps({"hello": "world"}))
    assert importers.parse(f).recognised == []
    with pytest.raises(SystemExit, match="no ChatGPT, Claude or Gemini export"):
        importers.main([str(f)])
    with pytest.raises(importers.ImportError_):
        importers.parse(tmp_path / "missing.zip")


def test_same_export_on_two_devices_is_stored_once_after_sync(tmp_path):
    share = tmp_path / "share"
    sync.SyncFolder(share, "pw", create=True)
    a, b = MemoryStore(tmp_path / "a.db"), MemoryStore(tmp_path / "b.db")
    z = chatgpt_zip(tmp_path)
    for s in (a, b):
        importers.import_parsed(s, importers.parse(z))
    for s in (a, b, a):
        sync.sync(s, sync.SyncFolder(share, "pw"))
    assert a.stats()["episodes"] == b.stats()["episodes"] == 6
    a.close(), b.close()


def test_cli(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("KEPTELLO_DB", str(tmp_path / "m.db"))
    monkeypatch.setenv("KEPTELLO_EMBEDDER", "none")
    z = chatgpt_zip(tmp_path)
    from keptello import cli

    cli.main(["import", str(z), "--dry-run"])
    out = capsys.readouterr().out
    assert "Found 1 conversations (2 of your messages, 2 replies), 1 saved memories" in out and "Dry run" in out
    assert not (tmp_path / "m.db").exists()
    cli.main(["import", str(z), "--json"])
    res = json.loads(capsys.readouterr().out)
    assert res["imported"]["messages"] == 2 and res["imported"]["awaiting_extraction"] == 4


def test_browser_chats_are_threaded(st):
    h = Handler(lambda: st)
    for i, text in enumerate(["first message here", "second message here"]):
        h.handle({"id": i, "method": "remember", "params": {"site": "claude", "content": text, "chat": "abc-123"}})
    assert {r[0] for r in rows(st, "SELECT conversation_id FROM episodes")} == {"claude-web:abc-123"}
