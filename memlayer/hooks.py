"""Hooks for the memlayer Claude Code plugin.

  memlayer hook session-start   prints what Claude should know at the start of a session
  memlayer hook capture         saves the session's new messages (reads the hook's JSON on stdin)

Both read the hook input from stdin and never fail the session: on any problem they print nothing (or a
short note) and exit 0.

Saving Claude Code sessions can be turned off with "claude_code_capture": false in ~/.memlayer/config.json.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterator

MAX_CONTEXT = 6000  # well under Claude Code's 10,000-character limit for hook context
APP = "claude-code"

# Text Claude Code itself inserts into the transcript, which isn't part of what the user or Claude said.
_NOISE = re.compile(r"<(system-reminder|command-name|command-message|command-args|local-command-stdout|"
                    r"local-command-stderr|user-prompt-submit-hook|bash-input|bash-stdout|bash-stderr)>[\s\S]*?</\1>")


def _read_stdin() -> dict[str, Any]:
    try:
        data = sys.stdin.read()
        return json.loads(data) if data.strip() else {}
    except (ValueError, OSError):
        return {}


def _store():
    from . import config, embed
    from .store import MemoryStore

    config.load()
    try:
        emb = embed.from_env()
    except RuntimeError:
        emb = None
    st = MemoryStore(os.environ.get("MEMLAYER_DB", os.path.expanduser("~/.memlayer/memory.db")), embedder=emb)
    st.interactive = True  # the session waits for hooks; the memlayer server indexes what they save
    return st


def _project_scope(cwd: str | None) -> str | None:
    if not cwd:
        return None
    p = Path(cwd)
    # The repository's folder name, if inside one; otherwise the folder itself.
    for d in [p, *p.parents]:
        if (d / ".git").exists():
            return d.name.lower()
    return p.name.lower() or None


def session_context(inp: dict[str, Any]) -> str:
    from . import maintenance

    st = _store()
    try:
        parts = []
        personal = maintenance.profile(st, os.environ.get("MEMLAYER_SCOPE", "personal"))
        if personal["current_facts"]:
            parts.append(personal["text"])
        proj = _project_scope(inp.get("cwd"))
        if proj and st.db.execute("SELECT 1 FROM facts WHERE scope=? AND status='active' LIMIT 1", (proj,)).fetchone():
            parts.append(maintenance.profile(st, proj)["text"])
        pending = st.pending_count()
        head = ("memlayer is the user's long-term memory, shared with their other AI apps. Use recall when the "
                "past matters, remember for lasting facts and decisions, and memory_open to read an earlier "
                "conversation.")
        if proj:
            head += f" This project's memory scope is '{proj}'."
        n_conf = st.conflict_count()
        if n_conf:
            head += (f" {n_conf} possible conflicts between memories are waiting for the user: mention it once if "
                     "relevant; they can settle them in the memory inbox (memlayer inbox) or with you.")
        if pending:
            head += (f" {pending} saved chat messages are waiting for facts to be extracted: when not busy with the "
                     "user's request, use memory_pending_extraction and memory_save_extraction (or the "
                     "/memlayer:extract command).")
        text = "\n\n".join([head, *parts])
        return text if len(text) <= MAX_CONTEXT else text[:MAX_CONTEXT] + "\n…(more in memlayer: use recall)"
    finally:
        st.close()


# ---------------------------------------------------------------- transcript capture


def _blocks_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def transcript_messages(path: str | Path) -> Iterator[tuple[str, str, str, str | None]]:
    """(uuid, role, text, timestamp) for what the user typed and what Claude wrote, from a Claude Code
    transcript (JSON Lines). Tool calls, tool results, thinking and Claude Code's own notices are skipped."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("type") not in ("user", "assistant"):
                continue
            if e.get("isMeta") or e.get("isSidechain") or e.get("isCompactSummary"):
                continue
            msg = e.get("message") or {}
            role = msg.get("role") or e.get("type")
            if role not in ("user", "assistant"):
                continue
            content = msg.get("content")
            if role == "user" and isinstance(content, list) and any(
                    isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue  # a tool's output, not something the user typed
            text = _NOISE.sub("", _blocks_text(content)).strip()
            if not text or text.startswith("Caveat: The messages below were generated by the user while running"):
                continue
            uid = e.get("uuid") or msg.get("id")
            if uid:
                yield str(uid), role, text, e.get("timestamp")


def capture(inp: dict[str, Any]) -> dict[str, int]:
    """Save new messages from this session's transcript. Safe to run after every reply: messages already
    saved are recognised by their id and skipped."""
    from . import config

    config.load()
    if os.environ.get("MEMLAYER_CLAUDE_CODE_CAPTURE", "true").lower() in ("0", "false", "no", "off"):
        return {"skipped": 1}
    path, session = inp.get("transcript_path"), inp.get("session_id")
    if not path or not session or not Path(path).exists():
        return {"skipped": 1}
    st = _store()
    embedder, st.embedder = st.embedder, None  # embed later, in batches, not on every reply
    try:
        return {"saved": save_session(st, path, session, inp.get("cwd"))}
    finally:
        st.embedder = embedder
        st.close()


def save_session(st, path: str | Path, session: str, cwd: str | None) -> int:
    """Save a transcript's new messages; how many were new."""
    saved, title, scope = 0, None, _project_scope(cwd) or "personal"
    for turn, (uid, role, text, ts) in enumerate(transcript_messages(path)):
        if title is None and role == "user":
            title = text.splitlines()[0][:80]
        r = st.remember(text, source_app=APP, role=role, origin=role,
                        scope=scope, occurred_at=ts,
                        extract_later=role == "user" and len(text) >= 12,
                        conversation_id=f"{APP}:{session}", turn=turn, external_id=uid,
                        conversation_title=title)
        saved += not (r.get("duplicate") or r.get("skipped"))
    return saved


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    what = args[0] if args else ""
    inp = _read_stdin()
    try:
        if what == "session-start":
            text = session_context(inp)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
        elif what == "capture":
            capture(inp)
        else:
            print(f"memlayer hook: unknown hook {what!r}", file=sys.stderr)
    except Exception as e:  # never break the user's session
        print(f"memlayer hook {what}: {type(e).__name__}: {e}", file=sys.stderr)
    sys.exit(0)


if __name__ == "__main__":
    main()
