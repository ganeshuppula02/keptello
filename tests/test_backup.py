"""Backups: made daily, pruned, cleaned by forget, and restored without losing or resurrecting anything."""

import json
import os
import shutil
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from keptello import backup, dbcrypt, doctor, importers, oplog, runtime, sync
from keptello.inbox import Api
from keptello.store import MemoryStore

KEY = "ab" * 32
F = lambda p, v: [{"subject": "user", "predicate": p, "value": v}]  # noqa: E731


@pytest.fixture(params=["plain", "encrypted"])
def st(tmp_path, request, monkeypatch):
    monkeypatch.delenv("KEPTELLO_BACKUP_DIR", raising=False)
    backup._next_try = 0.0
    if request.param == "encrypted":
        pytest.importorskip("sqlcipher3")
        kf = tmp_path / "key"
        kf.write_text(KEY)
        monkeypatch.setenv("KEPTELLO_DB_KEY_FILE", str(kf))
    s = MemoryStore(tmp_path / "m.db")
    s.remember("I live in Pune", facts=F("lives in", "Pune"))
    yield s
    s.close()


def texts(s):
    return {r[0] for r in s.db.execute("SELECT content FROM episodes")}


def raw(s):
    return b"".join(p.read_bytes() for p in backup.folder(s.path).iterdir())


def test_backup_is_one_private_file_and_restore_can_be_undone(st):
    b = backup.create(st)
    f = backup.folder(st.path)
    assert [p.name for p in f.iterdir()] == [os.path.basename(b["path"])] and b["messages"] == 1
    if os.name == "posix":
        assert os.stat(b["path"]).st_mode & 0o777 == 0o600 and f.stat().st_mode & 0o777 == 0o700
    assert (b"I live in Pune" in raw(st)) is not st.encrypted
    st.remember("I moved to Goa", facts=F("lives in", "Goa"))
    r = backup.restore(st.path, "latest")
    # The store that was open the whole time sees the restored memory at once, and can go on saving.
    assert texts(st) == {"I live in Pune"} and st.recall("where do I live")["facts"][0]["text"] == "user lives in Pune"
    st.remember("I like tea")
    assert "I like tea" in texts(st)
    backup.restore(st.path, r["undo_with"])
    assert texts(st) == {"I live in Pune", "I moved to Goa"}
    assert st.recall("where do I live")["facts"][0]["text"] == "user lives in Goa"
    assert not [p for p in os.listdir(os.path.dirname(st.path)) if "restoring" in p]


def test_forget_reaches_backups_and_restore_never_brings_it_back(st):
    e = st.remember("My locker code word is Zorbitis", facts=F("locker word", "Zorbitis"))["episode_id"]
    st.recall("Zorbitis")
    b = backup.create(st)
    aside = str(st.path) + ".elsewhere"  # a copy Keptello doesn't manage
    shutil.copyfile(b["path"], aside)
    out = st.forget(ids=[e], dry_run=False)
    assert out["backups_cleaned"] == 1 and "still_in_these_backups" not in out
    assert b"Zorbitis" not in raw(st)
    old = MemoryStore(b["path"], backups=False, key=st.key)
    assert not old.verify_deleted("Zorbitis")["found_anywhere"] and texts(old) == {"I live in Pune"}
    old.close()
    r = backup.restore(st.path, aside)
    assert r["left_out_because_deleted"] == 2
    assert not st.verify_deleted("Zorbitis")["found_anywhere"] and texts(st) == {"I live in Pune"}


def test_a_backup_that_cant_be_cleaned_is_named(st, tmp_path):
    b = backup.create(st)
    with open(b["path"], "r+b") as f:
        f.write(b"\1" * 8192)
    e = st.remember("something else")["episode_id"]
    assert os.path.basename(b["path"]) in st.forget(ids=[e], dry_run=False)["still_in_these_backups"][0]
    assert "error" in backup.details(st.path)[0]


def test_disconnected_backup_drive(st, tmp_path, monkeypatch):
    drive = tmp_path / "usb"
    drive.mkdir()
    monkeypatch.setenv("KEPTELLO_BACKUP_DIR", str(drive / "keptello"))
    e = st.remember("Zorbitis")["episode_id"]
    assert "error" not in backup.daily(st)
    drive.rename(tmp_path / "unplugged")
    assert "not reachable" in st.forget(ids=[e], dry_run=False)["still_in_these_backups"][0]
    with pytest.raises(backup.BackupError, match="drive connected"):
        backup.create(st)
    assert not drive.exists()  # no stand-in folder where the drive should be
    (tmp_path / "unplugged").rename(drive)
    assert backup.clean(st)["cleaned"] == 1 and b"Zorbitis" not in raw(st)


def test_daily_once_a_day_and_not_when_empty(st, tmp_path):
    assert backup.daily(st)["kind"] == "daily"
    backup._next_try = 0.0
    assert backup.daily(st) is None
    empty = MemoryStore(tmp_path / "empty.db", key=None)
    assert not backup.due(empty)
    empty.close()


def test_tick_backs_up(tmp_path, monkeypatch):
    s = MemoryStore(tmp_path / "t.db", key=None)
    s.remember("hello")
    backup._next_try = 0.0
    monkeypatch.setattr(runtime, "_store", s)
    runtime.tick()
    assert [b["kind"] for b in backup.files(s.path)] == ["daily"]
    monkeypatch.setattr(runtime, "_store", None)
    s.close()


def test_prune_keeps_days_then_weeks(tmp_path):
    db = tmp_path / "m.db"
    f = tmp_path / "backups"
    f.mkdir()
    now = datetime.now(timezone.utc)
    names = {}
    for d in range(60):
        for h in (0, 1):
            t = now - timedelta(days=400 + d, hours=h)  # long unused: age alone must not delete them
            names[t] = f / f"m-{t:{backup.STAMP}}-daily.db"
            names[t].write_text("x")
    for i in range(7):
        (f / f"m-{now - timedelta(days=i):{backup.STAMP}}-manual.db").write_text("x")
    (f / f"m-{now - timedelta(days=31):{backup.STAMP}}-before-restore.db").write_text("x")
    (f / f"m2-{now:{backup.STAMP}}-daily.db").write_text("x")  # another memory file's
    (f / "my notes.txt").write_text("x")
    backup.prune(db)
    left = backup.files(db)
    daily = [b["at"].date() for b in left if b["kind"] == "daily"]
    assert len(daily) == len(set(daily)) == backup.KEEP_DAYS + backup.KEEP_WEEKS
    assert (daily[0] - daily[-1]).days >= 21
    assert [b["kind"] for b in left].count("manual") == backup.KEEP_MANUAL
    assert "before-restore" not in [b["kind"] for b in left]
    assert (f / "my notes.txt").exists() and len(list(f.glob("m2-*"))) == 1


def test_damaged_memory_file(st):
    backup.create(st)
    st.close()
    for ext in ("-wal", "-shm"):
        if os.path.exists(st.path + ext):
            os.remove(st.path + ext)
    with open(st.path, "r+b") as f:
        f.write(os.urandom(20000))
    before = open(st.path, "rb").read()
    r = backup.restore(st.path, "latest")
    assert open(r["damaged_file_kept_as"], "rb").read() == before
    again = MemoryStore(st.path)
    assert texts(again) == {"I live in Pune"} and again.encrypted == st.encrypted
    again.close()


def test_lost_memory_file_and_doctor(st, monkeypatch):
    backup.create(st)
    st.close()
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(st.path + ext):
            os.remove(st.path + ext)
    monkeypatch.setenv("KEPTELLO_DB", st.path)
    c = doctor._backup_check()
    assert c.ok is False and "empty" in c.detail and c.fix.startswith("keptello restore")
    backup.restore(st.path, "latest")
    assert doctor._backup_check().ok


def test_failed_restore_changes_nothing(st, tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 500)
    for which in (bad, tmp_path / "missing.db", st.path):
        with pytest.raises(backup.BackupError):
            backup.restore(st.path, which)
    assert texts(st) == {"I live in Pune"} and backup.files(st.path) == []


def test_restore_gives_up_when_the_file_stays_busy(st, monkeypatch):
    backup.create(st)
    monkeypatch.setattr(backup, "_give_up_after", lambda s, real=backup._give_up_after: real(0.3))
    other = dbcrypt.connect(st.path)
    other.execute("BEGIN IMMEDIATE")
    with pytest.raises(backup.BackupError, match="not changed"):
        backup.restore(st.path, "latest")
    other.rollback()
    other.close()
    assert texts(st) == {"I live in Pune"}


def test_encryption_changes_convert_backups(tmp_path):
    pytest.importorskip("sqlcipher3")
    s = MemoryStore(tmp_path / "m.db", key=None)
    s.remember("I live in Pune")
    backup.create(s)
    s.close()
    kf = str(tmp_path / "k")
    out = dbcrypt.encrypt(s.path, kf)
    assert out["backups_converted"] == 1 and b"Pune" not in raw(s)
    os.environ["KEPTELLO_DB_KEY_FILE"] = kf
    assert dbcrypt.rekey(s.path)["backups_converted"] == 1
    assert "error" not in backup.details(s.path)[0]
    s = MemoryStore(s.path)  # the version survives encryption, so this isn't taken for an old file
    assert [b["kind"] for b in backup.files(s.path)] == ["manual"]
    s.close()
    assert dbcrypt.decrypt(s.path)["backups_converted"] == 1
    del os.environ["KEPTELLO_DB_KEY_FILE"]
    assert backup.details(s.path)[0]["messages"] == 1


def test_backup_before_upgrade(tmp_path):
    s = MemoryStore(tmp_path / "m.db", key=None)
    s.remember("old times")
    s.db.execute("PRAGMA user_version=0")
    s.close()
    MemoryStore(tmp_path / "m.db", key=None).close()
    MemoryStore(tmp_path / "m.db", key=None).close()
    assert [b["kind"] for b in backup.files(s.path)] == ["before-upgrade"]


def test_restore_with_sync(tmp_path, monkeypatch):
    folder = sync.SyncFolder(tmp_path / "share", "pass", create=True)
    a, b = MemoryStore(tmp_path / "a.db", key=None), MemoryStore(tmp_path / "b.db", key=None)
    both = lambda: [sync.sync(x, folder) for x in (a, b, a, b)]  # noqa: E731
    a.remember("one")
    gone = a.remember("Zorbitis")["episode_id"]
    both()
    name = backup.create(a)["path"]
    backup.create(b)
    a.remember("two")
    both()
    a.forget(ids=[gone], dry_run=False)  # not sent yet when the restore happens
    old_id = oplog.meta(a.db, "device_id")
    backup.restore(a.path, name)
    assert oplog.meta(a.db, "device_id") != old_id and texts(a) == {"one"}
    a.remember("three")  # must reach the other device, though the backup's change counter was behind
    both()
    assert texts(a) == texts(b) == {"one", "two", "three"}
    assert b"Zorbitis" not in b"".join(p.read_bytes() for p in (tmp_path / "backups").iterdir())
    a.close(), b.close()


def test_export_can_be_imported(tmp_path, monkeypatch, capsys):
    a, b = MemoryStore(tmp_path / "a.db", key=None), MemoryStore(tmp_path / "b.db", key=None)
    a.remember("I live in Pune", facts=F("lives in", "Pune"), occurred_at="2024-01-01", conversation_id="x:1",
               conversation_title="Homes")
    gone = a.remember("private thing")["episode_id"]
    a.remember("I live in Goa", facts=F("lives in", "Goa"), occurred_at="2025-01-01")
    b.remember("I like tea")
    a.export(tmp_path / "e.json")
    b.db.execute("INSERT INTO tombstones VALUES(?, '2025-01-01')", (gone,))
    b.db.commit()
    b.close()
    monkeypatch.setenv("KEPTELLO_DB", b.path)
    importers.main([str(tmp_path / "e.json")])
    importers.main([str(tmp_path / "e.json")])  # twice adds nothing
    assert "Added 2 messages" in (o := capsys.readouterr().out) and "Added 0 messages" in o
    b = MemoryStore(b.path, key=None)
    assert texts(b) == {"I like tea", "I live in Pune", "I live in Goa"}
    assert b.recall("where do I live")["facts"][0]["text"] == "user lives in Goa"
    assert b.recall("where do I live", as_of="2024-06-01")["facts"][0]["text"] == "user lives in Pune"
    assert b.db.execute("SELECT count(*) FROM oplog WHERE type='ep_add'").fetchone()[0] == 3  # so they sync onwards
    assert "before-import" in [x["kind"] for x in backup.files(b.path)]
    a.close(), b.close()


def test_inbox_restores_only_listed_backups(st, tmp_path):
    api = Api(st)
    name = os.path.basename(api.backup({})["path"])
    st.remember("later")
    for bad in ("../m.db", str(tmp_path / "m.db"), "latest", ""):
        with pytest.raises(ValueError):
            api.restore({"name": bad})
    api.restore({"name": name})
    assert texts(st) == {"I live in Pune"} and len(api.backups({})["backups"]) == 2


def test_command_line(st, monkeypatch, capsys):
    monkeypatch.setenv("KEPTELLO_DB", st.path)
    backup.main([])
    st.remember("later")
    monkeypatch.setattr("builtins.input", lambda _: "")
    backup.restore_main([])
    assert "Nothing changed" in capsys.readouterr().out and "later" in texts(st)
    answers = iter(["1", "y"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    backup.restore_main([])
    assert "later" not in texts(st)


class Axis:
    name, min_similarity = "fake:axis", 0.9

    def embed(self, texts, kind):
        return np.array([[1.0, 0.0] if kind == "query" or "match" in t else [0.0, 1.0] for t in texts], np.float32)


def test_one_app_finds_by_meaning_what_another_just_saved(tmp_path):
    a, b = (MemoryStore(tmp_path / "m.db", embedder=Axis(), key=None) for _ in range(2))
    a.remember("unrelated")
    assert a.recall("zebra")["evidence"] == []
    b.remember("a match")
    b.recall("zebra")
    assert [e["excerpt"] for e in a.recall("zebra")["evidence"]] == ["a match"]
    a.close(), b.close()
