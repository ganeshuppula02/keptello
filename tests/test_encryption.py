"""Encryption at rest with SQLCipher."""

import json
import os
import sys

import anyio
import pytest

pytest.importorskip("sqlcipher3")
keyring = pytest.importorskip("keyring")
from keyring.backend import KeyringBackend  # noqa: E402

from memlayer import dbcrypt, maintenance, sync  # noqa: E402
from memlayer.store import MemoryStore  # noqa: E402

SECRET = "Zorbanek"


def fact(subject, predicate, value, **kw):
    return {"subject": subject, "predicate": predicate, "value": value, **kw}


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        self.data = {}

    def get_password(self, service, user):
        return self.data.get((service, user))

    def set_password(self, service, user, pw):
        self.data[(service, user)] = pw

    def delete_password(self, service, user):
        self.data.pop((service, user), None)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("MEMLAYER_DB_KEY", "MEMLAYER_DB_KEY_FILE"):
        monkeypatch.delenv(k, raising=False)
    kr = MemoryKeyring()
    old = keyring.get_keyring()
    keyring.set_keyring(kr)
    yield kr
    keyring.set_keyring(old)


def raw_bytes(db):
    return b"".join(open(p, "rb").read() for p in (db, f"{db}-wal", f"{db}-shm") if os.path.exists(p))


def fill(st):
    st.remember(f"My therapist is Dr {SECRET}", facts=[fact("user", "therapist", f"Dr {SECRET}")])
    st.remember("I drive a Tesla", facts=[fact("user", "owns", "Tesla")])
    st.recall("therapist")


def test_new_file_with_key_is_encrypted_on_disk(tmp_path):
    db = tmp_path / "m.db"
    st = MemoryStore(db, key=dbcrypt.new_key())
    fill(st)
    assert st.encrypted and st.stats()["encrypted_at_rest"]
    assert st.recall(SECRET)["facts"][0]["text"] == f"user therapist Dr {SECRET}"  # search works
    data = raw_bytes(db)
    st.close()
    assert SECRET.encode() not in data and b"Tesla" not in data
    assert not data.startswith(dbcrypt.PLAIN_HEADER) and dbcrypt.is_encrypted(db)


def test_plain_file_contains_text_for_comparison(tmp_path):
    db = tmp_path / "m.db"
    st = MemoryStore(db, key=None)
    fill(st)
    st.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    st.close()
    assert SECRET.encode() in raw_bytes(db) and dbcrypt.is_encrypted(db) is False


def test_wrong_or_missing_key_gives_clear_error(tmp_path):
    db = tmp_path / "m.db"
    MemoryStore(db, key=dbcrypt.new_key()).close()
    with pytest.raises(dbcrypt.EncryptionError, match="Wrong key"):
        MemoryStore(db, key=dbcrypt.new_key())
    with pytest.raises(dbcrypt.EncryptionError, match="no key was found"):
        MemoryStore(db)  # auto: nothing in env or keychain


def test_key_set_but_file_plain(tmp_path, monkeypatch):
    db = tmp_path / "m.db"
    MemoryStore(db, key=None).close()
    monkeypatch.setenv("MEMLAYER_DB_KEY", dbcrypt.new_key())
    with pytest.raises(dbcrypt.EncryptionError, match="memlayer-encrypt encrypt"):
        MemoryStore(db)


def test_passphrase_keys_work(tmp_path):
    db = tmp_path / "m.db"
    st = MemoryStore(db, key="my long passphrase with ' quote")
    fill(st)
    st.close()
    assert MemoryStore(db, key="my long passphrase with ' quote").stats()["facts_active"] == 2


def test_encrypt_existing_file_into_keychain(tmp_path, clean_env):
    db = tmp_path / "m.db"
    st = MemoryStore(db, key=None)
    fill(st)
    maintenance.run(st)
    before = st.stats()
    st.close()

    out = dbcrypt.encrypt(db)
    assert out["key_saved_in"] == "OS keychain"
    assert SECRET.encode() not in raw_bytes(db)
    assert not list(tmp_path.glob("*.encrypting*"))

    st = MemoryStore(db)  # finds the key in the keychain by itself
    after = st.stats()
    for k in ("episodes", "facts_active", "facts_history", "awaiting_review"):
        assert before[k] == after[k], k
    assert st.recall("Tesla")["facts"][0]["text"] == "user owns Tesla"
    assert maintenance.profile(st, "personal")["current_facts"] == 2
    assert st.db.execute("SELECT count(*) FROM oplog").fetchone()[0] > 0  # sync log kept
    st.close()


def test_encrypt_into_key_file_then_rekey_then_decrypt(tmp_path, monkeypatch):
    db = tmp_path / "m.db"
    kf = tmp_path / "keys" / "db.key"
    st = MemoryStore(db, key=None)
    fill(st)
    st.close()

    dbcrypt.encrypt(db, key_file=str(kf))
    assert oct(kf.stat().st_mode & 0o777) == "0o600"
    monkeypatch.setenv("MEMLAYER_DB_KEY_FILE", str(kf))
    old_key = kf.read_text().strip()
    assert MemoryStore(db).encrypted

    dbcrypt.rekey(db)  # goes to the same key file the apps use
    new = kf.read_text().strip()
    assert new != old_key
    with pytest.raises(dbcrypt.EncryptionError, match="Wrong key"):
        MemoryStore(db, key=old_key)
    assert MemoryStore(db).stats()["facts_active"] == 2

    dbcrypt.decrypt(db)
    monkeypatch.delenv("MEMLAYER_DB_KEY_FILE")
    st = MemoryStore(db)
    assert not st.encrypted and st.recall("therapist")["facts"]
    st.close()


def test_encrypt_refuses_twice_and_missing_file(tmp_path):
    db = tmp_path / "m.db"
    with pytest.raises(dbcrypt.EncryptionError, match="No memory file"):
        dbcrypt.encrypt(db)
    MemoryStore(db, key=None).close()
    dbcrypt.encrypt(db)
    with pytest.raises(dbcrypt.EncryptionError, match="already encrypted"):
        dbcrypt.encrypt(db)


def test_status(tmp_path):
    db = tmp_path / "m.db"
    assert dbcrypt.status(db)["encrypted"] == "no file yet"
    MemoryStore(db, key=None).close()
    assert dbcrypt.status(db)["encrypted"] is False
    dbcrypt.encrypt(db)
    s = dbcrypt.status(db)
    assert s["encrypted"] is True and s["key_source"] == "OS keychain" and s["key_works"]


def test_forget_and_sync_work_encrypted(tmp_path):
    share = tmp_path / "share"
    sync.SyncFolder(share, "pw", create=True)
    a = MemoryStore(tmp_path / "a.db", key=dbcrypt.new_key())
    b = MemoryStore(tmp_path / "b.db", key=dbcrypt.new_key())
    fill(a)
    sync.sync(a, sync.SyncFolder(share, "pw"))
    sync.sync(b, sync.SyncFolder(share, "pw"))
    assert b.recall("Tesla")["facts"]
    b.forget(query=SECRET, dry_run=False)
    assert not b.verify_deleted(SECRET)["found_anywhere"]
    a.close(), b.close()


def test_cli(tmp_path, capsys):
    db = tmp_path / "m.db"
    MemoryStore(db, key=None).close()
    dbcrypt.main(["encrypt", "--db", str(db)])
    assert json.loads(capsys.readouterr().out)["key_saved_in"] == "OS keychain"
    with pytest.raises(SystemExit):
        dbcrypt.main(["encrypt", "--db", str(db)])
    assert "already encrypted" in capsys.readouterr().err


def test_server_opens_encrypted_file_with_key_file(tmp_path):
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from tests.test_mcp_e2e import _data

    db, kf = tmp_path / "m.db", tmp_path / "k"
    kf.write_text(dbcrypt.new_key())
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "memlayer.server"],
        env={**os.environ, "MEMLAYER_DB": str(db), "MEMLAYER_DB_KEY_FILE": str(kf), "MEMLAYER_EMBEDDER": "none", "MEMLAYER_TOOLS": "all"},
    )

    async def run():
        async with Client(params) as c:
            await c.call_tool("remember", {"content": f"Dr {SECRET} on Tuesdays",
                                           "facts": [{"subject": "user", "predicate": "therapist", "value": SECRET}]})
            got = _data(await c.call_tool("recall", {"query": "therapist"}))
            assert got["facts"][0]["text"] == f"user therapist {SECRET}"
            exp = _data(await c.call_tool("export_memory", {"path": str(tmp_path / "e.json")}))
            assert "NOT encrypted" in exp["warning"]

    anyio.run(run)
    assert dbcrypt.is_encrypted(db) and SECRET.encode() not in raw_bytes(db)
