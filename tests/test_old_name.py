"""Keptello was called memlayer. Whatever was set up under that name must keep working."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from keptello import backup, browser, clients, config, dbcrypt, model, sync
from keptello.store import MemoryStore


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for k in ("KEPTELLO_CONFIG", "KEPTELLO_DB", "KEPTELLO_HOME", "CODEX_HOME"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def test_old_memory_stays_where_it_is(home):
    assert config.db_path() == str(home / ".keptello" / "memory.db")
    old = home / ".memlayer"
    old.mkdir()
    assert config.home() == home / ".keptello"  # an empty folder isn't a memory
    MemoryStore(old / "memory.db").close()
    assert config.db_path() == str(old / "memory.db") and browser.home_dir() == old and config.path() == old / "config.json"
    (home / ".keptello").mkdir()
    (home / ".keptello" / "memory.db").touch()
    assert config.home() == home / ".keptello"


def test_old_settings_still_count(home, monkeypatch):
    monkeypatch.delenv("KEPTELLO_SCOPE", raising=False)
    (home / ".memlayer").mkdir()
    (home / ".memlayer" / "config.json").write_text(json.dumps({"MEMLAYER_SCOPE": "work"}))
    assert config.load()["KEPTELLO_SCOPE"] == "work"
    out = subprocess.run([sys.executable, "-c", "import keptello, os; print(os.environ['KEPTELLO_APP'], os.environ['KEPTELLO_SCOPE'])"],
                         env={**os.environ, "MEMLAYER_APP": "old", "MEMLAYER_SCOPE": "old", "KEPTELLO_SCOPE": "new"},
                         cwd=Path(__file__).parent.parent, capture_output=True, text=True).stdout.split()
    assert out == ["old", "new"]


def test_old_key_in_the_keychain_is_found_and_deleted(tmp_path, monkeypatch):
    class Ring:
        d = {}
        get_password = lambda self, s, n: self.d.get((s, n))  # noqa: E731
        set_password = lambda self, s, n, k: self.d.__setitem__((s, n), k)  # noqa: E731
        delete_password = lambda self, s, n: self.d.pop((s, n))  # noqa: E731

    ring, f = Ring(), tmp_path / "memory.db"
    monkeypatch.setattr(dbcrypt, "_keyring", lambda: ring)
    ring.d[("memlayer", str(f.resolve()))] = "old key"
    assert dbcrypt.keychain_get(f) == "old key"
    dbcrypt.keychain_set(f, "new key")
    assert dbcrypt.keychain_get(f) == "new key"
    dbcrypt.keychain_delete(f)
    assert ring.d == {}


def test_old_sync_folder_and_export_open(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    monkeypatch.setattr(sync, "SCRYPT", {**sync.SCRYPT, "n": 2 ** 12})
    with monkeypatch.context() as m:
        m.setattr(sync, "CONFIG", sync.OLD_CONFIG)
        m.setattr(sync, "CHECK_TEXT", sync.OLD_CHECK_TEXT)
        sync.SyncFolder(tmp_path, "a good passphrase", create=True)
    sync.SyncFolder(tmp_path, "a good passphrase", create=True)
    assert [p.name for p in tmp_path.glob("*.json")] == ["memlayer-sync.json"]
    with pytest.raises(sync.SyncError, match="Wrong"):
        sync.SyncFolder(tmp_path, "another passphrase")
    assert backup.is_export({"format": "memlayer-export-v1"}) and backup.is_export({"format": "keptello-export-v1"})


@pytest.mark.parametrize("key", ["cursor", "codex", "vscode"])
def test_an_app_moves_to_the_new_name(home, key):
    c = clients.BY_KEY[key]
    if c.toml:
        clients._toml_entry(c.config_file(), clients.server_entry(c, ["/old/memlayer"]), "memlayer")
    else:
        clients._write(c.config_file(), {c.servers_key: {"memlayer": clients.server_entry(c, ["/old/memlayer"])}})
    assert clients.has_old_name(c)
    assert "was connected as memlayer" in clients.add(c, ["/new/keptello"])
    text = c.config_file().read_text()
    assert "/new/keptello" in text and "memlayer" not in text and not clients.has_old_name(c)
    assert clients.remove(c) and clients.remove(c) is None


def test_the_hindi_model_and_its_vectors_are_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("KEPTELLO_MODEL_DIR", str(tmp_path))
    model._file("memlayer/indic-e5-small", "ready").touch()
    assert model.ready(model.INDIAN)
    model.forget_ready(model.INDIAN)
    assert not model.ready(model.INDIAN)

    from tests.test_meaning import FakeEmbedder

    class E(FakeEmbedder):
        name = "local:memlayer/indic-e5-small"

    s = MemoryStore(tmp_path / "m.db", embedder=E())
    s.remember("I live in Pune")
    s.recall("Pune")
    n = s.db.execute("SELECT count(*) FROM embeddings").fetchone()[0]
    s.close()
    e = E()
    e.name = "local:keptello/indic-e5-small"
    s = MemoryStore(tmp_path / "m.db", embedder=e)
    assert n and s.db.execute("SELECT count(*) FROM embeddings WHERE model=?", (e.name,)).fetchone()[0] == n
    s.close()


def test_every_command_is_lowercase():
    import tomllib

    scripts = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())["project"]["scripts"]
    assert "keptello" in scripts and all(k == k.lower() for k in scripts)
