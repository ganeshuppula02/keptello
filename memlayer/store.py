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
  status TEXT NOT NULL,          -- active | superseded | retracted | proposed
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


class MemoryStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
            self.path = str(Path(self.path).expanduser())
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        # Overwrite deleted content on disk instead of leaving it in free pages.
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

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
    ) -> dict[str, Any]:
        origin = normalize_origin(origin)
        scope = _norm(scope) or "personal"
        if not content or not content.strip():
            raise ValueError("content is empty")
        clean, kinds = redact(content)
        flagged = origin in ("tool", "web", "assistant") and looks_like_injection(clean)
        at = now_iso()
        occurred = parse_time(occurred_at) or at
        ep = _id("ep")
        with self.db:
            self.db.execute(
                "INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ep, at, occurred, source_app, role, origin, scope, clean, json.dumps(kinds), int(flagged)),
            )
            self.db.execute("INSERT INTO episodes_fts(id, content) VALUES(?,?)", (ep, clean))
            results = [self._add_fact(f, origin, scope, ep, occurred, flagged) for f in facts]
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
        self, f: dict[str, Any], origin: str, scope: str, ep: str | None, valid_from: str, flagged: bool, note: str | None = None
    ) -> dict[str, Any]:
        subject, predicate = _norm(str(f.get("subject", ""))), _norm(str(f.get("predicate", "")))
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
        if flagged or rank == 1 or outranked or (origin != "user" and looks_like_injection(value)):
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
                "held for review: lower-trust source than the current fact"
                if outranked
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

        if q:
            facts = self._search_facts(q, scope_n, as_of_iso, include_untrusted, limit)
            evidence = self._search_episodes(q, scope_n, as_of_iso, include_untrusted, limit)
            # The message each fact came from is evidence too, even if it shares no words with the query.
            seen = {e["episode_id"] for e in evidence}
            for f in facts:
                src = f.get("source")
                if src and src["episode_id"] not in seen:
                    seen.add(src["episode_id"])
                    e = self.db.execute("SELECT * FROM episodes WHERE id=?", (src["episode_id"],)).fetchone()
                    if e and (include_untrusted or (not e["flagged"] and e["origin"] in ("user", "assistant"))):
                        evidence.append(self._episode_item(e, None))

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
        with self.db:
            self.db.execute(
                "INSERT INTO recall_log VALUES(?,?,?,?,?)", (_id("rc"), now_iso(), client_app, query, json.dumps(ids))
            )
        out: dict[str, Any] = {"facts": kept_f, "evidence": kept_e, "approx_tokens": used // 4}
        if as_of_iso:
            out["as_of"] = as_of_iso
        if not kept_f and not kept_e:
            out["note"] = "No matching memories."
        return out

    def _search_facts(self, q, scope, as_of, include_untrusted, limit):
        statuses = ["active"]
        if as_of:
            statuses.append("superseded")
        if include_untrusted:
            statuses.append("proposed")
        sql = (
            "SELECT f.*, bm25(facts_fts) AS rank FROM facts_fts JOIN facts f ON f.id=facts_fts.id "
            f"WHERE facts_fts MATCH ? AND f.status IN ({','.join('?' * len(statuses))})"
        )
        args: list[Any] = [q, *statuses]
        if scope:
            sql += " AND f.scope=?"
            args.append(scope)
        if as_of:
            sql += " AND f.valid_from<=? AND (f.valid_to IS NULL OR f.valid_to>?)"
            args += [as_of, as_of]
        sql += " ORDER BY rank LIMIT ?"
        args.append(limit * 3)
        rows = self.db.execute(sql, args).fetchall()
        scored = []
        for r in rows:
            score = -r["rank"] * self._recency(r["valid_from"]) * (0.5 + TRUST_RANK[r["origin"]] / 6)
            score *= 1 + 0.1 * math.log1p(r["confirmations"])
            item = {
                "fact_id": r["id"],
                "text": self._fact_text(r),
                "since": r["valid_from"],
                "scope": r["scope"],
                "origin": r["origin"],
                "source": self._citation(r["source_episode_id"]),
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

    def _search_episodes(self, q, scope, as_of, include_untrusted, limit):
        sql = (
            "SELECT e.*, bm25(episodes_fts) AS rank, snippet(episodes_fts, 1, '', '', ' … ', 48) AS snip "
            "FROM episodes_fts JOIN episodes e ON e.id=episodes_fts.id WHERE episodes_fts MATCH ?"
        )
        args: list[Any] = [q]
        if not include_untrusted:
            sql += " AND e.flagged=0 AND e.origin IN ('user','assistant')"
        if scope:
            sql += " AND e.scope=?"
            args.append(scope)
        if as_of:
            sql += " AND e.occurred_at<=?"
            args.append(as_of)
        sql += " ORDER BY rank LIMIT ?"
        args.append(limit * 3)
        rows = self.db.execute(sql, args).fetchall()
        scored = sorted(rows, key=lambda r: -r["rank"] * self._recency(r["occurred_at"]), reverse=True)
        return [self._episode_item(r, r["snip"]) for r in scored[:limit]]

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
            res = self._add_fact(
                {"subject": f["subject"], "predicate": f["predicate"], "value": f["value"], "exclusive": bool(f["exclusive"])},
                "user",
                f["scope"],
                f["source_episode_id"],
                f["valid_from"],
                False,
                note=f"approved by user (originally from {f['origin']})",
            )
        return res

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
            for f in fas:
                self.db.execute("DELETE FROM facts WHERE id=?", (f["id"],))
                self.db.execute("DELETE FROM facts_fts WHERE id=?", (f["id"],))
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
        }
        q = _fts_query(text)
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
