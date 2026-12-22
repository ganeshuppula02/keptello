"""memlayer inbox: a page in your browser to see, review, correct and delete your memory.

    memlayer inbox

Runs a small web server on this computer only (127.0.0.1) and opens the page. Your memory never leaves the
computer. Every request for data must carry a random key that only the page you opened knows, requests
naming another host are refused (so other websites can't reach it by pointing a domain at 127.0.0.1), and
no other website is allowed to read its answers. It stops after 30 minutes without use.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

UI = Path(__file__).resolve().parent / "inbox_ui" / "index.html"
MAX_BODY = 1_000_000


class Api:
    """The page's requests, mapped onto the store. One store, used by one request at a time."""

    def __init__(self, store):
        self.st = store
        self.lock = threading.Lock()

    # --- reading

    def overview(self, q):
        from . import sync

        s = self.st.stats()
        r = self.review(q)
        out = {"stats": s, "review": len(r["held"]) + len(r["flagged"]) + len(r["conflicts"])}
        try:
            out["devices"] = len(sync.status(self.st)["devices"])
        except Exception:
            out["devices"] = 1
        return out

    def review(self, q):
        held = []
        for r in self.st.db.execute("SELECT * FROM facts WHERE status='proposed' ORDER BY recorded_at DESC LIMIT 200"):
            src = self.st._citation(r["source_episode_id"])
            msg = None
            if r["source_episode_id"]:
                e = self.st.db.execute("SELECT content FROM episodes WHERE id=?", (r["source_episode_id"],)).fetchone()
                msg = e[0][:500] if e else None
            held.append({"fact_id": r["id"], "subject": r["subject"], "predicate": r["predicate"], "value": r["value"],
                         "origin": r["origin"], "why": r["note"] or self._why(r), "source": src, "message": msg,
                         "current": self._current(r)})
        flagged = self.st.inbox(limit=1).get("flagged", [])
        for f in flagged:
            r = self.st.db.execute("SELECT * FROM facts WHERE id=?", (f["fact_id"],)).fetchone()
            f.update({"subject": r["subject"], "predicate": r["predicate"], "value": r["value"],
                      "since": r["valid_from"], "source": self.st._citation(r["source_episode_id"])})
        from . import conflicts

        return {"held": held, "flagged": flagged, "conflicts": conflicts.open_conflicts(self.st)}

    def _why(self, r) -> str:
        if r["origin"] in ("web", "tool"):
            return "It came from a web page or a tool, not from you."
        if r["origin"] == "assistant":
            return "An AI suggested it, and it disagrees with something you said."
        return "It needs your confirmation."

    def _current(self, r):
        c = self.st.db.execute("SELECT value FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active'",
                               (r["scope"], r["subject"], r["predicate"])).fetchone()
        return c[0] if c else None

    def facts(self, q):
        return self.st.list_facts(status=q.get("status", "current"), query=q.get("q") or None,
                                  scope=q.get("scope") or None, limit=int(q.get("limit", 100)),
                                  offset=int(q.get("offset", 0)))

    def fact(self, q):
        out = self.st.explain(q["id"])
        out["usefulness"] = {k: v for k, v in self.st.utility(q["id"]).items() if k != "factor"}
        return out

    def messages(self, q):
        return self.st.search_messages(q.get("q", ""), app=q.get("app") or None, said_by=q.get("said_by") or None,
                                       date_from=q.get("from") or None, date_to=q.get("to") or None,
                                       limit=int(q.get("limit", 30)), newest_first=not q.get("q"),
                                       client_app="inbox")

    def conversation(self, q):
        return self.st.open_conversation(q.get("episode_id") or None, q.get("conversation_id") or None,
                                         before=int(q.get("before", 25)), after=int(q.get("after", 25)),
                                         start=int(q["start"]) if q.get("start") else None)

    def backups(self, q):
        from . import backup

        return {"backups": backup.details(self.st.path, self.st.key), "folder": str(backup.folder(self.st.path)),
                "error": backup.last_error, "automatic": os.environ.get("MEMLAYER_AUTO_BACKUP", "1") != "0"}

    def activity(self, q):
        return {"recalls": self.st.audit(int(q.get("limit", 50))),
                "deletions": [{"at": r[0], "reason": r[1], "count": sum(len(v) for v in json.loads(r[2]).values())}
                              for r in self.st.db.execute(
                                  "SELECT at, reason, deleted FROM deletion_receipts ORDER BY at DESC LIMIT 20")]}

    # --- changing

    def approve(self, b):
        return self.st.review(b["fact_id"], bool(b["approve"]))

    def correct(self, b):
        return self.st.correct(b["fact_id"], b.get("value") or None, b.get("note") or "corrected in the memory inbox")

    def confirm(self, b):
        return self.st.feedback([{"id": b["fact_id"], "verdict": "helpful", "note": "confirmed in the memory inbox"}],
                                app="inbox")

    def forget(self, b):
        ids = b.get("ids")
        if not ids or not isinstance(ids, list):
            raise ValueError("ids are needed")
        return self.st.forget(ids=[str(i) for i in ids][:500], dry_run=not b.get("confirm"),
                              reason="deleted in the memory inbox")

    def backup(self, b):
        from . import backup

        try:
            return backup.create(self.st)
        except backup.BackupError as e:
            raise ValueError(str(e)) from e

    def restore(self, b):
        from . import backup

        # Only a backup from the list, never a path sent by the page.
        name = str(b.get("name", ""))
        if name not in {x["path"].name for x in backup.files(self.st.path)}:
            raise ValueError("No such backup")
        try:
            return backup.restore(self.st.path, name)
        except backup.BackupError as e:
            raise ValueError(str(e)) from e

    def resolve(self, b):
        from . import conflicts

        return conflicts.resolve(self.st, str(b.get("conflict_id", "")), str(b.get("resolution", "")))

    def remember(self, b):
        text = str(b.get("text", "")).strip()
        if not text:
            raise ValueError("Write something to remember")
        facts = []
        if b.get("subject") and b.get("predicate") and b.get("value"):
            facts.append({"subject": b["subject"], "predicate": b["predicate"], "value": b["value"],
                          "exclusive": b.get("exclusive", True) is not False})
        return self.st.remember(text, source_app="inbox", scope=b.get("scope") or "personal", facts=facts,
                                extract_later=not facts)

    GET: dict[str, str] = {"overview": "overview", "review": "review", "facts": "facts", "fact": "fact",
                           "messages": "messages", "conversation": "conversation", "activity": "activity",
                           "backups": "backups"}
    POST: dict[str, str] = {"approve": "approve", "correct": "correct", "confirm": "confirm", "forget": "forget",
                            "remember": "remember", "resolve": "resolve", "backup": "backup", "restore": "restore"}


def make_handler(api: Api, token: str, port_ref: list[int], touch: Callable[[], None]):
    class Handler(BaseHTTPRequestHandler):
        server_version = "memlayer-inbox"

        def log_message(self, *a):  # keep the terminal quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                 "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
                                 "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode())

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            return host in (f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}")

        def _authorised(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-Memlayer-Key", ""), token)

        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return self._json(403, {"error": "wrong host"})
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                return self._send(200, UI.read_bytes(), "text/html; charset=utf-8")
            if url.path.startswith("/api/"):
                if not self._authorised():
                    return self._json(401, {"error": "missing or wrong key"})
                name = api.GET.get(url.path[5:])
                if not name:
                    return self._json(404, {"error": "unknown"})
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                return self._call(getattr(api, name), q)
            return self._json(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._host_ok():
                return self._json(403, {"error": "wrong host"})
            if not self._authorised():
                return self._json(401, {"error": "missing or wrong key"})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._json(415, {"error": "send JSON"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._json(413, {"error": "too large"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json(400, {"error": "invalid JSON"})
            name = api.POST.get(urlparse(self.path).path[5:]) if self.path.startswith("/api/") else None
            if not name or not isinstance(body, dict):
                return self._json(404, {"error": "unknown"})
            return self._call(getattr(api, name), body)

        def _call(self, fn, arg) -> None:
            touch()
            try:
                with api.lock:
                    out = fn(arg)
                self._json(200, out)
            except (ValueError, KeyError) as e:
                self._json(400, {"error": str(e).strip("'")})
            except Exception as e:
                self._json(500, {"error": f"{type(e).__name__}: {e}"})

    return Handler


def serve(store, port: int = 0, idle_exit: float = 1800, ready: Callable[[str], None] | None = None,
          token: str | None = None) -> ThreadingHTTPServer:
    """Start the inbox server on 127.0.0.1 in a background thread and return it. ready(url) is called once
    it listens. The server shuts itself down after idle_exit seconds without requests."""
    token = token or secrets.token_urlsafe(24)
    port_ref = [0]
    last = [time.monotonic()]
    touch = lambda: last.__setitem__(0, time.monotonic())  # noqa: E731
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(Api(store), token, port_ref, touch))
    httpd.daemon_threads = True
    port_ref[0] = httpd.server_address[1]
    url = f"http://127.0.0.1:{port_ref[0]}/#key={token}"
    httpd.memlayer_url = url  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, name="memlayer-inbox", daemon=True).start()

    def watchdog():
        while True:
            time.sleep(min(30, idle_exit / 4))
            if time.monotonic() - last[0] > idle_exit:
                httpd.shutdown()
                httpd.server_close()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    if ready:
        ready(url)
    return httpd


def main(argv: list[str] | None = None) -> None:
    import argparse

    from . import config, embed
    from .store import MemoryStore

    ap = argparse.ArgumentParser(prog="memlayer inbox", description="See, review and correct your memory in your browser.")
    ap.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free port)")
    ap.add_argument("--no-open", action="store_true", help="print the address instead of opening the browser")
    ap.add_argument("--idle-minutes", type=float, default=float(os.environ.get("MEMLAYER_INBOX_IDLE_MINUTES", "30")))
    a = ap.parse_args(argv)
    config.load()
    try:
        emb = embed.from_env()
    except RuntimeError:
        emb = None
    st = MemoryStore(os.environ.get("MEMLAYER_DB", os.path.expanduser("~/.memlayer/memory.db")), embedder=emb)
    httpd = serve(st, a.port, a.idle_minutes * 60)
    url = httpd.memlayer_url  # type: ignore[attr-defined]
    print(url, flush=True)
    if not a.no_open:
        print("Opening your memory inbox in the browser. Press Ctrl+C to stop.", file=sys.stderr)
        webbrowser.open(url)
    try:
        while httpd.socket.fileno() != -1 and any(t.name == "memlayer-inbox" for t in threading.enumerate()):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        st.close()


if __name__ == "__main__":
    main()
