"""Conflicts between facts: the same kind of fact under two names, and facts that contradict each other.

Found in three ways:
  - a built-in list of relation names that mean the same thing ("lives in", "home city", "based in")
  - with search by meaning on, relation names whose meanings are very close
  - an AI app reporting two memories that can't both be true (memory_report_conflict)

What happens:
  - same relation (from the built-in list) and same value: the daily cleanup gives both facts one name and
    the duplicate is merged; history is kept
  - anything else goes to the inbox for the user to decide: keep one, both are true, or the same thing
    (one name, newest value current)

Conflicts store only the ids of the facts involved, never their text, so forgetting a fact leaves nothing.
Conflicts and decisions sync between devices.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .store import MemoryStore

# Relation names that mean the same thing. The first of each group is the name kept when unifying.
SYNONYMS = [
    ["lives in", "lives at", "home city", "location", "based in", "resides in", "residence", "current city", "city"],
    ["works at", "works for", "employer", "company", "employed by", "job at", "workplace"],
    ["job title", "role", "position", "occupation", "profession", "job"],
    ["code editor", "editor", "ide", "text editor"],
    ["package manager", "package tool", "dependency manager"],
    ["database", "db", "datastore", "data store"],
    ["deploy target", "hosted on", "hosting", "deployed on", "deploys to", "host", "hosting provider"],
    ["diet", "dietary preference", "diet type"],
    ["phone", "smartphone", "mobile phone", "handset"],
    ["car", "drives", "vehicle", "owns car"],
    ["operating system", "os", "computer os"],
    ["email", "email address"],
    ["timezone", "time zone"],
    ["language", "programming language", "main language"],
    ["birthday", "date of birth", "born on"],
    ["partner", "spouse", "wife", "husband"],
]
GROUP = {name: g[0] for g in SYNONYMS for name in g}

REASONS = {
    "same_name_list": "these are the same kind of fact under two names",
    "same_name_meaning": "these relation names mean nearly the same thing",
    "reported": "an app reported that these can't both be true",
}
RESOLUTIONS = ("keep_first", "keep_second", "both_true", "same_thing")


def pair_key(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


def conflict_id(a: str, b: str) -> str:
    return "cf_" + hashlib.sha256(pair_key(a, b).encode()).hexdigest()[:12]


def _decided(st: MemoryStore, a: str, b: str) -> bool:
    return st.db.execute("SELECT 1 FROM conflict_decisions WHERE pair_key=?", (pair_key(a, b),)).fetchone() is not None


def add(st: MemoryStore, a: str, b: str, kind: str, reason: str, app: str | None = None) -> str | None:
    if a == b or _decided(st, a, b):
        return None
    cid = conflict_id(a, b)
    first, second = sorted((a, b))
    st.db.execute("INSERT OR IGNORE INTO conflicts VALUES(?,?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
                  (cid, kind, first, second, reason, app))
    return cid


def detect(st: MemoryStore, embedder=None, min_sim: float | None = None) -> dict[str, int]:
    """Find facts about the same subject whose relation names mean the same thing. Same value: unify the
    name (built-in list only). Different values, or a match found only by meaning: send to the inbox."""
    db = st.db
    out = {"names_unified": 0, "conflicts_found": 0}
    groups = db.execute(
        "SELECT scope, subject FROM facts WHERE status='active' GROUP BY scope, subject "
        "HAVING count(DISTINCT predicate) > 1").fetchall()
    for scope, subject in groups:
        rows = db.execute("SELECT * FROM facts WHERE status='active' AND scope=? AND subject=? ORDER BY valid_from, id",
                          (scope, subject)).fetchall()
        preds = sorted({r["predicate"] for r in rows})
        pairs: list[tuple[str, str, str]] = []
        for i, p in enumerate(preds):
            for q in preds[i + 1:]:
                if GROUP.get(p) and GROUP.get(p) == GROUP.get(q):
                    pairs.append((p, q, "same_name_list"))
        if embedder is not None and len(preds) <= 60:
            seen = {(p, q) for p, q, _ in pairs}
            try:
                vecs = embedder.embed([f"{subject} {p}" for p in preds], "document")
                thr = min_sim if min_sim is not None else getattr(
                    embedder, "alias_similarity", min(0.95, getattr(embedder, "min_similarity", 0.6) + 0.2))
                for i, p in enumerate(preds):
                    for j in range(i + 1, len(preds)):
                        q = preds[j]
                        if (p, q) not in seen and float(vecs[i] @ vecs[j]) >= thr:
                            pairs.append((p, q, "same_name_meaning"))
            except Exception:
                pass  # meaning search unavailable: the built-in list still works
        for p, q, how in pairs:
            keep = _name_to_keep(st, scope, subject, p, q)
            other = q if keep == p else p
            for rb in [r for r in rows if r["predicate"] == other]:
                for ra in [r for r in rows if r["predicate"] == keep]:
                    if ra["value"].strip().lower() == rb["value"].strip().lower() and how == "same_name_list":
                        _rename(st, rb["id"], keep)
                        out["names_unified"] += 1
                    elif add(st, ra["id"], rb["id"], "same_relation", how):
                        out["conflicts_found"] += 1
    return out


def _name_to_keep(st: MemoryStore, scope: str, subject: str, p: str, q: str) -> str:
    """The canonical name from the built-in list if one is; otherwise the more used, then the older."""
    for name in (p, q):
        if GROUP.get(name) == name:
            return name
    def uses(n):
        return st.db.execute("SELECT count(*), min(recorded_at) FROM facts WHERE scope=? AND subject=? AND predicate=?",
                             (scope, subject, n)).fetchone()
    up, uq = uses(p), uses(q)
    if up[0] != uq[0]:
        return p if up[0] > uq[0] else q
    return p if (up[1] or "") <= (uq[1] or "") else q


def _rename(st: MemoryStore, fact_id: str, predicate: str) -> None:
    r = st.db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
    note = f"relation renamed from '{r['predicate']}'" + (f"; {r['note']}" if r["note"] else "")
    st.db.execute("UPDATE facts SET predicate=?, note=? WHERE id=?", (predicate, note[:500], fact_id))
    st.db.execute("UPDATE facts_fts SET text=?2, sound=sounds(?2) WHERE id=?1", (fact_id, f"{r['subject']} {predicate} {r['value']}"))


def report(st: MemoryStore, a: str, b: str, app: str = "unknown") -> dict[str, Any]:
    for fid in (a, b):
        if not st.db.execute("SELECT 1 FROM facts WHERE id=?", (fid,)).fetchone():
            raise ValueError(f"No fact with id {fid}")
    with st.db:
        cid = add(st, a, b, "contradiction", "reported", app)
    if cid is None:
        return {"status": "already decided" if a != b else "same fact"}
    return {"conflict_id": cid, "status": "sent to the user's inbox"}


def open_conflicts(st: MemoryStore) -> list[dict[str, Any]]:
    out = []
    for c in st.db.execute(
            "SELECT c.* FROM conflicts c JOIN facts a ON a.id=c.fact_a JOIN facts b ON b.id=c.fact_b "
            "WHERE a.status='active' AND b.status='active' "
            "AND NOT EXISTS (SELECT 1 FROM conflict_decisions d WHERE d.pair_key=c.fact_a||'|'||c.fact_b) "
            "ORDER BY c.created_at DESC").fetchall():
        facts = []
        for fid in (c["fact_a"], c["fact_b"]):
            r = st.db.execute("SELECT * FROM facts WHERE id=?", (fid,)).fetchone()
            facts.append({"fact_id": fid, "subject": r["subject"], "predicate": r["predicate"], "value": r["value"],
                          "since": r["valid_from"], "origin": r["origin"], "source": st._citation(r["source_episode_id"])})
        reason = REASONS.get(c["reason"], c["reason"])
        if c["app"]:
            reason += f" ({c['app']})"
        out.append({"conflict_id": c["id"], "kind": c["kind"], "why": reason, "first": facts[0], "second": facts[1],
                    "choices": list(RESOLUTIONS)})
    return out


def resolve(st: MemoryStore, conflict_id: str, resolution: str) -> dict[str, Any]:
    """keep_first / keep_second: the other is marked no longer true. both_true: never ask again.
    same_thing: one relation name (the standard one), and the newer value is current."""
    from .maintenance import normalize_timelines

    if resolution not in RESOLUTIONS:
        raise ValueError(f"resolution must be one of {', '.join(RESOLUTIONS)}")
    c = st.db.execute("SELECT * FROM conflicts WHERE id=?", (conflict_id,)).fetchone()
    if not c:
        raise ValueError(f"No conflict with id {conflict_id}")
    a = st.db.execute("SELECT * FROM facts WHERE id=?", (c["fact_a"],)).fetchone()
    b = st.db.execute("SELECT * FROM facts WHERE id=?", (c["fact_b"],)).fetchone()
    if not a or not b:
        raise ValueError("One of these facts no longer exists")
    done: dict[str, Any] = {"conflict_id": conflict_id, "resolution": resolution}
    with st.db:
        if resolution in ("keep_first", "keep_second"):
            keep, drop = (a, b) if resolution == "keep_first" else (b, a)
            st.db.execute("UPDATE facts SET status='retracted', valid_to=strftime('%Y-%m-%dT%H:%M:%SZ','now'), note=? "
                          "WHERE id=?", ("user kept the other fact", drop["id"]))
            done["kept"] = keep["id"]
        elif resolution == "same_thing":
            name = _name_to_keep(st, a["scope"], a["subject"], a["predicate"], b["predicate"])
            keep, other = (a, b) if a["predicate"] == name else (b, a)
            for r in st.db.execute("SELECT id FROM facts WHERE scope=? AND subject=? AND predicate=?",
                                   (other["scope"], other["subject"], other["predicate"])).fetchall():
                _rename(st, r[0], name)
            if keep["value"].strip().lower() == other["value"].strip().lower():
                st.db.execute("UPDATE facts SET status='merged', superseded_by=? WHERE id=?", (keep["id"], other["id"]))
            normalize_timelines(st, {(a["scope"], a["subject"], name)})
            done["name"] = name
            cur = st.db.execute("SELECT value FROM facts WHERE scope=? AND subject=? AND predicate=? AND status='active'",
                                (a["scope"], a["subject"], name)).fetchone()
            done["current"] = cur[0] if cur else None
        st.db.execute("INSERT OR IGNORE INTO conflict_decisions VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
                      (pair_key(a["id"], b["id"]), resolution))
        st.db.execute("DELETE FROM summaries WHERE scope=?", (a["scope"],))
    return done
