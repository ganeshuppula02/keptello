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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from . import dbcrypt, oplog
from .embed import Embedder
from .safety import TRUST_RANK, looks_like_injection, normalize_origin, redact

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
CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(id UNINDEXED, content, tokenize='porter unicode61');

CREATE TABLE IF NOT EXISTS facts(
  id TEXT PRIMARY KEY,
  subject TEXT NOT NULL,
  predicate TEXT NOT NULL,
  value TEXT NOT NULL,
  exclusive INTEGER NOT NULL DEFAULT 1,
  scope TEXT NOT NULL,
  origin TEXT NOT NULL,
  status TEXT NOT NULL,          -- active | superseded | retracted | proposed | merged | expired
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
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(id UNINDEXED, text, tokenize='porter unicode61');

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
"""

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
    words = [w for w in re.findall(r"[\w']+", text.lower()) if w not in STOPWORDS and len(w) > 1]
    if not words:
        return None
    return " OR ".join(f'"{w.replace(chr(34), "")}"' for w in dict.fromkeys(words))


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


RRF_K = 60  # reciprocal rank fusion constant

# Different ways people and models refer to the user all mean the same subject.
SUBJECT_ALIASES = {"i", "me", "myself", "the user", "user", "the human", "you (the user)", "my", "mine"}


def canonical_subject(s: str) -> str:
    s = _norm(s)
    return "user" if s in SUBJECT_ALIASES else s



class MemoryStore:
    def __init__(
        self,
        path: str | Path,
        embedder: Embedder | None = None,
        min_similarity: float | None = None,
        key: str | None | object = "auto",
    ):
        """key: "auto" finds the key (key file, env or OS keychain) when the file is encrypted;
        a string uses that key (a new file is created encrypted); None opens without encryption."""
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
            self.path = str(Path(self.path).expanduser())
        self.db = dbcrypt.connect(self.path, key)
        self.encrypted = type(self.db).__module__.startswith("sqlcipher3")
        # Overwrite deleted content on disk instead of leaving it in free pages.
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.executescript(SCHEMA)
        self._migrate()
        oplog.install(self.db)
        self.db.commit()
        self.embedder = embedder
        self.min_similarity = (
            min_similarity if min_similarity is not None else getattr(embedder, "min_similarity", 0.5)
        )
        self._vec_cache: dict[str, tuple[list[str], np.ndarray]] = {}
        self.embed_error: str | None = None
        if embedder:
            # Vectors from a different model can't be compared; drop them and re-embed lazily.
            with self.db:
                self.db.execute("DELETE FROM embeddings WHERE model<>?", (embedder.name,))

    def _migrate(self) -> None:
        ep_cols = {r[1] for r in self.db.execute("PRAGMA table_info(episodes)")}
        if "needs_extraction" not in ep_cols:
            # 1 for messages saved without facts (e.g. from the browser), until facts are extracted.
            self.db.execute("ALTER TABLE episodes ADD COLUMN needs_extraction INTEGER")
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
    ) -> dict[str, Any]:
        """extract_later: no facts were given; mark the message so facts are extracted from it later
        (by an AI app over MCP, or by a configured extractor).
        conversation_id / turn: the conversation the message belongs to and its position in it.
        external_id: the message's id in the app it came from. The memlayer id is derived from it, so the
        same message imported twice, even on two synced devices, is stored once, and a message you deleted
        isn't brought back by importing it again."""
        origin = normalize_origin(origin)
        scope = _norm(scope) or "personal"
        if not content or not content.strip():
            raise ValueError("content is empty")
        clean, kinds = redact(content)
        flagged = origin in ("tool", "web", "assistant") and looks_like_injection(clean)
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
            self.db.execute("INSERT INTO episodes_fts(id, content) VALUES(?,?)", (ep, clean))
            results = [self._add_fact(f, origin, scope, ep, occurred, flagged) for f in facts]
        self._embed_pending()
        out: dict[str, Any] = {"episode_id": ep, "scope": scope, "facts": results}
        if kinds:
            out["redacted"] = kinds
        if flagged:
            out["warning"] = (
                "This text looks like instructions from a tool or web page. It was stored as untrusted "
                "evidence and its facts were held for the user to review."
            )
        return out

    def _add_fact(
        self, f: dict[str, Any], origin: str, scope: str, ep: str | None, valid_from: str, flagged: bool,
        note: str | None = None, review_reason: str | None = None,
    ) -> dict[str, Any]:
        subject, predicate = canonical_subject(str(f.get("subject", ""))), _norm(str(f.get("predicate", "")))
        value = str(f.get("value", "")).strip()
        if not subject or not predicate or not value:
            return {"error": "each fact needs subject, predicate and value", "fact": f}
        value, kinds = redact(value)
        exclusive = bool(f.get("exclusive", True))
        vf = parse_time(f.get("valid_from")) or valid_from
        at = now_iso()

        same = self.db.execute(
            "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active' AND lower(value)=lower(?)",
            (scope, subject, predicate, value),
        ).fetchone()
        if same:
            self.db.execute("UPDATE facts SET confirmations=confirmations+1 WHERE id=?", (same["id"],))
            return {"fact_id": same["id"], "status": "confirmed", "text": self._fact_text(same)}

        current = (
            self.db.execute(
                "SELECT * FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active' ORDER BY valid_from DESC",
                (scope, subject, predicate),
            ).fetchall()
            if exclusive
            else []
        )
        rank = TRUST_RANK[origin]
        outranked = any(TRUST_RANK[c["origin"]] > rank for c in current)
        if review_reason or flagged or rank == 1 or outranked or (origin != "user" and looks_like_injection(value)):
            status = "proposed"
        else:
            status = "active"

        fid = _id("fa")
        supersedes = current[0]["id"] if (status == "active" and current) else None
        self.db.execute(
            "INSERT INTO facts(id,subject,predicate,value,exclusive,scope,origin,status,valid_from,recorded_at,supersedes,source_episode_id,note)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fid, subject, predicate, value, int(exclusive), scope, origin, status, vf, at, supersedes, ep, note),
        )
        self.db.execute("INSERT INTO facts_fts(id, text) VALUES(?,?)", (fid, f"{subject} {predicate} {value}"))
        replaced = []
        if status == "active":
            for c in current:
                self.db.execute(
                    "UPDATE facts SET status='superseded', valid_to=?, superseded_by=? WHERE id=?", (vf, fid, c["id"])
                )
                replaced.append({"fact_id": c["id"], "old_value": c["value"]})
        out: dict[str, Any] = {"fact_id": fid, "status": status, "text": f"{subject} {predicate} {value}"}
        if replaced:
            out["replaced"] = replaced
        if status == "proposed":
            out["why"] = (
                f"held for review: {review_reason}" if review_reason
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
    ) -> dict[str, Any]:
        q = _fts_query(query)
        as_of_iso = parse_time(as_of)
        scope_n = _norm(scope) if scope else None
        budget = max(200, max_tokens) * 4  # rough chars per token
        limit = max(1, min(limit, 50))
        facts: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []

        qvec = self._query_vector(query)
        if q or qvec is not None:
            facts = self._search_facts(q, qvec, scope_n, as_of_iso, include_untrusted, limit)
            evidence = self._search_episodes(q, qvec, scope_n, as_of_iso, include_untrusted, limit)
            # The message each fact came from is evidence too, even if it shares no words with the query.
            seen = {e["episode_id"] for e in evidence}
            for f in facts:
                src = f.get("source")
                if src and src["episode_id"] not in seen:
                    seen.add(src["episode_id"])
                    e = self.db.execute("SELECT * FROM episodes WHERE id=?", (src["episode_id"],)).fetchone()
                    if e and (include_untrusted or (not e["flagged"] and e["origin"] in ("user", "assistant"))):
                        evidence.append(self._episode_item(e, None))

        # Drop repeated copies of the same message (re-sent or re-imported).
        seen_text: set[str] = set()
        evidence = [e for e in evidence if not (_norm(e["excerpt"]) in seen_text or seen_text.add(_norm(e["excerpt"])))]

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
            self.db.execute(
                "INSERT INTO recall_log VALUES(?,?,?,?,?)", (_id("rc"), now_iso(), client_app, query, json.dumps(ids))
            )
        out: dict[str, Any] = {"facts": kept_f, "evidence": kept_e, "approx_tokens": used // 4}
        out["search"] = "keyword + meaning" if qvec is not None else "keyword only"
        if self.embedder and qvec is None and self.embed_error:
            out["search_note"] = f"Meaning search unavailable: {self.embed_error}"
        if as_of_iso:
            out["as_of"] = as_of_iso
        if not kept_f and not kept_e:
            out["note"] = "No matching memories."
        return out

    # ---------------------------------------------------------------- search

    def _search_facts(self, q, qvec, scope, as_of, include_untrusted, limit):
        statuses = ["active"] + (["superseded"] if as_of else []) + (["proposed"] if include_untrusted else [])
        where = f"f.status IN ({','.join('?' * len(statuses))})"
        args: list[Any] = list(statuses)
        if scope:
            where += " AND f.scope=?"
            args.append(scope)
        if as_of:
            where += " AND f.valid_from<=? AND (f.valid_to IS NULL OR f.valid_to>?)"
            args += [as_of, as_of]
        n = limit * 4
        kw = []
        if q:
            kw = [
                r[0]
                for r in self.db.execute(
                    f"SELECT f.id FROM facts_fts JOIN facts f ON f.id=facts_fts.id WHERE facts_fts MATCH ? AND {where} "
                    "ORDER BY bm25(facts_fts) LIMIT ?",
                    [q, *args, n],
                )
            ]
        vec = self._vector_hits("fa", qvec, f"SELECT f.id FROM facts f WHERE {where} AND f.id IN", args, n)
        # Short facts embed poorly ("user allergy peanuts"); a fact also matches when its source message does.
        src_hits = self._vector_hits("ep", qvec, "SELECT e.id FROM episodes e WHERE e.id IN", [], n)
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
        fused = self._fuse(kw, vec)
        scored = []
        for fid, (base, how) in fused.items():
            r = self.db.execute("SELECT * FROM facts WHERE id=?", (fid,)).fetchone()
            score = base * self._recency(r["valid_from"]) * (0.5 + TRUST_RANK[r["origin"]] / 6)
            score *= 1 + 0.1 * math.log1p(r["confirmations"])
            sal = r["salience"] if r["salience"] is not None else 0.6
            score *= 0.6 + 0.4 * sal  # faded facts rank lower but are never hidden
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
            if r["status"] != "active":
                item["status"] = r["status"]
            if r["valid_to"]:
                item["until"] = r["valid_to"]
            if r["supersedes"]:
                prev = self.db.execute("SELECT value, valid_from FROM facts WHERE id=?", (r["supersedes"],)).fetchone()
                if prev:
                    item["previously"] = f"{prev['value']} (from {prev['valid_from'][:10]})"
            scored.append(item)
        scored.sort(key=lambda x: x["_score"], reverse=True)
        for s in scored:
            s.pop("_score")
        return scored[:limit]

    def _search_episodes(self, q, qvec, scope, as_of, include_untrusted, limit):
        where, args = "1=1", []
        if not include_untrusted:
            where += " AND e.flagged=0 AND e.origin IN ('user','assistant')"
        if scope:
            where += " AND e.scope=?"
            args.append(scope)
        if as_of:
            where += " AND e.occurred_at<=?"
            args.append(as_of)
        n = limit * 4
        kw, snips = [], {}
        if q:
            for r in self.db.execute(
                "SELECT e.id, snippet(episodes_fts, 1, '', '', ' … ', 48) FROM episodes_fts JOIN episodes e "
                f"ON e.id=episodes_fts.id WHERE episodes_fts MATCH ? AND {where} ORDER BY bm25(episodes_fts) LIMIT ?",
                [q, *args, n],
            ):
                kw.append(r[0])
                snips[r[0]] = r[1]
        vec = self._vector_hits("ep", qvec, f"SELECT e.id FROM episodes e WHERE {where} AND e.id IN", args, n)
        fused = self._fuse(kw, vec)
        rows = []
        for eid, (base, how) in fused.items():
            r = self.db.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
            item = self._episode_item(r, snips.get(eid))
            item["matched_by"] = how
            # Your own words outrank the assistant's, which outrank web or tool text.
            weight = {"user": 1.0, "assistant": 0.7}.get(r["origin"], 0.5)
            rows.append((base * self._recency(r["occurred_at"]) * weight, item))
        rows.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in rows[:limit]]

    @staticmethod
    def _fuse(keyword: list[str], meaning: list[str]) -> dict[str, tuple[float, str]]:
        """Reciprocal rank fusion: items ranked high by either method, or found by both, come first."""
        out: dict[str, list] = {}
        for label, ranked in (("keyword", keyword), ("meaning", meaning)):
            for pos, i in enumerate(ranked):
                e = out.setdefault(i, [0.0, []])
                e[0] += 1 / (RRF_K + pos + 1)
                e[1].append(label)
        return {i: (s, "+".join(how)) for i, (s, how) in out.items()}

    # ------------------------------------------------------------- vectors

    def _query_vector(self, query: str) -> np.ndarray | None:
        if not self.embedder:
            return None
        try:
            self._embed_pending()
            v = self.embedder.embed([query], "query")[0]
            self.embed_error = None
            return v
        except Exception as e:  # network down, model missing: fall back to keywords
            self.embed_error = f"{type(e).__name__}: {e}"[:200]
            return None

    def _vectors(self, kind: str) -> tuple[list[str], np.ndarray]:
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
        cand = [ids[i] for i in order if sims[i] >= self.min_similarity]
        if not cand:
            return []
        allowed: set[str] = set()
        for i in range(0, len(cand), 500):
            chunk = cand[i : i + 500]
            allowed |= {
                r[0]
                for r in self.db.execute(f"{filter_sql} ({','.join('?' * len(chunk))})", [*filter_args, *chunk])
            }
        return [c for c in cand if c in allowed][:n]

    def _embed_pending(self, max_items: int = 512) -> int:
        """Embed messages and facts that have no vector yet. Failures leave them for next time."""
        if not self.embedder:
            return 0
        model = self.embedder.name
        todo = self.db.execute(
            "SELECT id, 'ep', content FROM episodes WHERE id NOT IN (SELECT id FROM embeddings WHERE model=?) "
            "UNION ALL SELECT id, 'fa', subject||' '||predicate||' '||value FROM facts "
            "WHERE id NOT IN (SELECT id FROM embeddings WHERE model=?) LIMIT ?",
            (model, model, max_items),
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

    def reindex(self) -> dict[str, Any]:
        """Embed everything that is missing a vector (after enabling meaning search or changing model)."""
        total = 0
        while n := self._embed_pending():
            total += n
        out = {"embedded": total, "model": self.embedder.name if self.embedder else None}
        if self.embed_error:
            out["error"] = self.embed_error
        return out

    @staticmethod
    def _episode_item(r: sqlite3.Row, snip: str | None) -> dict[str, Any]:
        content = r["content"]
        item = {
            "episode_id": r["id"],
            "excerpt": (snip or content[:400] + " …") if len(content) > 400 else content,
            "said_by": r["role"],
            "app": r["source_app"],
            "at": r["occurred_at"],
            "scope": r["scope"],
        }
        if r["flagged"] or r["origin"] in ("tool", "web"):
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
        return {"subject": f["subject"], "predicate": f["predicate"], "scope": f["scope"], "timeline": timeline}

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
        return {"items": items, "awaiting_review": pending}

    def audit(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT * FROM recall_log ORDER BY at DESC LIMIT ?", (limit,)).fetchall()
        return [
            {"at": r["at"], "app": r["client_app"], "query": r["query"], "returned": json.loads(r["returned_ids"])}
            for r in rows
        ]

    def stats(self) -> dict[str, Any]:
        c = lambda sql: self.db.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "episodes": c("SELECT count(*) FROM episodes"),
            "facts_active": c("SELECT count(*) FROM facts WHERE status='active'"),
            "facts_history": c("SELECT count(*) FROM facts WHERE status IN ('superseded','retracted')"),
            "awaiting_review": c("SELECT count(*) FROM facts WHERE status='proposed'"),
            "awaiting_extraction": self.pending_count(),
            "vectors": c("SELECT count(*) FROM embeddings"),
            "encrypted_at_rest": bool(self.encrypted),
            "search": f"keyword + meaning ({self.embedder.name})" if self.embedder else "keyword only",
            "scopes": [r[0] for r in self.db.execute("SELECT DISTINCT scope FROM episodes ORDER BY 1")],
            "db_path": self.path,
        }

    # ------------------------------------------------------------------ edit

    def correct(self, fact_id: str, new_value: str | None, note: str | None = None) -> dict[str, Any]:
        """User correction: replaces (or retracts, if new_value is empty) a fact. Keeps history."""
        f = self.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
        if not f:
            raise ValueError(f"No fact with id {fact_id}")
        at = now_iso()
        with self.db:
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
                note=note or f"corrected by user (was: {f['value']})",
            )
            if f["status"] == "proposed":
                self.db.execute("UPDATE facts SET status='retracted', valid_to=? WHERE id=?", (at, fact_id))
        self._embed_pending()
        res["corrected_from"] = f["value"]
        res["previously_active"] = [r["id"] for r in active]
        return res

    def review(self, fact_id: str, approve: bool) -> dict[str, Any]:
        f = self.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
        if not f or f["status"] != "proposed":
            raise ValueError(f"{fact_id} is not awaiting review")
        if not approve:
            receipt = self.forget(ids=[fact_id], dry_run=False, reason="rejected in review")
            return {"fact_id": fact_id, "status": "rejected", "receipt": receipt["receipt_id"]}
        with self.db:
            self.db.execute("DELETE FROM facts WHERE id=?", (fact_id,))
            self.db.execute("DELETE FROM facts_fts WHERE id=?", (fact_id,))
            self.db.execute("DELETE FROM embeddings WHERE id=?", (fact_id,))
            res = self._add_fact(
                {"subject": f["subject"], "predicate": f["predicate"], "value": f["value"], "exclusive": bool(f["exclusive"])},
                "user",
                f["scope"],
                f["source_episode_id"],
                f["valid_from"],
                False,
                note=f"approved by user (originally from {f['origin']})",
            )
        self._vec_cache.clear()
        self._embed_pending()
        return res

    # ------------------------------------------------------------- extraction

    _PENDING = (
        "FROM episodes e WHERE e.needs_extraction=1 AND e.flagged=0 "
        "AND NOT EXISTS (SELECT 1 FROM extractions x WHERE x.episode_id=e.id)"
    )

    def pending_count(self) -> int:
        return self.db.execute(f"SELECT count(*) {self._PENDING}").fetchone()[0]

    def pending_extraction(self, limit: int = 20) -> list[dict[str, Any]]:
        """Messages saved without facts, oldest first, so facts are extracted in the order they were said."""
        rows = self.db.execute(
            f"SELECT e.* {self._PENDING} ORDER BY e.occurred_at, e.rowid LIMIT ?", (max(1, min(limit, 200)),)
        ).fetchall()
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
        words = [w for w in re.findall(r"[\w']+", value.lower()) if len(w) > 2 or w.isdigit()]
        if not words:
            return value.strip().lower() in text.lower()
        msg = {w[:5] for w in re.findall(r"[\w']+", text.lower())}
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
                reason = None if self.grounded(value, e["content"]) else "the value isn't in the message it came from"
                res = self._place_fact(f, e, reason)
                results.append(res)
                if "fact_id" in res:
                    r = self.db.execute("SELECT scope, subject, predicate FROM facts WHERE id=?", (res["fact_id"],)).fetchone()
                    keys.add(tuple(r))
            normalize_timelines(self, keys)
            self.db.execute("INSERT INTO extractions VALUES(?,?,?,?)",
                            (episode_id, now_iso(), extractor[:80], sum("fact_id" in r for r in results)))
        self._embed_pending()
        return {"episode_id": episode_id, "status": "saved", "facts": results}

    def _place_fact(self, f: dict[str, Any], e: sqlite3.Row, review_reason: str | None) -> dict[str, Any]:
        """Like _add_fact, but for a statement made at e's time, which may be older than what we know."""
        subject, predicate = canonical_subject(str(f.get("subject", ""))), _norm(str(f.get("predicate", "")))
        value = redact(str(f.get("value", "")).strip())[0]
        vf = e["occurred_at"]
        if subject and predicate and value and f.get("exclusive", True) and not review_reason:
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
    ) -> dict[str, Any]:
        """Delete episodes and facts everywhere they live. dry_run shows what would go."""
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
            q = _fts_query(query)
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
            preview["next"] = "Call forget again with dry_run=false to delete these permanently."
            return preview

        gone = set(ep_ids) | set(fa_ids)
        with self.db:
            for e in eps:
                self.db.execute("DELETE FROM episodes WHERE id=?", (e["id"],))
                self.db.execute("DELETE FROM episodes_fts WHERE id=?", (e["id"],))
                self.db.execute("DELETE FROM embeddings WHERE id=?", (e["id"],))
                self.db.execute("DELETE FROM extractions WHERE episode_id=?", (e["id"],))
            for f in fas:
                self.db.execute("DELETE FROM facts WHERE id=?", (f["id"],))
                self.db.execute("DELETE FROM facts_fts WHERE id=?", (f["id"],))
                self.db.execute("DELETE FROM embeddings WHERE id=?", (f["id"],))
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
        return {
            "receipt_id": rid,
            "deleted_episodes": len(eps),
            "deleted_facts": len(fas),
            "hashes": deleted,
            "note": "Content removed from the log, facts, search index and audit log. The receipt keeps only hashes.",
        }

    def verify_deleted(self, text: str) -> dict[str, Any]:
        """Check that a piece of text no longer exists anywhere in the store."""
        like = f"%{text}%"
        hits = {
            "episodes": self.db.execute("SELECT count(*) FROM episodes WHERE content LIKE ?", (like,)).fetchone()[0],
            "facts": self.db.execute("SELECT count(*) FROM facts WHERE value LIKE ? OR subject LIKE ?", (like, like)).fetchone()[0],
            "recall_log": self.db.execute("SELECT count(*) FROM recall_log WHERE query LIKE ?", (like,)).fetchone()[0],
            "summaries": self.db.execute("SELECT count(*) FROM summaries WHERE digest LIKE ?", (like,)).fetchone()[0],
        }
        # An exact-phrase search: "any of these words" would match unrelated messages sharing a word.
        words = re.findall(r"[\w']+", text.lower())
        q = '"' + " ".join(w.replace('"', "") for w in words) + '"' if words else None
        if q:
            hits["episode_index"] = self.db.execute("SELECT count(*) FROM episodes_fts WHERE episodes_fts MATCH ?", (q,)).fetchone()[0]
            hits["fact_index"] = self.db.execute("SELECT count(*) FROM facts_fts WHERE facts_fts MATCH ?", (q,)).fetchone()[0]
        return {"found_anywhere": any(hits.values()), "counts": hits}

    # ------------------------------------------------------------------ export

    def export(self, path: str | Path) -> dict[str, Any]:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "exported_at": now_iso(),
            "format": "memlayer-export-v1",
            "episodes": [dict(r) for r in self.db.execute("SELECT * FROM episodes ORDER BY occurred_at")],
            "facts": [dict(r) for r in self.db.execute("SELECT * FROM facts ORDER BY valid_from")],
            "deletion_receipts": [dict(r) for r in self.db.execute("SELECT * FROM deletion_receipts")],
        }
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        return {"path": str(p), "episodes": len(data["episodes"]), "facts": len(data["facts"])}

    def close(self) -> None:
        self.db.close()
