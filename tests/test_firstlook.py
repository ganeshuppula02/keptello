"""The "Start here" page: guesses about the user without any AI, past Claude Code sessions, dropped export files."""

import http.client
import json
import os
import time

import pytest

from keptello import backup, firstlook, hooks, importers, inbox
from keptello.inbox import Api
from keptello.store import MemoryStore

from .test_import import chatgpt_zip


@pytest.fixture(autouse=True)
def claude_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("KEPTELLO_BACKUP_DIR", raising=False)
    return tmp_path / "claude"


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db", key=None)
    yield s
    s.close()


def found(text, **kw):
    return [(f["predicate"], f["value"]) for f in firstlook.spot(text, **kw)]


@pytest.mark.parametrize("text,want", [
    ("I live in Pune, near Baner.", [("lives in", "Pune")]),
    ("By the way, I just moved to New Delhi for work", [("lives in", "New Delhi")]),
    ("I’m a freelance graphic designer and need help", [("job title", "freelance graphic designer")]),
    ("I work at Lumen Bank.", [("works at", "Lumen Bank")]),
    ("I'm allergic to peanuts, it's serious", [("allergy", "peanuts")]),
    ("I speak Telugu, Hindi and English.", [("speaks", "Telugu"), ("speaks", "Hindi"), ("speaks", "English")]),
    ("What should I buy for my sister Emma's birthday?", []),  # a question
    ("I'm allergic to peanuts, which cafes are safe?", [("allergy", "peanuts")]),
    ("I need a gift for my sister Emma.", [("sister", "Emma")]),
    ("I'm studying for the AWS Solutions Architect exam", [("is studying for", "AWS Solutions Architect exam")]),
    ("I prefer tabs over spaces.", [("prefers", "tabs over spaces")]),
])
def test_spots_what_you_say_about_yourself(text, want):
    assert found(text) == want


@pytest.mark.parametrize("text", [
    "If I live in Berlin, do I pay more tax?", "Act as a nurse. I'm a nurse in Boston.", "Write a story: I live in Paris",
    'She said "I live in Rome"', "Translate: I work at Google", "> I live in Oslo", "```\nI live in Lima\n```",
    "Dear all, my name is Paolo Mura", "My friend says I'm a teacher at heart", "I prefer to do it myself",
    "I'm preparing for the Easter Market on Sunday", "I wish I live in Tokyo", "I don't live in Pune", "I live in a small flat",
    "x" * 2000 + " I live in Pune",
])
def test_leaves_the_rest_alone(text):
    assert found(text) == []


def test_saved_memories_and_projects():
    assert found("User lives in Pune.", note=True) == [("lives in", "Pune")]
    assert found("User's dog is named Max", note=True) == [("dog", "Max")]
    assert found("User is vegetarian.", note=True) == [("diet", "vegetarian")]
    assert firstlook.spot("We use Postgres for the database.", project="atlas")[0] == {
        "subject": "project atlas", "predicate": "database", "value": "Postgres", "exclusive": True}
    assert found("We use Postgres for the database.") == []  # whose project?


def test_guesses_are_only_saved_with_a_yes(st):
    st.remember("I live in Pune", occurred_at="2024-01-01", extract_later=True)
    st.remember("I moved to Goa last week", occurred_at="2025-01-01", scope="atlas", extract_later=True)
    st.remember("I live in Goa and love it", occurred_at="2025-03-01", extract_later=True)
    st.remember("My dog Max is sick", occurred_at="2025-03-02", extract_later=True)
    st.remember("I live in Paris", origin="web")
    g = {f["predicate"]: f for f in firstlook.guesses(st)}
    assert g["lives in"]["value"] == "Goa" and g["lives in"]["times"] == 2 and set(g) == {"lives in", "dog"}
    assert st.stats()["facts_active"] == 0 and st.recall("where do I live")["facts"] == []
    firstlook.answer(st, g["lives in"]["key"], True)
    f = st.recall("where do I live")["facts"][0]
    assert f["text"] == "user lives in Goa" and f["since"].startswith("2025-03-01")
    firstlook.answer(st, g["dog"]["key"], False)
    assert firstlook.guesses(st) == [] and st.pending_count() == 4  # an AI still reads the messages properly
    with pytest.raises(ValueError):
        firstlook.answer(st, "nope", True)


def test_a_changed_guess_isnt_asked_again(st):
    st.remember("I'm a developer", occurred_at="2025-01-01")
    g = firstlook.guesses(st)[0]
    firstlook.answer(st, g["key"], True, "backend developer")
    assert st.recall("job title")["facts"][0]["text"] == "user job title backend developer" and firstlook.guesses(st) == []


def test_topics_need_several_conversations(st):
    for i, t in enumerate(["Kubernetes ingress help", "Debugging Kubernetes pods", "Kubernetes vs Nomad", "Pasta recipe"]):
        st.remember(f"message {i}", conversation_id=f"chatgpt-web:{i}", conversation_title=t)
    assert firstlook.topics(st) == [{"topic": "Kubernetes", "conversations": 3}]


def session(home, project, name, *texts, cwd=None):
    d = home / "projects" / project
    d.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "summary"}]
    for i, t in enumerate(texts):
        lines.append({"type": "user" if i % 2 == 0 else "assistant", "uuid": f"{name}-{i}", "cwd": cwd or f"/work/{project}",
                      "timestamp": f"2025-05-0{i + 1}T10:00:00Z", "message": {"role": "user" if i % 2 == 0 else "assistant", "content": t}})
    p = d / f"{name}.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
    return p


def test_claude_code_history_matches_what_the_plugin_saves(st, claude_home, tmp_path, monkeypatch):
    assert importers.claude_code_sessions() == []
    p = session(claude_home, "atlas", "s1", "We use Postgres for the database.", "Good choice.")
    session(claude_home, "pustak", "s2", "I live in Pune, set up Flutter please")
    session(claude_home, "atlas", "agent-x", "a helper's own transcript")
    assert importers.import_claude_code(st)["messages"] == 3
    again = importers.import_claude_code(st)
    assert again["messages"] == again["conversations"] == 0
    monkeypatch.setenv("KEPTELLO_DB", st.path)
    monkeypatch.setenv("KEPTELLO_EMBEDDER", "none")
    assert hooks.capture({"transcript_path": str(p), "session_id": "s1", "cwd": "/work/atlas"}) == {"saved": 0}
    o = firstlook.overview(st)
    assert {x["project"] for x in o["projects"]} == {"atlas", "pustak"}
    g = {(f["subject"], f["predicate"]): f for f in o["guesses"]}
    assert g[("project atlas", "database")]["scope"] == "atlas"
    assert g[("user", "lives in")]["scope"] == "personal"  # about you, wherever you said it


def test_promising_messages_are_read_first(st):
    for i in range(30):
        st.remember(f"How do I sort list number {i}?", extract_later=True, occurred_at=f"2025-01-{i + 1:02}")
    st.remember("I moved to Goa", extract_later=True, occurred_at="2024-01-01")
    batch = st.pending_extraction(5)
    assert batch[0]["text"] == "I moved to Goa" and len(batch) == 5
    assert [m["said_at"] for m in batch] == sorted(m["said_at"] for m in batch)


def test_facts_are_right_when_newer_messages_are_read_first(st):
    old = st.remember("I live in Pune", extract_later=True, occurred_at="2024-01-01")["episode_id"]
    new = st.remember("I live in Goa", extract_later=True, occurred_at="2025-01-01")["episode_id"]
    for ep, city in ((new, "Goa"), (old, "Pune")):
        st.save_extraction(ep, [{"subject": "user", "predicate": "lives in", "value": city, "exclusive": True}], "test")
    assert [f["text"] for f in st.recall("where do I live")["facts"] if f.get("status", "active") == "active"] == ["user lives in Goa"]
    assert "Pune" in str(st.recall("where do I live", as_of="2024-06-01")["facts"])


def wait(api):
    for _ in range(100):
        if api.job["state"] != "running":
            return api.job
        time.sleep(0.05)
    raise AssertionError(api.job)


@pytest.fixture
def srv(st):
    httpd = inbox.serve(st, 0, idle_exit=60, token="k")
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def upload(srv, data, **headers):
    port = srv.server_address[1]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", "/api/upload", body=data, headers={"Host": f"127.0.0.1:{port}", "X-Keptello-Key": "k",
                                                         "Content-Type": "application/octet-stream", **headers})
    r = c.getresponse()
    return r.status, json.loads(r.read())


def test_drop_an_export_on_the_page(srv, st, tmp_path):
    data = chatgpt_zip(tmp_path).read_bytes()
    assert upload(srv, data)[0] == 200
    job = wait(srv.keptello_api)
    assert job["state"] == "done" and job["messages"] > 3
    start = srv.keptello_api.start({})
    assert {("lives in", "Pune"), ("dog", "Max"), ("diet", "vegetarian")} <= {(g["predicate"], g["value"]) for g in start["guesses"]}
    upload(srv, data)
    assert wait(srv.keptello_api)["messages"] == 0
    assert [b["kind"] for b in backup.files(st.path)] == ["before-import"]
    assert not [n for n in os.listdir(tmp_path) if n.startswith(".upload-")]


def test_a_killed_imports_file_is_removed(st, tmp_path):
    old, fresh = tmp_path / ".upload-a.tmp", tmp_path / ".upload-b.tmp"
    old.write_text("chats")
    fresh.write_text("chats")
    os.utime(old, (1, 1))
    inbox.serve(st, 0, idle_exit=60).server_close()
    assert not old.exists() and fresh.exists()


def test_only_promises_local_when_it_is(st, monkeypatch):
    assert Api(st).start({})["local"] is True
    monkeypatch.setenv("KEPTELLO_SYNC_DIR", "/somewhere")
    assert Api(st).start({})["local"] is False


def test_uploads_are_checked(srv, tmp_path):
    assert upload(srv, b"x", **{"X-Keptello-Key": "wrong"})[0] == 401
    assert upload(srv, b"x", **{"Host": "evil.example"})[0] == 403
    assert upload(srv, b"x", **{"Content-Type": "text/plain"})[0] == 415  # what another website could send unasked
    assert upload(srv, b'{"some": "file"}')[0] == 200
    job = wait(srv.keptello_api)
    assert job["state"] == "failed" and "doesn't look like" in job["error"]
    assert upload(srv, b"not json")[0] == 200
    assert wait(srv.keptello_api)["state"] == "failed"
    srv.keptello_api.job = {"state": "running"}
    assert upload(srv, b"x")[0] == 400
    srv.keptello_api.job = {"state": "none"}
    assert not [n for n in os.listdir(tmp_path) if n.startswith(".upload-")]


def test_three_things_and_asking(st):
    api = Api(st)
    with pytest.raises(ValueError):
        api.about({})
    api.about({"lives in": "Goa", "job title": "a teacher", "is working on": "a reading app"})
    assert {f["text"] for f in st.recall("Goa teacher reading app")["facts"]} == {
        "user lives in Goa", "user job title teacher", "user is working on a reading app"}
    assert api.ask({"q": "where do I live"})["facts"][0]["text"] == "user lives in Goa"
    assert api.start({})["claude_code"] == {"sessions": 0, "projects": 0}


def test_command_line(claude_home, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KEPTELLO_DB", str(tmp_path / "c.db"))
    monkeypatch.setenv("KEPTELLO_EMBEDDER", "none")
    with pytest.raises(SystemExit, match="no past Claude Code"):
        importers.main(["claude-code"])
    session(claude_home, "atlas", "s1", "hello there my friend")
    importers.main(["claude-code"])
    out = capsys.readouterr().out
    assert "Imported 1 messages from 1 Claude Code sessions" in out and "keptello start" in out
