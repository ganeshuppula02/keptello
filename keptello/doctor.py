"""keptello doctor: check that every part of Keptello works on this computer, and say how to fix what doesn't.

It really runs things: opens the memory file, starts the MCP server the way your AI apps do and lists its
tools, and asks the browser helper for its status the way the extension does.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__, browser, clients, config


@dataclass
class Check:
    name: str
    ok: bool | None          # None: not set up (fine, just informational)
    detail: str
    fix: str = ""


def _db_checks() -> list[Check]:
    from . import dbcrypt
    from .store import MemoryStore

    db = Path(config.db_path())
    out = []
    try:
        st = MemoryStore(db)
        s = st.stats()
        out.append(Check("memory file", True, f"{db}: {s['episodes']} messages, {s['facts_active']} facts, "
                                              f"{s['awaiting_review']} to review, {s['awaiting_extraction']} awaiting extraction"))
        out.append(Check("encryption", True if st.encrypted else None,
                         "on" if st.encrypted else "off",
                         "" if st.encrypted else "Optional: keptello setup --encrypt"))
        st.close()
    except dbcrypt.EncryptionError as e:
        out.append(Check("memory file", False, str(e), "Check the key: keptello encrypt status"))
    except Exception as e:
        out.append(Check("memory file", False, f"{type(e).__name__}: {e}", "Run keptello setup"))
    return out


def _chat_checks() -> list[Check]:
    """Per site: are the AI's answers saved, or only what you ask? And does the browser run this version?"""
    from . import dbcrypt

    out = []
    try:
        if not Path(config.db_path()).exists():
            return []
        db = dbcrypt.connect(str(config.db_path()))
        try:
            v = db.execute("SELECT v FROM sync_meta WHERE k='extension'").fetchone()
            rows = db.execute("SELECT source_app, sum(role='user'), sum(role='assistant'), max(CASE WHEN role='assistant' THEN length(content) END)"
                              " FROM episodes WHERE source_app IN ('chatgpt-web','claude-web','gemini-web') GROUP BY 1 ORDER BY 1").fetchall()
        finally:
            db.close()
    except Exception as e:
        return [Check("browser chats", False, f"{type(e).__name__}: {e}"[:200])]
    if v or rows:
        now = bool(v) and v[0] == __version__
        out.append(Check("extension in use", now or (False if v else None), ("an old version" if v[0] == "0" else f"version {v[0]}") if v else "not seen since this update",
                         "" if now else f"Open chrome://extensions, click Load unpacked, choose {config.home() / 'extension'}, then press F5 in ChatGPT and Claude"))
    for app, mine, theirs, longest in rows:
        name = {"chatgpt-web": "ChatGPT", "claude-web": "Claude", "gemini-web": "Gemini"}[app]
        out.append(Check(f"{name} chats", bool(theirs), f"{mine} messages from you, {theirs} answers" + (f", the longest {longest:,} letters" if theirs else ""),
                         "" if theirs else f"Open a chat in {name}, click Memory, then Save this chat, and read what it says"))
    return out


def _backup_check() -> Check:
    from datetime import datetime, timezone

    from . import backup, dbcrypt

    db = Path(config.db_path())
    where = backup.folder(db)
    have = backup.files(db)
    try:
        conn = dbcrypt.connect(str(db)) if db.exists() else None
        now = backup._count(conn) if conn else {"messages": 0, "facts": 0}
        newest = conn.execute("SELECT max(created_at) FROM episodes").fetchone()[0] if conn else None
        if conn:
            conn.close()
    except Exception:
        if have:
            return Check("backups", None, f"{len(have)} in {where}", "To go back to one: keptello restore")
        return Check("backups", None, "none")
    if not have:
        off = os.environ.get("KEPTELLO_AUTO_BACKUP", "1") == "0"
        return Check("backups", None, "none; daily backups are off" if off else "none yet (made daily while you use Keptello)",
                     "To make one now: keptello backup")
    held = next((b for b in backup.details(db) if b.get("messages") or b.get("facts")), None)
    if not any(now.values()) and held:
        return Check("backups", False, f"your memory is empty, but the backup of {held['at'][:10]} has {held['messages']} "
                                       f"messages and {held['facts']} facts", f"keptello restore {held['name']}")
    age = (datetime.now(timezone.utc) - have[0]["at"]).days
    detail = f"{len(have)}, newest {have[0]['at']:%Y-%m-%d}, in {where}"
    if age > 3 and newest and newest[:10] > f"{have[0]['at']:%Y-%m-%d}" and os.environ.get("KEPTELLO_AUTO_BACKUP", "1") != "0":
        return Check("backups", False, f"{detail}; newer memories aren't backed up", "Run keptello backup to see why")
    return Check("backups", True, detail)


def _search_check(full: bool) -> Check:
    from . import embed

    try:
        emb = embed.from_env()
    except RuntimeError as e:
        return Check("search by meaning", False, str(e), "Run keptello setup and choose search again")
    if emb is None:
        return Check("search by meaning", None, "off (keyword search only)",
                     f"Optional: add the local model with: {config.INSTALL}")
    if isinstance(emb, embed.LocalEmbedder):
        from . import model

        if full and not model.ready(emb.model_name):
            model.fetch_with_progress(emb.model_name, lambda t: print(t, file=sys.stderr))
        if not model.ready(emb.model_name):
            s = model.state(emb.model_name)["state"]
            return Check("search by meaning", None if s == "downloading" else False,
                         f"{model.describe(emb.model_name)}; keyword search until then"[:300], "" if s == "downloading" else "Run keptello model")
    ranking = _ranking(full)
    if not full:
        return Check("search by meaning", True, f"{emb.name}{ranking} (use --full to test it)")
    try:
        emb.embed(["keptello doctor"], "query")
        return Check("search by meaning", True, f"{emb.name}: working{ranking}")
    except Exception as e:
        return Check("search by meaning", False, f"{emb.name}: {type(e).__name__}: {e}"[:300],
                     "Run keptello model --again" if emb.name.startswith("local") else "Check your connection and API key")


def _language_check() -> list[Check]:
    """Someone who writes Hindi but has the English search model misses most of what they wrote."""
    from . import embed, hindi
    from .store import MemoryStore

    db = Path(config.db_path())
    try:
        emb = embed.from_env()
        if type(emb) is not embed.LocalEmbedder or not db.exists():
            return []
        st = MemoryStore(db)
        try:
            hint = hindi.used_in(st.db)
        finally:
            st.close()
    except Exception:
        return []  # reported by the other checks
    return [Check("language", None, "you write Hindi or Hinglish, but search is set up for English",
                  "Run keptello setup --language hindi")] if hint else []


def _ranking(full: bool) -> str:
    """About the model that orders results. It is an extra, so its absence is said but is not a failure."""
    from . import model, rerank

    r = rerank.from_env()
    if r is None:
        return ""
    if full and not r.ready():
        model.fetch_ranking(lambda t: print(t, file=sys.stderr))
    if not r.ready():
        return "; ranking model not here yet, so results come in the simpler order"
    if full:
        try:
            r.score("keptello", ["keptello doctor"])
        except Exception as e:
            return f"; ranking model: {type(e).__name__}: {e}"[:200]
    return ", with ranking model"


def _sync_check() -> Check:
    d = os.environ.get("KEPTELLO_SYNC_DIR")
    if not d:
        return Check("sync", None, "off", "Optional: keptello setup --sync-dir <folder you already sync>")
    from . import sync
    from .store import MemoryStore

    try:
        sync.from_env(None)
    except Exception as e:
        return Check("sync", False, f"{d}: {e}", "Check the folder and the passphrase file in ~/.keptello/config.json")
    st = MemoryStore(config.db_path())
    s = sync.status(st)
    st.close()
    return Check("sync", True, f"{d}; {len(s['devices'])} device(s); last sync {s['last_sync'] or 'never'}")


def _extract_check() -> Check:
    from . import extract

    try:
        ex = extract.from_env()
    except extract.ExtractionError as e:
        return Check("fact extraction", False, str(e), "Run keptello setup and choose again")
    if ex is None:
        return Check("fact extraction", None, "by your AI apps over MCP (no extractor of its own)")
    if ex.name.startswith("claude"):
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return Check("fact extraction", False, f"{ex.name}: the anthropic package is missing",
                         f"Add it with: {config.INSTALL}")
        has_cred = (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("KEPTELLO_ANTHROPIC_KEY_FILE")
                    or (Path.home() / ".config" / "anthropic").exists())
        if not has_cred:
            return Check("fact extraction", False, f"{ex.name}: no Claude credentials found",
                         "Run: ant auth login   (or set ANTHROPIC_API_KEY)")
    return Check("fact extraction", True, ex.name)


def _server_check(command: list[str]) -> Check:
    """Start the MCP server exactly as the apps do and list its tools."""
    import anyio
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from .server import cost

    names: list[str] = []
    tokens = 0

    async def run():
        nonlocal tokens
        params = StdioServerParameters(command=command[0], args=command[1:], env=dict(os.environ))
        with anyio.fail_after(60):
            async with Client(params) as c:
                tools = (await c.list_tools()).tools
                names.extend(t.name for t in tools)
                tokens = cost(tools, c.instructions)

    try:
        anyio.run(run)
    except Exception as e:
        return Check("MCP server", False, f"{' '.join(command)}: {type(e).__name__}: {e}"[:300],
                     "Run keptello setup again; if it still fails, run `keptello` in a terminal to see the error")
    return Check("MCP server", "recall" in names, f"starts and offers {len(names)} tools, "
                 f"which add about {tokens:,} tokens to each chat")


def _client_checks(command: list[str]) -> list[Check]:
    out = []
    for c in clients.CLIENTS:
        if not c.installed():
            continue
        s = clients.status(c)
        if s.get("error"):
            out.append(Check(c.label, False, s["error"], "Run keptello setup"))
        elif not s.get("configured"):
            out.append(Check(c.label, None, "installed, not connected", f"keptello setup --apps {c.key}"))
        elif s.get("duplicate"):
            out.append(Check(c.label, False, "connected twice: through the plugin and by hand, so every tool appears twice",
                             "Run keptello setup (it removes the hand-added entry)"))
        elif s.get("via") == "plugin":
            out.append(Check(c.label, True, "connected through the Keptello plugin"))
        elif s.get("command_exists") is False:
            out.append(Check(c.label, False, f"points at a missing command: {s['command']}",
                             "Run keptello setup again (Keptello was moved or reinstalled)"))
        else:
            out.append(Check(c.label, True, "connected"))
    return out


def _browser_checks() -> list[Check]:
    st = browser.status()
    if not st["browsers"]:
        return [Check("browser helper", None, "not installed", "Optional: keptello setup (connects your browsers)")]
    out = []
    bad = [b for b, v in st["browsers"].items() if not v["launcher_exists"]]
    out.append(Check("browser helper", not bad, f"registered for {', '.join(st['browsers'])}"
                     + (f"; missing launcher for {', '.join(bad)}" if bad else ""), "Run keptello setup"))
    launcher = next(iter(st["browsers"].values()))
    path = json.loads(Path(launcher["manifest"]).read_text(encoding="utf-8"))["path"]
    msg = json.dumps({"id": 1, "method": "status"}).encode()
    try:
        p = subprocess.run([path], input=struct.pack("=I", len(msg)) + msg, capture_output=True, timeout=60)
        n = struct.unpack("=I", p.stdout[:4])[0]
        r = json.loads(p.stdout[4:4 + n])
        ok = r.get("ok")
        out.append(Check("browser helper responds", bool(ok), "yes" if ok else r.get("error", "no answer"),
                         "" if ok else "Run keptello doctor in a terminal to see the error"))
    except Exception as e:
        out.append(Check("browser helper responds", False, f"{type(e).__name__}: {e}"[:200], "Run keptello setup"))
    ext = Path(config.path().parent) / "extension" / "manifest.json"
    out.append(Check("extension files", ext.exists() or None, str(ext.parent) if ext.exists() else "not copied yet",
                     "" if ext.exists() else "Run keptello setup"))
    return out


def run_checks(full: bool = False, command: list[str] | None = None) -> list[Check]:
    from .installer import server_command

    config.load()
    command = command or server_command()
    checks = [Check("keptello", True, f"version {__version__}, Python {sys.version.split()[0]}")]
    cfg = config.path()
    checks.append(Check("settings file", cfg.exists() or None, str(cfg) if cfg.exists() else "none yet",
                        "" if cfg.exists() else "Run keptello setup"))
    checks += _db_checks()
    checks += [_backup_check(), _search_check(full), *_language_check(), _sync_check(), _extract_check(), _server_check(command)]
    checks += _client_checks(command)
    checks += _browser_checks()
    checks += _chat_checks()
    return checks


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser(prog="keptello doctor", description="Check that Keptello works on this computer.")
    ap.add_argument("--full", action="store_true", help="also load the meaning-search model (may download it)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    checks = run_checks(a.full)
    if a.json:
        print(json.dumps([c.__dict__ for c in checks], indent=2))
    else:
        mark = {True: "ok  ", False: "FAIL", None: "--  "}
        for c in checks:
            print(f"{mark[c.ok]} {c.name:<24} {c.detail}")
            if c.fix and c.ok is not True:
                print(f"     {'':<24} {c.fix}")
        failed = [c for c in checks if c.ok is False]
        print(f"\n{'All good.' if not failed else f'{len(failed)} problem(s) found.'}")
    if any(c.ok is False for c in checks):
        sys.exit(1)


if __name__ == "__main__":
    main()
