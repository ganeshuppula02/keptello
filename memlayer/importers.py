"""memlayer import: bring in your history from ChatGPT, Claude and Gemini data exports.

    memlayer import ~/Downloads/chatgpt-export.zip
    memlayer import ~/Downloads/claude-export.zip
    memlayer import ~/Downloads/takeout.zip

Accepts the export zip, an unzipped folder, or a single JSON file. The format is recognised from the
files' structure, not their names, and anything unrecognised is reported rather than guessed at.

  ChatGPT  conversations.json (the message tree; only the branch you kept is imported, not edits you
           abandoned), plus saved memories and custom instructions when the export includes them
  Claude   conversations.json
  Gemini   Google Takeout: My Activity > Gemini Apps, in JSON format

Messages keep their original dates and conversation, your own messages are queued for fact extraction,
and the AI's replies are kept as evidence. Importing the same export again adds nothing twice.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

MAX_TEXT = 100_000
MIN_EXTRACT = 12  # shorter messages ("thanks!", "ok") hold no lasting facts


@dataclass
class Msg:
    role: str             # user | assistant
    text: str
    at: datetime | None
    ext_id: str


@dataclass
class Conv:
    app: str              # chatgpt-web | claude-web | gemini-web
    conv_id: str
    title: str
    messages: list[Msg] = field(default_factory=list)


@dataclass
class Note:
    """A saved memory or custom instruction from another app."""

    app: str
    text: str
    at: datetime | None
    ext_id: str
    kind: str             # saved memory | custom instructions


@dataclass
class Parsed:
    conversations: list[Conv] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    recognised: list[str] = field(default_factory=list)
    unrecognised: list[str] = field(default_factory=list)


class ImportError_(ValueError):
    pass


# ---------------------------------------------------------------- reading files


def _json_files(path: Path) -> Iterator[tuple[str, Any]]:
    """(name, parsed JSON) for each .json file in a zip, a folder, or a single file."""
    if path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.filename.lower().endswith(".json") and not info.is_dir() and "__MACOSX" not in info.filename:
                    try:
                        yield info.filename, json.loads(z.read(info).decode("utf-8-sig"))
                    except ValueError:
                        continue
    elif path.is_dir():
        for f in sorted(path.rglob("*.json")):
            try:
                yield str(f.relative_to(path)), json.loads(f.read_text(encoding="utf-8-sig"))
            except (ValueError, OSError):
                continue
    elif path.is_file():
        try:
            yield path.name, json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise ImportError_(f"{path.name} isn't valid JSON or a zip file ({e})") from e
    else:
        raise ImportError_(f"{path} doesn't exist")


def _ts(v: Any) -> datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        try:
            return datetime.fromtimestamp(float(v), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _clip(s: str) -> str:
    s = s.replace("\x00", "").strip()
    return s if len(s) <= MAX_TEXT else s[:MAX_TEXT] + " …[truncated]"


# ---------------------------------------------------------------- ChatGPT


def _is_chatgpt(data: Any) -> bool:
    return isinstance(data, list) and bool(data) and isinstance(data[0], dict) and "mapping" in data[0]


def _chatgpt_text(msg: dict[str, Any]) -> str | None:
    content = msg.get("content") or {}
    ctype = content.get("content_type")
    if ctype in ("text", "multimodal_text"):
        parts = [p for p in content.get("parts") or [] if isinstance(p, str)]
        return "\n".join(parts)
    if ctype == "code" and isinstance(content.get("text"), str):
        return content["text"]
    return None  # tool output, browsing results, images only, ...


def _chatgpt(data: list[dict[str, Any]], out: Parsed) -> None:
    for c in data:
        mapping = c.get("mapping") or {}
        conv_id = str(c.get("conversation_id") or c.get("id") or "")
        # Follow the branch you ended on, from its last message back to the start.
        node_id = c.get("current_node")
        if node_id not in mapping:  # no pointer: take the latest leaf
            leaves = [k for k, n in mapping.items() if not n.get("children")]
            node_id = max(leaves, key=lambda k: (mapping[k].get("message") or {}).get("create_time") or 0, default=None)
        chain, seen = [], set()
        while node_id and node_id in mapping and node_id not in seen:
            seen.add(node_id)
            chain.append(mapping[node_id])
            node_id = mapping[node_id].get("parent")
        conv = Conv("chatgpt-web", conv_id, str(c.get("title") or ""))
        for node in reversed(chain):
            m = node.get("message")
            if not m:
                continue
            role = (m.get("author") or {}).get("role")
            meta = m.get("metadata") or {}
            if role == "user" and (m.get("content") or {}).get("content_type") == "user_editable_context":
                text = "\n".join(str(v) for k, v in (m.get("content") or {}).items()
                                 if k in ("user_profile", "user_instructions") and v)
                if text.strip():
                    out.notes.append(Note("chatgpt-web", _clip(text), _ts(m.get("create_time")),
                                          f"ci:{conv_id}:{m.get('id')}", "custom instructions"))
                continue
            if role not in ("user", "assistant") or meta.get("is_visually_hidden_from_conversation"):
                continue
            text = _chatgpt_text(m)
            if text and text.strip():
                conv.messages.append(Msg(role, _clip(text), _ts(m.get("create_time")) or _ts(c.get("create_time")),
                                         str(m.get("id") or node.get("id"))))
        if conv.messages:
            out.conversations.append(conv)


def _memlayer_export(path: Path) -> dict[str, Any] | None:
    """The contents of a file made by memlayer export, or None if it is something else."""
    from .backup import is_export

    if not path.is_file() or zipfile.is_zipfile(path):
        return None
    data = next(iter(_json_files(path)), (None, None))[1]
    return data if is_export(data) else None


def _is_chatgpt_memory(name: str, data: Any) -> bool:
    base = name.lower().rsplit("/", 1)[-1]
    if not base.startswith("memor") or not isinstance(data, (list, dict)):
        return False
    items = data if isinstance(data, list) else data.get("memories") or data.get("items") or []
    return isinstance(items, list) and all(isinstance(i, (dict, str)) for i in items)


def _chatgpt_memory(data: Any, out: Parsed) -> None:
    items = data if isinstance(data, list) else data.get("memories") or data.get("items") or []
    for i, it in enumerate(items):
        if isinstance(it, str):
            text, at, ext, enabled = it, None, f"mem:{i}", True
        else:
            text = it.get("content") or it.get("text") or it.get("memory") or ""
            at = _ts(it.get("timestamp") or it.get("created_at") or it.get("updated_at") or it.get("create_time"))
            ext = f"mem:{it.get('id') or _hash(text)}"
            enabled = it.get("enabled", True) is not False
        if isinstance(text, str) and text.strip() and enabled:
            out.notes.append(Note("chatgpt-web", _clip(text), at, ext, "saved memory"))


# ---------------------------------------------------------------- Claude


def _is_claude(data: Any) -> bool:
    return isinstance(data, list) and bool(data) and isinstance(data[0], dict) and "chat_messages" in data[0]


def _claude(data: list[dict[str, Any]], out: Parsed) -> None:
    for c in data:
        conv = Conv("claude-web", str(c.get("uuid") or ""), str(c.get("name") or ""))
        for i, m in enumerate(c.get("chat_messages") or []):
            sender = m.get("sender")
            role = "user" if sender == "human" else "assistant" if sender == "assistant" else None
            if not role:
                continue
            text = m.get("text") or ""
            if not text and isinstance(m.get("content"), list):
                text = "\n".join(b.get("text", "") for b in m["content"] if isinstance(b, dict) and b.get("type") == "text")
            if text.strip():
                conv.messages.append(Msg(role, _clip(text), _ts(m.get("created_at")) or _ts(c.get("created_at")),
                                         str(m.get("uuid") or f"{conv.conv_id}:{i}")))
        if conv.messages:
            out.conversations.append(conv)


# ---------------------------------------------------------------- Gemini (Google Takeout)


def _is_gemini(data: Any) -> bool:
    return (isinstance(data, list) and bool(data) and isinstance(data[0], dict) and "title" in data[0]
            and "time" in data[0] and any("Gemini" in str(d.get("header", "")) or "Gemini" in str(d.get("products", ""))
                                          for d in data[:50] if isinstance(d, dict)))


_TAGS = re.compile(r"<[^>]+>")


def _strip_html(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(_TAGS.sub("", s))).strip()


def _gemini(data: list[dict[str, Any]], out: Parsed) -> None:
    # Takeout lists each prompt as one activity, newest first, with no conversation grouping.
    conv = Conv("gemini-web", "takeout", "Gemini activity")
    for i, d in enumerate(reversed(data)):
        if not isinstance(d, dict) or "Gemini" not in (str(d.get("header", "")) + str(d.get("products", ""))):
            continue
        title = str(d.get("title") or "")
        prompt = re.sub(r"^(Prompted|You said|Asked)\s*:?\s*", "", title).strip()
        at = _ts(d.get("time"))
        ext = f"{d.get('time')}|{_hash(prompt)}"
        if prompt and prompt not in ("Used Gemini Apps", "Gemini Apps"):
            conv.messages.append(Msg("user", _clip(prompt), at, ext + ":q"))
        reply = "\n".join(_strip_html(x.get("html", "")) for x in d.get("safeHtmlItem") or [] if isinstance(x, dict))
        if reply.strip():
            conv.messages.append(Msg("assistant", _clip(reply), at, ext + ":a"))
    if conv.messages:
        out.conversations.append(conv)


def _hash(s: str) -> str:
    import hashlib

    return hashlib.sha256(s.encode()).hexdigest()[:16]


# ---------------------------------------------------------------- parse + import


def parse(path: str | Path) -> Parsed:
    out = Parsed()
    for name, data in _json_files(Path(path).expanduser()):
        if _is_chatgpt(data):
            _chatgpt(data, out)
            out.recognised.append(f"{name} (ChatGPT conversations)")
        elif _is_claude(data):
            _claude(data, out)
            out.recognised.append(f"{name} (Claude conversations)")
        elif _is_gemini(data):
            _gemini(data, out)
            out.recognised.append(f"{name} (Gemini activity)")
        elif _is_chatgpt_memory(name, data):
            _chatgpt_memory(data, out)
            out.recognised.append(f"{name} (saved memories)")
        else:
            out.unrecognised.append(name)
    return out


Progress = Callable[[str, int, int], None]  # what is being done, how many done, of how many


def import_parsed(store, parsed: Parsed, *, replies: bool = True, extract: bool = True,
                  since: datetime | None = None, scope: str = "personal", progress: Progress | None = None) -> dict[str, Any]:
    counts = {"conversations": 0, "messages": 0, "replies": 0, "saved_memories": 0, "custom_instructions": 0,
              "already_imported": 0, "previously_deleted": 0, "older_than_since": 0}
    queued_chars = seen = 0
    total = sum(len(c.messages) for c in parsed.conversations)
    embedder, store.embedder = store.embedder, None  # embed once at the end, in batches
    try:
        for conv in parsed.conversations:
            added = False
            for turn, m in enumerate(conv.messages):
                seen += 1
                if progress and seen % 50 == 0:
                    progress("saving", seen, total)
                if since and m.at and m.at < since:
                    counts["older_than_since"] += 1
                    continue
                if m.role == "assistant" and not replies:
                    continue
                want_facts = extract and m.role == "user" and len(m.text) >= MIN_EXTRACT
                r = store.remember(
                    m.text, source_app=conv.app, role=m.role, origin=m.role, scope=scope,
                    occurred_at=m.at.isoformat() if m.at else None, extract_later=want_facts,
                    conversation_id=f"{conv.app}:{conv.conv_id}", turn=turn, external_id=f"{conv.conv_id}:{m.ext_id}",
                    conversation_title=conv.title or None)
                if r.get("duplicate"):
                    counts["already_imported"] += 1
                elif r.get("skipped"):
                    counts["previously_deleted"] += 1
                else:
                    added = True
                    counts["messages" if m.role == "user" else "replies"] += 1
                    queued_chars += len(m.text) if want_facts else 0
            counts["conversations"] += added
        for n in parsed.notes:
            if since and n.at and n.at < since:
                counts["older_than_since"] += 1
                continue
            # A saved memory is the other app's note about you, so it's trusted less than your own words;
            # custom instructions you wrote yourself.
            role = "assistant" if n.kind == "saved memory" else "user"
            r = store.remember(n.text, source_app=n.app.replace("-web", "-memory") if role == "assistant" else n.app,
                               role=role, origin=role, scope=scope, occurred_at=n.at.isoformat() if n.at else None,
                               extract_later=extract, external_id=n.ext_id)
            if r.get("duplicate"):
                counts["already_imported"] += 1
            elif r.get("skipped"):
                counts["previously_deleted"] += 1
            else:
                counts["saved_memories" if n.kind == "saved memory" else "custom_instructions"] += 1
                queued_chars += len(n.text) if extract else 0
    finally:
        store.embedder = embedder
    out: dict[str, Any] = {**counts, "awaiting_extraction": store.pending_count(),
                           "approx_tokens_to_extract": queued_chars // 4}
    if embedder:
        out["embedding"] = store.reindex(progress)
    return out


# ---------------------------------------------------------------- Claude Code's own history


def claude_code_folder() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "projects"


def claude_code_sessions() -> list[Path]:
    """Past Claude Code sessions on this computer (Claude Code itself deletes them after a while)."""
    d = claude_code_folder()
    try:
        return sorted((p for p in d.glob("*/*.jsonl") if not p.name.startswith("agent-") and p.stat().st_size),
                      key=lambda p: p.stat().st_mtime)
    except OSError:
        return []


def _session_folder(path: Path) -> str | None:
    """The folder a session was in. Every message says it; the first few lines may not."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for _, line in zip(range(50), f):
            try:
                if cwd := json.loads(line).get("cwd"):
                    return str(cwd)
            except (ValueError, AttributeError):
                continue
    return None


def import_claude_code(store, progress: Progress | None = None) -> dict[str, Any]:
    """Save past Claude Code sessions, exactly as the plugin saves new ones, so the two never double up."""
    from .hooks import save_session

    files = claude_code_sessions()
    out: dict[str, Any] = {"conversations": 0, "messages": 0, "unreadable": 0}
    embedder, store.embedder = store.embedder, None
    try:
        for i, p in enumerate(files):
            if progress:
                progress("saving", i, len(files))
            try:
                n = save_session(store, p, p.stem, _session_folder(p))
            except OSError:
                out["unreadable"] += 1
                continue
            out["messages"] += n
            out["conversations"] += bool(n)
    finally:
        store.embedder = embedder
    out["awaiting_extraction"] = store.pending_count()
    if embedder:
        out["embedding"] = store.reindex(progress)
    return out


def summarize(parsed: Parsed) -> dict[str, Any]:
    msgs = [m for c in parsed.conversations for m in c.messages]
    dates = [m.at for m in msgs if m.at]
    return {
        "recognised": parsed.recognised,
        "unrecognised": parsed.unrecognised,
        "conversations": len(parsed.conversations),
        "your_messages": sum(m.role == "user" for m in msgs),
        "replies": sum(m.role == "assistant" for m in msgs),
        "saved_memories": sum(n.kind == "saved memory" for n in parsed.notes),
        "custom_instructions": sum(n.kind == "custom instructions" for n in parsed.notes),
        "from": min(dates).date().isoformat() if dates else None,
        "to": max(dates).date().isoformat() if dates else None,
    }


def _backup_first(st) -> None:
    """An import can add thousands of messages: make it easy to undo."""
    from . import backup

    if st.db.execute("SELECT 1 FROM episodes LIMIT 1").fetchone():
        try:
            backup.create(st, "before-import")
        except (backup.BackupError, OSError) as e:
            print(f"Note: no backup was made before this import ({e})", file=sys.stderr)


def _show_progress(what: str, done: int, total: int) -> None:
    if sys.stderr.isatty():
        text = {"saving": "Saving", "indexing": "Making searchable by meaning"}[what]
        print(f"\r  {text}: {done:,} of {total:,}   ", end="", file=sys.stderr, flush=True)


def _offer_page() -> None:
    """After an import by hand: show what it brought."""
    if sys.stdin.isatty() and sys.stdout.isatty():
        if input("\nOpen the page that shows what memlayer learned about you? [Y/n] ").strip().lower() in ("", "y", "yes"):
            from .inbox import main as inbox

            inbox(["--start"])
            return
    print("See what memlayer learned about you: memlayer start")


def main(argv: list[str] | None = None) -> None:
    import argparse

    from . import backup, config, embed
    from .store import MemoryStore

    ap = argparse.ArgumentParser(prog="memlayer import", description="Import your ChatGPT, Claude or Gemini history.")
    ap.add_argument("path", help="the export zip, an unzipped export folder, or a JSON file; "
                    "or: claude-code, for the past Claude Code sessions on this computer")
    ap.add_argument("--dry-run", action="store_true", help="show what would be imported, change nothing")
    ap.add_argument("--no-replies", action="store_true", help="import only your own messages, not the AI's replies")
    ap.add_argument("--no-extract", action="store_true", help="don't queue messages for fact extraction")
    ap.add_argument("--since", help="only messages from this date on (YYYY-MM-DD)")
    ap.add_argument("--scope", default="personal", help="memory space to import into (default: personal)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    config.load()
    db = os.environ.get("MEMLAYER_DB", os.path.expanduser("~/.memlayer/memory.db"))
    history = a.path == "claude-code"
    try:
        if history:
            if not claude_code_sessions():
                raise ImportError_(f"no past Claude Code sessions in {claude_code_folder()}")
            if a.dry_run:
                print(f"{len(claude_code_sessions())} past Claude Code sessions. Dry run: nothing was imported.")
                return
        own = None if history else _memlayer_export(Path(a.path).expanduser())
        if own is not None:
            if a.dry_run:
                print(f"A memlayer export with {len(own.get('episodes') or [])} messages and {len(own.get('facts') or [])} "
                      "facts, history included. Dry run: nothing was imported.")
                return
            st = MemoryStore(db)
            _backup_first(st)
            out = backup.merge_export(st, own)
            st.close()
            print(json.dumps(out, indent=2) if a.json else
                  f"Added {out['messages_added']} messages; {out['current_facts_added']} more current facts than before. "
                  "What was already here, or deleted here, was left as it is.")
            return
        parsed = Parsed(recognised=["Claude Code sessions"]) if history else parse(a.path)
    except ImportError_ as e:
        sys.exit(f"memlayer import: {e}")
    summary = summarize(parsed)
    if not parsed.recognised:
        sys.exit("memlayer import: no ChatGPT, Claude or Gemini export found in "
                 f"{a.path}. Checked: {', '.join(parsed.unrecognised) or 'no JSON files'}. "
                 "For Gemini, choose JSON (not HTML) when exporting from Google Takeout.")
    since = _ts(a.since) if a.since else None
    if a.dry_run:
        result = {"would_import": summary}
    else:
        try:
            emb = embed.from_env()
        except RuntimeError:
            emb = None
        if isinstance(emb, embed.LocalEmbedder):
            from . import model

            if problem := model.fetch_with_progress(emb.model_name, lambda t: print(t, file=sys.stderr)):
                print(f"The search model isn't here yet ({problem}). Importing anyway; messages become searchable by "
                      "meaning once it is.", file=sys.stderr)
        st = MemoryStore(db, embedder=emb)
        _backup_first(st)
        if history:
            result = {"imported": import_claude_code(st, _show_progress)}
        else:
            result = {"found": summary, "imported": import_parsed(
                st, parsed, replies=not a.no_replies, extract=not a.no_extract, since=since, scope=a.scope,
                progress=_show_progress)}
        st.close()
        if sys.stderr.isatty():
            print("\r" + " " * 60 + "\r", end="", file=sys.stderr)
    if a.json:
        print(json.dumps(result, indent=2))
        return
    if history:
        imp = result["imported"]
        print(f"Imported {imp['messages']:,} messages from {imp['conversations']} Claude Code sessions.")
        _offer_page()
        return
    s = summary
    saved = f", {s['saved_memories']} saved memories" if s["saved_memories"] else ""
    print(f"Found {s['conversations']} conversations ({s['your_messages']} of your messages, "
          f"{s['replies']} replies){saved}, from {s['from']} to {s['to']}.")
    for r in s["recognised"]:
        print(f"  read    {r}")
    for u in s["unrecognised"]:
        print(f"  skipped {u} (not a conversation file)")
    if a.dry_run:
        print("Dry run: nothing was imported.")
        return
    imp = result["imported"]
    print(f"Imported {imp['messages']} messages and {imp['replies']} replies from {imp['conversations']} conversations"
          + (f", plus {imp['saved_memories']} saved memories" if imp["saved_memories"] else "")
          + (f" and {imp['custom_instructions']} custom instructions" if imp["custom_instructions"] else "") + ".")
    if imp["already_imported"]:
        print(f"  {imp['already_imported']} were already imported and were skipped.")
    if imp["previously_deleted"]:
        print(f"  {imp['previously_deleted']} you had deleted were not brought back.")
    if imp["awaiting_extraction"]:
        print(f"{imp['awaiting_extraction']} messages are waiting for fact extraction (about "
              f"{imp['approx_tokens_to_extract']:,} tokens). Your AI apps connected to memlayer work through them for "
              "free; an extractor set in memlayer setup does it on its own (and costs that provider's API price).")
    _offer_page()
