"""Sync across devices through a folder you already sync (Dropbox, iCloud Drive, Google Drive, Syncthing).

Layout of the sync folder:
  keptello-sync.json         key-derivation salt and a passphrase check (no memory content)
  devices/<device_id>.log    one file per device, written only by that device

Each line of a device file is one change, encrypted with AES-256-GCM using a key derived from your
passphrase (scrypt). The file name is bound into each line's authentication, so lines can't be moved
between device files. The sync service only ever sees ciphertext.

Merging:
  - new messages and facts are added; ids are random, so devices never collide
  - a changed fact field: the most recent change wins (ties broken by device id)
  - two devices giving the same exclusive fact different current values: every device keeps the
    newest and marks the other superseded, the same way, so all devices agree
  - deletions leave a tombstone, so a deleted memory can't come back from an old log
  - each device scrubs deleted content from its own log, so after every device syncs once,
    the content is gone from the folder too
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import config, oplog

if TYPE_CHECKING:
    from .store import MemoryStore

CONFIG = "keptello-sync.json"
CHECK_TEXT = b"keptello sync key check v1"
# Folders set up before the project was renamed keep their file, so devices on either version can share them.
OLD_CONFIG, OLD_CHECK_TEXT = "memlayer-sync.json", b"memlayer sync key check v1"
SCRYPT = {"n": 2**15, "r": 8, "p": 1}


class SyncError(RuntimeError):
    pass


def _crypto():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    except ImportError as e:  # pragma: no cover
        raise SyncError(f"Sync needs a part that isn't installed. Add it with: {config.INSTALL}") from e
    return AESGCM, Scrypt


class Cipher:
    def __init__(self, key: bytes):
        AESGCM, _ = _crypto()
        self._aes = AESGCM(key)

    @classmethod
    def from_passphrase(cls, passphrase: str, salt: bytes, n: int, r: int, p: int) -> "Cipher":
        _, Scrypt = _crypto()
        if not passphrase:
            raise SyncError("Set a sync passphrase (KEPTELLO_SYNC_PASSPHRASE or a passphrase file)")
        return cls(Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(passphrase.encode()))

    def seal(self, data: bytes, aad: bytes) -> str:
        nonce = os.urandom(12)
        return base64.b64encode(nonce + self._aes.encrypt(nonce, data, aad)).decode()

    def open(self, line: str, aad: bytes) -> bytes:
        raw = base64.b64decode(line)
        return self._aes.decrypt(raw[:12], raw[12:], aad)


class SyncFolder:
    def __init__(self, path: str | Path, passphrase: str, create: bool = False):
        self.root = Path(path).expanduser()
        cfg_path = self.root / CONFIG
        if not cfg_path.exists() and (self.root / OLD_CONFIG).exists():
            cfg_path = self.root / OLD_CONFIG
        if not cfg_path.exists():
            if not create:
                raise SyncError(f"No keptello sync folder at {self.root}. Run: keptello-sync init --dir {self.root}")
            self.root.mkdir(parents=True, exist_ok=True)
            salt = os.urandom(16)
            cipher = Cipher.from_passphrase(passphrase, salt, **SCRYPT)
            cfg = {"version": 1, "kdf": "scrypt", "salt": base64.b64encode(salt).decode(), **SCRYPT,
                   "check": cipher.seal(CHECK_TEXT, b"check")}
            _atomic_write(cfg_path, json.dumps(cfg, indent=2))
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.cipher = Cipher.from_passphrase(passphrase, base64.b64decode(cfg["salt"]), cfg["n"], cfg["r"], cfg["p"])
        try:
            ok = self.cipher.open(cfg["check"], b"check") in (CHECK_TEXT, OLD_CHECK_TEXT)
        except Exception:
            ok = False
        if not ok:
            raise SyncError("Wrong sync passphrase for this folder")
        (self.root / "devices").mkdir(exist_ok=True)

    def device_file(self, device_id: str) -> Path:
        return self.root / "devices" / f"{device_id}.log"

    def read_device(self, path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        device_id = path.stem
        aad = device_id.encode()
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            return {}, []
        head = json.loads(self.cipher.open(lines[0], aad))
        ops = [json.loads(self.cipher.open(ln, aad)) for ln in lines[1:] if ln.strip()]
        return head, ops

    def write_device(self, device_id: str, head: dict[str, Any], ops: list[dict[str, Any]]) -> None:
        aad = device_id.encode()
        lines = [self.cipher.seal(json.dumps(head).encode(), aad)]
        lines += [self.cipher.seal(json.dumps(op, ensure_ascii=False).encode(), aad) for op in ops]
        _atomic_write(self.device_file(device_id), "\n".join(lines) + "\n")


def _atomic_write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ---------------------------------------------------------------- sync


def sync(store: MemoryStore, folder: SyncFolder) -> dict[str, Any]:
    """Pull changes from other devices, then push this device's changes."""
    pulled = pull(store, folder)
    pushed = push(store, folder)
    with store.db:
        store.db.execute("INSERT OR REPLACE INTO sync_meta VALUES('last_sync', strftime('%Y-%m-%dT%H:%M:%SZ','now'))")
    return {"pulled": pulled, "pushed": pushed, "devices": status(store)["devices"]}


def push(store: MemoryStore, folder: SyncFolder) -> dict[str, Any]:
    db = store.db
    dev = oplog.meta(db, "device_id")
    path = folder.device_file(dev)
    written = db.execute("SELECT v FROM sync_meta WHERE k='pushed_file'").fetchone()
    if path.exists() and written and written[0] != _content_hash(path):
        # Someone else wrote this device's file: the database was copied to another computer.
        # This copy takes a new identity and re-logs its memories, so nothing is lost.
        old = dev
        new_device(store)
        out = push(store, folder)
        out["new_device_id"] = {"from": old, "to": oplog.meta(db, "device_id"),
                                "why": "another computer was writing as this device (copied database)"}
        return out
    rows = db.execute("SELECT seq, at, type, row_id, payload FROM oplog WHERE device=? ORDER BY seq", (dev,)).fetchall()
    sig = f"{len(rows)}:{rows[-1]['seq'] if rows else 0}"
    last = db.execute("SELECT v FROM sync_meta WHERE k='pushed_sig'").fetchone()
    if last and last[0] == sig and path.exists():
        return {"written": False, "ops": len(rows)}
    head = {"device_id": dev, "name": oplog.meta(db, "device_name"), "format": 1}
    ops = [{"seq": r["seq"], "at": r["at"], "type": r["type"], "id": r["row_id"], "p": json.loads(r["payload"])} for r in rows]
    folder.write_device(dev, head, ops)
    with db:
        db.execute("INSERT OR REPLACE INTO sync_meta VALUES('pushed_sig', ?)", (sig,))
        db.execute("INSERT OR REPLACE INTO sync_meta VALUES('pushed_file', ?)", (_content_hash(path),))
    return {"written": True, "ops": len(rows)}


def pull(store: MemoryStore, folder: SyncFolder) -> dict[str, Any]:
    db = store.db
    me = oplog.meta(db, "device_id")
    new_ops: list[tuple[str, dict[str, Any]]] = []
    seen: dict[str, tuple[str, int, str]] = {}
    errors = []
    for path in sorted((folder.root / "devices").glob("*.log")):
        dev = path.stem
        if dev == me:
            continue
        sig = _file_sig(path)
        peer = db.execute("SELECT * FROM sync_peers WHERE device=?", (dev,)).fetchone()
        if peer and peer["file_sig"] == sig:
            continue
        try:
            head, ops = folder.read_device(path)
        except Exception as e:  # half-synced file or tampering: try again next time
            errors.append(f"{path.name}: {type(e).__name__}")
            continue
        floor = peer["max_seq"] if peer else 0
        new_ops += [(dev, op) for op in ops if op["seq"] > floor]
        top = max([floor] + [op["seq"] for op in ops])
        seen[dev] = (head.get("name", dev), top, sig)

    applied = _apply(store, new_ops) if new_ops else {}
    with db:
        for dev, (name, top, sig) in seen.items():
            db.execute(
                "INSERT INTO sync_peers(device, name, max_seq, file_sig, last_seen) VALUES(?,?,?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now')) "
                "ON CONFLICT(device) DO UPDATE SET name=excluded.name, max_seq=excluded.max_seq, file_sig=excluded.file_sig, last_seen=excluded.last_seen",
                (dev, name, top, sig),
            )
    out = {"ops": len(new_ops), **applied}
    if errors:
        out["unreadable"] = errors
    return out


def _file_sig(path: Path) -> str:
    st = path.stat()
    return f"{st.st_size}:{st.st_mtime_ns}"


def _content_hash(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def new_device(store: MemoryStore) -> str:
    """Give a copied database its own identity. Its memories are re-logged so they sync as this device's."""
    import secrets

    db = store.db
    dev = "dv_" + secrets.token_hex(6)
    with db:
        db.execute("UPDATE sync_meta SET v=? WHERE k='device_id'", (dev,))
        db.execute("DELETE FROM sync_meta WHERE k IN ('pushed_sig','pushed_file')")
        db.execute("DELETE FROM oplog")
        db.execute("UPDATE sync_meta SET v='0' WHERE k='backfilled'")
        oplog.install(db)
        # Deletions this device hadn't sent yet must still reach the others.
        for r in db.execute("SELECT id, at FROM tombstones WHERE id NOT IN (SELECT id FROM conversations)").fetchall():
            db.execute("UPDATE sync_meta SET v=CAST(v AS INTEGER)+1 WHERE k='seq'")
            db.execute("INSERT INTO oplog VALUES(?, CAST((SELECT v FROM sync_meta WHERE k='seq') AS INTEGER), ?, 'del', ?, ?)",
                       (dev, r["at"], r["id"], json.dumps({"id": r["id"]})))
    return dev


ORDER = {"cv_add": 0, "ep_add": 0, "fa_add": 1, "fa_set": 2, "ex_add": 2, "fb_add": 2, "cf_add": 2, "cd_add": 2,
         "del": 3}


def _apply(store: MemoryStore, ops: list[tuple[str, dict[str, Any]]], log: bool = False) -> dict[str, int]:
    """Apply changes from other devices. log=True for changes from elsewhere (an export file), which this
    device then passes on as its own."""
    from . import maintenance  # local import: maintenance imports store

    db = store.db
    counts = {"added": 0, "updated": 0, "deleted": 0, "ignored": 0}
    scopes: set[str] = set()
    keys: set[tuple[str, str, str]] = set()  # (scope, subject, predicate) of facts that changed
    ops.sort(key=lambda x: (ORDER.get(x[1]["type"], 9), x[1]["at"], x[0], x[1]["seq"]))
    tomb = lambda i: db.execute("SELECT 1 FROM tombstones WHERE id=?", (i,)).fetchone() is not None  # noqa: E731
    db.execute("UPDATE sync_meta SET v=? WHERE k='applying'", ("0" if log else "1",))
    try:
        for dev, op in ops:
            kind, rid, p = op["type"], op["id"], op["p"]
            if kind == "del":
                row = db.execute(
                    "SELECT scope FROM episodes WHERE id=? UNION ALL SELECT scope FROM facts WHERE id=?", (rid, rid)
                ).fetchone()
                if row:
                    scopes.add(row[0])
                    store.forget(ids=[rid], dry_run=False, reason=f"deleted on another device ({dev})",
                                 clean_backups=False)  # once for all of them, below
                    counts["deleted"] += 1
                elif db.execute("DELETE FROM conversations WHERE id=?", (rid,)).rowcount:
                    counts["deleted"] += 1
                db.execute("INSERT OR IGNORE INTO tombstones VALUES(?,?)", (rid, op["at"]))
                continue
            if tomb(rid):
                counts["ignored"] += 1
                continue
            if kind == "ep_add":
                vals = [p.get(c) for c in oplog.EP_COLS]
                if db.execute(f"INSERT OR IGNORE INTO episodes({','.join(oplog.EP_COLS)}) VALUES({','.join('?' * len(vals))})", vals).rowcount:
                    db.execute("INSERT INTO episodes_fts(id, content, sound) VALUES(?1,?2,sounds(?2))", (rid, p["content"]))
                    counts["added"] += 1
            elif kind == "fa_add":
                vals = [p.get(c) for c in oplog.FA_COLS]
                if db.execute(f"INSERT OR IGNORE INTO facts({','.join(oplog.FA_COLS)}) VALUES({','.join('?' * len(vals))})", vals).rowcount:
                    db.execute("INSERT INTO facts_fts(id, text, sound) VALUES(?1,?2,sounds(?2))", (rid, f"{p['subject']} {p['predicate']} {p['value']}"))
                    scopes.add(p["scope"])
                    keys.add((p["scope"], p["subject"], p["predicate"]))
                    counts["added"] += 1
            elif kind in ("cf_add", "cd_add"):
                cols = oplog.CF_COLS if kind == "cf_add" else oplog.CD_COLS
                table = "conflicts" if kind == "cf_add" else "conflict_decisions"
                vals = [p.get(c) for c in cols]
                db.execute(f"INSERT OR IGNORE INTO {table} VALUES({','.join('?' * len(vals))})", vals)
            elif kind == "fb_add":
                vals = [p.get(c) for c in oplog.FB_COLS]
                if db.execute("SELECT 1 FROM facts WHERE id=? UNION ALL SELECT 1 FROM episodes WHERE id=?",
                              (rid, rid)).fetchone():
                    db.execute(f"INSERT OR IGNORE INTO feedback VALUES({','.join('?' * len(vals))})", vals)
            elif kind == "cv_add":
                vals = [p.get(c) for c in oplog.CV_COLS]
                db.execute(f"INSERT OR IGNORE INTO conversations VALUES({','.join('?' * len(vals))})", vals)
            elif kind == "ex_add":
                vals = [p.get(c) for c in oplog.EX_COLS]
                if db.execute("SELECT 1 FROM episodes WHERE id=?", (rid,)).fetchone():
                    db.execute(f"INSERT OR IGNORE INTO extractions VALUES({','.join('?' * len(vals))})", vals)
            elif kind == "fa_set":
                field = p["f"]
                if field not in oplog.FA_FIELDS:
                    counts["ignored"] += 1
                    continue
                row = db.execute("SELECT * FROM facts WHERE id=?", (rid,)).fetchone()
                if not row:
                    counts["ignored"] += 1
                    continue
                clock = db.execute("SELECT at, device FROM field_clock WHERE row_id=? AND field=?", (rid, field)).fetchone()
                if clock and (clock["at"], clock["device"]) >= (op["at"], dev):
                    counts["ignored"] += 1  # a newer change to this field already won
                    continue
                db.execute(f"UPDATE facts SET {field}=? WHERE id=?", (p["v"], rid))
                db.execute("INSERT OR REPLACE INTO field_clock VALUES(?,?,?,?)", (rid, field, op["at"], dev))
                if field in ("subject", "predicate"):
                    new = dict(row)
                    new[field] = p["v"]
                    db.execute("UPDATE facts_fts SET text=?2, sound=sounds(?2) WHERE id=?1",
                               (rid, f"{new['subject']} {new['predicate']} {row['value']}"))
                scopes.add(row["scope"])
                keys.add((row["scope"], row["subject"], row["predicate"]))
                if field == "subject":
                    keys.add((row["scope"], p["v"], row["predicate"]))
                if field == "predicate":
                    keys.add((row["scope"], row["subject"], p["v"]))
                counts["updated"] += 1
        db.commit()
    finally:
        db.execute("UPDATE sync_meta SET v='0' WHERE k='applying'")
        db.commit()

    # Concurrent edits can leave a fact's history inconsistent (two current values, overlapping dates).
    # Every device rebuilds it the same way from start dates, and the fix is logged so it syncs too.
    counts["timelines_fixed"] = maintenance.normalize_timelines(store, keys)
    for sc in scopes:
        db.execute("DELETE FROM summaries WHERE scope=?", (sc,))
    db.commit()
    store._vec_cache.clear()
    store._embed_new()
    if counts["deleted"]:
        from . import backup

        backup.clean(store)
    return counts


def status(store: MemoryStore) -> dict[str, Any]:
    db = store.db
    me = {"device_id": oplog.meta(db, "device_id"), "name": oplog.meta(db, "device_name"), "this_device": True}
    last = db.execute("SELECT v FROM sync_meta WHERE k='last_sync'").fetchone()
    peers = [
        {"device_id": r["device"], "name": r["name"], "last_seen": r["last_seen"]}
        for r in db.execute("SELECT * FROM sync_peers ORDER BY last_seen DESC")
    ]
    return {"last_sync": last[0] if last else None, "devices": [me, *peers]}


def from_env(store: MemoryStore) -> SyncFolder | None:
    d = os.environ.get("KEPTELLO_SYNC_DIR")
    if not d:
        return None
    return SyncFolder(d, _passphrase())


def _passphrase(file: str | None = None) -> str:
    file = file or os.environ.get("KEPTELLO_SYNC_PASSPHRASE_FILE")
    if file:
        return Path(file).expanduser().read_text(encoding="utf-8").strip()
    return os.environ.get("KEPTELLO_SYNC_PASSPHRASE", "")


def main(argv: list[str] | None = None) -> None:
    """keptello-sync [init] --dir FOLDER [--passphrase-file FILE] [--name NAME] [--status]"""
    import argparse
    import getpass

    from . import embed
    from .store import MemoryStore

    ap = argparse.ArgumentParser(prog="keptello-sync", description="Sync memory with your other devices.")
    ap.add_argument("command", nargs="?", choices=["init", "now", "status", "new-device"], default="now")
    ap.add_argument("--dir", default=os.environ.get("KEPTELLO_SYNC_DIR"), help="the shared sync folder")
    ap.add_argument("--passphrase-file", default=os.environ.get("KEPTELLO_SYNC_PASSPHRASE_FILE"))
    ap.add_argument("--name", help="a friendly name for this device")
    ap.add_argument("--db", default=config.db_path())
    a = ap.parse_args(argv)
    try:
        emb = embed.from_env()
    except RuntimeError:
        emb = None
    s = MemoryStore(a.db, embedder=emb)
    if a.name:
        with s.db:
            s.db.execute("UPDATE sync_meta SET v=? WHERE k='device_name'", (a.name,))
    if a.command == "new-device":
        print(json.dumps({"device_id": new_device(s)}))
        return
    if a.command == "status":
        print(json.dumps(status(s), indent=2))
        return
    if not a.dir:
        ap.error("--dir or KEPTELLO_SYNC_DIR is required")
    pw = _passphrase(a.passphrase_file) or getpass.getpass("Sync passphrase: ")
    folder = SyncFolder(a.dir, pw, create=a.command == "init")
    print(json.dumps(sync(s, folder), indent=2))
    s.close()


if __name__ == "__main__":
    main()
