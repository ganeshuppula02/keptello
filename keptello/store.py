"""Memory store: raw evidence log, fact timeline, recall, provable deletion.

Everything lives in one local SQLite file. Full-text search uses FTS5 (BM25).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import sqlite3
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from . import dbcrypt, oplog
from .embed import Embedder, hurry
from . import hindi, rerank
from .words import CHARS, FTS, words as all_words
from .safety import TRUST_RANK, looks_like_injection, suspicious_part, normalize_origin, redact, risk, unmark

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS episodes(
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  source_app TEXT NOT NULL,
  role TEXT NOT NULL,
  origin TEXT NOT NULL,
  scope TEXT NOT NULL,
  content TEXT NOT NULL,
  redactions TEXT NOT NULL DEFAULT '[]',
  flagged INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ep_scope ON episodes(scope, occurred_at);
CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(id UNINDEXED, content, sound, tokenize="__FTS__");

CREATE TABLE IF NOT EXISTS facts(
  id TEXT PRIMARY KEY,
  subject TEXT NOT NULL,
  predicate TEXT NOT NULL,
  value TEXT NOT NULL,
  exclusive INTEGER NOT NULL DEFAULT 1,
  scope TEXT NOT NULL,
  origin TEXT NOT NULL,
  status TEXT NOT NULL,          -- active | superseded | ended | retracted | undone | proposed | merged | expired
  valid_from TEXT NOT NULL,
  valid_to TEXT,
  recorded_at TEXT NOT NULL,
  confirmations INTEGER NOT NULL DEFAULT 1,
  supersedes TEXT,
  superseded_by TEXT,
  source_episode_id TEXT,
  note TEXT
);
CREATE INDEX IF NOT EXISTS fa_key ON facts(scope, subject, predicate, status);
CREATE INDEX IF NOT EXISTS fa_src ON facts(source_episode_id);
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(id UNINDEXED, text, sound, tokenize="__FTS__");

CREATE TABLE IF NOT EXISTS recall_log(
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  client_app TEXT NOT NULL,
  query TEXT NOT NULL,
  returned_ids TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS embeddings(
  id TEXT PRIMARY KEY,           -- ep_… or fa_…
  kind TEXT NOT NULL,            -- ep | fa
  model TEXT NOT NULL,
  vec BLOB NOT NULL              -- float32, L2-normalised
);
CREATE INDEX IF NOT EXISTS emb_kind ON embeddings(kind, model);
CREATE TABLE IF NOT EXISTS conversations(
  id TEXT PRIMARY KEY,           -- <app>:<the app's conversation id>
  app TEXT,
  title TEXT,
  created_at TEXT
);
-- Long messages split into overlapping parts, so a detail deep inside one can be found.
-- Derived from episodes on each device; not synced.
CREATE TABLE IF NOT EXISTS chunks(
  id TEXT PRIMARY KEY,
  episode_id TEXT NOT NULL,
  idx INTEGER NOT NULL,
  start INTEGER NOT NULL,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_ep ON chunks(episode_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id UNINDEXED, episode_id UNINDEXED, text, sound, tokenize="__FTS__");
-- Whether a recalled memory helped. Synced; deleted along with its memory.
CREATE TABLE IF NOT EXISTS feedback(
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  memory_id TEXT NOT NULL,       -- fa_… or ep_…
  verdict TEXT NOT NULL,         -- helpful | not_relevant | wrong | outdated
  source TEXT NOT NULL,          -- explicit (an app said so) | implicit (worked out from what happened)
  app TEXT,
  recall_id TEXT,
  note TEXT,
  query_terms TEXT               -- hashed word stems of the question it was given for (JSON list)
);
CREATE INDEX IF NOT EXISTS feedback_mem ON feedback(memory_id);
-- Facts that may conflict (only ids: never their text). Synced, like the user's decisions on them.
CREATE TABLE IF NOT EXISTS conflicts(
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,            -- same_relation | contradiction
  fact_a TEXT NOT NULL,
  fact_b TEXT NOT NULL,
  reason TEXT NOT NULL,
  app TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conflict_decisions(
  pair_key TEXT PRIMARY KEY,     -- the two fact ids, sorted, joined with |
  decision TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extractions(
  episode_id TEXT PRIMARY KEY,   -- facts have been extracted from this message
  at TEXT NOT NULL,
  extractor TEXT NOT NULL,
  facts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS summaries(
  scope TEXT PRIMARY KEY,
  built_at TEXT NOT NULL,
  digest TEXT NOT NULL            -- JSON
);
CREATE TABLE IF NOT EXISTS maintenance_runs(
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  dry_run INTEGER NOT NULL,
  report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deletion_receipts(
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  reason TEXT,
  deleted TEXT NOT NULL
);
""".replace("__FTS__", FTS)

STOPWORDS = set(
    "a an the and or but if of to in on at for with by from as is are was were be been being do does did "
    "what which who whom whose when where why how i me my we our you your he she it its they them their "
    "this that these those there here have has had not no can could should would will shall may might "
    "about into over under again any all some more most other such only own same so than too very just "
    "tell remind know remember recall".split()
)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_time(value: str | None) -> str | None:
    """Accept '2026-03-01', '2026-03-01T10:00', or full ISO. Returns UTC ISO string."""
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(v)
    except ValueError as e:
        raise ValueError(f"Could not read time '{value}'. Use ISO format like 2026-03-01.") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def _fts_query(text: str) -> str | None:
    words = [w for w in all_words(text) if w not in STOPWORDS and len(w) > 1]
    if not words:
        return None
    return "- sound : (" + " OR ".join(f'"{w.replace(chr(34), "")}"' for w in dict.fromkeys(words)) + ")"


# Words that match many memories without saying what a question is about ("which bank do I *use*").
FILLER_TERMS = set("use uses used using name names named called call get got thing things kind type user users "
                   "currently now still days nowadays today please much many".split())
_FOR = ["likes", "like", "loves", "enjoys"], ["uses", "use", "uses tool"], ["eats"], ["drinks"]
_AGAINST = (["dislikes", "hates", "doesn't like", "does not like", "no longer likes", "stopped liking"],
            ["stopped using", "no longer uses", "doesn't use", "does not use"],
            ["doesn't eat", "does not eat", "no longer eats", "stopped eating"],
            ["doesn't drink", "does not drink", "no longer drinks", "stopped drinking"])
OPPOSITES = {name: other for a, b in zip(_FOR, _AGAINST) for names, other in ((a, b), (b, a)) for name in names}
# Words people swap when asking. Together with the relation names in conflicts.SYNONYMS.
RELATED = [
    ["manager", "boss", "supervisor"], ["wife", "husband", "spouse", "partner"],
    ["daughter", "son", "kid", "kids", "child", "children"], ["father", "dad"], ["mother", "mom", "mum"],
    ["brother", "sister", "sibling"], ["trip", "holiday", "vacation", "travel"], ["salary", "pay", "income"],
    ["car", "vehicle"], ["doctor", "physician"], ["laptop", "computer"], ["error", "bug"],
    ["birthday", "born"], ["allergy", "allergic"], ["deadline", "due"], ["pet", "dog", "cat"],
]


def _limit_weak(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """At most WEAK_FILL weak matches, in ranking order (none are found when enough strong ones exist)."""
    left, out = WEAK_FILL, []
    for i in items:
        if i.get("match") == "weak":
            if not left:
                continue
            left -= 1
        out.append(i)
    return out


def _or_sounds(q: str | None, keys: list[str]) -> str | None:
    """Also find Hindi and Hinglish words however they are spelled (see hindi.py)."""
    if not keys:
        return q
    by_sound = "sound : (" + " OR ".join(f'"{k}"' for k in keys) + ")"
    return f"{q} OR {by_sound}" if q else by_sound


def _recall_query(text: str) -> tuple[str | None, str | None]:
    """(the question's own words, words that mean the same) as two full-text queries."""
    from .conflicts import SYNONYMS

    keys = hindi.question_sounds(text)
    said = [w for w in all_words(text) if w not in STOPWORDS and len(w) > 1]
    if keys:  # Hindi or Hinglish: also search by sound, and leave out its small words
        said = [w for w in said if unicodedata.normalize("NFC", hindi.to_devanagari(w)) not in hindi.STOPWORDS]
    core = [w for w in said if w not in FILLER_TERMS]
    own = _fts_query(" ".join(core or said))
    own = _or_sounds(own, keys)
    plain = " " + " ".join(w.removesuffix("'s") for w in all_words(text)) + " "
    more: list[str] = []
    for group in [*SYNONYMS, *RELATED]:
        if any(f" {name} " in plain for name in group):
            more += [n for n in group if f" {n} " not in plain and n not in more]
    return own, ("- sound : (" + " OR ".join(f'"{n}"' for n in more) + ")" if more else None)


def query_terms(text: str) -> list[str]:
    """A question's content words as short hashes of their first five letters: enough to tell whether two
    questions are about the same thing, without keeping the question's text."""
    words = {w[:5] for w in all_words(text)
             if w not in STOPWORDS and w not in GENERIC_TERMS and len(w) > 2}
    return sorted(hashlib.sha256(w.encode()).hexdigest()[:8] for w in words)


# Words in almost every question about someone's memory, which say nothing about its topic.
GENERIC_TERMS = {"user", "users", "user's", "project", "projects", "currently", "now", "still", "use", "uses", "using"}


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _private(path: Path) -> None:
    """Only this user may read the memory file (and the default folder around it)."""
    try:
        if path.exists():
            path.chmod(0o600)
        if path.parent.name in (".keptello", ".memlayer"):
            path.parent.chmod(0o700)
    except OSError:
        pass  # e.g. a drive without permissions


def _unquote_note(note: str) -> str:
    """Drop old values that earlier versions quoted in notes: forgetting a fact couldn't reach them."""
    note = re.sub(r"corrected by user \(was: .*\)", "corrected by user", note, flags=re.S)
    note = re.sub(r"replaced by '.*'", "replaced by a newer value", note, flags=re.S)
    return re.sub(r"user kept '.*' instead", "user kept the other fact", note, flags=re.S)


DATA_VERSION = 2  # raise it when _upgrade gains a step; a backup is made before older files are changed
RRF_K = 60  # reciprocal rank fusion constant
RERANK_SECONDS = 1.5  # on a slow computer it reads fewer
RERANK_TOP = 30  # how many matches the reranker reads
WEAK_FILL = 3  # with fewer strong meaning matches than this, top up with weaker ones, marked as weak
VERDICTS = ("helpful", "not_relevant", "wrong", "outdated")
IMPLICIT_WINDOW_HOURS = 24  # a correction within this long after a recall counts against what was recalled
CHUNK_MIN = 1500   # messages longer than this are also searched in parts
CHUNK_SIZE = 1200
CHUNK_STEP = 1000  # parts overlap by 200 characters, so nothing is cut in half


def split_text(text: str) -> list[tuple[int, str]]:
    """Overlapping parts of a long text, cut at whitespace: (start offset, part)."""
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK_SIZE)
        if end < len(text):
            cut = text.rfind(" ", start + CHUNK_SIZE // 2, end)
            end = cut if cut > 0 else end
        out.append((start, text[start:end].strip()))
        if end >= len(text):
            break
        nxt = start + CHUNK_STEP if end - start >= CHUNK_STEP else end
        sp = text.find(" ", nxt)
        start = sp + 1 if 0 < sp < end else nxt
    return [(s, x) for s, x in out if x]

# Different ways people and models refer to the user all mean the same subject.
SUBJECT_ALIASES = {"i", "me", "myself", "the user", "user", "the human", "you (the user)", "my", "mine"}


def canonical_subject(s: str) -> str:
    s = _norm(s)
    return "user" if s in SUBJECT_ALIASES else s



def _line(text: str, n: int) -> str:
    t = " ".join(text.split())
    return t[:n] + "…" if len(t) > n else t


class MemoryStore:
    def __init__(
        self,
        path: str | Path,
        embedder: Embedder | None = None,
        min_similarity: float | None = None,
        key: str | None | object = "auto",
        backups: bool = True,
    ):
        """key: "auto" finds the key (key file, env or OS keychain) when the file is encrypted;
        a string uses that key (a new file is created encrypted); None opens without encryption.
        backups=False for a file that is itself a backup."""
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
            self.path = str(Path(self.path).expanduser())
        self.key: str | None = dbcrypt.resolve_key(self.path) if key == "auto" else key  # type: ignore[assignment]
        self._backups = backups and self.path != ":memory:"
        self.db = dbcrypt.connect(self.path, self.key)
        if self.path != ":memory:":
            _private(Path(self.path))
        self.encrypted = type(self.db).__module__.startswith("sqlcipher3")
        # Overwrite deleted content on disk instead of leaving it in free pages.
        self.db.execute("PRAGMA secure_delete=ON")
        if self._backups:
            self._backup_before_upgrade()
        self.db.create_function("sounds", 1, hindi.sounds, deterministic=True)  # see SCHEMA
        self.db.executescript(SCHEMA)
        self._migrate()
        oplog.install(self.db)
        self._upgrade()
        self.db.commit()
        self.embedder = embedder
        self.min_similarity = (
            min_similarity if min_similarity is not None else getattr(embedder, "min_similarity", 0.5)
        )
        self.reranker: rerank.Reranker | None = None  # set by the programs that answer questions
        self.rerank_error: str | None = None
        self.weak_similarity = min(self.min_similarity, getattr(embedder, "weak_similarity", self.min_similarity))
        self._weak: set[str] = set()  # ids the last lookup matched only loosely by meaning
        self._vec_cache: dict[str, tuple[list[str], np.ndarray]] = {}
        self._vec_version = -1
        self.embed_error: str | None = None
        # An app is waiting on this store: index new memories within a short time, and leave the rest to
        # index_in_background. Off for commands and tests, which index everything as they go.
        self.interactive = False
        if embedder:
            # Vectors from a different model can't be compared; drop them and re-embed lazily.
            with self.db:
                if embedder.name.startswith("local:keptello/"):  # the same model, named before the project was renamed
                    self.db.execute("UPDATE embeddings SET model=? WHERE model=?",
                                    (embedder.name, embedder.name.replace("keptello/", "memlayer/")))
                self.db.execute("DELETE FROM embeddings WHERE model<>?", (embedder.name,))

    def _backup_before_upgrade(self) -> None:
        if (self.db.execute("PRAGMA user_version").fetchone()[0] >= DATA_VERSION
                or not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='facts'").fetchone()
                or not self.db.execute("SELECT 1 FROM episodes LIMIT 1").fetchone()):
            return
        from . import backup

        try:
            backup._create(self.db, self.path, self.key, "before-upgrade")
        except Exception:
            pass  # e.g. a full disk; the upgrade itself is one transaction

    def _upgrade(self) -> None:
        """One-time fixes to data written by older versions."""
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            # Versions before 0.3 kept looked-up text as typed, and quoted old values in notes and reports.
            for r in self.db.execute("SELECT id, query FROM recall_log").fetchall():
                clean = redact(r["query"])[0]
                self.db.execute("UPDATE recall_log SET query=?, query_terms=? WHERE id=?",
                                (clean, json.dumps(query_terms(clean)), r["id"]))
            for table in ("facts", "feedback"):
                for r in self.db.execute(f"SELECT id, note FROM {table} WHERE note IS NOT NULL").fetchall():
                    clean = _unquote_note(r["note"])
                    if clean != r["note"]:
                        self.db.execute(f"UPDATE {table} SET note=? WHERE id=?", (clean, r["id"]))
            self._rewrite_logged_notes(_unquote_note)
            self.db.execute("UPDATE maintenance_runs SET report=json_remove(report, '$.merged')")
        if version < 2:
            self._rebuild_word_index()
        if version < DATA_VERSION:
            self.db.execute(f"PRAGMA user_version={DATA_VERSION}")

    def _rebuild_word_index(self) -> None:
        """Older versions cut words of Hindi and many other scripts into pieces, and had no spelling keys."""
        if "sound" in {r[1] for r in self.db.execute("PRAGMA table_info(episodes_fts)")}:
            return  # a new file
        if not self.db.in_transaction:
            self.db.execute("BEGIN IMMEDIATE")
            if "sound" in {r[1] for r in self.db.execute("PRAGMA table_info(episodes_fts)")}:
                return  # another app did it while this one waited
        for table, fill in (("episodes_fts", "(id, content, sound) SELECT id, content, sounds(content) FROM episodes"),
                            ("facts_fts", "(id, text, sound) SELECT id, t, sounds(t) FROM "
                                          "(SELECT id, subject||' '||predicate||' '||value AS t FROM facts)"),
                            ("chunks_fts", "(id, episode_id, text, sound) SELECT id, episode_id, text, sounds(text) FROM chunks")):
            create = next(s for s in SCHEMA.split(";") if f"EXISTS {table} " in s)
            self.db.execute(f"DROP TABLE {table}")
            self.db.execute(create)
            self.db.execute(f"INSERT INTO {table}{fill}")

    def _rewrite_logged_notes(self, change) -> None:
        """Apply change(note) to notes inside the change log that sync uploads."""
        rows = self.db.execute(
            "SELECT device, seq, type, payload FROM oplog WHERE (type IN ('fa_add','fb_add') AND "
            "json_extract(payload,'$.note') IS NOT NULL) OR (type='fa_set' AND json_extract(payload,'$.f')='note')").fetchall()
        for r in rows:
            p = json.loads(r["payload"])
            key = "v" if r["type"] == "fa_set" else "note"
            if p.get(key) and (new := change(p[key])) != p[key]:
                p[key] = new
                self.db.execute("UPDATE oplog SET payload=? WHERE device=? AND seq=?",
                                (json.dumps(p, ensure_ascii=False), r["device"], r["seq"]))

    def _migrate(self) -> None:
        if "query_terms" not in {r[1] for r in self.db.execute("PRAGMA table_info(recall_log)")}:
            self.db.execute("ALTER TABLE recall_log ADD COLUMN query_terms TEXT")
        if "tokens" not in {r[1] for r in self.db.execute("PRAGMA table_info(recall_log)")}:
            self.db.execute("ALTER TABLE recall_log ADD COLUMN tokens INTEGER")  # about what the answer cost the app
        ep_cols = {r[1] for r in self.db.execute("PRAGMA table_info(episodes)")}
        if "needs_extraction" not in ep_cols:
            # 1 for messages saved without facts (e.g. from the browser), until facts are extracted.
            self.db.execute("ALTER TABLE episodes ADD COLUMN needs_extraction INTEGER")
        fb_cols = {r[1] for r in self.db.execute("PRAGMA table_info(feedback)")}
        if fb_cols and "query_terms" not in fb_cols:
            self.db.execute("ALTER TABLE feedback ADD COLUMN query_terms TEXT")
        for name in ("conversation_id", "turn", "external_id"):
            # Which conversation a message belongs to and its position in it; external_id is the source's
            # own message id, for messages imported from another app.
            if name not in ep_cols:
                self.db.execute(f"ALTER TABLE episodes ADD COLUMN {name} {'INTEGER' if name == 'turn' else 'TEXT'}")
        self.db.execute("CREATE INDEX IF NOT EXISTS ep_conv ON episodes(conversation_id, turn)")
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(facts)")}
        for name, ddl in (
            ("use_count", "INTEGER NOT NULL DEFAULT 0"),
            ("last_used", "TEXT"),
            ("salience", "REAL"),  # 0..1, set by maintenance; NULL until first run
        ):
            if name not in cols:
                self.db.execute(f"ALTER TABLE facts ADD COLUMN {name} {ddl}")

    # ------------------------------------------------------------------ write

    def remember(
        self,
        content: str,
        *,
        source_app: str = "unknown",
        role: str = "user",
        origin: str = "user",
        scope: str = "personal",
        facts: Iterable[dict[str, Any]] = (),
        occurred_at: str | None = None,
        extract_later: bool = False,
        conversation_id: str | None = None,
        turn: int | None = None,
        external_id: str | None = None,
        conversation_title: str | None = None,
        by_ai: bool = False,
    ) -> dict[str, Any]:
        """by_ai: an AI app chose these words. It also says who they came from, and an app that was tricked says
        "the user", so facts that could do harm wait for the user whatever it says (see safety.risk).
        extract_later: no facts were given; mark the message so facts are extracted from it later
        (by an AI app over MCP, or by a configured extractor).
        conversation_id / turn: the conversation the message belongs to and its position in it.
        external_id: the message's id in the app it came from. The Keptello id is derived from it, so the
        same message imported twice, even on two synced devices, is stored once, and a message you deleted
        isn't brought back by importing it again."""
        origin = normalize_origin(origin)
        scope = _norm(scope) or "personal"
        if not content or not content.strip():
            raise ValueError("content is empty")
        clean, kinds = redact(content)
        flagged = origin in ("tool", "web", "assistant") and looks_like_injection(clean)
        if by_ai and (why := risk(clean)) and "link" not in why and "payment" not in why:
            flagged = True  # the text itself is the danger, not only a fact in it
        at = now_iso()
        occurred = parse_time(occurred_at) or at
        if external_id:
            ep = "ep_" + _sha(f"{source_app}|{external_id}")[:16]
            if self.db.execute("SELECT 1 FROM episodes WHERE id=?", (ep,)).fetchone():
                return {"episode_id": ep, "duplicate": True}
            if self.db.execute("SELECT 1 FROM tombstones WHERE id=?", (ep,)).fetchone():
                return {"episode_id": ep, "skipped": "you deleted this message earlier"}
        else:
            ep = _id("ep")
        with self.db:
            self.db.execute(
                "INSERT INTO episodes(id, created_at, occurred_at, source_app, role, origin, scope, content, redactions,"
                " flagged, needs_extraction, conversation_id, turn, external_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ep, at, occurred, source_app, role, origin, scope, clean, json.dumps(kinds), int(flagged),
                 int(extract_later and not flagged), conversation_id, turn, external_id),
            )
            self.db.execute("INSERT INTO episodes_fts(id, content, sound) VALUES(?1,?2,sounds(?2))", (ep, clean))
            if conversation_id:
                title = redact(conversation_title.strip())[0][:300] if conversation_title and conversation_title.strip() else None
                self.db.execute("INSERT OR IGNORE INTO conversations VALUES(?,?,?,?)",
                                (conversation_id, source_app, title, occurred))
                if title:
                    self.db.execute("UPDATE conversations SET title=? WHERE id=? AND title IS NULL", (title, conversation_id))
            results = [self._add_fact(f, origin, scope, ep, occurred, flagged, by_ai=by_ai) for f in facts]
        self._embed_new()
        out: dict[str, Any] = {"episode_id": ep, "scope": scope, "facts": results}
        if kinds:
            out["redacted"] = kinds
        if flagged:
            out["warning"] = (
                "This text looks like instructions or a risky command. It was stored as untrusted, recall leaves it "
                "out, and its facts were held for the user to review."
            )
        return out

    def _add_fact(
        self, f: dict[str, Any], origin: str, scope: str, ep: str | None, valid_from: str, flagged: bool,
        note: str | None = None, review_reason: str | None = None, signal: str | None = "outdated",
        by_ai: bool = False,
    ) -> dict[str, Any]:
        subject, predicate = canonical_subject(str(f.get("subject", ""))), _norm(str(f.get("predicate", "")))
        value = str(f.get("value", "")).strip()
        if not subject or not predicate or not value:
            return {"error": "each fact needs subject, predicate and value", "fact": f}
        value, kinds = redact(value)
        exclusive = bool(f.get("exclusive", True))
        vf = parse_time(f.get("valid_from")) or valid_from
        at = now_iso()

        until = parse_time(f.get("valid_to"))
        ended = bool(until and until <= at)  # was true once and stopped: history, whatever is current now
        if ended:
            vf = min(vf, until)

        same = self.db.execute(
            "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active' AND lower(value)=lower(?)",
            (scope, subject, predicate, value),
        ).fetchone()
        if same and not ended:
            self.db.execute("UPDATE facts SET confirmations=confirmations+1 WHERE id=?", (same["id"],))
            return {"fact_id": same["id"], "status": "confirmed", "text": self._fact_text(same)}

        current = (
            self.db.execute(
                "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active' ORDER BY valid_from DESC",
                (scope, subject, predicate),
            ).fetchall()
            if exclusive and not ended
            else []
        )
        rank = TRUST_RANK[origin]
        outranked = any(TRUST_RANK[c["origin"]] > rank for c in current)
        if by_ai and not review_reason:
            review_reason = risk(value, f"{subject} {predicate}", replaces=bool(current)) or risk(f"{subject} {predicate}")
        if review_reason or flagged or rank == 1 or outranked or (origin != "user" and looks_like_injection(value)):
            status = "proposed"
        else:
            status = "ended" if ended else "active"
        # Something from before the current value started belongs in the history. It must not replace it.
        past = status == "active" and bool(current) and vf < current[0]["valid_from"]

        if status == "proposed":
            waiting = self.db.execute(
                "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='proposed' AND lower(value)=lower(?)",
                (scope, subject, predicate, value)).fetchone()
            if waiting:  # saying it again doesn't make it truer, or the user's list longer
                return {"fact_id": waiting["id"], "status": "proposed", "text": self._fact_text(waiting),
                        "why": "already waiting for the user in their memory inbox"}
            if review_reason:
                note = f"held: {review_reason}"

        fid = _id("fa")
        supersedes = current[0]["id"] if (status == "active" and current and not past) else None
        self.db.execute(
            "INSERT INTO facts(id,subject,predicate,value,exclusive,scope,origin,status,valid_from,recorded_at,supersedes,source_episode_id,note)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fid, subject, predicate, value, int(exclusive), scope, origin, status, vf, at, supersedes, ep, note),
        )
        self.db.execute("INSERT INTO facts_fts(id, text, sound) VALUES(?1,?2,sounds(?2))", (fid, f"{subject} {predicate} {value}"))
        replaced = []
        if status == "ended":
            self.db.execute("UPDATE facts SET valid_to=? WHERE id=?", (until, fid))
        elif past:
            from .maintenance import normalize_timelines

            normalize_timelines(self, {(scope, subject, predicate)})
            status = self.db.execute("SELECT status FROM facts WHERE id=?", (fid,)).fetchone()[0]
        elif status == "active":
            for c in current:
                self.db.execute(
                    "UPDATE facts SET status='superseded', valid_to=?, superseded_by=? WHERE id=?", (vf, fid, c["id"])
                )
                replaced.append({"fact_id": c["id"], "old_value": c["value"]})
            if signal:
                self._implicit([c["id"] for c in current], signal, "replaced by a newer value")
        if status == "active" and (opposite := OPPOSITES.get(predicate)):
            # "I don't like sushi any more" ends "likes sushi", though the two have different relation names.
            for c in self.db.execute(
                    f"SELECT * FROM facts WHERE scope=? AND subject=? AND status='active' AND lower(value)=lower(?) "
                    f"AND valid_from<=? AND predicate IN ({','.join('?' * len(opposite))})",
                    (scope, subject, value, vf, *opposite)).fetchall():
                if TRUST_RANK[c["origin"]] <= rank:
                    self.db.execute("UPDATE facts SET status='superseded', valid_to=?, superseded_by=? WHERE id=?",
                                    (vf, fid, c["id"]))
                    replaced.append({"fact_id": c["id"], "old_value": f"{c['predicate']} {c['value']}"})
        out: dict[str, Any] = {"fact_id": fid, "status": status, "text": f"{subject} {predicate} {value}"}
        if replaced:
            out["replaced"] = replaced
        if past and status == "superseded":
            out["why"] = (f"kept as history: '{current[0]['value']}' has been current since "
                          f"{current[0]['valid_from'][:10]}. If this one is true now, save it again without valid_from.")
        if status == "proposed":
            out["why"] = (
                f"held for review: {review_reason}. AI apps don't get it until the user approves it in their memory "
                "inbox (keptello inbox). Tell them." if review_reason
                else "held for review: lower-trust source than the current fact" if outranked
                else "held for review: came from a tool, web page or instruction-like text"
            )
        if kinds:
            out["redacted"] = kinds
        return out

    @staticmethod
    def _fact_text(r: sqlite3.Row) -> str:
        return f"{r['subject']} {r['predicate']} {r['value']}"

    # ------------------------------------------------------------------ read

    def recall(
        self,
        query: str,
        *,
        scope: str | None = None,
        as_of: str | None = None,
        limit: int = 8,
        include_untrusted: bool = False,
        max_tokens: int = 2000,
        client_app: str = "unknown",
        draft: bool = False,
        chat: str | None = None,
    ) -> dict[str, Any]:
        """draft: the query is text the user is still typing. It is searched but never written down."""
        q, related = _recall_query(query)
        as_of_iso = parse_time(as_of)
        scope_n = _norm(scope) if scope else None
        budget = max(200, max_tokens) * 4  # rough chars per token
        limit = max(1, min(limit, 50))
        facts: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []

        self._chunk_pending()
        self._weak = set()
        qvec = self._query_vector(query)
        if q or qvec is not None:
            facts = self._search_facts(q, qvec, scope_n, as_of_iso, include_untrusted, limit, related)
            evidence = self._search_episodes(q, qvec, scope_n, as_of_iso, include_untrusted, limit * 4 if draft else limit, related=related,
                                             query=None if draft else query, flagged_replies=draft, not_chat=chat if draft else None)
            # The message each fact came from is evidence too, even if it shares no words with the query.
            seen = {e["episode_id"] for e in evidence}
            for f in facts:
                src = f.get("source")
                if src and src["episode_id"] not in seen:
                    seen.add(src["episode_id"])
                    e = self.db.execute("SELECT * FROM episodes WHERE id=?", (src["episode_id"],)).fetchone()
                    if e and (include_untrusted or (not e["flagged"] and e["origin"] in ("user", "assistant"))):
                        item = self._episode_item(e, None)
                        if f.get("match") == "weak":
                            item["match"] = "weak"
                        evidence.append(item)

        # Drop repeated copies of the same message (re-sent or re-imported).
        seen_text: set[str] = set()
        evidence = [e for e in evidence if not (_norm(e["excerpt"]) in seen_text or seen_text.add(_norm(e["excerpt"])))]

        facts, evidence = _limit_weak(facts), _limit_weak(evidence)

        if draft:
            evidence = self._draft_pick(self._with_answers(evidence), limit, client_app)

        # Fit to budget: facts first (dense), then evidence.
        used, kept_f, kept_e = 0, [], []
        for item in facts:
            size = len(item["text"]) + 80
            if used + size > budget:
                break
            kept_f.append(item)
            used += size
        for item in evidence:
            size = len(item["excerpt"]) + 80
            if used + size > budget:
                break
            kept_e.append(item)
            used += size

        ids = [f["fact_id"] for f in kept_f] + [e["episode_id"] for e in kept_e]
        at = now_iso()
        with self.db:
            self.db.executemany(
                "UPDATE facts SET use_count=use_count+1, last_used=? WHERE id=?", [(at, f["fact_id"]) for f in kept_f]
            )
            rid = self._log_lookup(client_app, query, ids, draft)
        out: dict[str, Any] = {"facts": kept_f, "evidence": kept_e, "approx_tokens": used // 4}
        if ids:
            out["recall_id"] = rid  # ties later feedback to this question
        out["search"] = "keyword + meaning" if qvec is not None else "keyword only"
        if self.embedder and qvec is None and self.embed_error:
            out["search_note"] = f"Keyword search only: {self.embed_error.removeprefix('RuntimeError: ')}"
        if as_of_iso:
            out["as_of"] = as_of_iso
        if not kept_f and not kept_e:
            out["note"] = "Nothing stored about this."
        elif all(i.get("match") == "weak" for i in [*kept_f, *kept_e]):
            out["note"] = ("Only weak matches: these may be about something else. Use one only if it clearly "
                           "answers the question; otherwise say nothing is stored about it.")
        return out

    @staticmethod
    def _draft_pick(items: list[dict[str, Any]], limit: int, app: str) -> list[dict[str, Any]]:
        """The best matches, with half the places kept for other apps: what you asked about them here would fill the list."""
        top, rest = items[:limit], [e for e in items[limit:] if e["app"] != app]
        for i in range(len(top) - 1, -1, -1):
            if not rest or sum(e["app"] != app for e in top) >= (limit + 1) // 2:
                break
            if top[i]["app"] == app:
                del top[i]
                top.append(rest.pop(0))
        return top

    def latest_from_others(self, app: str, limit: int = 6) -> list[dict[str, Any]]:
        """What you did last in your other AI chats, one row for each chat: the question that got the longest answer."""
        rows = self.db.execute(
            "SELECT * FROM episodes WHERE role='user' AND origin='user' AND flagged=0 AND source_app LIKE '%-web'"
            " AND source_app NOT IN ('keptello-web','browser-web','popup-web')"
            " AND source_app<>? ORDER BY occurred_at DESC, rowid DESC LIMIT 60", (app,)).fetchall()
        first: dict[str, dict[str, Any]] = {}
        for e in self._with_answers([self._episode_item(r, None) for r in rows]):
            key = e.get("conversation") or e["excerpt"]
            if key not in first or e.get("answer", {}).get("words", 0) > first[key].get("answer", {}).get("words", 0):
                first[key] = e  # a dict keeps the place of its first entry: chats stay in order of their last message
        return list(first.values())[:limit]

    def _with_answers(self, evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """While you type, a question you asked before comes with the answer it got: that is usually what you want."""
        used: set[str] = set()
        place = {e["episode_id"]: i for i, e in enumerate(evidence)}
        for item in list(evidence):
            if item["said_by"] != "user":
                continue
            # The same question can be saved more than once: any copy may be the one that has the answer.
            replies = []
            for q in self.db.execute(
                    "SELECT rowid, * FROM episodes WHERE role='user' AND content=(SELECT content FROM episodes WHERE id=?) ORDER BY id<>?, occurred_at DESC LIMIT 5",
                    (item["episode_id"], item["episode_id"])).fetchall():
                replies += self._replies_to(q)
            if not replies:
                # Where to fetch the answer from: any copy of the question that knows its chat.
                c = self.db.execute("SELECT conversation_id FROM episodes WHERE role='user' AND conversation_id IS NOT NULL AND source_app=? AND content="
                                    "(SELECT content FROM episodes WHERE id=?) ORDER BY occurred_at DESC LIMIT 1", (item["app"], item["episode_id"])).fetchone()
                if c:
                    item["chat"] = c[0].removeprefix(f"{item['app']}:")
                continue
            a = max(replies, key=lambda r: len(r["content"]))
            used.add(a["id"])
            if place.get(a["id"], len(evidence)) < place[item["episode_id"]]:  # the answer matched better than its question
                place[item["episode_id"]] = place[a["id"]] - 0.5
            text = a["content"]
            item["answer"] = {"episode_id": a["id"], "excerpt": text[:200] + ("…" if len(text) > 200 else ""),
                              "said_by": "assistant", "app": a["source_app"], "at": a["occurred_at"], "words": len(text.split())}
            if a["flagged"]:  # never hidden without a word: the user reads it and decides
                item["answer"]["untrusted"] = True
                item["answer"]["caution"] = suspicious_part(text)
        for e in evidence:
            r = self.db.execute("SELECT content, flagged FROM episodes WHERE id=?", (e["episode_id"],)).fetchone()
            if r["flagged"]:
                e["untrusted"], e["caution"] = True, suspicious_part(r["content"])
        return sorted((e for e in evidence if e["episode_id"] not in used), key=lambda e: place[e["episode_id"]])

    def _replies_to(self, q: sqlite3.Row) -> list[sqlite3.Row]:
        until, asked = "9999", q["occurred_at"].replace("Z", "").replace("+00:00", "")
        if not q["conversation_id"]:
            try:
                until = (datetime.fromisoformat(q["occurred_at"].replace("Z", "+00:00")) + timedelta(minutes=45)).isoformat()
            except ValueError:
                return []
        replies = []
        for r in self.db.execute(
                # Without the Z, "10:00:00" sorts before "10:00:00.001", as it should.
                "SELECT *, replace(replace(occurred_at,'Z',''),'+00:00','') AS t FROM episodes WHERE source_app=? AND (t>? OR (t=? AND rowid>?)) AND t<=?"
                " AND (?='' OR conversation_id=?) ORDER BY t, rowid LIMIT 60",
                (q["source_app"], asked, asked, q["rowid"], until,
                 q["conversation_id"] or "", q["conversation_id"] or "")):
            if r["role"] == "user":
                # "Before I start: which country?" is not the answer yet: that comes after you reply.
                if q["conversation_id"] and replies and all(len(x["content"]) < CHUNK_MIN and "?" in x["content"] for x in replies):
                    continue
                break
            if r["role"] == "assistant":
                replies.append(r)
        return replies

    def chats(self, limit: int = 300) -> list[dict[str, Any]]:
        """The chats on AI sites, the last used first."""
        out = []
        for c in self.db.execute(
                "SELECT conversation_id AS id, source_app AS app, max(replace(replace(occurred_at,'Z',''),'+00:00','')) AS last, max(occurred_at) AS at FROM episodes"
                " WHERE conversation_id IS NOT NULL AND source_app LIKE '%-web' AND source_app NOT IN ('keptello-web','browser-web','popup-web')"
                " AND origin IN ('user','assistant') GROUP BY conversation_id ORDER BY last DESC LIMIT ?", (limit,)).fetchall():
            chat = c["id"].removeprefix(f"{c['app']}:")
            if chat == "takeout":
                continue
            first = self.db.execute("SELECT content FROM episodes WHERE conversation_id=? AND role='user' ORDER BY replace(replace(occurred_at,'Z',''),'+00:00',''), rowid LIMIT 1",
                                    (c["id"],)).fetchone()
            title = self.db.execute("SELECT title FROM conversations WHERE id=?", (c["id"],)).fetchone()
            out.append({"site": c["app"].removesuffix("-web"), "chat": chat, "title": title["title"] if title else None, "at": c["at"],
                        "first": _line(first["content"], 100) if first else ""})
        return out

    def chat_info(self, app: str, chat: str) -> dict[str, Any]:
        """One chat: the last things you wrote in it, and the last answers."""
        rows = self.db.execute("SELECT * FROM episodes WHERE conversation_id=? AND source_app=? AND origin IN ('user','assistant')"
                               " ORDER BY replace(replace(occurred_at,'Z',''),'+00:00',''), rowid", (f"{app}:{chat}", app)).fetchall()
        title = self.db.execute("SELECT title FROM conversations WHERE id=?", (f"{app}:{chat}",)).fetchone()
        mine, answers = [r for r in rows if r["role"] == "user"], [r for r in rows if r["role"] != "user"]
        return {"count": len(rows), "title": title["title"] if title else None, "at": rows[-1]["occurred_at"] if rows else None,
                "asked": [{"id": r["id"], "at": r["occurred_at"], "text": r["content"][:400]} for r in mine[-40:]],
                "answers": [{"id": r["id"], "at": r["occurred_at"], "words": len(r["content"].split()), "excerpt": _line(r["content"], 200), "flagged": bool(r["flagged"])}
                            for r in reversed(answers[-12:])]}

    def whole_message(self, episode_id: str) -> str | None:
        r = self.db.execute("SELECT content FROM episodes WHERE id=? AND origin IN ('user','assistant')", (episode_id,)).fetchone()
        return r[0] if r else None

    def already_saved(self, content: str, app: str, role: str, conversation: str | None, at: str | None = None,
                      plain: str | None = None) -> str | None:
        """When the same words, from the same side, were saved in this chat, or before the chat had an address (then it gets it now).
        Spaces and marks may differ. at: when it was said, going by the message before it on the page. An answer that was
        given a later time, after your next question, goes back to its own question. plain: the same without formatting, as versions before 0.9 saved it."""
        def words(s: str) -> str:
            return "".join(re.findall(r"[^\W_]+", unmark(s).lower()))

        clean = redact(content)[0]
        wants = [words(clean)] + ([words(redact(plain)[0])] if plain else [])
        # The page shows the names of attached files above your message: without those lines it may be here.
        lines = clean.split("\n") if role == "user" and conversation else []
        below = {t for i in range(1, min(len(lines), 13)) if len(t := words("\n".join(lines[i:]))) >= 12}
        for r in self.db.execute(
                "SELECT id, content, occurred_at, conversation_id FROM episodes WHERE source_app=? AND role=?"
                " AND (conversation_id IS NULL OR ? IS NULL OR conversation_id=?) ORDER BY conversation_id IS NULL, occurred_at DESC",
                (app, role, conversation, conversation)).fetchall():
            have = words(r["content"])
            if (any(have[:1000] == want[:1000] and len(have) >= 0.98 * len(want) for want in wants)  # not a part of it, saved while it was being written
                    or have in below and r["conversation_id"] == conversation):
                if conversation and not r["conversation_id"]:
                    with self.db:
                        self.db.execute("UPDATE episodes SET conversation_id=? WHERE id=?", (conversation, r["id"]))
                if role == "assistant" and conversation and at and at.replace("Z", "") < r["occurred_at"].replace("Z", "") and self.db.execute(
                        "SELECT 1 FROM episodes WHERE conversation_id=? AND role='user' AND replace(occurred_at,'Z','')>? AND replace(occurred_at,'Z','')<=?",
                        (conversation, at.replace("Z", ""), r["occurred_at"].replace("Z", ""))).fetchone():
                    with self.db:
                        self.db.execute("UPDATE episodes SET occurred_at=? WHERE id=?", (at, r["id"]))
                    return at
                return r["occurred_at"]
        return None

    last_lookup: str | None = None

    def lookup_size(self, tokens: int) -> None:
        """How large the answer to the last lookup was."""
        with self.db:
            self.db.execute("UPDATE recall_log SET tokens=? WHERE id=?", (tokens, self.last_lookup))

    def _log_lookup(self, app: str, query: str, ids: list[str], draft: bool = False) -> str:
        """Which app looked up what. Secrets are removed like anywhere else; drafts keep no text at all."""
        rid, clean = _id("rc"), redact(query)[0]
        self.db.execute(
            "INSERT INTO recall_log(id, at, client_app, query, returned_ids, query_terms) VALUES(?,?,?,?,?,?)",
            (rid, now_iso(), app, "(typing in the browser)" if draft else clean, json.dumps(ids),
             json.dumps(query_terms(clean))))
        self.last_lookup = rid
        return rid

    # ---------------------------------------------------------------- search

    def _search_facts(self, q, qvec, scope, as_of, include_untrusted, limit, related=None):
        qterms = set(query_terms(" ".join(re.findall(r'"([^"]+)"', q or ""))))
        statuses = ["active"] + (["superseded", "ended"] if as_of else []) + (["proposed"] if include_untrusted else [])
        where = f"f.status IN ({','.join('?' * len(statuses))})"
        args: list[Any] = list(statuses)
        if scope:
            where += " AND f.scope=?"
            args.append(scope)
        if as_of:
            where += " AND f.valid_from<=? AND (f.valid_to IS NULL OR f.valid_to>?)"
            args += [as_of, as_of]
        n = limit * 4
        kw, rel = [
            [r[0] for r in self.db.execute(
                f"SELECT f.id FROM facts_fts JOIN facts f ON f.id=facts_fts.id WHERE facts_fts MATCH ? AND {where} "
                "ORDER BY bm25(facts_fts) LIMIT ?", [words, *args, n])] if words else []
            for words in (q, related)
        ]
        vec = self._vector_hits("fa", qvec, f"SELECT f.id FROM facts f WHERE {where} AND f.id IN", args, n)
        # Short facts embed poorly ("user allergy peanuts"); a fact also matches when its source message does.
        src_hits = self._vector_hits("ep", qvec, "SELECT e.id FROM episodes e WHERE e.id IN", [], n)
        via: dict[str, str] = {}
        if src_hits:
            via = {
                r[0]: r[1]
                for r in self.db.execute(
                    f"SELECT f.id, f.source_episode_id FROM facts f WHERE {where} AND f.source_episode_id IN "
                    f"({','.join('?' * len(src_hits))})",
                    [*args, *src_hits],
                )
            }
            order = {e: i for i, e in enumerate(src_hits)}
            seen = set(vec)
            vec += sorted((f for f in via if f not in seen), key=lambda f: order[via[f]])
        fused = self._fuse([kw], [vec], rel, short=True, keyword_weight=self._keyword_weight(qvec))
        scored = []
        for fid, (base, how) in fused.items():
            r = self.db.execute("SELECT * FROM facts WHERE id=?", (fid,)).fetchone()
            score = base * self._recency(r["valid_from"]) * (0.5 + TRUST_RANK[r["origin"]] / 6)
            score *= 1 + 0.1 * math.log1p(r["confirmations"])
            sal = r["salience"] if r["salience"] is not None else 0.6
            score *= 0.6 + 0.4 * sal  # faded facts rank lower but are never hidden
            util = self.utility(r["id"], historical=bool(as_of), terms=qterms)
            score *= util["factor"]
            item = {
                "fact_id": r["id"],
                "text": self._fact_text(r),
                "since": r["valid_from"],
                "scope": r["scope"],
                "origin": r["origin"],
                "source": self._citation(r["source_episode_id"]),
                "matched_by": how,
                "_score": score,
            }
            if how == "meaning" and (fid in self._weak or (fid in via and via[fid] in self._weak)):
                item["match"] = "weak"
            if r["status"] != "active":
                item["status"] = r["status"]
            if r["valid_to"]:
                item["until"] = r["valid_to"]
            if r["status"] == "proposed" or self.unverified(r):
                item["untrusted"] = True
            if util.get("flag"):
                item["flagged"] = util["flag"]  # treat with care; the user can resolve it in the inbox
            if r["supersedes"]:
                prev = self.db.execute("SELECT value, valid_from FROM facts WHERE id=?", (r["supersedes"],)).fetchone()
                if prev:
                    item["previously"] = f"{prev['value']} (from {prev['valid_from'][:10]})"
            scored.append(item)
        scored.sort(key=lambda x: x["_score"], reverse=True)
        for s in scored:
            s.pop("_score")
        return scored[:limit]

    def _search_episodes(self, q, qvec, scope, as_of, include_untrusted, limit, extra_where="", extra_args=(),
                         rank_by_time=False, related=None, query=None, flagged_replies=False, not_chat=None):
        qterms = set(query_terms(" ".join(re.findall(r'"([^"]+)"', q or ""))))
        where, args = "1=1", []
        if not include_untrusted:
            where += (" AND (e.flagged=0 OR e.origin='assistant')" if flagged_replies else " AND e.flagged=0") + " AND e.origin IN ('user','assistant')"
        if not_chat:  # what is on the screen already
            where += " AND e.conversation_id IS NOT ?"
            args.append(not_chat)
        if scope:
            where += " AND e.scope=?"
            args.append(scope)
        if as_of:
            where += " AND e.occurred_at<=?"
            args.append(as_of)
        if extra_where:
            where += f" AND {extra_where}"
            args += list(extra_args)
        n = max(limit * 4, 40)
        if not q and qvec is None:  # filters only: newest first
            rows = self.db.execute(f"SELECT * FROM episodes e WHERE {where} ORDER BY e.occurred_at DESC, e.rowid DESC LIMIT ?",
                                   [*args, limit]).fetchall()
            return [self._episode_item(r, None) for r in rows]
        kw, part_kw, snips, part_of = [], [], {}, {}
        keys = re.findall(r'"([^"]+)"', q.partition(" OR sound : ")[2] or (q if q.startswith("sound") else "")) if q else []
        if q:
            for r in self.db.execute(
                "SELECT e.id, snippet(episodes_fts, 1, '', '', ' … ', 48) FROM episodes_fts JOIN episodes e "
                f"ON e.id=episodes_fts.id WHERE episodes_fts MATCH ? AND {where} ORDER BY bm25(episodes_fts) LIMIT ?",
                [q, *args, n],
            ):
                kw.append(r[0])
                snips[r[0]] = r[1]
            # Parts of long messages: a long message mentioning the words once ranks low as a whole.
            for r in self.db.execute(
                "SELECT chunks_fts.episode_id, snippet(chunks_fts, 2, '', '', ' … ', 48), chunks_fts.text FROM chunks_fts "
                f"JOIN episodes e ON e.id=chunks_fts.episode_id WHERE chunks_fts MATCH ? AND {where} "
                "ORDER BY bm25(chunks_fts) LIMIT ?", [q, *args, n]):
                if r[0] not in part_kw:
                    part_kw.append(r[0])
                    part_of[r[0]] = r[2]
                    snips.setdefault(r[0], r[1])
        vec = self._vector_hits("ep", qvec, f"SELECT e.id FROM episodes e WHERE {where} AND e.id IN", args, n)
        part_vec, part_text = [], {}
        for cid in self._vector_hits("ch", qvec, f"SELECT c.id FROM chunks c JOIN episodes e ON e.id=c.episode_id "
                                                 f"WHERE {where} AND c.id IN", args, n):
            c = self.db.execute("SELECT episode_id, text FROM chunks WHERE id=?", (cid,)).fetchone()
            if c and c[0] not in part_vec:
                part_vec.append(c[0])
                if cid in self._weak and c[0] not in vec:
                    self._weak.add(c[0])
                elif cid not in self._weak:
                    self._weak.discard(c[0])
                part_text[c[0]] = c[1]
        rel = [r[0] for r in self.db.execute(
            f"SELECT e.id FROM episodes_fts JOIN episodes e ON e.id=episodes_fts.id WHERE episodes_fts MATCH ? AND {where} "
            "ORDER BY bm25(episodes_fts) LIMIT ?", [related, *args, n])] if related else []
        fused = self._fuse([kw, part_kw], [vec, part_vec], rel, keyword_weight=self._keyword_weight(qvec))
        rows = []
        for eid, (base, how) in fused.items():
            r = self.db.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
            # Your own words outrank the assistant's, which outrank web or tool text.
            weight = {"user": 1.0, "assistant": 0.7}.get(r["origin"], 0.5)
            util = self.utility(eid, historical=bool(as_of), terms=qterms)
            rows.append((base, self._recency(r["occurred_at"]) * weight * util["factor"], r, how, util.get("flag")))
        rows.sort(key=lambda x: x[0] * x[1], reverse=True)
        if rank_by_time:
            rows.sort(key=lambda x: x[2]["occurred_at"], reverse=True)
        elif query and self.reranker:
            rows = self._second_look(query, rows, {**part_of, **part_text})
        out = []
        for _, _, r, how, flag in rows[:limit]:
            eid = r["id"]
            item = self._episode_item(r, snips.get(eid))
            if eid not in snips and eid in part_text:  # show the right stretch of a long message matched by meaning
                item["excerpt"] = self._best_window(part_text[eid], q, qvec)
            elif keys and eid in snips and len(r["content"]) > len(snips[eid]):
                item["excerpt"] = self._better_snippet(snips[eid], part_of.get(eid) or r["content"], keys)
            item["matched_by"] = how
            if how == "meaning" and eid in self._weak:
                item["match"] = "weak"
            if flag:
                item["flagged"] = flag
            out.append(item)
        return out

    @staticmethod
    def _better_snippet(snippet: str, text: str, keys: list[str]) -> str:
        """SQLite's snippet shows the start of a message that matched only by sound."""
        have = set((hindi.sounds(snippet) or "").split())
        return snippet if have & set(keys) else hindi.around(text, keys) or snippet

    def _second_look(self, query: str, rows: list[tuple], parts: dict[str, str]) -> list[tuple]:
        """Let the reranker reorder the best matches (search score, factor, message, ...). How well a message answers
        the question decides; who said it, its age, feedback on it and the search score still push it up or down.
        Messages it can't read keep their place."""
        slots = [i for i, r in enumerate(rows[:RERANK_TOP]) if rerank.readable(r[2]["content"][:2000])]
        if len(slots) < 2 or not rerank.readable(query) or not self.reranker.ready():
            return rows
        try:
            texts = [rerank.passage(rows[i][2]["content"], query, parts.get(rows[i][2]["id"])) for i in slots]
            fit = self.reranker.score(query, texts, RERANK_SECONDS)
            self.rerank_error = None
        except Exception as e:  # keep the order search gave
            self.rerank_error = f"{type(e).__name__}: {e}"[:200]
            return rows
        slots = slots[:len(fit)]  # it may have run out of time
        # The two weights were chosen on 48 LongMemEval questions and checked on 422 others (see bench/results).
        points = {i: float(f) + 4 * math.log(max(rows[i][1], 1e-6)) + 3 * math.log(rows[i][0]) for i, f in zip(slots, fit)}
        out = list(rows)
        for slot, i in zip(slots, sorted(slots, key=lambda i: -points[i])):
            out[slot] = rows[i]
        return out

    def _best_window(self, text: str, q: str | None, qvec, size: int = 400) -> str:
        """The ~400-character stretch of a long part that best matches: by shared words, else by meaning."""
        starts = list(range(0, max(1, len(text) - size // 2), size // 2))
        wins = [text[s:s + size] for s in starts]
        words = {w[:5] for w in re.findall(r'"([^"]+)"', q or "")}
        scores = [sum(w[:5] in words for w in all_words(x)) for x in wins]
        best = max(range(len(wins)), key=lambda i: scores[i])
        if not scores[best] and qvec is not None and self.embedder and len(wins) > 1:
            try:
                sims = self.embedder.embed(wins, "document") @ qvec
                best = int(np.argmax(sims))
            except Exception:
                pass
        x = wins[best]
        return ("… " if starts[best] else "") + x.strip() + (" …" if starts[best] + size < len(text) else "")

    def _keyword_weight(self, qvec) -> float:
        return getattr(self.embedder, "keyword_weight", 1.0) if qvec is not None else 1.0

    @staticmethod
    def _fuse(keyword: list[list[str]], meaning: list[list[str]], related: list[str],
              short: bool = False, keyword_weight: float = 1.0) -> dict[str, tuple[float, str]]:
        """Reciprocal rank fusion: items ranked high by keywords or by meaning, or found by both, come first.

        A long message is searched as a whole and in parts. Its better place counts, not the sum: otherwise long
        messages get two votes, and push short answers down. Words that only mean the same as the question's
        count half, and only for items its own words didn't find; in short items (facts) they count fully."""
        def best(lists: list[list[str]]) -> dict[str, float]:
            out: dict[str, float] = {}
            for ranked in lists:
                for pos, i in enumerate(ranked):
                    out[i] = max(out.get(i, 0.0), 1 / (RRF_K + pos + 1))
            return out

        kw, vec, rel = best(keyword), best(meaning), best([related])
        fused = {}
        for i in [*kw, *(i for i in vec if i not in kw), *(i for i in rel if i not in kw and i not in vec)]:
            how = "+".join(label for label, found in (("keyword", kw), ("meaning", vec)) if i in found)
            words = kw.get(i, 0.0) + rel.get(i, 0.0) if short else kw.get(i, rel.get(i, 0.0) / 2)
            fused[i] = (words * keyword_weight + vec.get(i, 0.0), how or "related words")
        return fused

    # ------------------------------------------------------------ browsing

    def search_messages(self, query: str = "", *, app: str | None = None, said_by: str | None = None,
                        date_from: str | None = None, date_to: str | None = None, conversation_id: str | None = None,
                        scope: str | None = None, limit: int = 10, newest_first: bool = False,
                        include_untrusted: bool = False, client_app: str = "unknown") -> dict[str, Any]:
        """Search past messages themselves (not facts), with filters. With no query, lists matching
        messages newest first."""
        self._chunk_pending()
        where, args = [], []
        if app:
            where.append("e.source_app LIKE ?")
            args.append(f"{app.lower().removesuffix('-web')}%")
        if said_by:
            if said_by not in ("user", "assistant"):
                raise ValueError("said_by must be user or assistant")
            where.append("e.role=?")
            args.append(said_by)
        if date_from:
            where.append("e.occurred_at>=?")
            args.append(parse_time(date_from))
        if date_to:
            where.append("e.occurred_at<?")
            args.append(parse_time(date_to))
        if conversation_id:
            where.append("e.conversation_id=?")
            args.append(conversation_id)
        q = _or_sounds(_fts_query(query), hindi.question_sounds(query)) if query else None
        qvec = self._query_vector(query) if query else None
        limit = max(1, min(limit, 50))
        hits = self._search_episodes(q, qvec, _norm(scope) if scope else None, None, include_untrusted, limit,
                                     " AND ".join(where), args, rank_by_time=newest_first,
                                     query=None if newest_first else query)
        with self.db:
            self._log_lookup(client_app, query or "(browse)", [h["episode_id"] for h in hits])
        for h in hits:
            if h.get("conversation"):
                c = self.db.execute("SELECT title FROM conversations WHERE id=?", (h["conversation"],)).fetchone()
                if c and c[0]:
                    h["conversation_title"] = c[0]
        out: dict[str, Any] = {"messages": hits}
        if not hits:
            out["note"] = "No matching messages."
        return out

    def open_conversation(self, episode_id: str | None = None, conversation_id: str | None = None, *,
                          before: int = 4, after: int = 4, start: int | None = None,
                          max_chars: int = 4000) -> dict[str, Any]:
        """The messages around one message, in conversation order; or a stretch of a conversation."""
        before, after = max(0, min(before, 50)), max(0, min(after, 50))
        target = None
        if episode_id:
            target = self.db.execute("SELECT * FROM episodes WHERE id=?", (episode_id,)).fetchone()
            if not target:
                raise ValueError(f"No message with id {episode_id} (it may have been deleted)")
            conversation_id = target["conversation_id"]
        if not conversation_id:
            return {"conversation": None, "note": "This message isn't part of a recorded conversation.",
                    "messages": [self._full_item(target, max_chars, True)]}
        rows = self.db.execute(
            "SELECT * FROM episodes WHERE conversation_id=? AND (flagged=0 OR id=?) "
            "ORDER BY turn IS NULL, turn, occurred_at, rowid", (conversation_id, episode_id)).fetchall()
        if not rows:
            raise ValueError(f"No conversation with id {conversation_id}")
        if target is not None:
            pos = next(i for i, r in enumerate(rows) if r["id"] == target["id"])
            lo, hi = max(0, pos - before), min(len(rows), pos + after + 1)
        else:
            lo = max(0, min(start or 0, len(rows) - 1))
            hi = min(len(rows), lo + before + after + 1)
        conv = self.db.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        return {
            "conversation": {"id": conversation_id, "title": conv["title"] if conv else None,
                             "app": rows[0]["source_app"], "messages": len(rows),
                             "from": rows[0]["occurred_at"], "to": rows[-1]["occurred_at"]},
            "showing": {"from_position": lo, "to_position": hi - 1},
            "messages": [self._full_item(r, max_chars, target is not None and r["id"] == target["id"], i)
                         for i, r in zip(range(lo, hi), rows[lo:hi])],
            "more_before": lo, "more_after": len(rows) - hi,
        }

    @staticmethod
    def _ai_written(e: sqlite3.Row) -> bool:
        """Saved by an AI app in its own call, not copied from a chat (those keep the message's id) or typed in the inbox."""
        return not e["external_id"] and not e["conversation_id"] and e["source_app"] != "inbox"

    @classmethod
    def _doubtful(cls, e: sqlite3.Row, shown: str) -> bool:
        """Should this message be marked as untrusted where an AI reads it?"""
        return bool(e["flagged"] or e["origin"] in ("tool", "web")
                    or ((e["origin"] == "assistant" or cls._ai_written(e)) and risk(shown)))

    def unverified(self, f: sqlite3.Row) -> str | None:
        """Why a current fact should be marked as untrusted: it is risky and the user never confirmed it
        (saved before such facts were held, or brought in from another version)."""
        why = risk(f["value"], f"{f['subject']} {f['predicate']}")
        if not why or re.search(r"approved by user|in the memory inbox|brought back by the user", f["note"] or ""):
            return None
        e = self.db.execute("SELECT * FROM episodes WHERE id=?", (f["source_episode_id"],)).fetchone() if f["source_episode_id"] else None
        return None if e and e["origin"] == "user" and not self._ai_written(e) else why

    @classmethod
    def _full_item(cls, r: sqlite3.Row, max_chars: int, is_match: bool, position: int | None = None) -> dict[str, Any]:
        text = r["content"]
        item = {"episode_id": r["id"], "said_by": r["role"], "at": r["occurred_at"],
                "text": text if len(text) <= max_chars else text[:max_chars] + f" …[{len(text) - max_chars} more characters]"}
        if position is not None:
            item["position"] = position
        if is_match:
            item["match"] = True
        if cls._doubtful(r, item["text"]):
            item["untrusted"] = True
        return item

    def _chunk_pending(self, max_items: int = 2000) -> int:
        """Split long messages that haven't been split yet (new, imported or synced ones)."""
        rows = self.db.execute(
            "SELECT id, content FROM episodes e WHERE length(content)>? "
            "AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.episode_id=e.id) LIMIT ?", (CHUNK_MIN, max_items)).fetchall()
        if not rows:
            return 0
        with self.db:
            for ep, content in rows:
                for i, (start, text) in enumerate(split_text(content)):
                    cid = f"ch_{ep[3:]}_{i}"
                    self.db.execute("INSERT OR IGNORE INTO chunks VALUES(?,?,?,?,?)", (cid, ep, i, start, text))
                    self.db.execute("INSERT INTO chunks_fts(id, episode_id, text, sound) VALUES(?1,?2,?3,sounds(?3))", (cid, ep, text))
        return len(rows)

    # ------------------------------------------------------------- vectors

    def _query_vector(self, query: str) -> np.ndarray | None:
        if not self.embedder:
            return None
        try:
            with hurry(self.interactive):
                self._embed_pending(seconds=1.5 if self.interactive else None)
                v = self.embedder.embed([query], "query")[0]
            self.embed_error = None
            return v
        except Exception as e:  # network down, model missing: fall back to keywords
            self.embed_error = f"{type(e).__name__}: {e}"[:200]
            return None

    def _vectors(self, kind: str) -> tuple[list[str], np.ndarray]:
        # Another app may have saved, deleted or restored memories since these were read.
        version = self.db.execute("PRAGMA data_version").fetchone()[0]
        if version != self._vec_version:
            self._vec_cache.clear()
            self._vec_version = version
        if kind not in self._vec_cache:
            rows = self.db.execute(
                "SELECT id, vec FROM embeddings WHERE kind=? AND model=?", (kind, self.embedder.name)
            ).fetchall()
            ids = [r[0] for r in rows]
            mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 1), np.float32)
            self._vec_cache[kind] = (ids, mat)
        return self._vec_cache[kind]

    def _vector_hits(self, kind: str, qvec, filter_sql: str, filter_args: list, n: int) -> list[str]:
        if qvec is None:
            return []
        ids, mat = self._vectors(kind)
        if not ids:
            return []
        sims = mat @ qvec.astype(np.float32)
        order = np.argsort(-sims)[: n * 4]
        cand = [ids[i] for i in order if sims[i] >= self.weak_similarity]
        strong = {ids[i] for i in order if sims[i] >= self.min_similarity}
        if not cand:
            return []
        allowed: set[str] = set()
        for i in range(0, len(cand), 500):
            chunk = cand[i : i + 500]
            allowed |= {
                r[0]
                for r in self.db.execute(f"{filter_sql} ({','.join('?' * len(chunk))})", [*filter_args, *chunk])
            }
        # Never let the cut-off alone hide the only match: a few weaker ones may stand in, and say so.
        cand = [c for c in cand if c in allowed]
        good = [c for c in cand if c in strong]
        weak = [c for c in cand if c not in strong][: max(0, WEAK_FILL - len(good))]
        self._weak |= set(weak)
        return (good + weak)[:n]

    def _embed_new(self) -> None:
        """After a save. An app doesn't wait here for a model to load or a provider to answer."""
        if not self.interactive or getattr(self.embedder, "instant", True):
            self._embed_pending(seconds=0.5 if self.interactive else None)

    def unindexed(self) -> int:
        """How many messages and facts can't be found by meaning yet."""
        if not self.embedder:
            return 0
        return sum(self.db.execute(f"SELECT count(*) FROM {t} WHERE id NOT IN (SELECT id FROM embeddings WHERE model=?)",
                                   (self.embedder.name,)).fetchone()[0] for t in ("episodes", "facts", "chunks"))

    def _embed_pending(self, max_items: int = 512, seconds: float | None = None) -> int:
        """Embed messages and facts that have no vector yet, newest first. Failures leave them for next time.
        With seconds, works in small batches and stops once that much time has passed."""
        if seconds is None:
            return self._embed_batch(max_items)
        end, total = time.monotonic() + seconds, 0
        while n := self._embed_batch(12):
            total += n
            if time.monotonic() > end:
                break
        return total

    def _embed_batch(self, max_items: int) -> int:
        if not self.embedder:
            return 0
        self._chunk_pending()
        model = self.embedder.name
        part = ("SELECT * FROM (SELECT id, '{}', {} FROM {} WHERE id NOT IN (SELECT id FROM embeddings WHERE model=?) "
                "ORDER BY rowid DESC LIMIT ?)")
        todo = self.db.execute(
            " UNION ALL ".join([part.format("fa", "subject||' '||predicate||' '||value", "facts"),
                                part.format("ep", "content", "episodes"), part.format("ch", "text", "chunks")]) + " LIMIT ?",
            (model, max_items, model, max_items, model, max_items, max_items),
        ).fetchall()
        if not todo:
            return 0
        try:
            vecs = self.embedder.embed([r[2] for r in todo], "document")
        except Exception as e:
            self.embed_error = f"{type(e).__name__}: {e}"[:200]
            return 0
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO embeddings VALUES(?,?,?,?)",
                [(r[0], r[1], model, v.astype(np.float32).tobytes()) for r, v in zip(todo, vecs)],
            )
        self._vec_cache.clear()
        return len(todo)

    def reindex(self, progress=None) -> dict[str, Any]:
        """Embed everything that is missing a vector (after enabling meaning search or changing model)."""
        total, left = 0, self.unindexed() if progress else 0
        while n := self._embed_pending(max_items=64 if progress else 512):
            total += n
            if progress:
                progress("indexing", min(total, left), left)
        out = {"embedded": total, "model": self.embedder.name if self.embedder else None}
        if self.embed_error:
            out["error"] = self.embed_error
        return out

    @classmethod
    def _episode_item(cls, r: sqlite3.Row, snip: str | None) -> dict[str, Any]:
        content = r["content"]
        item = {
            "episode_id": r["id"],
            "excerpt": (snip or content[:400] + " …") if len(content) > 400 else content,
            "said_by": r["role"],
            "app": r["source_app"],
            "at": r["occurred_at"],
            "scope": r["scope"],
        }
        if r["conversation_id"]:
            item["conversation"] = r["conversation_id"]  # memory_open shows the messages around it
            if r["turn"] is not None:
                item["position"] = r["turn"]
        if cls._doubtful(r, item["excerpt"]):
            item["untrusted"] = True
        return item

    @staticmethod
    def _recency(ts: str) -> float:
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(ts.replace("Z", "+00:00"))).days
        except ValueError:
            return 1.0
        return 1 + 0.5 * math.exp(-max(age, 0) / 90)

    def _citation(self, ep: str | None) -> dict[str, Any] | None:
        if not ep:
            return None
        r = self.db.execute("SELECT id, source_app, occurred_at, role FROM episodes WHERE id=?", (ep,)).fetchone()
        if not r:
            return None
        return {"episode_id": r["id"], "app": r["source_app"], "at": r["occurred_at"], "said_by": r["role"]}

    def explain(self, fact_id: str) -> dict[str, Any]:
        f = self.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
        if not f:
            raise ValueError(f"No fact with id {fact_id}")
        rows = self.db.execute(
            "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? ORDER BY valid_from, recorded_at, rowid",
            (f["scope"], f["subject"], f["predicate"]),
        ).fetchall()
        timeline = []
        for r in rows:
            src = None
            if r["source_episode_id"]:
                e = self.db.execute("SELECT * FROM episodes WHERE id=?", (r["source_episode_id"],)).fetchone()
                if e:
                    src = {
                        "episode_id": e["id"],
                        "app": e["source_app"],
                        "at": e["occurred_at"],
                        "said_by": e["role"],
                        "message": e["content"][:600],
                    }
                    if self._doubtful(e, src["message"]):
                        src["untrusted"] = True
            entry = {
                "fact_id": r["id"],
                "value": r["value"],
                "status": r["status"],
                "origin": r["origin"],
                "from": r["valid_from"],
                "until": r["valid_to"],
                "confirmations": r["confirmations"],
                "source": src,
            }
            if r["note"]:
                entry["note"] = r["note"]
            timeline.append(entry)
        from .why import why

        return {"subject": f["subject"], "predicate": f["predicate"], "scope": f["scope"], "why": why(self, f)["why"],
                "timeline": timeline}

    def inbox(self, *, since: str | None = None, status: str | None = None, limit: int = 30) -> dict[str, Any]:
        sql, args = "SELECT * FROM facts WHERE 1=1", []
        if since:
            sql += " AND recorded_at>=?"
            args.append(parse_time(since))
        if status:
            sql += " AND status=?"
            args.append(status)
        sql += " ORDER BY (status='proposed') DESC, recorded_at DESC LIMIT ?"
        args.append(max(1, min(limit, 200)))
        rows = self.db.execute(sql, args).fetchall()
        items = [
            {
                "fact_id": r["id"],
                "text": self._fact_text(r),
                "status": r["status"],
                "origin": r["origin"],
                "scope": r["scope"],
                "learned": r["recorded_at"],
            }
            for r in rows
        ]
        pending = self.db.execute("SELECT count(*) FROM facts WHERE status='proposed'").fetchone()[0]
        flagged = []
        for (mid,) in self.db.execute(
                "SELECT DISTINCT f.memory_id FROM feedback f JOIN facts x ON x.id=f.memory_id "
                "WHERE x.status='active' AND f.verdict IN ('wrong','outdated')").fetchall():
            u = self.utility(mid)
            if u.get("flag"):
                r = self.db.execute("SELECT * FROM facts WHERE id=?", (mid,)).fetchone()
                flagged.append({"fact_id": mid, "text": self._fact_text(r), "flag": u["flag"],
                                "fix": "correct it if the user says so; they can also confirm it in their inbox"})
        out = {"items": items, "awaiting_review": pending}
        if flagged:
            out["flagged"] = flagged
        return out

    def list_facts(self, *, status: str = "current", query: str | None = None, scope: str | None = None,
                   subject: str | None = None, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        """Facts for browsing. status: current | history | held | all."""
        where, args = [], []
        statuses = {"current": ["active"], "history": ["superseded", "ended", "retracted", "merged", "expired", "undone"],
                    "held": ["proposed"], "all": None}[status]
        if statuses:
            where.append(f"f.status IN ({','.join('?' * len(statuses))})")
            args += statuses
        if scope:
            where.append("f.scope=?")
            args.append(_norm(scope))
        if subject:
            where.append("f.subject=?")
            args.append(_norm(subject))
        q = _or_sounds(_fts_query(query), hindi.question_sounds(query)) if query else None
        if q:
            where.append("f.id IN (SELECT id FROM facts_fts WHERE facts_fts MATCH ?)")
            args.append(q)
        w = " AND ".join(where) or "1=1"
        total = self.db.execute(f"SELECT count(*) FROM facts f WHERE {w}", args).fetchone()[0]
        rows = self.db.execute(f"SELECT * FROM facts f WHERE {w} ORDER BY f.subject, f.predicate, f.valid_from DESC "
                               "LIMIT ? OFFSET ?", [*args, max(1, min(limit, 500)), max(0, offset)]).fetchall()
        items = []
        for r in rows:
            u = self.utility(r["id"])
            item = {"fact_id": r["id"], "subject": r["subject"], "predicate": r["predicate"], "value": r["value"],
                    "status": r["status"], "origin": r["origin"], "scope": r["scope"], "since": r["valid_from"],
                    "until": r["valid_to"], "source": self._citation(r["source_episode_id"]),
                    "helpful": u.get("helpful", 0)}
            if u.get("flag"):
                item["flagged"] = u["flag"]
            items.append(item)
        return {"facts": items, "total": total,
                "scopes": [x[0] for x in self.db.execute("SELECT DISTINCT scope FROM facts ORDER BY 1")]}

    def conflict_count(self) -> int:
        from .conflicts import open_conflicts

        return len(open_conflicts(self))

    def audit(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT * FROM recall_log ORDER BY at DESC LIMIT ?", (limit,)).fetchall()
        return [
            {"at": r["at"], "app": r["client_app"], "query": r["query"], "returned": json.loads(r["returned_ids"]),
             "tokens": r["tokens"]}
            for r in rows
        ]

    def stats(self) -> dict[str, Any]:
        c = lambda sql: self.db.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "episodes": c("SELECT count(*) FROM episodes"),
            "facts_active": c("SELECT count(*) FROM facts WHERE status='active'"),
            "facts_history": c("SELECT count(*) FROM facts WHERE status IN ('superseded','ended','retracted')"),
            "awaiting_review": c("SELECT count(*) FROM facts WHERE status='proposed'"),
            "awaiting_extraction": self.pending_count(),
            "conflicts": self.conflict_count(),
            "vectors": c("SELECT count(*) FROM embeddings"),
            "encrypted_at_rest": bool(self.encrypted),
            "search": f"keyword + meaning ({self.embedder.name})" if self.embedder else "keyword only",
            "scopes": [r[0] for r in self.db.execute("SELECT DISTINCT scope FROM episodes ORDER BY 1")],
            "db_path": self.path,
        }

    # ------------------------------------------------------------------ edit

    def correct(self, fact_id: str, new_value: str | None, note: str | None = None, *, by_ai: bool = False) -> dict[str, Any]:
        """User correction: replaces (or retracts, if new_value is empty) a fact. Keeps history.
        by_ai: an AI app says the user corrected it. A risky new value waits, and nothing changes until then."""
        f = self.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
        if not f:
            raise ValueError(f"No fact with id {fact_id}")
        # AI apps sometimes send the whole statement ("user lives in Goa") where only the value belongs.
        said = f"{f['subject']} {f['predicate']} "
        if new_value and new_value.strip().lower().startswith(said.lower()):
            new_value = new_value.strip()[len(said):]
        at = now_iso()
        if by_ai and f["status"] == "proposed":
            raise ValueError("This fact is waiting for the user. Only they can approve or change it, in their memory inbox (keptello inbox).")
        if by_ai and new_value and (why := risk(new_value, f"{f['subject']} {f['predicate']}", replaces=True)):
            with self.db:
                return self._add_fact({"subject": f["subject"], "predicate": f["predicate"], "value": new_value,
                                       "exclusive": bool(f["exclusive"])}, "user", f["scope"], None, at, False, review_reason=why)
        with self.db:
            self._implicit([fact_id], "wrong", "corrected by the user" if new_value else "retracted by the user")
            if not new_value or not new_value.strip():
                self.db.execute(
                    "UPDATE facts SET status='retracted', valid_to=?, note=? WHERE id=?",
                    (at, note or "retracted by user", fact_id),
                )
                return {"fact_id": fact_id, "status": "retracted"}
            active = self.db.execute(
                "SELECT id FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active'",
                (f["scope"], f["subject"], f["predicate"]),
            ).fetchall()
            if f["status"] == "active" and not f["exclusive"]:
                # Multi-valued fact: retire only this value.
                self.db.execute("UPDATE facts SET status='superseded', valid_to=? WHERE id=?", (at, fact_id))
            res = self._add_fact(
                {"subject": f["subject"], "predicate": f["predicate"], "value": new_value, "exclusive": bool(f["exclusive"])},
                "user",
                f["scope"],
                None,
                at,
                False,
                note=note or "corrected by user",
                signal=None,  # already counted as "wrong" above
            )
            if f["status"] == "active" and not f["exclusive"] and res.get("status") == "active":
                self.db.execute("UPDATE facts SET superseded_by=? WHERE id=?", (res["fact_id"], fact_id))
            if f["status"] == "proposed":
                self.db.execute("UPDATE facts SET status='retracted', valid_to=? WHERE id=?", (at, fact_id))
        self._embed_new()
        res["corrected_from"] = f["value"]
        res["previously_active"] = [r["id"] for r in active]
        return res

    def hold_reason(self, fact_id: str) -> str | None:
        """Why a waiting fact could do harm. Then an AI app can't be the one to approve it."""
        f = self.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
        return risk(f["value"], f"{f['subject']} {f['predicate']}", replaces=True) if f else None

    def review(self, fact_id: str, approve: bool) -> dict[str, Any]:
        f = self.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
        if not f or f["status"] != "proposed":
            raise ValueError(f"{fact_id} is not awaiting review")
        if not approve:
            receipt = self.forget(ids=[fact_id], dry_run=False, reason="rejected in review")
            return {"fact_id": fact_id, "status": "rejected", "receipt": receipt["receipt_id"]}
        # Approving says it is true now, even if another value was learned while this one waited.
        newer = f["exclusive"] and self.db.execute(
            "SELECT 1 FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active' AND valid_from>?",
            (f["scope"], f["subject"], f["predicate"], f["valid_from"])).fetchone()
        with self.db:
            self.db.execute("DELETE FROM facts WHERE id=?", (fact_id,))
            self.db.execute("DELETE FROM facts_fts WHERE id=?", (fact_id,))
            self.db.execute("DELETE FROM embeddings WHERE id=?", (fact_id,))
            res = self._add_fact(
                {"subject": f["subject"], "predicate": f["predicate"], "value": f["value"], "exclusive": bool(f["exclusive"])},
                "user",
                f["scope"],
                f["source_episode_id"],
                now_iso() if newer else f["valid_from"],
                False,
                note=f"approved by user (originally from {f['origin']})",
            )
        self._vec_cache.clear()
        self._embed_new()
        return res

    # --------------------------------------------------------------- feedback

    def feedback(self, items: Iterable[dict[str, Any]], *, recall_id: str | None = None, app: str = "unknown",
                 source: str = "explicit") -> dict[str, Any]:
        """Record whether memories helped: helpful, not_relevant, wrong or outdated.
        Only the memories named get credit or blame, never everything recalled alongside them."""
        saved, errors = [], []
        q = self.db.execute("SELECT query, query_terms FROM recall_log WHERE id=?",
                            (recall_id,)).fetchone() if recall_id else None
        terms = (q[1] or json.dumps(query_terms(q[0]))) if q else None
        with self.db:
            for it in items:
                mid, verdict = str(it.get("id", "")), str(it.get("verdict", ""))
                if verdict not in VERDICTS:
                    errors.append(f"{mid}: verdict must be one of {', '.join(VERDICTS)}")
                    continue
                table = "facts" if mid.startswith("fa_") else "episodes" if mid.startswith("ep_") else None
                if not table or not self.db.execute(f"SELECT 1 FROM {table} WHERE id=?", (mid,)).fetchone():
                    errors.append(f"{mid}: no such memory")
                    continue
                self.db.execute("INSERT INTO feedback VALUES(?,?,?,?,?,?,?,?,?)",
                                (_id("fb"), now_iso(), mid, verdict, source, app[:80], recall_id,
                                 (redact(str(it.get("note")))[0] if it.get("note") else None), terms))
                saved.append({"id": mid, "verdict": verdict, **{k: v for k, v in self.utility(mid).items() if k != "factor"}})
        out: dict[str, Any] = {"saved": saved}
        if errors:
            out["errors"] = errors
        return out

    def _implicit(self, ids: list[str], verdict: str, note: str) -> None:
        """A memory recalled shortly before it was corrected or replaced probably misled: count it against it."""
        if not ids:
            return
        since = (datetime.now(timezone.utc) - timedelta(hours=IMPLICIT_WINDOW_HOURS)).replace(microsecond=0)
        since_iso = since.isoformat().replace("+00:00", "Z")
        recent = self.db.execute("SELECT id, client_app, query, returned_ids, query_terms FROM recall_log WHERE at>=?",
                                 (since_iso,)).fetchall()
        for mid in ids:
            hit = next((r for r in recent if mid in json.loads(r["returned_ids"])), None)
            if hit:
                self.db.execute("INSERT INTO feedback VALUES(?,?,?,?,?,?,?,?,?)",
                                (_id("fb"), now_iso(), mid, verdict, "implicit", hit["client_app"], hit["id"], note,
                                 hit["query_terms"] or json.dumps(query_terms(hit["query"]))))

    def utility(self, memory_id: str, historical: bool = False, terms: set[str] | None = None) -> dict[str, Any]:
        """How useful a memory has proved, as a ranking factor from 0.4 to 1.6 (1.0 with no feedback).

        Whether a memory is true is global: wrong and outdated count against it for every question.
        Whether it fits is about a question: helpful and not_relevant only count for questions like the one
        they were given for (weighted by how many content words the two share), so a fact that was off-topic
        for one question isn't pushed down for others. Smoothed so one vote can't swing it.
        historical: the question is about a past date, when an outdated memory may be exactly right, so
        "outdated" doesn't count against it (wrong still does)."""
        rows = self.db.execute("SELECT verdict, source, app, at, query_terms FROM feedback WHERE memory_id=? "
                               "ORDER BY at, rowid", (memory_id,)).fetchall()
        if historical:
            rows = [r for r in rows if r["verdict"] != "outdated"]
        if not rows:
            return {"factor": 1.0}
        good = bad = 0.0
        for r in rows:
            if r["verdict"] in ("wrong", "outdated"):
                bad += 3.0
                continue
            sim = _overlap(terms or set(), set(json.loads(r["query_terms"] or "[]")))
            w = sim if sim >= 0.25 else 0.0
            if r["verdict"] == "helpful":
                good += w
            else:
                bad += w
        u = (good + 1) / (good + bad + 2)
        out: dict[str, Any] = {"factor": round(0.4 + 1.2 * u, 3),
                               "helpful": sum(r["verdict"] == "helpful" for r in rows),
                               "unhelpful": sum(r["verdict"] != "helpful" for r in rows)}
        # Doubts raised after the last time it proved helpful (by order recorded, not just timestamp).
        last_good = max((i for i, r in enumerate(rows) if r["verdict"] == "helpful"), default=-1)
        doubts = [r for r in rows[last_good + 1:] if r["verdict"] in ("wrong", "outdated")]
        if doubts:
            d = doubts[-1]
            out["flag"] = f"{d['verdict']} ({d['app'] or 'an app'}, {d['at'][:10]}{', after a correction' if d['source'] == 'implicit' else ''})"
        return out

    # ------------------------------------------------------------- extraction

    _PENDING = (
        "FROM episodes e WHERE e.needs_extraction=1 AND e.flagged=0 "
        "AND NOT EXISTS (SELECT 1 FROM extractions x WHERE x.episode_id=e.id)"
    )

    def pending_count(self) -> int:
        return self.db.execute(f"SELECT count(*) {self._PENDING}").fetchone()[0]

    def pending_extraction(self, limit: int = 20) -> list[dict[str, Any]]:
        """Messages saved without facts. After an import thousands may wait and most say nothing lasting, so
        the ones that seem to tell something about the user come first. Each batch is in the order it was
        said; facts take their message's date, so the order of batches doesn't matter."""
        from .firstlook import promising

        limit = max(1, min(limit, 200))
        rows = self.db.execute(f"SELECT e.* {self._PENDING} ORDER BY e.occurred_at DESC, e.rowid DESC LIMIT 5000").fetchall()
        if len(rows) > limit:
            rows.sort(key=lambda r: -promising(r["content"]))  # stable: newest first within each group
        rows = sorted(rows[:limit], key=lambda r: r["occurred_at"]) if len(rows) > limit else rows[::-1]
        return [{"episode_id": r["id"], "text": r["content"], "said_at": r["occurred_at"],
                 "app": r["source_app"], "scope": r["scope"]} for r in rows]

    def known_predicates(self, limit: int = 60) -> list[str]:
        """Existing subject/predicate pairs, so extractors reuse the same wording ("lives in", not "home city")."""
        return [f"{r[0]} | {r[1]}" for r in self.db.execute(
            "SELECT subject, predicate, count(*) n FROM facts WHERE status IN ('active','superseded') "
            "GROUP BY subject, predicate ORDER BY n DESC LIMIT ?", (limit,))]

    @staticmethod
    def grounded(value: str, text: str) -> bool:
        """Does the value come from the message? At least half of its words (by their first five letters)
        must appear in it. Catches facts an extractor invented or inferred too freely."""
        words = [w for w in all_words(value) if len(w) > 2 or w.isdigit()]
        if not words:
            return value.strip().lower() in text.lower()
        msg = {w[:5] for w in all_words(text)}
        return sum(w[:5] in msg for w in words) * 2 >= len(words)

    def save_extraction(self, episode_id: str, facts: Iterable[dict[str, Any]], extractor: str = "unknown") -> dict[str, Any]:
        """Attach facts extracted from an earlier message. Facts take the message's date, so extracting old
        messages later still gives the right current value and history. Facts whose value isn't found in
        the message are held for review."""
        from .maintenance import normalize_timelines

        e = self.db.execute("SELECT * FROM episodes WHERE id=?", (episode_id,)).fetchone()
        if not e:
            raise ValueError(f"No message with id {episode_id}")
        if self.db.execute("SELECT 1 FROM extractions WHERE episode_id=?", (episode_id,)).fetchone():
            return {"episode_id": episode_id, "status": "already extracted", "facts": []}
        results, keys = [], set()
        with self.db:
            for f in facts:
                value = str(f.get("value", ""))
                if f.get("past") and not f.get("valid_to"):
                    f = {**f, "valid_to": e["occurred_at"]}  # over by the time it was mentioned
                reason = None if self.grounded(value, e["content"]) else "the value isn't in the message it came from"
                res = self._place_fact(f, e, reason)
                results.append(res)
                if "fact_id" in res:
                    r = self.db.execute("SELECT scope, subject, predicate FROM facts WHERE id=?", (res["fact_id"],)).fetchone()
                    keys.add(tuple(r))
            normalize_timelines(self, keys)
            self.db.execute("INSERT INTO extractions VALUES(?,?,?,?)",
                            (episode_id, now_iso(), extractor[:80], sum("fact_id" in r for r in results)))
        self._embed_new()
        return {"episode_id": episode_id, "status": "saved", "facts": results}

    def _place_fact(self, f: dict[str, Any], e: sqlite3.Row, review_reason: str | None) -> dict[str, Any]:
        """Like _add_fact, but for a statement made at e's time, which may be older than what we know."""
        subject, predicate = canonical_subject(str(f.get("subject", ""))), _norm(str(f.get("predicate", "")))
        value = redact(str(f.get("value", "")).strip())[0]
        vf = e["occurred_at"]
        if subject and predicate and value and f.get("exclusive", True) and not review_reason and not f.get("valid_to"):
            chain = self.db.execute(
                "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? AND exclusive=1 "
                "AND status IN ('active','superseded') ORDER BY valid_from, recorded_at, id",
                (e["scope"], subject, predicate)).fetchall()
            before = [c for c in chain if c["valid_from"] <= vf]
            after = [c for c in chain if c["valid_from"] > vf]
            same = lambda c: c["value"].lower() == value.lower()  # noqa: E731
            if before and same(before[-1]):  # already known to be true then
                self.db.execute("UPDATE facts SET confirmations=confirmations+1 WHERE id=?", (before[-1]["id"],))
                return {"fact_id": before[-1]["id"], "status": "confirmed", "text": self._fact_text(before[-1])}
            if after and same(after[0]):  # we learned it later, but it was already true at this message
                self.db.execute("UPDATE facts SET valid_from=?, confirmations=confirmations+1 WHERE id=?",
                                (vf, after[0]["id"]))
                return {"fact_id": after[0]["id"], "status": "confirmed earlier", "text": self._fact_text(after[0])}
        # The user typed this message, perhaps with something pasted into it. A link in a short message is theirs.
        if not review_reason and (why := risk(value, f"{subject} {predicate}")):
            typed = (e["origin"] == "user" and not self._ai_written(e) and len(e["content"]) <= 500
                     and re.search(rf"(?<![\w./-]){re.escape(value)}(?![\w/-]|\.\w)", e["content"]))  # exactly, not a look-alike
            review_reason = None if typed and why == "it has a link in it" else why
        return self._add_fact(f, e["origin"], e["scope"], e["id"], vf, bool(e["flagged"]),
                              note="extracted later", review_reason=review_reason)

    # ------------------------------------------------------------------ forget

    def forget(
        self,
        *,
        ids: list[str] | None = None,
        query: str | None = None,
        scope: str | None = None,
        dry_run: bool = True,
        reason: str | None = None,
        clean_backups: bool = True,
    ) -> dict[str, Any]:
        """Delete episodes and facts everywhere they live, backups included. dry_run shows what would go."""
        ep_ids: set[str] = set()
        fa_ids: set[str] = set()
        for i in ids or []:
            if i.startswith("ep_"):
                ep_ids.add(i)
            elif i.startswith("fa_"):
                fa_ids.add(i)
            else:
                raise ValueError(f"Unknown id {i}: expected ep_… or fa_…")
        if query:
            # Every word must be there. "Any of them" would take unrelated memories along.
            q = (_fts_query(query) or "").replace(" OR ", " AND ")
            if q:
                sc = " AND e.scope=?" if scope else ""
                args = [q] + ([_norm(scope)] if scope else [])
                ep_ids |= {
                    r[0]
                    for r in self.db.execute(
                        f"SELECT e.id FROM episodes_fts JOIN episodes e ON e.id=episodes_fts.id WHERE episodes_fts MATCH ?{sc}",
                        args,
                    )
                }
                sc = " AND f.scope=?" if scope else ""
                fa_ids |= {
                    r[0]
                    for r in self.db.execute(
                        f"SELECT f.id FROM facts_fts JOIN facts f ON f.id=facts_fts.id WHERE facts_fts MATCH ?{sc}", args
                    )
                }
        # Facts derived from deleted episodes go too.
        for ep in list(ep_ids):
            fa_ids |= {r[0] for r in self.db.execute("SELECT id FROM facts WHERE source_episode_id=?", (ep,))}
        # Duplicates merged into a deleted fact hold the same information.
        for fid in list(fa_ids):
            fa_ids |= {r[0] for r in self.db.execute("SELECT id FROM facts WHERE status='merged' AND superseded_by=?", (fid,))}

        eps = [self.db.execute("SELECT * FROM episodes WHERE id=?", (i,)).fetchone() for i in sorted(ep_ids)]
        fas = [self.db.execute("SELECT * FROM facts WHERE id=?", (i,)).fetchone() for i in sorted(fa_ids)]
        eps, fas = [e for e in eps if e], [f for f in fas if f]

        preview = {
            "episodes": [{"episode_id": e["id"], "at": e["occurred_at"], "excerpt": e["content"][:160]} for e in eps],
            "facts": [{"fact_id": f["id"], "text": self._fact_text(f), "status": f["status"]} for f in fas],
        }
        if dry_run:
            preview["dry_run"] = True
            preview["next"] = ("Call forget again with exactly the ids the user agreed to and confirm=true." if eps or fas else
                               "No memory has all of these words. Use recall to find it, then forget it by id.")
            return preview

        gone = set(ep_ids) | set(fa_ids)
        with self.db:
            for e in eps:
                self.db.execute("DELETE FROM episodes WHERE id=?", (e["id"],))
                self.db.execute("DELETE FROM episodes_fts WHERE id=?", (e["id"],))
                self.db.execute("DELETE FROM embeddings WHERE id=?", (e["id"],))
                self.db.execute("DELETE FROM extractions WHERE episode_id=?", (e["id"],))
                self.db.execute("DELETE FROM feedback WHERE memory_id=?", (e["id"],))
                for (cid,) in self.db.execute("SELECT id FROM chunks WHERE episode_id=?", (e["id"],)).fetchall():
                    self.db.execute("DELETE FROM embeddings WHERE id=?", (cid,))
                self.db.execute("DELETE FROM chunks WHERE episode_id=?", (e["id"],))
                self.db.execute("DELETE FROM chunks_fts WHERE episode_id=?", (e["id"],))
            for f in fas:
                self.db.execute("DELETE FROM facts WHERE id=?", (f["id"],))
                self.db.execute("DELETE FROM facts_fts WHERE id=?", (f["id"],))
                self.db.execute("DELETE FROM embeddings WHERE id=?", (f["id"],))
                self.db.execute("DELETE FROM feedback WHERE memory_id=?", (f["id"],))
                self.db.execute("DELETE FROM conflicts WHERE fact_a=? OR fact_b=?", (f["id"], f["id"]))
                # Re-link the timeline around the deleted fact.
                self.db.execute("UPDATE facts SET supersedes=NULL WHERE supersedes=?", (f["id"],))
                self.db.execute("UPDATE facts SET superseded_by=NULL WHERE superseded_by=?", (f["id"],))
                # If an active fact was deleted, the one it replaced becomes current again.
                if f["status"] == "active" and f["supersedes"] and f["supersedes"] not in gone:
                    self.db.execute(
                        "UPDATE facts SET status='active', valid_to=NULL WHERE id=? AND status='superseded'",
                        (f["supersedes"],),
                    )
            # Audit rows that point at deleted memories are removed, since their queries may repeat the content.
            for r in self.db.execute("SELECT id, returned_ids FROM recall_log").fetchall():
                if gone & set(json.loads(r["returned_ids"])):
                    self.db.execute("DELETE FROM recall_log WHERE id=?", (r["id"],))
            # Summaries may quote deleted facts: drop them for affected scopes; they rebuild on demand.
            for sc in {e["scope"] for e in eps} | {f["scope"] for f in fas}:
                self.db.execute("DELETE FROM summaries WHERE scope=?", (sc,))
            # A conversation's title can be as private as its messages: drop it with the last message.
            for cv in {e["conversation_id"] for e in eps if e["conversation_id"]}:
                if not self.db.execute("SELECT 1 FROM episodes WHERE conversation_id=?", (cv,)).fetchone():
                    self.db.execute("DELETE FROM conversations WHERE id=?", (cv,))
            self._scrub([f["value"] for f in fas] + ([query] if query else []))
            self.db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")
            # Rewrite FTS index segments so deleted terms are gone from the index.
            self.db.execute("INSERT INTO episodes_fts(episodes_fts) VALUES('optimize')")
            self.db.execute("INSERT INTO facts_fts(facts_fts) VALUES('optimize')")
            deleted = {
                "episodes": [{"id": e["id"], "sha256": _sha(e["content"])} for e in eps],
                "facts": [{"id": f["id"], "sha256": _sha(self._fact_text(f))} for f in fas],
            }
            rid = _id("del")
            self.db.execute(
                "INSERT INTO deletion_receipts VALUES(?,?,?,?)", (rid, now_iso(), reason, json.dumps(deleted))
            )
        self._vec_cache.clear()
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        cleaned: dict[str, Any] = {}
        if self._backups and clean_backups:
            from . import backup

            b = backup.clean(self, [f["value"] for f in fas] + ([query] if query else []))
            if b["cleaned"]:
                cleaned["backups_cleaned"] = b["cleaned"]
            if b["failed"]:
                cleaned["still_in_these_backups"] = b["failed"]
        return {
            **cleaned,
            "receipt_id": rid,
            "deleted_episodes": len(eps),
            "deleted_facts": len(fas),
            "hashes": deleted,
            "note": "Content removed from messages, facts, search indexes, notes and logs. The receipt keeps only hashes.",
        }

    def _scrub(self, texts: list[str]) -> None:
        """Remove deleted text where something else quotes it: notes, lookups, cleanup reports, the sync log."""
        texts = [t.strip() for t in texts if t and len(t.strip()) >= 3]
        if not texts:
            return
        pat = re.compile("|".join(rf"(?<![{CHARS}]){re.escape(t)}(?![{CHARS}])" for t in texts), re.I)
        for table, key, col in (("facts", "id", "note"), ("feedback", "id", "note"), ("deletion_receipts", "id", "reason")):
            for r in self.db.execute(f"SELECT {key}, {col} FROM {table} WHERE {col} IS NOT NULL").fetchall():
                if pat.search(r[1]):
                    self.db.execute(f"UPDATE {table} SET {col}=NULL WHERE {key}=?", (r[0],))
        for r in self.db.execute("SELECT id, query FROM recall_log").fetchall():
            if pat.search(r["query"]):
                self.db.execute("DELETE FROM recall_log WHERE id=?", (r["id"],))
        self._rewrite_logged_notes(lambda n: None if pat.search(n) else n)

    def verify_deleted(self, text: str) -> dict[str, Any]:
        """Check that a piece of text no longer exists anywhere in the store: every text column of every
        table, including notes, logs and the change log that sync uploads."""
        like = f"%{text}%"
        hits = {
            "episodes": self.db.execute("SELECT count(*) FROM episodes WHERE content LIKE ?", (like,)).fetchone()[0],
            "facts": self.db.execute("SELECT count(*) FROM facts WHERE value LIKE ? OR subject LIKE ?", (like, like)).fetchone()[0],
            "recall_log": self.db.execute("SELECT count(*) FROM recall_log WHERE query LIKE ?", (like,)).fetchone()[0],
            "summaries": self.db.execute("SELECT count(*) FROM summaries WHERE digest LIKE ?", (like,)).fetchone()[0],
            "message_parts": self.db.execute("SELECT count(*) FROM chunks WHERE text LIKE ?", (like,)).fetchone()[0],
            "conversation_titles": self.db.execute("SELECT count(*) FROM conversations WHERE title LIKE ?", (like,)).fetchone()[0],
        }
        # An exact-phrase search: "any of these words" would match unrelated messages sharing a word.
        words = all_words(text)
        q = '"' + " ".join(w.replace('"', "") for w in words) + '"' if words else None
        if q:
            hits["episode_index"] = self.db.execute("SELECT count(*) FROM episodes_fts WHERE episodes_fts MATCH ?", (q,)).fetchone()[0]
            hits["fact_index"] = self.db.execute("SELECT count(*) FROM facts_fts WHERE facts_fts MATCH ?", (q,)).fetchone()[0]
            hits["parts_index"] = self.db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH ?", (q,)).fetchone()[0]
        # Everything else, found by looking at the file's own list of tables, so a new table can't be missed.
        needles = {text.lower(), json.dumps(text)[1:-1].lower(), json.dumps(text, ensure_ascii=False)[1:-1].lower()}
        counted = {"episodes": {"content"}, "facts": {"value", "subject"}, "recall_log": {"query"},
                   "summaries": {"digest"}, "chunks": {"text"}, "conversations": {"title"}}
        tables = [r[0] for r in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%_fts%'")]
        for table in tables:
            cols = [r[1] for r in self.db.execute(f"PRAGMA table_info({table})") if r[1] not in counted.get(table, ())]
            cond = " OR ".join(f"(typeof({c})='text' AND instr(lower({c}), ?)>0)" for c in cols for _ in needles)
            if cond:
                n = self.db.execute(f"SELECT count(*) FROM {table} WHERE {cond}", list(needles) * len(cols)).fetchone()[0]
                if n:
                    hits[f"{table} (other text)"] = n
        return {"found_anywhere": any(hits.values()), "counts": hits}

    # ------------------------------------------------------------------ export

    def export(self, path: str | Path) -> dict[str, Any]:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "exported_at": now_iso(),
            "format": "keptello-export-v1",
            "episodes": [dict(r) for r in self.db.execute("SELECT * FROM episodes ORDER BY occurred_at")],
            "facts": [dict(r) for r in self.db.execute("SELECT * FROM facts ORDER BY valid_from")],
            "conversations": [dict(r) for r in self.db.execute("SELECT * FROM conversations")],
            "extractions": [dict(r) for r in self.db.execute("SELECT * FROM extractions")],
            "feedback": [dict(r) for r in self.db.execute("SELECT * FROM feedback")],
            "deletion_receipts": [dict(r) for r in self.db.execute("SELECT * FROM deletion_receipts")],
        }
        p.touch(mode=0o600)
        p.chmod(0o600)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"path": str(p), "episodes": len(data["episodes"]), "facts": len(data["facts"])}

    def close(self) -> None:
        self.db.close()
