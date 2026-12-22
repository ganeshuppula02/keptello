"""Change log for sync. SQLite triggers record every change this device makes, whichever code path
makes it (remember, correct, forget, cleanup), so nothing can be missed.

Only this device's own changes are logged. Changes applied from other devices are not logged again:
the sync code sets sync_meta.applying=1 while it applies them.
"""

from __future__ import annotations

import secrets
import socket
import sqlite3

EP_COLS = ["id", "created_at", "occurred_at", "source_app", "role", "origin", "scope", "content", "redactions", "flagged",
           "needs_extraction", "conversation_id", "turn", "external_id"]
EX_COLS = ["episode_id", "at", "extractor", "facts"]
CV_COLS = ["id", "app", "title", "created_at"]
CF_COLS = ["id", "kind", "fact_a", "fact_b", "reason", "app", "created_at"]
CD_COLS = ["pair_key", "decision", "at"]
FB_COLS = ["id", "at", "memory_id", "verdict", "source", "app", "recall_id", "note", "query_terms"]
FA_COLS = [
    "id", "subject", "predicate", "value", "exclusive", "scope", "origin", "status", "valid_from", "valid_to",
    "recorded_at", "confirmations", "supersedes", "superseded_by", "source_episode_id", "note",
]
# Fact fields that can change after a fact is created, synced field by field (last writer wins).
# Local-only: use_count, last_used, salience (usage differs per device).
FA_FIELDS = ["subject", "predicate", "status", "valid_to", "confirmations", "supersedes", "superseded_by", "note"]

NOW = "strftime('%Y-%m-%dT%H:%M:%fZ','now')"
META = "(SELECT v FROM sync_meta WHERE k='{}')"
LOCAL = f"{META.format('applying')}='0'"

TABLES = """
CREATE TABLE IF NOT EXISTS sync_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS oplog(
  device TEXT NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL,
  type TEXT NOT NULL,            -- ep_add | fa_add | fa_set | del
  row_id TEXT NOT NULL, payload TEXT NOT NULL,
  PRIMARY KEY(device, seq)
);
CREATE INDEX IF NOT EXISTS oplog_row ON oplog(row_id);
CREATE TABLE IF NOT EXISTS field_clock(
  row_id TEXT NOT NULL, field TEXT NOT NULL, at TEXT NOT NULL, device TEXT NOT NULL,
  PRIMARY KEY(row_id, field)
);
CREATE TABLE IF NOT EXISTS tombstones(id TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync_peers(
  device TEXT PRIMARY KEY, name TEXT, max_seq INTEGER NOT NULL DEFAULT 0,
  file_sig TEXT, last_seen TEXT
);
"""


def _emit(type_: str, row: str, payload: str) -> str:
    """SQL that logs one op, only for changes made on this device."""
    return (
        f"UPDATE sync_meta SET v=CAST(v AS INTEGER)+1 WHERE k='seq' AND {LOCAL};\n"
        f"  INSERT INTO oplog SELECT {META.format('device_id')}, CAST({META.format('seq')} AS INTEGER), {NOW}, "
        f"'{type_}', {row}, {payload} WHERE {LOCAL};"
    )


def _obj(cols: list[str], prefix: str) -> str:
    return "json_object(" + ", ".join(f"'{c}', {prefix}.{c}" for c in cols) + ")"


def _triggers() -> list[str]:
    t = [
        f"""CREATE TRIGGER IF NOT EXISTS sync_ep_add AFTER INSERT ON episodes BEGIN
  {_emit('ep_add', 'NEW.id', _obj(EP_COLS, 'NEW'))}
END""",
        f"""CREATE TRIGGER IF NOT EXISTS sync_fa_add AFTER INSERT ON facts BEGIN
  {_emit('fa_add', 'NEW.id', _obj(FA_COLS, 'NEW'))}
END""",
        # "facts were extracted from this message", so other devices don't extract it again.
        # Logged under the message's id, so forgetting the message scrubs this too.
        f"""CREATE TRIGGER IF NOT EXISTS sync_cv_add AFTER INSERT ON conversations BEGIN
  {_emit('cv_add', 'NEW.id', _obj(CV_COLS, 'NEW'))}
END""",
        # Logged under the memory's id, so forgetting the memory scrubs its feedback from the log too.
        f"""CREATE TRIGGER IF NOT EXISTS sync_fb_add AFTER INSERT ON feedback BEGIN
  {_emit('fb_add', 'NEW.memory_id', _obj(FB_COLS, 'NEW'))}
END""",
        f"""CREATE TRIGGER IF NOT EXISTS sync_cf_add AFTER INSERT ON conflicts BEGIN
  {_emit('cf_add', 'NEW.id', _obj(CF_COLS, 'NEW'))}
END""",
        f"""CREATE TRIGGER IF NOT EXISTS sync_cd_add AFTER INSERT ON conflict_decisions BEGIN
  {_emit('cd_add', 'NEW.pair_key', _obj(CD_COLS, 'NEW'))}
END""",
        f"""CREATE TRIGGER IF NOT EXISTS sync_ex_add AFTER INSERT ON extractions BEGIN
  {_emit('ex_add', 'NEW.episode_id', _obj(EX_COLS, 'NEW'))}
END""",
    ]
    for table in ("episodes", "facts", "conversations"):
        # A delete also scrubs this device's earlier ops for the row, since they hold its content.
        t.append(
            f"""CREATE TRIGGER IF NOT EXISTS sync_{table}_del AFTER DELETE ON {table} BEGIN
  DELETE FROM oplog WHERE row_id=OLD.id;
  DELETE FROM field_clock WHERE row_id=OLD.id;
  INSERT OR IGNORE INTO tombstones VALUES(OLD.id, {NOW});
  {_emit('del', 'OLD.id', "json_object('id', OLD.id)")}
END"""
        )
    for f in FA_FIELDS:
        t.append(
            f"""CREATE TRIGGER IF NOT EXISTS sync_fa_set_{f} AFTER UPDATE OF {f} ON facts
WHEN OLD.{f} IS NOT NEW.{f} AND {LOCAL} BEGIN
  INSERT OR REPLACE INTO field_clock VALUES(NEW.id, '{f}', {NOW}, {META.format('device_id')});
  {_emit('fa_set', 'NEW.id', f"json_object('id', NEW.id, 'f', '{f}', 'v', NEW.{f})")}
END"""
        )
    return t


def install(db: sqlite3.Connection) -> None:
    db.executescript(TABLES)
    defaults = {
        "device_id": "dv_" + secrets.token_hex(6),
        "device_name": socket.gethostname() or "device",
        "seq": "0",
        "applying": "0",
        "backfilled": "0",
    }
    db.executemany("INSERT OR IGNORE INTO sync_meta VALUES(?,?)", defaults.items())
    db.execute("UPDATE sync_meta SET v='0' WHERE k='applying'")  # recover from a crash mid-apply
    have = {r[0]: r[1] for r in db.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger'")}
    for sql in _triggers():
        # A file made by an older version has older triggers, which would leave new columns out of sync.
        name = sql.split()[5]
        if have.get(name) != sql.replace("IF NOT EXISTS ", "", 1):
            db.execute(f"DROP TRIGGER IF EXISTS {name}")
            db.execute(sql)
    if db.execute(f"SELECT v FROM sync_meta WHERE k='backfilled'").fetchone()[0] == "0":
        _backfill(db)


def _backfill(db: sqlite3.Connection) -> None:
    """Memories saved before the change log existed get ops too, so they reach other devices."""
    dev = db.execute("SELECT v FROM sync_meta WHERE k='device_id'").fetchone()[0]
    seq = int(db.execute("SELECT v FROM sync_meta WHERE k='seq'").fetchone()[0])
    rows = []
    for table, key, cols, kind in (("episodes", "id", EP_COLS, "ep_add"), ("facts", "id", FA_COLS, "fa_add"),
                                   ("extractions", "episode_id", EX_COLS, "ex_add"),
                                   ("conversations", "id", CV_COLS, "cv_add")):
        for r in db.execute(
            f"SELECT {key}, {_obj(cols, table)} FROM {table} "
            f"WHERE {key} NOT IN (SELECT row_id FROM oplog WHERE type='{kind}') ORDER BY rowid"
        ):
            seq += 1
            rows.append((dev, seq, r[0], kind, r[0], r[1]))
    db.executemany(f"INSERT INTO oplog(device, seq, at, type, row_id, payload) VALUES(?,?,{NOW},?,?,?)",
                   [(d, s, k, i, p) for d, s, _, k, i, p in rows])
    db.execute("UPDATE sync_meta SET v=? WHERE k='seq'", (str(seq),))
    db.execute("UPDATE sync_meta SET v='1' WHERE k='backfilled'")


def meta(db: sqlite3.Connection, key: str) -> str:
    return db.execute("SELECT v FROM sync_meta WHERE k=?", (key,)).fetchone()[0]
