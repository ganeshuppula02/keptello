"""Several devices sharing one sync folder, each with its own database."""

import json
import os
import time

import pytest

from memlayer import maintenance, sync
from memlayer.store import MemoryStore

PW = "correct horse battery staple"


def fact(subject, predicate, value, **kw):
    return {"subject": subject, "predicate": predicate, "value": value, **kw}


@pytest.fixture
def env(tmp_path):
    folder_dir = tmp_path / "Dropbox" / "memlayer"
    sync.SyncFolder(folder_dir, PW, create=True)
    stores = {}

    def device(name):
        if name not in stores:
            st = MemoryStore(tmp_path / f"{name}.db")
            st.db.execute("UPDATE sync_meta SET v=? WHERE k='device_name'", (name,))
            st.db.commit()
            stores[name] = st
        return stores[name]

    def run(*names):
        for n in names:
            sync.sync(device(n), sync.SyncFolder(folder_dir, PW))

    yield device, run, folder_dir
    for st in stores.values():
        st.close()


def texts(st, q, **kw):
    return sorted(f["text"] for f in st.recall(q, **kw)["facts"])


def test_memory_reaches_other_device_with_source(env):
    dev, run, _ = env
    dev("laptop").remember("For acme we use pnpm", scope="acme", source_app="cursor",
                           facts=[fact("project acme", "package manager", "pnpm")])
    run("laptop", "desktop")
    r = dev("desktop").recall("acme package manager")
    assert r["facts"][0]["text"] == "project acme package manager pnpm"
    assert r["facts"][0]["source"]["app"] == "cursor"
    assert r["evidence"][0]["excerpt"] == "For acme we use pnpm"


def test_folder_holds_only_ciphertext(env):
    dev, run, folder = env
    dev("laptop").remember("My bank is Zorbank and my doctor is Dr Quill", facts=[fact("user", "bank", "Zorbank")])
    run("laptop")
    raw = b"".join(p.read_bytes() for p in folder.rglob("*") if p.is_file())
    assert b"Zorbank" not in raw and b"Quill" not in raw and b"laptop" not in raw


def test_wrong_passphrase_is_rejected(env):
    _, _, folder = env
    with pytest.raises(sync.SyncError, match="Wrong sync passphrase"):
        sync.SyncFolder(folder, "not it")


def test_changes_flow_both_ways_and_applied_changes_are_not_echoed(env):
    dev, run, _ = env
    fid = dev("laptop").remember("my editor is vim", facts=[fact("user", "editor", "vim")])["facts"][0]["fact_id"]
    run("laptop", "desktop")
    dev("desktop").correct(fid, "neovim")
    run("desktop", "laptop")
    assert texts(dev("laptop"), "editor") == ["user editor neovim"]
    # The laptop only logs its own changes; the desktop's correction is not logged again.
    laptop_ops = dev("laptop").db.execute("SELECT type FROM oplog").fetchall()
    assert [r[0] for r in laptop_ops] == ["ep_add", "fa_add"]


def test_concurrent_exclusive_values_converge_to_newest(env):
    dev, run, _ = env
    dev("laptop").remember("I live in Pune", facts=[fact("user", "lives in", "Pune")], occurred_at="2024-01-01")
    run("laptop", "desktop")
    # Both devices record a move while offline from each other.
    dev("laptop").remember("Moved to Goa", facts=[fact("user", "lives in", "Goa")], occurred_at="2026-03-01")
    dev("desktop").remember("Moved to Delhi", facts=[fact("user", "lives in", "Delhi")], occurred_at="2026-05-01")
    run("laptop", "desktop", "laptop", "desktop")
    for name in ("laptop", "desktop"):
        assert texts(dev(name), "where does user live") == ["user lives in Delhi"], name
        assert texts(dev(name), "where does user live", as_of="2026-04-01") == ["user lives in Goa"], name


def test_same_field_last_writer_wins(env):
    dev, run, _ = env
    fid = dev("laptop").remember("I own a cat", facts=[fact("user", "pet", "cat")])["facts"][0]["fact_id"]
    run("laptop", "desktop")
    dev("laptop").correct(fid, None, note="laptop retracted")
    time.sleep(0.01)
    dev("desktop").db.execute("UPDATE facts SET note='desktop note' WHERE id=?", (fid,))
    dev("desktop").db.commit()
    run("laptop", "desktop", "laptop")
    for name in ("laptop", "desktop"):
        row = dev(name).db.execute("SELECT status, note FROM facts WHERE id=?", (fid,)).fetchone()
        assert tuple(row) == ("retracted", "desktop note"), name  # different fields both survive


def test_forget_propagates_and_scrubs_every_log(env):
    dev, run, folder = env
    dev("laptop").remember("My therapist is Dr Zorbanek", facts=[fact("user", "therapist", "Dr Zorbanek")])
    run("laptop", "desktop", "phone")
    assert texts(dev("phone"), "therapist")
    dev("phone").forget(query="Zorbanek", dry_run=False)
    run("phone", "laptop", "desktop")
    for name in ("laptop", "desktop", "phone"):
        assert not dev(name).verify_deleted("Zorbanek")["found_anywhere"], name
        assert dev(name).db.execute("SELECT count(*) FROM oplog WHERE payload LIKE '%Zorbanek%'").fetchone()[0] == 0
    # Decrypt every device file in the folder: the content is gone from all of them.
    f = sync.SyncFolder(folder, PW)
    for path in (folder / "devices").glob("*.log"):
        _, ops = f.read_device(path)
        assert "Zorbanek" not in json.dumps(ops), path.name


def test_deleted_memory_cannot_come_back_from_a_stale_log(env):
    dev, run, folder = env
    dev("laptop").remember("secret plan alpha", facts=[fact("user", "plan", "alpha")])
    run("laptop", "desktop")
    fid = dev("desktop").db.execute("SELECT id FROM facts").fetchone()[0]
    dev("desktop").correct(fid, None)  # desktop changes the fact; its log now references it
    dev("laptop").forget(query="alpha", dry_run=False)
    run("laptop")
    # Force the laptop to re-read the desktop's log, which still holds a change to the deleted fact.
    run("desktop")
    dev("laptop").db.execute("UPDATE sync_peers SET max_seq=0, file_sig=NULL")
    dev("laptop").db.commit()
    run("laptop", "desktop")
    for name in ("laptop", "desktop"):
        assert dev(name).db.execute("SELECT count(*) FROM facts").fetchone()[0] == 0, name


def test_memories_from_before_sync_are_included(env, tmp_path):
    dev, run, _ = env
    # A database created before the change log existed: simulate by clearing its log.
    old = dev("oldbox")
    old.remember("I prefer tabs", facts=[fact("user", "indentation", "tabs")])
    old.db.execute("DELETE FROM oplog")
    old.db.execute("UPDATE sync_meta SET v='0' WHERE k='backfilled'")
    old.db.commit()
    from memlayer import oplog

    oplog.install(old.db)
    old.db.commit()
    run("oldbox", "desktop")
    assert texts(dev("desktop"), "indentation") == ["user indentation tabs"]


def test_cleanup_on_two_devices_converges(env):
    dev, run, _ = env
    dev("laptop").remember("I like Go", facts=[fact("user", "likes", "Go", exclusive=False)], occurred_at="2026-01-01")
    dev("laptop").remember("I like the Go!", facts=[fact("user", "likes", "the Go!", exclusive=False)], occurred_at="2026-02-01")
    run("laptop", "desktop")
    maintenance.run(dev("laptop"))
    maintenance.run(dev("desktop"))
    run("laptop", "desktop", "laptop")
    states = [
        sorted(tuple(r) for r in dev(n).db.execute("SELECT id, status, superseded_by FROM facts"))
        for n in ("laptop", "desktop")
    ]
    assert states[0] == states[1]
    assert texts(dev("desktop"), "what does user like") == ["user likes Go"]


def test_unreadable_peer_file_is_skipped_not_fatal(env):
    dev, run, folder = env
    dev("laptop").remember("hello there", facts=[fact("user", "greeting", "hello")])
    run("laptop")
    (folder / "devices" / "dv_bogus.log").write_text("not encrypted\n")
    r = sync.sync(dev("desktop"), sync.SyncFolder(folder, PW))
    assert r["pulled"]["unreadable"] == ["dv_bogus.log: Error"] or r["pulled"]["unreadable"][0].startswith("dv_bogus.log")
    assert texts(dev("desktop"), "greeting") == ["user greeting hello"]


def test_status_lists_devices(env):
    dev, run, _ = env
    dev("laptop").remember("x y z")
    run("laptop", "desktop")
    names = [d["name"] for d in sync.status(dev("desktop"))["devices"]]
    assert names == ["desktop", "laptop"]


def test_cli_init_and_sync(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("MEMLAYER_EMBEDDER", "none")
    pw = tmp_path / "pw.txt"
    pw.write_text(PW)
    d = tmp_path / "share"
    sync.main(["init", "--dir", str(d), "--passphrase-file", str(pw), "--db", str(tmp_path / "a.db"), "--name", "a"])
    out = json.loads(capsys.readouterr().out)
    assert out["pushed"]["written"] and (d / "memlayer-sync.json").exists()
    assert os.listdir(d / "devices")


def test_copied_database_gets_its_own_identity_automatically(env, tmp_path):
    import shutil

    dev, run, folder = env
    dev("laptop").remember("I like jazz", facts=[fact("user", "likes", "jazz", exclusive=False)])
    run("laptop")
    dev("laptop").db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    shutil.copy(tmp_path / "laptop.db", tmp_path / "clone.db")
    clone = MemoryStore(tmp_path / "clone.db")
    clone.remember("clone note", facts=[fact("user", "likes", "blues", exclusive=False)])
    sync.sync(clone, sync.SyncFolder(folder, PW))  # the copy writes the shared device file first
    old = dev("laptop").db.execute("SELECT v FROM sync_meta WHERE k='device_id'").fetchone()[0]
    dev("laptop").remember("laptop note", facts=[fact("user", "likes", "soul", exclusive=False)])
    r = sync.sync(dev("laptop"), sync.SyncFolder(folder, PW))
    assert r["pushed"]["new_device_id"]["from"] == old
    sync.sync(clone, sync.SyncFolder(folder, PW))
    run("laptop", "desktop")
    for st in (dev("desktop"), dev("laptop"), clone):
        assert texts(st, "what music does user like") == ["user likes blues", "user likes jazz", "user likes soul"]
    clone.close()
