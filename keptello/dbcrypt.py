"""Encryption at rest for the local memory file, using SQLCipher (AES-256, whole file).

Everything on disk is encrypted: tables, search indexes, vectors and the write-ahead log. Temporary
data (large sorts) is kept in memory so it never reaches disk. Without the key the file is unreadable.

Where the key comes from, in order:
  1. KEPTELLO_DB_KEY_FILE   a file holding the key (64 hex characters, or a passphrase)
  2. KEPTELLO_DB_KEY        the key itself
  3. the OS keychain        macOS Keychain, Windows Credential Manager, Linux Secret Service
                            (keptello-encrypt stores a random key there by default)

The file's own header says whether it is encrypted, so once encrypted, apps need no extra settings
when the key is in the keychain.
"""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
import sys
from pathlib import Path
from typing import Any

from . import config

KEYCHAIN_SERVICE = "keptello"
OLD_KEYCHAIN_SERVICE = "memlayer"  # keys saved before the project was renamed
PLAIN_HEADER = b"SQLite format 3\x00"
_HEX_KEY = re.compile(r"^[0-9a-fA-F]{64}$")


class EncryptionError(RuntimeError):
    pass


def _cipher_module():
    try:
        from sqlcipher3 import dbapi2
    except ImportError as e:
        raise EncryptionError(f"Encryption needs a part that isn't installed. Add it with: {config.INSTALL}") from e
    return dbapi2


def is_encrypted(path: str | Path) -> bool | None:
    """True / False from the file header; None if the file doesn't exist yet or is empty."""
    p = Path(str(path)).expanduser()
    if str(path) == ":memory:" or not p.exists() or p.stat().st_size == 0:
        return None
    with open(p, "rb") as f:
        return f.read(16) != PLAIN_HEADER


def new_key() -> str:
    return secrets.token_hex(32)


def pragma_key(key: str, name: str = "key") -> str:
    """64 hex characters are used as the raw AES key; anything else is a passphrase (PBKDF2)."""
    key = key.strip()
    if _HEX_KEY.match(key):
        return f"PRAGMA {name} = \"x'{key.lower()}'\""
    return f"PRAGMA {name} = '{key.replace(chr(39), chr(39) * 2)}'"


def _attach_key(key: str) -> str:
    key = key.strip()
    return f"x'{key.lower()}'" if _HEX_KEY.match(key) else key


# ---------------------------------------------------------------- keychain


def _keyring():
    try:
        import keyring

        return keyring
    except ImportError:
        return None


def keychain_get(path: str | Path) -> str | None:
    kr = _keyring()
    if not kr:
        return None
    try:
        name = str(Path(str(path)).expanduser().resolve())
        return kr.get_password(KEYCHAIN_SERVICE, name) or kr.get_password(OLD_KEYCHAIN_SERVICE, name)
    except Exception:  # no keychain on this system
        return None


def keychain_set(path: str | Path, key: str) -> None:
    kr = _keyring()
    if not kr:
        raise EncryptionError(f"Saving the key in the OS keychain needs a part that isn't installed. Add it with: {config.INSTALL}")
    try:
        kr.set_password(KEYCHAIN_SERVICE, str(Path(str(path)).expanduser().resolve()), key)
    except Exception as e:
        raise EncryptionError(f"Could not save the key in the OS keychain ({e}). Use --key-file instead.") from e


def keychain_delete(path: str | Path) -> None:
    kr = _keyring()
    if kr:
        for service in (KEYCHAIN_SERVICE, OLD_KEYCHAIN_SERVICE):
            try:
                kr.delete_password(service, str(Path(str(path)).expanduser().resolve()))
            except Exception:
                pass


def resolve_key(path: str | Path) -> str | None:
    f = os.environ.get("KEPTELLO_DB_KEY_FILE")
    if f:
        try:
            return Path(f).expanduser().read_text(encoding="utf-8").strip()
        except OSError as e:
            raise EncryptionError(f"Can't read KEPTELLO_DB_KEY_FILE ({f}): {e.strerror}") from e
    if os.environ.get("KEPTELLO_DB_KEY"):
        return os.environ["KEPTELLO_DB_KEY"].strip()
    if str(path) != ":memory:":
        return keychain_get(path)
    return None


# ---------------------------------------------------------------- open


def connect(path: str, key: str | None | object = "auto"):
    """Open the memory file, encrypted or not, with clear errors when the key is missing or wrong."""
    if key == "auto":
        key = resolve_key(path)
    enc = is_encrypted(path)
    if enc and not key:
        raise EncryptionError(
            f"The memory file {path} is encrypted, but no key was found. Set KEPTELLO_DB_KEY_FILE, "
            "or run this on the computer whose keychain holds the key."
        )
    if key and enc is False:
        raise EncryptionError(
            f"A key is set, but the memory file {path} is not encrypted yet. Run: keptello-encrypt encrypt"
        )
    if not key:
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    mod = _cipher_module()
    conn = mod.connect(path, check_same_thread=False)
    conn.execute(pragma_key(str(key)))
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except mod.DatabaseError as e:
        conn.close()
        raise EncryptionError(f"Wrong key for the memory file {path}.") from e
    conn.execute("PRAGMA temp_store=MEMORY")  # keep temporary data off disk
    conn.row_factory = mod.Row
    return conn


# ---------------------------------------------------------------- convert


def _export(src: Path, src_key: str | None, dst: Path, dst_key: str | None) -> dict[str, int]:
    """Copy every table into a new file with a different key (or none), then check row counts."""
    mod = _cipher_module()
    for p in (dst, Path(f"{dst}-wal"), Path(f"{dst}-shm")):
        p.unlink(missing_ok=True)
    conn = mod.connect(str(src))
    if src_key:
        conn.execute(pragma_key(src_key))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("ATTACH DATABASE ? AS dst KEY ?", (str(dst), _attach_key(dst_key) if dst_key else ""))
    conn.execute("SELECT sqlcipher_export('dst')")
    conn.execute(f"PRAGMA dst.user_version={conn.execute('PRAGMA user_version').fetchone()[0]}")  # not copied by the export
    conn.execute("DETACH DATABASE dst")
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%fts_%'")]
    before = {t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
    conn.close()

    check = mod.connect(str(dst))
    if dst_key:
        check.execute(pragma_key(dst_key))
    after = {t: check.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
    ok = check.execute("PRAGMA integrity_check").fetchone()[0]
    check.execute("PRAGMA journal_mode=WAL")
    check.close()
    if before != after or ok != "ok":
        dst.unlink(missing_ok=True)
        raise EncryptionError(f"Copy check failed ({ok}); nothing was changed.")
    return before


def shred(path: Path) -> None:
    """Overwrite a file with zeros before deleting it. On SSDs and copy-on-write file systems the old
    blocks may survive anyway; full-disk encryption covers that case."""
    if not path.exists():
        return
    size = path.stat().st_size
    with open(path, "r+b") as f:
        chunk = b"\0" * (1 << 20)
        left = size
        while left > 0:
            n = min(left, len(chunk))
            f.write(chunk[:n])
            left -= n
        f.flush()
        os.fsync(f.fileno())
    path.unlink()


def _swap(path: Path, tmp: Path) -> None:
    for p in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
        shred(p)
    os.replace(tmp, path)


def _target_key_file(key_file: str | None) -> str | None:
    """Where a new key goes: --key-file, else the key file your apps already use, else the keychain."""
    if os.environ.get("KEPTELLO_DB_KEY") and not key_file:
        raise EncryptionError("KEPTELLO_DB_KEY is set, so a new key can't be saved where your apps look. "
                              "Unset it, or pass --key-file.")
    return key_file or os.environ.get("KEPTELLO_DB_KEY_FILE")


def _store_key(path: Path, key: str, key_file: str | None) -> str:
    if key_file:
        kf = Path(key_file).expanduser()
        kf.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key + "\n")
        return f"key file {kf} (set KEPTELLO_DB_KEY_FILE={kf} for your apps)"
    keychain_set(path, key)
    if keychain_get(path) != key:
        raise EncryptionError("The OS keychain did not keep the key. Use --key-file instead.")
    return "OS keychain"


def _convert_backups(path: Path, old: str | None, new: str | None) -> dict[str, Any]:
    from . import backup

    out = backup.rekey(path, old, new)
    if new and old is None and out.get("backups_not_converted"):
        out["warning"] = "The backups listed are still NOT encrypted. Delete them, or run the command again."
    return out


def encrypt(path: str | Path, key_file: str | None = None) -> dict[str, Any]:
    p = Path(str(path)).expanduser()
    state = is_encrypted(p)
    if state:
        raise EncryptionError("The memory file is already encrypted. Use rekey to change the key.")
    if state is None:
        raise EncryptionError(f"No memory file at {p} yet. Set the key first and Keptello will create it encrypted.")
    key_file = _target_key_file(key_file)
    key = new_key()
    tmp = p.with_name(p.name + ".encrypting")
    rows = _export(p, None, tmp, key)
    where = _store_key(p, key, key_file)  # saved before the old file goes, so you can't be locked out
    _swap(p, tmp)
    return {"encrypted": str(p), "key_saved_in": where, "rows": sum(rows.values()), **_convert_backups(p, None, key)}


def rekey(path: str | Path, key_file: str | None = None) -> dict[str, Any]:
    p = Path(str(path)).expanduser()
    if not is_encrypted(p):
        raise EncryptionError("The memory file is not encrypted. Use encrypt.")
    old = resolve_key(p)
    if not old:
        raise EncryptionError("No current key found, so the file can't be re-keyed.")
    connect(str(p), old).close()  # fails clearly on a wrong key
    key_file = _target_key_file(key_file)
    key = new_key()
    tmp = p.with_name(p.name + ".rekeying")
    rows = _export(p, old, tmp, key)
    where = _store_key(p, key, key_file)
    _swap(p, tmp)
    return {"rekeyed": str(p), "key_saved_in": where, "rows": sum(rows.values()), **_convert_backups(p, old, key)}


def decrypt(path: str | Path) -> dict[str, Any]:
    p = Path(str(path)).expanduser()
    if not is_encrypted(p):
        raise EncryptionError("The memory file is not encrypted.")
    key = resolve_key(p)
    if not key:
        raise EncryptionError("No key found for the memory file.")
    connect(str(p), key).close()
    tmp = p.with_name(p.name + ".decrypting")
    rows = _export(p, key, tmp, None)
    _swap(p, tmp)
    keychain_delete(p)
    return {"decrypted": str(p), "rows": sum(rows.values()), **_convert_backups(p, key, None),
            "note": "Remove KEPTELLO_DB_KEY_FILE / KEPTELLO_DB_KEY from your app settings if you set them."}


def status(path: str | Path) -> dict[str, Any]:
    p = Path(str(path)).expanduser()
    state = is_encrypted(p)
    out: dict[str, Any] = {"db": str(p), "encrypted": state if state is not None else "no file yet"}
    if state:
        src = ("KEPTELLO_DB_KEY_FILE" if os.environ.get("KEPTELLO_DB_KEY_FILE") else
               "KEPTELLO_DB_KEY" if os.environ.get("KEPTELLO_DB_KEY") else
               "OS keychain" if keychain_get(p) else None)
        out["key_source"] = src or "not found on this computer"
        if src:
            try:
                connect(str(p)).close()
                out["key_works"] = True
            except EncryptionError as e:
                out["key_works"] = False
                out["error"] = str(e)
    return out


def main(argv: list[str] | None = None) -> None:
    """keptello-encrypt {status,encrypt,rekey,decrypt} [--db PATH] [--key-file FILE]"""
    import argparse
    import json

    ap = argparse.ArgumentParser(
        prog="keptello-encrypt",
        description="Encrypt the local memory file. Close your AI apps first so nothing is writing to it.",
    )
    ap.add_argument("command", choices=["status", "encrypt", "rekey", "decrypt"])
    ap.add_argument("--db", default=config.db_path())
    ap.add_argument("--key-file", help="save the new key in this file instead of the OS keychain")
    a = ap.parse_args(argv)
    try:
        fn = {"status": status, "decrypt": decrypt}.get(a.command)
        out = fn(a.db) if fn else {"encrypt": encrypt, "rekey": rekey}[a.command](a.db, a.key_file)
    except EncryptionError as e:
        print(f"keptello-encrypt: {e}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
