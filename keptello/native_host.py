"""Browser helper: the extension talks to Keptello through Chrome's native messaging.

The browser starts this program on demand and talks to it over stdin/stdout: each message is a 4-byte
length (native byte order) followed by UTF-8 JSON. There is no network port, and the browser only lets
the extension IDs listed in the host manifest connect (see `keptello-browser install`).

Request:  {"id": 7, "method": "recall", "params": {...}}
Response: {"id": 7, "ok": true, "result": {...}}  or  {"id": 7, "ok": false, "error": "..."}
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import traceback
from typing import Any, BinaryIO, Callable

MAX_IN = 1024 * 1024  # Chrome caps messages to the host at 4 GB; we accept far less
MAX_OUT = 1024 * 1024  # Chrome caps messages from the host at 1 MB
SITES = {"chatgpt": "chatgpt-web", "claude": "claude-web", "gemini": "gemini-web", "chatgpt-memory": "chatgpt-memory"}
MAX_FACTS = 20


def read_message(stream: BinaryIO) -> dict[str, Any] | None:
    head = stream.read(4)
    if len(head) < 4:
        return None  # browser closed the port
    (n,) = struct.unpack("=I", head)
    if n > MAX_IN:
        stream.read(n)
        raise ValueError("message too large")
    return json.loads(stream.read(n).decode("utf-8"))


def write_message(stream: BinaryIO, msg: dict[str, Any]) -> None:
    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_OUT:
        data = json.dumps({"id": msg.get("id"), "ok": False, "error": "response too large"}).encode()
    stream.write(struct.pack("=I", len(data)) + data)
    stream.flush()


def _str(p: dict[str, Any], key: str, default: str | None = None, limit: int = 100_000) -> str | None:
    v = p.get(key, default)
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError(f"{key} must be text")
    return v[:limit]


def _app(p: dict[str, Any]) -> str:
    site = _str(p, "site", "browser", 100) or "browser"
    return SITES.get(site, f"{site}-web")


MAX_MESSAGE = 5_000_000
MAX_WHOLE = 100_000  # how much of one answer is inserted into a message


class Handler:
    """Maps extension requests onto the store. Only these methods exist; params are checked."""

    def __init__(self, store_fn: Callable[[], Any], tick: Callable[[], None] = lambda: None):
        self.store = store_fn
        self.tick = tick
        self.extension: str | None = None

    def handle(self, req: dict[str, Any]) -> dict[str, Any]:
        rid = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        fn = getattr(self, f"m_{method}", None) if isinstance(method, str) and method.isidentifier() else None
        if fn is None:
            return {"id": rid, "ok": False, "error": f"unknown method {method!r}"}
        try:
            if not isinstance(params, dict):
                raise ValueError("params must be an object")
            # Before 0.7.1 the extension didn't say: "0". Only for chat pages: doctor itself asks for the status.
            self.note_extension(params.pop("extension", "0" if method in ("remember", "recall") else None))
            return {"id": rid, "ok": True, "result": fn(params)}
        except Exception as e:
            return {"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}"[:500]}

    def note_extension(self, version: Any) -> None:
        """Which version the browser really runs, for keptello doctor: it can be older than its files."""
        if not isinstance(version, str) or version == self.extension or not re.fullmatch(r"[\d.]{1,20}", version):
            return
        self.extension = version
        db = self.store().db
        with db:
            db.execute("INSERT OR REPLACE INTO sync_meta VALUES('extension', ?)", (version,))

    # -- methods

    def m_status(self, p: dict[str, Any]) -> dict[str, Any]:
        from . import __version__, sync

        st = self.store()
        out = {"version": __version__, "stats": st.stats()}
        try:
            out["sync"] = sync.status(st)
        except Exception:
            pass
        return out

    def m_remember(self, p: dict[str, Any]) -> dict[str, Any]:
        """Save a chat message as evidence. Facts are extracted from it later (see keptello.extract)."""
        role = _str(p, "role", "user", 20)
        if role not in ("user", "assistant"):
            raise ValueError("role must be user or assistant")
        content = (_str(p, "content", limit=MAX_MESSAGE) or "").strip()
        if len(content) < 2:
            return {"skipped": "empty"}
        chat = _str(p, "chat", None, 200)
        # Facts the extension found or you wrote while it kept your memory in the browser (extension/local.js).
        facts = [{"subject": "user", "predicate": f["predicate"][:100], "value": f["value"][:1000], "exclusive": bool(f.get("exclusive"))}
                 for f in (p.get("facts") if isinstance(p.get("facts"), list) else [])[:MAX_FACTS]
                 if isinstance(f, dict) and isinstance(f.get("predicate"), str) and isinstance(f.get("value"), str)]
        if p.get("once") and (at := self.store().already_saved(content, _app(p), role, chat and f"{_app(p)}:{chat}", _str(p, "at", None, 40),
                                                                        plain=_str(p, "plain", None, MAX_MESSAGE))):
            return {"skipped": "already saved", "at": at}
        out = self.store().remember(
            content,
            facts=facts if role == "user" else [],
            source_app=_app(p),
            role=role,
            origin=role,  # what you typed is yours; replies are the assistant's
            scope=_str(p, "scope", "personal", 80) or "personal",
            extract_later=role == "user" or p.get("site") == "chatgpt-memory",  # your own words, and ChatGPT's notes about you
            conversation_id=f"{_app(p)}:{chat}" if chat else None,
            conversation_title=_str(p, "title", None, 300),
            external_id=_str(p, "message_id", None, 100),  # sending the same message again saves it once
            occurred_at=_str(p, "at", None, 40),  # a queued message keeps the time it was written
        )
        if p.get("once") and out.get("duplicate") and p.get("message_id"):
            # The same message, longer: what is here was saved while it was still being written.
            more = hashlib.sha256(content.encode("utf-8", "replace")).hexdigest()[:12]
            return self.m_remember({**p, "once": False, "message_id": f"{p['message_id'][:80]}:{more}"})
        self.tick()  # after saving, so a configured extractor sees this message too
        return out

    def m_recall(self, p: dict[str, Any]) -> dict[str, Any]:
        self.tick()
        q = (_str(p, "query", "", 4000) or "").strip()
        limit = int(p.get("limit", 6))
        if p.get("latest"):
            return {"facts": [], "evidence": self.store().latest_from_others(_app(p), max(1, min(limit, 20))), "latest": True}
        if not q:
            return {"facts": [], "evidence": []}
        return self.store().recall(
            q,
            scope=_str(p, "scope", None, 80),
            limit=max(1, min(limit, 20)),
            max_tokens=max(200, min(int(p.get("max_tokens", 1200)), 4000)),
            client_app=_app(p),
            draft=bool(p.get("draft")),
            chat=f"{_app(p)}:{c}" if (c := _str(p, "chat", None, 200)) else None,
        )

    def m_inbox(self, p: dict[str, Any]) -> dict[str, Any]:
        return self.store().inbox(limit=max(1, min(int(p.get("limit", 20)), 100)))

    def m_profile(self, p: dict[str, Any]) -> dict[str, Any]:
        from . import maintenance

        self.tick()
        return maintenance.profile(self.store(), (_str(p, "scope", "personal", 80) or "personal").lower())

    def m_inbox(self, p: dict[str, Any]) -> dict[str, Any]:
        """Start the memory inbox as its own process (it outlives this helper) and return its address."""
        import subprocess

        proc = subprocess.Popen([sys.executable, "-m", "keptello", "inbox", "--no-open"], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True, text=True)
        url = (proc.stdout.readline() if proc.stdout else "").strip()
        if not url.startswith("http://127.0.0.1:"):
            raise RuntimeError("the memory inbox didn't start")
        return {"url": url}

    def m_message(self, p: dict[str, Any]) -> dict[str, Any] | None:
        """One saved message in full, to insert an answer into another chat."""
        text = self.store().whole_message(_str(p, "id", "", 40) or "")
        if text is None:
            return None
        return {"content": text if len(text) <= MAX_WHOLE else text[:MAX_WHOLE] + " …[the rest is left out]"}

    def m_why(self, p: dict[str, Any]) -> dict[str, Any]:
        from . import why

        return why.card(self.store(), _str(p, "fact_id", "", 40) or "")

    def m_old_info(self, p: dict[str, Any]) -> list[dict[str, Any]]:
        """Chats that still have something that changed since. See keptello/stale.py."""
        from . import stale

        given = [{"old": g["old"].strip()[:100], "new": g["new"].strip()[:200], "at": g["at"][:40]}
                 for g in (p.get("given") if isinstance(p.get("given"), list) else [])[:50]
                 if isinstance(g, dict) and all(isinstance(g.get(k), str) for k in ("old", "new", "at"))]
        chat = _str(p, "chat", None, 200)
        return stale.old_info(self.store(), given, f"{_app(p)}:{chat}" if chat else None)

    def m_chats(self, p: dict[str, Any]) -> list[dict[str, Any]]:
        """Your chats in all AIs, the last used first, to put in a project."""
        return self.store().chats()

    def m_chat_info(self, p: dict[str, Any]) -> dict[str, Any]:
        chat = _str(p, "chat", "", 200) or ""
        return self.store().chat_info(_app(p), chat)

    def m_feedback(self, p: dict[str, Any]) -> dict[str, Any]:
        items = p.get("items")
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ValueError("items must be a list")
        return self.store().feedback(items[:50], recall_id=_str(p, "recall_id", None, 40), app=_app(p))

    def m_forget(self, p: dict[str, Any]) -> dict[str, Any]:
        ids = p.get("ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError("ids must be a non-empty list")
        return self.store().forget(ids=ids[:200], dry_run=not bool(p.get("confirm")), reason="browser extension")


def serve(stdin: BinaryIO, stdout: BinaryIO, handler: Handler) -> None:
    while True:
        try:
            msg = read_message(stdin)
        except ValueError as e:
            write_message(stdout, {"id": None, "ok": False, "error": str(e)})
            continue
        if msg is None:
            return
        write_message(stdout, handler.handle(msg))


def main() -> None:
    import os

    # Keep a private copy of stdout for the protocol, and point fd 1 at stderr, so a stray print from
    # any library can't corrupt the message stream.
    proto_out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    try:
        from . import runtime

        handler = Handler(runtime.store, runtime.tick)
    except Exception as e:  # report setup problems (e.g. missing key) to the extension, not just stderr
        err = f"{type(e).__name__}: {e}"

        class Broken(Handler):
            def handle(self, req):
                return {"id": req.get("id"), "ok": False, "error": err}

        handler = Broken(lambda: None)
        traceback.print_exc(file=sys.stderr)
    serve(sys.stdin.buffer, proto_out, handler)


if __name__ == "__main__":
    main()
