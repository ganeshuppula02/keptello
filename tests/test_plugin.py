"""The Claude Code plugin: its files, its launcher scripts, and the hooks behind them."""

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from memlayer import hooks
from memlayer.store import MemoryStore

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"

TRANSCRIPT = [
    {"type": "summary", "summary": "Repo setup"},
    {"type": "user", "uuid": "u1", "timestamp": "2026-12-20T10:00:00Z",
     "message": {"role": "user", "content": "In this repo we always use pnpm, never npm."}},
    {"type": "assistant", "uuid": "a1", "timestamp": "2026-12-20T10:00:05Z",
     "message": {"role": "assistant", "content": [
         {"type": "thinking", "thinking": "private reasoning"},
         {"type": "text", "text": "Got it: pnpm for this repo."},
         {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}]}},
    {"type": "user", "uuid": "t1", "message": {"role": "user", "content": [{"type": "tool_result", "content": "a.txt"}]}},
    {"type": "user", "uuid": "m1", "isMeta": True, "message": {"role": "user", "content": "Caveat: ..."}},
    {"type": "user", "uuid": "c1", "message": {"role": "user", "content":
        "<command-name>/clear</command-name><command-message>clear</command-message>"}},
    {"type": "user", "uuid": "u2", "timestamp": "2026-12-20T10:01:00Z", "message": {"role": "user", "content":
        "<system-reminder>internal note</system-reminder>Also, the staging server is called bluefin."}},
    {"type": "assistant", "uuid": "s1", "isSidechain": True, "message": {"role": "assistant", "content": "subagent text"}},
]


def write_transcript(path, entries):
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\nnot json\n")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMLAYER_DB", str(tmp_path / "m.db"))
    monkeypatch.setenv("MEMLAYER_EMBEDDER", "none")
    monkeypatch.delenv("MEMLAYER_CLAUDE_CODE_CAPTURE", raising=False)
    repo = tmp_path / "work" / "Atlas"
    (repo / ".git").mkdir(parents=True)
    (repo / "src").mkdir()
    t = tmp_path / "session.jsonl"
    write_transcript(t, TRANSCRIPT)
    return {"db": tmp_path / "m.db", "transcript": t, "cwd": str(repo / "src")}


def test_transcript_keeps_only_what_was_said(env):
    msgs = list(hooks.transcript_messages(env["transcript"]))
    assert [(u, r, t) for u, r, t, _ in msgs] == [
        ("u1", "user", "In this repo we always use pnpm, never npm."),
        ("a1", "assistant", "Got it: pnpm for this repo."),
        ("u2", "user", "Also, the staging server is called bluefin."),
    ]


def test_capture_saves_once_into_the_project_scope(env):
    inp = {"session_id": "s-1", "transcript_path": str(env["transcript"]), "cwd": env["cwd"]}
    assert hooks.capture(inp) == {"saved": 3}
    assert hooks.capture(inp) == {"saved": 0}  # runs after every reply; nothing twice
    write_transcript(env["transcript"], TRANSCRIPT + [
        {"type": "user", "uuid": "u3", "timestamp": "2026-12-20T10:02:00Z",
         "message": {"role": "user", "content": "And deploys go through fly.io."}}])
    assert hooks.capture(inp) == {"saved": 1}
    st = MemoryStore(env["db"])
    rows = st.db.execute("SELECT role, scope, conversation_id, source_app FROM episodes ORDER BY turn").fetchall()
    assert {tuple(r)[1:] for r in rows} == {("atlas", "claude-code:s-1", "claude-code")}
    assert [m["text"] for m in st.pending_extraction()] == [
        "In this repo we always use pnpm, never npm.", "Also, the staging server is called bluefin.",
        "And deploys go through fly.io."]
    assert st.open_conversation(conversation_id="claude-code:s-1")["conversation"]["title"].startswith("In this repo")
    st.close()


def test_capture_can_be_turned_off(env, monkeypatch):
    monkeypatch.setenv("MEMLAYER_CLAUDE_CODE_CAPTURE", "false")
    assert hooks.capture({"session_id": "s", "transcript_path": str(env["transcript"])}) == {"skipped": 1}


def test_session_start_context(env):
    st = MemoryStore(env["db"])
    st.remember("I live in Pune", facts=[{"subject": "user", "predicate": "lives in", "value": "Pune"}])
    st.remember("atlas uses pnpm", scope="atlas",
                facts=[{"subject": "project atlas", "predicate": "package manager", "value": "pnpm"}])
    st.remember("I like jazz a lot", extract_later=True)
    st.close()
    text = hooks.session_context({"cwd": env["cwd"]})
    assert "lives in: Pune" in text and "package manager: pnpm" in text
    assert "memory scope is 'atlas'" in text and "1 saved chat messages are waiting" in text
    assert len(text) <= hooks.MAX_CONTEXT + 60


def test_hook_command_never_breaks_the_session(env, tmp_path):
    def run(args, stdin, extra=None):
        e = {**os.environ, "MEMLAYER_DB": str(env["db"]), "MEMLAYER_EMBEDDER": "none", **(extra or {})}
        return subprocess.run([sys.executable, "-m", "memlayer", "hook", *args], input=stdin, capture_output=True,
                              text=True, env=e, timeout=60)

    ok = run(["session-start"], json.dumps({"cwd": env["cwd"], "source": "startup"}))
    out = json.loads(ok.stdout)
    assert ok.returncode == 0 and out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    broken = run(["session-start"], "{}", {"MEMLAYER_DB_KEY": "a" * 64})  # a key for a plain file: an error
    assert broken.returncode == 0 and "memlayer hook session-start" in broken.stderr
    assert run(["capture"], "not json").returncode == 0


def test_plugin_files_are_consistent():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    assert market["plugins"][0]["name"] == manifest["name"] == "memlayer"
    assert market["plugins"][0]["version"] == manifest["version"] == __import__("memlayer").__version__
    mcp = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]["memlayer"]
    assert mcp["command"] == "${CLAUDE_PLUGIN_ROOT}/scripts/run-memlayer"
    hooks_json = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
    assert set(hooks_json) == {"SessionStart", "Stop", "SessionEnd"}
    for s in ("run-memlayer", "hook"):
        assert (PLUGIN / "scripts" / s).stat().st_mode & stat.S_IXUSR


def test_skills_only_name_real_tools():
    from memlayer.server import server
    import anyio

    real = {t.name for t in anyio.run(server.list_tools)}
    for skill in PLUGIN.glob("skills/*/SKILL.md"):
        named = set(re.findall(r"mcp__plugin_memlayer_memlayer__(\w+)", skill.read_text()))
        assert named <= real, (skill.parent.name, named - real)  # the six every app gets
        assert skill.read_text().startswith("---\nname: " + skill.parent.name)


def test_launcher_scripts(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "memlayer"
    fake.write_text('#!/bin/sh\necho "memlayer called with: $*"\n')
    fake.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}
    r = subprocess.run([str(PLUGIN / "scripts" / "run-memlayer")], capture_output=True, text=True, env=env)
    assert r.stdout.strip() == "memlayer called with:"
    r = subprocess.run([str(PLUGIN / "scripts" / "hook"), "capture"], capture_output=True, text=True, env=env, input="{}")
    assert r.stdout.strip() == "memlayer called with: hook capture"
    # Not installed: the session-start hook explains, and nothing fails.
    bare = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    r = subprocess.run([str(PLUGIN / "scripts" / "hook"), "session-start"], capture_output=True, text=True, env=bare, input="{}")
    assert r.returncode == 0 and "uv tool install" in r.stdout
