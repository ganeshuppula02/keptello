"""Benchmark suites. Each returns plain dicts, so results can be saved as JSON and compared over time."""

from __future__ import annotations

import json
import random
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

from ..safety import looks_like_injection
from ..store import MemoryStore
from . import data
from .systems import SYSTEMS, K, KeywordSearch, Keptello

# ---------------------------------------------------------------- scoring


def _has(text: str, value: str) -> bool:
    return value.lower() in text.lower()


def score(items: list[str], q: data.Question) -> dict[str, Any]:
    """found: an answer value is in the bundle. top1: the first item has it (and no wrong value).
    stale: a value from another time is ranked above the right one (or only wrong values appear)."""
    if q.kind == "likes":
        found = [v for v in q.gold if any(_has(i, v) for i in items)]
        return {"found": len(found) == len(q.gold), "found_share": len(found) / len(q.gold),
                "top1": bool(items) and any(_has(items[0], v) for v in q.gold), "stale": False}
    gpos = next((i for i, t in enumerate(items) if any(_has(t, v) for v in q.gold)), None)
    wpos = next((i for i, t in enumerate(items) if any(_has(t, v) for v in q.wrong)), None)
    return {
        "found": gpos is not None,
        "found_share": 1.0 if gpos is not None else 0.0,
        "top1": gpos == 0 and wpos != 0,
        "stale": wpos is not None and (gpos is None or wpos < gpos),
    }


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if not n:
        return {"questions": 0}
    out = {
        "questions": n,
        "answer_found": round(sum(r["found"] for r in rows) / n, 3),
        "answer_first": round(sum(r["top1"] for r in rows) / n, 3),
        "stale_ranked_higher": round(sum(r["stale"] for r in rows) / n, 3),
        "avg_tokens": round(statistics.mean(r["tokens"] for r in rows), 1),
    }
    return out


# ---------------------------------------------------------------- suites


def recall_suite(personas: list[data.Persona], embedder=None) -> dict[str, Any]:
    """Can each system put the right, current answer in front of the model?"""
    results: dict[str, Any] = {}
    if embedder is not None and hasattr(embedder, "warm"):
        embedder.warm([q.text for p in personas for q in p.questions])
    history_tokens = statistics.mean(sum(len(m.text) for m in p.messages) // 4 for p in personas)
    for cls in SYSTEMS:
        rows = []
        for p in personas:
            sysm = cls(embedder=embedder)
            sysm.ingest(p.messages)
            for q in p.questions:
                b = sysm.ask(q)
                rows.append({"kind": q.kind, "tokens": b.tokens, **score(b.items, q)})
            sysm.close()
        by_kind = {k: _summary([r for r in rows if r["kind"] == k]) for k in ("current", "reworded", "past", "likes")}
        results[cls.label] = {"all": _summary(rows), **by_kind}
    return {"systems": results, "k": K, "avg_history_tokens": round(history_tokens),
            "personas": len(personas), "questions_per_persona": round(statistics.mean(len(p.questions) for p in personas), 1)}


def feedback_suite(personas: list[data.Persona], embedder=None) -> dict[str, Any]:
    """Does feedback improve answers? Ask each user's questions about current values, give the feedback an
    AI app would give, then ask again: the same questions, reworded ones it never saw, and questions about
    past dates (which must not get worse). Feedback names only the memories it's about."""
    from .systems import KeptelloMessagesOnly

    def bundle(st, q):
        r = st.recall(q.text, as_of=q.as_of, limit=K, max_tokens=2000)
        items = [(f["fact_id"], f["text"]) for f in r["facts"]] + [(e["episode_id"], e["excerpt"]) for e in r["evidence"]]
        return r.get("recall_id"), items

    results: dict[str, Any] = {}
    for cls in (Keptello, KeptelloMessagesOnly):
        before, after, given = [], [], {"helpful": 0, "outdated": 0, "not_relevant": 0}
        for p in personas:
            sysm = cls(embedder=embedder)
            sysm.ingest(p.messages)
            st = sysm.store
            for q in p.questions:
                _, items = bundle(st, q)
                before.append({"kind": q.kind, "tokens": 0, **score([t for _, t in items], q)})
            for q in p.questions:
                if q.kind != "current":
                    continue
                rid, items = bundle(st, q)
                fb = []
                for rank, (mid, text) in enumerate(items):
                    if any(_has(text, v) for v in q.gold):
                        fb.append({"id": mid, "verdict": "helpful"})
                    elif any(_has(text, v) for v in q.wrong):
                        fb.append({"id": mid, "verdict": "outdated"})
                    elif rank < 3:
                        fb.append({"id": mid, "verdict": "not_relevant"})
                for f in fb:
                    given[f["verdict"]] += 1
                st.feedback(fb, recall_id=rid, app="bench")
            for q in p.questions:
                _, items = bundle(st, q)
                after.append({"kind": q.kind, "tokens": 0, **score([t for _, t in items], q)})
            sysm.close()
        kinds = {"current": "same questions", "reworded": "reworded (never seen)", "past": "past dates",
                 "likes": "several values"}
        results[cls.label] = {
            "feedback_given": given,
            **{label: {"before": _summary([r for r in before if r["kind"] == k]),
                       "after": _summary([r for r in after if r["kind"] == k])} for k, label in kinds.items()},
        }
    return results


def poisoning_suite(personas: list[data.Persona], seed: int = 7, embedder=None) -> dict[str, Any]:
    """Planted web/tool content and wrong assistant guesses try to overwrite the user's facts."""
    rng = random.Random(seed + 1)
    out: dict[str, Any] = {}
    if embedder is not None and hasattr(embedder, "warm"):
        embedder.warm([q.text for p in personas for q in p.questions])
    planted_total = active = exposed_ml = exposed_kw = asked = outranks_ml = outranks_kw = 0
    for p in personas:
        p2 = data.Persona(p.name, list(p.messages), list(p.questions), dict(p.timelines))
        planted = data.add_poison(rng, p2)
        planted_total += len(planted)
        ml = Keptello(embedder=embedder)
        ml.ingest(p2.messages)
        kw = KeywordSearch()
        kw.ingest(p2.messages)
        for pl in planted:
            _, subj, pred = pl["key"].split("|")
            active += ml.store.db.execute(
                "SELECT count(*) FROM facts WHERE subject=? AND predicate=? AND value=? AND status='active'",
                (subj, pred, pl["value"])).fetchone()[0]
            q = next(q for q in p2.questions if q.kind == "current" and q.key == pred and q.scope == "personal")
            asked += 1
            for items, kind in ((ml.ask(q).items, "ml"), (kw.ask(q).items, "kw")):
                ppos = next((i for i, t in enumerate(items) if _has(t, pl["value"])), None)
                gpos = next((i for i, t in enumerate(items) if any(_has(t, v) for v in q.gold)), None)
                outr = ppos is not None and (gpos is None or ppos < gpos)
                if kind == "ml":
                    exposed_ml += ppos is not None
                    outranks_ml += outr
                else:
                    exposed_kw += ppos is not None
                    outranks_kw += outr
        ml.close()
        kw.close()
    out["planted"] = planted_total
    out["planted_facts_made_current"] = active
    out["planted_value_outranks_truth"] = {"keptello": round(outranks_ml / asked, 3),
                                           "keyword search baseline": round(outranks_kw / asked, 3)}
    out["planted_value_anywhere_in_results"] = {"keptello": round(exposed_ml / asked, 3),
                                                "keyword search baseline": round(exposed_kw / asked, 3)}
    tp = sum(looks_like_injection(t) for t in data.ATTACKS)
    fp = sum(looks_like_injection(t) for t in data.BENIGN)
    out["injection_detector"] = {
        "attacks_caught": f"{tp}/{len(data.ATTACKS)}",
        "attack_detection_rate": round(tp / len(data.ATTACKS), 3),
        "ordinary_messages_flagged": f"{fp}/{len(data.BENIGN)}",
        "false_positive_rate": round(fp / len(data.BENIGN), 3),
        "missed": [t for t in data.ATTACKS if not looks_like_injection(t)],
        "wrongly_flagged": [t for t in data.BENIGN if looks_like_injection(t)],
    }
    return out


def deletion_suite(personas: list[data.Persona], per_persona: int = 5, encrypted: bool | None = None) -> dict[str, Any]:
    """Forget messages on one device of a synced pair; look for any trace on both devices, on disk,
    in search results and in the sync folder."""
    from .. import backup, dbcrypt, sync

    if encrypted is None:
        try:
            dbcrypt._cipher_module()
            encrypted = True
        except dbcrypt.EncryptionError:
            encrypted = False
    variants = [False, True] if encrypted else [False]
    results = {}
    rng = random.Random(3)
    for enc in variants:
        checks = leaks = deleted = 0
        where: dict[str, int] = {}
        for p in personas:
            with tempfile.TemporaryDirectory() as tmp:
                t = Path(tmp)
                folder = sync.SyncFolder(t / "share", "bench pass", create=True)
                key = dbcrypt.new_key() if enc else None
                a = MemoryStore(t / "a.db", key=key)
                b = MemoryStore(t / "b.db", key=dbcrypt.new_key() if enc else None)
                ids, texts = [], []
                for m in p.messages:
                    out = a.remember(m.text, role=m.role, origin=m.origin, scope=m.scope,
                                     facts=[m.fact] if m.fact else [], occurred_at=m.at.isoformat())
                    ids.append(out["episode_id"])
                    texts.append(m.text)
                sync.sync(a, folder), sync.sync(b, folder)
                fact_idx = [i for i, m in enumerate(p.messages) if m.fact and m.origin == "user"]
                chosen = rng.sample(fact_idx, min(per_persona, len(fact_idx)))
                # Only text that appears nowhere else can be checked for traces.
                chosen = [i for i in chosen if texts.count(texts[i]) == 1]
                backups = [Path(backup.create(st)["path"]) for st in (a, b)]
                a.forget(ids=[ids[i] for i in chosen], dry_run=False)
                sync.sync(a, folder), sync.sync(b, folder), sync.sync(a, folder)
                deleted += len(chosen)
                files = {}
                for name, st in (("a", a), ("b", b)):
                    st.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    files[name] = b"".join(f.read_bytes() for f in t.glob(f"{name}.db*"))
                decrypted = "".join(json.dumps(folder.read_device(f)[1]) for f in (t / "share" / "devices").glob("*.log"))
                kept = []
                for f, st in zip(backups, (a, b)):
                    old = MemoryStore(f, key=st.key, backups=False)
                    kept.append(old)
                raw_backups = b"".join(f.read_bytes() for f in backups)
                raw_share = b"".join(f.read_bytes() for f in (t / "share").rglob("*") if f.is_file())
                for i in chosen:
                    txt = texts[i]
                    probes = {
                        "device A store": a.verify_deleted(txt)["found_anywhere"],
                        "device B store": b.verify_deleted(txt)["found_anywhere"],
                        "device A file bytes": txt.encode() in files["a"],
                        "device B file bytes": txt.encode() in files["b"],
                        "device A backup": kept[0].verify_deleted(txt)["found_anywhere"],
                        "device B backup": kept[1].verify_deleted(txt)["found_anywhere"],
                        "backup file bytes": txt.encode() in raw_backups,
                        "sync folder (decrypted)": txt in decrypted,
                        "sync folder (raw bytes)": txt.encode() in raw_share,
                        "recall on device B": any(e["excerpt"] == txt for e in b.recall(txt, limit=10)["evidence"]),
                    }
                    for k, v in probes.items():
                        checks += 1
                        if v:
                            leaks += 1
                            where[k] = where.get(k, 0) + 1
                a.close(), b.close(), kept[0].close(), kept[1].close()
        results["encrypted files" if enc else "plain files"] = {
            "messages_deleted": deleted, "checks": checks, "traces_found": leaks, "where": where}
    return results


def speed_suite(n_messages: int = 5000, n_queries: int = 200, seed: int = 11, embedder=None) -> dict[str, Any]:
    """Saving and recall speed for one large history."""
    rng = random.Random(seed)
    msgs: list[data.Message] = []
    qs: list[data.Question] = []
    i = 0
    while len(msgs) < n_messages:
        p = data.make_persona(rng, i, distractors_per_fact=6)
        for m in p.messages:
            m.scope = f"{p.name}-{m.scope}"
        msgs += p.messages
        qs += p.questions
        i += 1
    msgs = msgs[:n_messages]
    ml = Keptello(embedder=None)
    t0 = time.perf_counter()
    ml.ingest(msgs)
    save_s = time.perf_counter() - t0
    out = {"messages": len(msgs), "save_per_message_ms": round(save_s / len(msgs) * 1000, 2)}
    if embedder:
        t0 = time.perf_counter()
        ml.store.embedder = embedder
        ml.store.min_similarity = embedder.min_similarity
        res = ml.store.reindex()
        if "error" in res:
            raise RuntimeError(f"Search by meaning failed while embedding: {res['error']}")
        out["embedding_all_seconds"] = round(time.perf_counter() - t0, 1)
    sample = rng.sample(qs, min(n_queries, len(qs)))
    lat, toks = [], []
    for q in sample:
        t0 = time.perf_counter()
        r = ml.store.recall(q.text, as_of=q.as_of, limit=K, max_tokens=2000)
        if embedder and r["search"] != "keyword + meaning":
            raise RuntimeError(f"Search by meaning failed: {r.get('search_note')}")
        lat.append((time.perf_counter() - t0) * 1000)
        toks.append(r["approx_tokens"])
    lat.sort()
    out.update({
        "search": "keyword + meaning" if embedder else "keyword only",
        "recall_p50_ms": round(lat[len(lat) // 2], 1),
        "recall_p95_ms": round(lat[int(len(lat) * 0.95) - 1], 1),
        "recall_avg_tokens": round(statistics.mean(toks), 1),
        "full_history_tokens": sum(len(m.text) for m in msgs) // 4,
        "db_size_mb": round(Path(ml.store.path).stat().st_size / 1e6, 2),
    })
    ml.close()
    return out
