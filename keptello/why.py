"""Why Keptello believes a fact, in plain sentences, and undoing the last change to it.

Everything here is worked out from what is stored: the message behind the fact, what it replaced, how often it
came up and who used it. Nothing is guessed, and no AI is asked.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from typing import TYPE_CHECKING, Any

from .words import words as words_of

if TYPE_CHECKING:
    from .store import MemoryStore

APPS = {"chatgpt-web": "ChatGPT", "claude-web": "Claude", "gemini-web": "Gemini", "grok-web": "Grok", "perplexity-web": "Perplexity",
        "deepseek-web": "DeepSeek", "copilot-web": "Copilot", "mistral-web": "Mistral", "qwen-web": "Qwen", "kimi-web": "Kimi", "meta-web": "Meta AI", "claude-code": "Claude Code",
        "chatgpt-memory": "ChatGPT's saved memory", "cursor": "Cursor", "claude-desktop": "Claude Desktop",
        "windsurf": "Windsurf", "vscode": "VS Code", "codex": "Codex",
        "inbox": "your memory inbox", "keptello-web": "Keptello in your browser"}
UNDONE = "undone; "


def app_name(app: str | None) -> str:
    return APPS.get(app or "", app.removesuffix("-web") if app and app != "unknown" else "an app that didn't give its name")


def day(iso: str) -> str:
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    return f"{d.day} {d:%b %Y}"


def quote(value: str, text: str, size: int = 280) -> str:
    """The part of a message that a fact rests on: the sentence with most of its words, or the start."""
    if len(text) <= size:
        return text
    words = {w[:5] for w in words_of(value) if len(w) > 2 or w.isdigit()}
    parts = [m for m in re.finditer(r"[^.!?।\n]+[.!?।]*", text) if m[0].strip()]
    best = max(parts, key=lambda m: len(words & {w[:5] for w in words_of(m[0])}), default=None)
    if best is None:
        return text[:size] + "…"
    s = best[0].strip()
    if len(s) > size:
        at = min((i for w in words if (i := s.lower().find(w)) >= 0), default=0)
        a = max(0, at - size // 3)
        return ("…" if a else "") + s[a:a + size].strip() + ("…" if a + size < len(s) else "")
    return ("… " if text[:best.start()].strip() else "") + s + (" …" if text[best.end():].strip() else "")


def _source(st: MemoryStore, f: sqlite3.Row, note: str) -> tuple[list[str], str | None]:
    e = st.db.execute("SELECT * FROM episodes WHERE id=?", (f["source_episode_id"],)).fetchone() if f["source_episode_id"] else None
    approved = re.search(r"approved by user \(originally from (\w+)\)", note)
    origin = approved[1] if approved else f["origin"]
    if not e:
        if note.startswith("corrected"):
            old = st.db.execute("SELECT value FROM facts WHERE id=?", (f["supersedes"],)).fetchone()
            return [f"It was corrected on {day(f['recorded_at'])}" + (f", from “{old[0]}”." if old else ".")], None
        return [f"It was saved on {day(f['recorded_at'])}, without a message behind it."], None
    title = st.db.execute("SELECT title FROM conversations WHERE id=?", (e["conversation_id"],)).fetchone() if e["conversation_id"] else None
    chat = f", in “{title[0]}”" if title and title[0] else ""
    where = f"in {app_name(e['source_app'])} on {day(e['occurred_at'])}{chat}"
    if origin == "user":
        lines = [f"You told Keptello on {day(e['occurred_at'])}." if e["source_app"] == "inbox" else f"You said it {where}."]
    elif origin == "assistant":
        lines = [f"An AI said it {where}. It didn't come from you."]
    else:
        lines = [f"It came from {'a web page' if origin == 'web' else 'a file or a tool'}, {where}. It didn't come from you."]
    if approved:
        lines.append(f"You approved it on {day(f['recorded_at'])}.")
    if not st.grounded(f["value"], e["content"]):
        lines.append("The message doesn't say it in these words: this is how an AI understood it.")
    return lines, quote(f["value"], e["content"])


def _used(st: MemoryStore, fact_id: str) -> str | None:
    rows = st.db.execute("SELECT at, client_app FROM recall_log WHERE returned_ids LIKE ? AND client_app NOT IN ('inbox','popup-web') "
                         "ORDER BY at DESC, rowid DESC", (f'%"{fact_id}"%',)).fetchall()
    if not rows:
        return None
    times = "once," if len(rows) == 1 else f"{len(rows)} times, last"
    return f"Your AI apps have looked it up {times} in {app_name(rows[0]['client_app'])} on {day(rows[0]['at'])}."


def why(st: MemoryStore, f: sqlite3.Row) -> dict[str, Any]:
    note = (f["note"] or "").removeprefix(UNDONE)
    lines, said = _source(st, f, note)
    if (n := f["confirmations"] - 1) > 0:
        lines.append(f"It came up again {n} more time{'s' if n > 1 else ''}.")
    old = replaced(st, f)
    if old and not note.startswith("corrected"):
        lines.append("It replaced " + " and ".join(
            f"“{r['value'] if r['predicate'] == f['predicate'] else r['predicate'] + ' ' + r['value']}” (from {day(r['valid_from'])})"
            for r in old) + ".")
    ended = f" on {day(f['valid_to'])}" if f["valid_to"] else ""
    if f["status"] == "superseded":
        new = st.db.execute("SELECT predicate, value FROM facts WHERE id=?", (f["superseded_by"],)).fetchone()
        lines.append((f"“{new['value'] if new['predicate'] == f['predicate'] else new['predicate'] + ' ' + new['value']}” replaced it"
                      if new else "A newer value replaced it") + f"{ended}.")
    elif f["status"] != "active":
        end = {"retracted": f"It was marked as no longer true{ended}.", "undone": f"You undid it{ended}.",
               "ended": f"It was true until {day(f['valid_to'])}." if f["valid_to"] else None,
               "merged": "It said the same as another fact, so the two were combined.",
               "proposed": "It is waiting for your OK, so AI apps don't use it yet"
                           + (f": {note.removeprefix('held: ')}." if note.startswith("held: ") else "."),
               "expired": f"Nobody approved it, so it was dropped{ended}."}.get(f["status"])
        if end:
            lines.append(end)
    if used := _used(st, f["id"]):
        lines.append(used)
    return {"why": lines, "quote": said}


# ---------------------------------------------------------------- undo


def replaced(st: MemoryStore, f: sqlite3.Row) -> list[sqlite3.Row]:
    """The values that gave way to this one."""
    return st.db.execute("SELECT * FROM facts WHERE superseded_by=? AND status='superseded' ORDER BY valid_from DESC",
                         (f["id"],)).fetchall()


def undo_choice(st: MemoryStore, f: sqlite3.Row) -> dict[str, str] | None:
    """What one click can take back, if anything."""
    if f["status"] == "active":
        old = replaced(st, f)
        if old:
            return {"label": "Go back to “" + "” and “".join(r["value"] for r in old) + "”",
                    "effect": f"“{f['value']}” stays in the history."}
    elif f["status"] in ("retracted", "undone"):
        # Bringing back an old value must not hide a newer one.
        newer = f["exclusive"] and st.db.execute(
            "SELECT 1 FROM facts WHERE scope=? AND subject=? AND predicate=? AND exclusive=1 AND id!=? "
            "AND status IN ('active','superseded') AND valid_from>?",
            (f["scope"], f["subject"], f["predicate"], f["id"], f["valid_from"])).fetchone()
        if not newer:
            return {"label": f"Bring back “{f['value']}”", "effect": "It becomes a current fact again."}
    return None


def undo(st: MemoryStore, fact_id: str) -> dict[str, Any]:
    """Take back the last change to a fact: a replacement or correction returns the earlier value, and a fact
    marked as no longer true (or undone) becomes current again. Nothing is deleted, so an undo can be undone."""
    from .maintenance import normalize_timelines
    from .store import now_iso

    f = st.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
    if not f:
        raise ValueError(f"No fact with id {fact_id}")
    if not undo_choice(st, f):
        raise ValueError("There is nothing to undo for this fact, or it has changed since. Reload the page.")
    key = lambda r: (r["scope"], r["subject"], r["predicate"])  # noqa: E731
    with st.db:
        if f["status"] == "active":
            back = replaced(st, f)
            st.db.execute("UPDATE facts SET status='undone', valid_to=?, supersedes=?, note=? WHERE id=?",
                          (now_iso(), back[0]["id"], UNDONE + (f["note"] or ""), fact_id))
            for r in back:
                st.db.execute("UPDATE facts SET status='active', valid_to=NULL, superseded_by=NULL WHERE id=?", (r["id"],))
            normalize_timelines(st, {key(r) for r in (f, *back) if r["exclusive"]})
        else:
            back = [f]
            note = f["note"] or ""
            st.db.execute("UPDATE facts SET status='active', valid_to=NULL, superseded_by=NULL, note=? WHERE id=?",
                          ((note.removeprefix(UNDONE) or None) if f["status"] == "undone" else "brought back by the user", fact_id))
            if f["status"] == "undone" and f["supersedes"]:
                st.db.execute("UPDATE facts SET status='superseded', valid_to=?, superseded_by=? WHERE id=? AND status='active'",
                              (f["valid_from"], fact_id, f["supersedes"]))
            if f["exclusive"]:
                normalize_timelines(st, {key(f)})
        now = [st.db.execute("SELECT * FROM facts WHERE id=?", (r["id"],)).fetchone() for r in back]
        if any(r["status"] != "active" for r in now):
            raise ValueError("A newer value is current now, so this can't be undone. Correct the fact instead.")
        st.db.execute("DELETE FROM summaries WHERE scope=?", (f["scope"],))
    # Correcting a value counts against it. The user has just said it was right.
    doubted = [r["id"] for r in now if st.utility(r["id"]).get("flag")]
    if doubted:
        st.feedback([{"id": i, "verdict": "helpful", "note": "brought back by the user"} for i in doubted], app="inbox")
    return {"undone": fact_id, "current": [{"fact_id": r["id"], "value": r["value"]} for r in now]}


def card(st: MemoryStore, fact_id: str) -> dict[str, Any]:
    """One fact's card, for the inbox page and the browser extension."""
    f = st.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
    if not f:
        raise ValueError("This fact no longer exists")
    return {"fact_id": fact_id, "text": st._fact_text(f), "value": f["value"], "status": f["status"], **why(st, f),
            "episode_id": f["source_episode_id"], "undo": undo_choice(st, f)}
