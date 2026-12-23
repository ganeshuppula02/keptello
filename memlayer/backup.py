"""Backups of the memory file, and restoring them.

  - One backup a day while memlayer is in use, plus one before an upgrade, a restore or an import.
  - A backup is a complete copy, encrypted with the same key as the memory file, and checked before it counts.
  - "Forget" reaches backups too: whatever was deleted from memory is deleted from every backup, and
    restoring an old backup never brings back something you deleted.
  - Restoring replaces the memory file's contents in one step, so apps can stay open, and saves a backup
    of the current memory first, so a restore can be undone.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import dbcrypt, oplog

KEEP_DAYS = 7      # the newest backup of each of the last 7 days that have one...
KEEP_WEEKS = 4     # ...then the newest of each of the 4 weeks with a backup before those
KEEP_MANUAL = 5
KEEP_SAFETY = 3    # before an upgrade, restore or import
SAFETY_DAYS = 30
SAFETY = ("before-upgrade", "before-restore", "before-import")
KINDS = ("daily", "manual", *SAFETY)
STAMP = "%Y%m%dT%H%M%SZ"


class BackupError(RuntimeError):
    pass


def folder(db_path: str | Path) -> Path:
    d = os.environ.get("MEMLAYER_BACKUP_DIR")
    return Path(d).expanduser() if d else Path(str(db_path)).expanduser().parent / "backups"


def _ready_folder(db_path: str | Path) -> Path:
    f = folder(db_path)
    if not f.parent.is_dir():  # e.g. an external drive that isn't connected: don't create a stand-in for it
        raise BackupError(f"The backup folder {f} can't be reached. Is its drive connected?")
    f.mkdir(exist_ok=True)
    try:
        f.chmod(0o700)
    except OSError:
        pass
    return f


def files(db_path: str | Path) -> list[dict[str, Any]]:
    """This memory file's backups, newest first."""
    stem = re.escape(Path(str(db_path)).stem)
    pat = re.compile(rf"{stem}-(\d{{8}}T\d{{6}}Z)(?:-\d+)?-({'|'.join(KINDS)})\.db")
    f, out = folder(db_path), []
    for p in f.iterdir() if f.is_dir() else []:
        if m := pat.fullmatch(p.name):
            at = datetime.strptime(m[1], STAMP).replace(tzinfo=timezone.utc)
            out.append({"path": p, "at": at, "kind": m[2]})
    return sorted(out, key=lambda b: (b["at"], b["path"].name), reverse=True)


def _count(conn) -> dict[str, int]:
    return {"messages": conn.execute("SELECT count(*) FROM episodes").fetchone()[0],
            "facts": conn.execute("SELECT count(*) FROM facts WHERE status='active'").fetchone()[0]}


def _drop(path: Path) -> None:
    for p in (path, Path(f"{path}-wal"), Path(f"{path}-shm"), Path(f"{path}-journal")):
        dbcrypt.shred(p)


def _copy(conn, dst: Path, key: str | None) -> dict[str, int]:
    """Copy an open database into a new single file and check it. Leaves nothing behind if that fails."""
    _drop(dst)
    try:
        os.close(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        out = dbcrypt.connect(str(dst), key)
        try:
            conn.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")  # one file, no -wal beside it
            if (ok := out.execute("PRAGMA quick_check").fetchone()[0]) != "ok":
                raise BackupError(f"The memory file looks damaged ({ok[:120]}). Older backups were kept.")
            return _count(out)
        finally:
            out.close()
    except Exception as e:
        _drop(dst)
        if isinstance(e, OSError):
            raise BackupError(f"Can't write to {dst.parent}: {e.strerror or e}") from e
        raise


def create(store, kind: str = "manual") -> dict[str, Any]:
    """Back up an open store into the backup folder."""
    out = _create(store.db, store.path, store.key, kind)
    if os.environ.get("MEMLAYER_BACKUP_DIR"):  # remembered, so forget can say when that place can't be reached
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO sync_meta VALUES('backup_dir_used', ?)", (str(folder(store.path)),))
    return out


def _create(conn, db_path: str, key: str | None, kind: str) -> dict[str, Any]:
    f = _ready_folder(db_path)
    # SQLCipher answers some PRAGMAs with text
    size = int(conn.execute("PRAGMA page_count").fetchone()[0]) * int(conn.execute("PRAGMA page_size").fetchone()[0])
    if shutil.disk_usage(f).free < size * 1.2 + 20_000_000:
        raise BackupError(f"Not enough free disk space for a backup ({size / 1e6:.0f} MB needed in {f}).")
    base = f"{Path(db_path).stem}-{datetime.now(timezone.utc):{STAMP}}"
    n, path = 1, f / f"{base}-{kind}.db"
    while path.exists():
        n += 1
        path = f / f"{base}-{n}-{kind}.db"
    tmp = f / f".{path.name}.{os.getpid()}.tmp"
    counts = _copy(conn, tmp, key)
    os.replace(tmp, path)
    prune(db_path)
    return {"path": str(path), "kind": kind, **counts, "size_mb": round(path.stat().st_size / 1e6, 2)}


def prune(db_path: str | Path) -> list[str]:
    """Delete backups past their time. Counted in days that have a backup, so not using memlayer for
    a year doesn't cost you the last good ones."""
    keep: set[Path] = set()
    days: dict[Any, Path] = {}
    weeks: dict[Any, Path] = {}
    all_ = files(db_path)
    daily = [b for b in all_ if b["kind"] == "daily"]
    for b in daily:
        days.setdefault(b["at"].date(), b["path"])
    recent = list(days.items())[:KEEP_DAYS]
    keep |= {p for _, p in recent}
    for day, p in list(days.items())[KEEP_DAYS:]:
        weeks.setdefault(day.isocalendar()[:2], p)
    keep |= set(list(weeks.values())[:KEEP_WEEKS])
    keep |= {b["path"] for b in [b for b in all_ if b["kind"] == "manual"][:KEEP_MANUAL]}
    cutoff = datetime.now(timezone.utc) - timedelta(days=SAFETY_DAYS)
    keep |= {b["path"] for b in [b for b in all_ if b["kind"] in SAFETY][:KEEP_SAFETY] if b["at"] > cutoff}
    gone = [b["path"] for b in all_ if b["path"] not in keep]
    # Copies left by a crash mid-backup hold memories too.
    f = folder(db_path)
    stale = [p for p in f.glob(f".{Path(str(db_path)).stem}-*.tmp*") if time.time() - p.stat().st_mtime > 3600]
    for p in [*gone, *stale]:
        _drop(p)
    return [p.name for p in gone]


# ---------------------------------------------------------------- daily


_next_try = 0.0
last_error: str | None = None


def due(store, every_hours: float = 24) -> bool:
    newest = next((b["at"] for b in files(store.path) if b["kind"] == "daily"), None)
    if newest and datetime.now(timezone.utc) - newest < timedelta(hours=every_hours):
        return False
    # An empty memory (say, the file was lost and made anew) must not push out the backups that could help.
    return store.db.execute("SELECT 1 FROM episodes UNION ALL SELECT 1 FROM facts LIMIT 1").fetchone() is not None


def daily(store) -> dict[str, Any] | None:
    """Back up if a day has passed. Never raises: a backup problem must not stop memory from working."""
    global _next_try, last_error
    if store.path == ":memory:" or os.environ.get("MEMLAYER_AUTO_BACKUP", "1") == "0" or time.monotonic() < _next_try:
        return None
    _next_try = time.monotonic() + 600
    try:
        if not due(store):
            return None
        clean(store)  # deletions that a disconnected backup drive missed
        out = create(store, "daily")
        last_error = None
        return out
    except Exception as e:
        last_error = f"{type(e).__name__}: {e}"[:300]
        _next_try = time.monotonic() + 3600
        return {"error": last_error}


# ---------------------------------------------------------------- forgetting


def _deleted_ids(db) -> set[str]:
    """Ids deleted from this memory that aren't in it now (a conversation can come back with new messages)."""
    return {r[0] for r in db.execute(
        "SELECT id FROM tombstones WHERE id NOT IN (SELECT id FROM episodes) AND id NOT IN (SELECT id FROM facts) "
        "AND id NOT IN (SELECT id FROM conversations)")}


def _erase(path: Path, key: str | None, gone: set[str], texts: list[str]) -> bool:
    """Delete these ids from a backup the same way forget does. Returns whether it held any."""
    from .store import MemoryStore

    conn = dbcrypt.connect(str(path), key)
    try:
        have = {t: {r[0] for r in conn.execute(f"SELECT id FROM {t}")} & gone
                for t in ("episodes", "facts", "conversations")
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone()}
    finally:
        conn.close()
    if not any(have.values()) and not texts:
        return False
    st = MemoryStore(path, key=key, backups=False)
    try:
        ids = [*have.get("episodes", ()), *have.get("facts", ())]
        if ids:
            st.forget(ids=ids, dry_run=False, reason="deleted from memory")
        with st.db:
            st._scrub(texts)
            for cv in have.get("conversations", ()):
                st.db.execute("DELETE FROM conversations WHERE id=?", (cv,))
        st.db.execute("PRAGMA journal_mode=DELETE")
    finally:
        st.close()
    return True


def clean(store, texts: list[str] | None = None) -> dict[str, Any]:
    """Remove everything deleted from this memory from its backups too. texts are deleted words that
    may be quoted in a backup's notes or lookups."""
    f = folder(store.path)
    out: dict[str, Any] = {"cleaned": 0, "failed": []}
    if os.environ.get("MEMLAYER_BACKUP_DIR") and not f.is_dir() and store.db.execute(
            "SELECT 1 FROM sync_meta WHERE k='backup_dir_used' AND v=?", (str(f),)).fetchone():
        out["failed"].append(f"{f} (not reachable; it will be cleaned when it is connected again)")
    all_ = files(store.path)
    gone = _deleted_ids(store.db) if all_ else set()
    for b in all_ if gone or texts else []:
        try:
            out["cleaned"] += _erase(b["path"], store.key, gone, texts or [])
        except Exception as e:
            out["failed"].append(f"{b['path'].name}: {type(e).__name__}: {e}"[:200])
    return out


# ---------------------------------------------------------------- restoring


def _open_backup(path: Path, keys: list[str | None]):
    """(connection, key) with the first key that opens it."""
    if not path.is_file():
        raise BackupError(f"No backup at {path}.")
    if dbcrypt.is_encrypted(path) is False:
        keys = [None]
    err: Exception | None = None
    for k in dict.fromkeys(k for k in keys if k or dbcrypt.is_encrypted(path) is False):
        try:
            conn = dbcrypt.connect(str(path), k)
            conn.execute("SELECT count(*) FROM episodes").fetchone()
            return conn, k
        except (dbcrypt.EncryptionError, sqlite3.DatabaseError) as e:
            err = e
        except Exception as e:  # SQLCipher has its own error classes
            err = e
    if err is None or isinstance(err, dbcrypt.EncryptionError):
        raise BackupError(f"{path.name} can't be opened: it is encrypted with a key this computer doesn't have, or it "
                          "isn't a memlayer backup. If you have that key in a file, pass --key-file.")
    raise BackupError(f"{path.name} isn't a readable memlayer backup ({err}).")


def details(db_path: str | Path, key: str | None = None) -> list[dict[str, Any]]:
    """The list of backups with what each holds."""
    key = key or (dbcrypt.resolve_key(db_path) if files(db_path) else None)
    out = []
    for b in files(db_path):
        item = {"name": b["path"].name, "at": b["at"].strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": b["kind"],
                "size_mb": round(b["path"].stat().st_size / 1e6, 2)}
        try:
            conn, _ = _open_backup(b["path"], [key])
            item.update(_count(conn), encrypted=bool(dbcrypt.is_encrypted(b["path"])))
            conn.close()
        except Exception as e:
            item["error"] = str(e)[:200]
        out.append(item)
    return out


def find(db_path: str | Path, which: str) -> Path:
    """A backup by name, by path, or "latest" (the newest that isn't a before-restore copy)."""
    if which == "latest":
        for b in files(db_path):
            if b["kind"] != "before-restore":
                return b["path"]
        raise BackupError("There are no backups yet.")
    named = folder(db_path) / which
    return named if Path(which).name == which and named.is_file() else Path(which).expanduser()


def _give_up_after(seconds: float):
    """sqlite3 retries a busy file forever; stop after a while instead."""
    end = time.monotonic() + seconds

    def progress(status, remaining, total):  # 101: done
        if status != 101 and time.monotonic() > end:
            raise TimeoutError("another app kept the memory file busy")
    return progress


def restore(db_path: str | Path, which: str | Path, key_file: str | None = None) -> dict[str, Any]:
    """Make the memory file hold what this backup holds, minus anything deleted since."""
    from . import sync
    from .store import MemoryStore

    live = Path(str(db_path)).expanduser()
    src = find(live, str(which))
    if src.exists() and live.exists() and src.samefile(live):
        raise BackupError("That is the memory file itself, not a backup.")
    key = dbcrypt.resolve_key(live)
    extra = Path(key_file).expanduser().read_text(encoding="utf-8").strip() if key_file else None
    conn, src_key = _open_backup(src, [extra, key])

    # Open the current memory, if it still can be. A wrong key is a setup problem, not damage: stop there.
    cur, broken = None, None
    if live.exists() and live.stat().st_size:
        encrypted = dbcrypt.is_encrypted(live)
        try:
            cur = dbcrypt.connect(str(live), key if encrypted else None)
            if (ok := cur.execute("PRAGMA quick_check").fetchone()[0]) != "ok":
                raise sqlite3.DatabaseError(ok)
            cur.execute("SELECT count(*) FROM episodes").fetchone()
        except Exception as e:
            if cur is None and src_key != key:
                # The key doesn't open the backup as it is either, so the key is the likelier problem.
                conn.close()
                raise BackupError(f"{e} Nothing was changed. If the memory file is damaged beyond opening, move it "
                                  "away and run restore again.") from e
            broken = str(e)
            if cur is not None:
                cur.close()
                cur = None
    # The restored file is encrypted if the current one is, or if a key is set up for it.
    if cur is not None:
        live_key = key if dbcrypt.is_encrypted(live) else None
    else:
        live_key = key or src_key

    tmp = live.with_name(f".{live.name}.restoring")
    out: dict[str, Any] = {"restored": src.name}
    try:
        _copy(conn, tmp, src_key)
        if src_key != live_key:
            step = live.with_name(f".{live.name}.restoring2")
            dbcrypt._export(tmp, src_key, step, live_key)
            _drop(tmp)
            os.replace(step, tmp)
        # Prepare the copy fully, so the swap below is the only step apps can notice.
        gone = _deleted_ids(cur) if cur is not None and cur.execute(
            "SELECT 1 FROM sqlite_master WHERE name='tombstones'").fetchone() else set()
        stones = [tuple(r) for r in cur.execute("SELECT id, at FROM tombstones")] if gone else []
        if gone:
            _erase(tmp, live_key, gone, [])
        st = MemoryStore(tmp, key=live_key, backups=False)
        with st.db:
            st.db.executemany("INSERT OR IGNORE INTO tombstones VALUES(?,?)", [s for s in stones if s[0] in gone])
        # Going back in time as the same device would make other devices skip this one's next changes.
        sync.new_device(st)
        st.db.commit()
        st.db.execute("PRAGMA journal_mode=DELETE")
        out.update(_count(st.db), left_out_because_deleted=None)
        st.close()
        ready = dbcrypt.connect(str(tmp), live_key)
        held = {r[0] for t in ("episodes", "facts") for r in conn.execute(f"SELECT id FROM {t}")}
        out["left_out_because_deleted"] = len(held & gone)
        if cur is not None:
            now = _count(cur)
            if now["messages"] or now["facts"]:
                out["undo_with"] = Path(_create(cur, str(live), live_key, "before-restore")["path"]).name
            cur.execute("PRAGMA secure_delete=ON")
            ready.backup(cur, progress=_give_up_after(30))  # one transaction: apps see the old memory or the new one, never a mix
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            ready.close()
        else:
            ready.close()
            live.parent.mkdir(parents=True, exist_ok=True)
            if broken:
                aside = live.with_name(f"{live.name}.damaged-{datetime.now(timezone.utc):{STAMP}}")
                for ext in ("-wal", "-shm"):
                    if Path(f"{live}{ext}").exists():
                        os.replace(f"{live}{ext}", f"{aside}{ext}")
                os.replace(live, aside)
                out["damaged_file_kept_as"] = str(aside)
                out["next"] = "Restart your AI apps so they open the restored file."
            else:
                for ext in ("-wal", "-shm"):  # leftovers of a lost file don't belong to the restored one
                    Path(f"{live}{ext}").unlink(missing_ok=True)
            os.replace(tmp, live)
            if live_key and live_key != key:
                out["next"] = "Set MEMLAYER_DB_KEY_FILE to your key file, so your apps can open the restored memory."
    except Exception as e:
        if type(e).__name__ != "OperationalError" and not isinstance(e, TimeoutError):  # SQLCipher has its own class
            raise
        raise BackupError(f"Restore didn't go through ({e}); your memory was not changed. Try again, or close your "
                          "AI apps first.") from e
    finally:
        conn.close()
        if cur is not None:
            cur.close()
        for p in (tmp, live.with_name(f".{live.name}.restoring2")):
            _drop(p)
    if os.environ.get("MEMLAYER_SYNC_DIR"):
        out["sync"] = ("Sync is on, so changes made since this backup, on any device, come back with the next sync. "
                       "Turn sync off first if you want to go back for good.")
    return out


# ---------------------------------------------------------------- encryption changes


def rekey(db_path: str | Path, old: str | None, new: str | None) -> dict[str, Any]:
    """After the memory file is encrypted, re-keyed or decrypted, do the same to its backups."""
    done, failed = 0, []
    for b in files(db_path):
        p = b["path"]
        tmp = p.with_name(f".{p.name}.rekey.tmp")
        try:
            conn, k = _open_backup(p, [old, new])
            conn.close()
            if k == new:
                continue
            dbcrypt._export(p, k, tmp, new)
            c = dbcrypt.connect(str(tmp), new)
            c.execute("PRAGMA journal_mode=DELETE")
            c.close()
            tmp.chmod(0o600)
            _drop(p)
            os.replace(tmp, p)
            done += 1
        except Exception as e:
            failed.append(f"{p.name}: {e}"[:200])
            _drop(tmp)
    out: dict[str, Any] = {"backups_converted": done}
    if failed:
        out["backups_not_converted"] = failed
    return out


# ---------------------------------------------------------------- exports from memlayer


def is_export(data: Any) -> bool:
    return isinstance(data, dict) and data.get("format") == "memlayer-export-v1"


def merge_export(store, data: dict[str, Any]) -> dict[str, Any]:
    """Add what a memlayer export file holds to this memory. What is already here, or was deleted here, stays so."""
    from . import sync

    ops = []
    for table, kind, key, cols in (("conversations", "cv_add", "id", oplog.CV_COLS), ("episodes", "ep_add", "id", oplog.EP_COLS),
                                   ("facts", "fa_add", "id", oplog.FA_COLS), ("extractions", "ex_add", "episode_id", oplog.EX_COLS),
                                   ("feedback", "fb_add", "memory_id", oplog.FB_COLS)):
        for r in data.get(table) or []:
            if isinstance(r, dict) and isinstance(r.get(key), str):
                ops.append(("import", {"type": kind, "id": r[key], "at": "", "seq": len(ops), "p": {c: r.get(c) for c in cols}}))
    before = _count(store.db)
    sync._apply(store, ops, log=True)
    after = _count(store.db)
    return {"messages_added": after["messages"] - before["messages"], "current_facts_added": after["facts"] - before["facts"],
            "in_file": {"messages": len(data.get("episodes") or []), "facts": len(data.get("facts") or [])}}


# ---------------------------------------------------------------- commands


WHY = {"daily": "daily", "manual": "made by you", "before-upgrade": "before an upgrade", "before-restore": "before a restore",
       "before-import": "before an import"}


def _db_path() -> Path:
    from . import config

    config.load()
    return Path(os.environ.get("MEMLAYER_DB", os.path.expanduser("~/.memlayer/memory.db")))


def _line(i: int, b: dict[str, Any]) -> str:
    when = datetime.fromisoformat(b["at"].replace("Z", "+00:00")).astimezone().strftime("%d %b %Y %H:%M")
    what = b.get("error") or f"{b['messages']} messages, {b['facts']} facts"
    return f"{i:>3}. {when}   {WHY[b['kind']]:<18} {what}   ({b['size_mb']} MB)"


def main(argv: list[str] | None = None) -> None:
    import argparse
    import json

    from .store import MemoryStore

    ap = argparse.ArgumentParser(prog="memlayer backup", description="Back up your memory now, or list the backups.")
    ap.add_argument("--list", action="store_true", help="show the backups instead of making one")
    ap.add_argument("--to", help="also put a copy in this folder (a USB drive, for example)")
    a = ap.parse_args(argv)
    db = _db_path()
    try:
        if a.list:
            items = details(db)
            print(f"Backups in {folder(db)}:" if items else f"No backups yet in {folder(db)}.")
            for i, b in enumerate(items, 1):
                print(_line(i, b))
            return
        if not db.exists():
            raise BackupError(f"There is no memory file at {db} yet.")
        st = MemoryStore(db)
        out = create(st)
        st.close()
        if a.to:
            to = Path(a.to).expanduser()
            if not to.is_dir():
                raise BackupError(f"{to} isn't a folder. The backup itself was saved: {out['path']}")
            dst = to / Path(out["path"]).name
            shutil.copyfile(out["path"], dst)
            dst.chmod(0o600)
            out["copy"] = str(dst)
            out["note"] = ("memlayer doesn't manage this copy: it keeps memories you delete later."
                           + (" It opens only with your key, so keep a copy of the key somewhere else." if st.encrypted
                              else " It isn't encrypted."))
        print(json.dumps(out, indent=2))
    except (BackupError, dbcrypt.EncryptionError) as e:
        sys.exit(f"memlayer backup: {e}")


def export_main(argv: list[str] | None = None) -> None:
    import argparse
    import json

    from .store import MemoryStore

    ap = argparse.ArgumentParser(prog="memlayer export", description="Write everything in your memory to a JSON file. "
                                 "The file is not encrypted. memlayer import reads it back.")
    ap.add_argument("file", nargs="?", help="where to write it (default: export-DATE.json beside the memory file)")
    a = ap.parse_args(argv)
    db = _db_path()
    out = Path(a.file).expanduser() if a.file else db.parent / f"export-{datetime.now():%Y%m%d-%H%M%S}.json"
    try:
        if not db.exists():
            raise BackupError(f"There is no memory file at {db} yet.")
        if out.exists():
            raise BackupError(f"{out} already exists. Choose another name.")
        st = MemoryStore(db)
        done = st.export(out)
        st.close()
        print(json.dumps(done, indent=2))
        print("This file is not encrypted, and it keeps memories you delete later. Store it somewhere safe.", file=sys.stderr)
    except (BackupError, dbcrypt.EncryptionError, OSError) as e:
        sys.exit(f"memlayer export: {e}")


def restore_main(argv: list[str] | None = None) -> None:
    import argparse
    import json

    ap = argparse.ArgumentParser(prog="memlayer restore", description="Go back to a backup of your memory.")
    ap.add_argument("backup", nargs="?", help="a backup's name or file, or: latest. Leave out to choose from a list")
    ap.add_argument("--key-file", help="the key of a backup that was encrypted with another key")
    ap.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    a = ap.parse_args(argv)
    db = _db_path()
    try:
        which = a.backup
        if not which:
            items = details(db)
            if not items:
                raise BackupError(f"There are no backups in {folder(db)}. To use a file from elsewhere: memlayer restore FILE")
            for i, b in enumerate(items, 1):
                print(_line(i, b))
            pick = input("Restore which one? Number, or Enter to cancel: ").strip()
            if not pick.isdigit() or not 1 <= int(pick) <= len(items):
                print("Nothing changed.")
                return
            which = items[int(pick) - 1]["name"]
        src = find(db, which)
        if not a.yes:
            print(f"This replaces your current memory with {src.name}. A backup of the current memory is saved first.")
            if input("Restore? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Nothing changed.")
                return
        print(json.dumps(restore(db, str(src), a.key_file), indent=2))
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nNothing changed.")
    except (BackupError, dbcrypt.EncryptionError, OSError) as e:
        sys.exit(f"memlayer restore: {e}")


if __name__ == "__main__":
    main()
