"""Adapters for public long-term memory benchmarks, scored on retrieval: does memlayer put the messages
that hold the answer in front of the model? (Answer accuracy also needs a model to write and grade
answers; retrieval is the part memlayer is responsible for, and needs no API key.)

  LoCoMo       https://github.com/snap-research/locomo         (data/locomo10.json)
  LongMemEval  https://github.com/xiaowu0162/LongMemEval      (longmemeval_s / _oracle json)

Download the files yourself and pass their paths; nothing is fetched by this module.
"""

from __future__ import annotations

import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .data import Message
from .systems import KeywordSearch, Memlayer

KS = (1, 5, 10)


def _locomo_date(s: str) -> datetime | None:
    # e.g. "1:56 pm on 8 May, 2023"
    for fmt in ("%I:%M %p on %d %B, %Y", "%I:%M %p on %d %b, %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            pass
    return None


def _lme_date(s: str) -> datetime | None:
    # e.g. "2023/05/20 (Sat) 02:21"
    m = re.match(r"(\d{4})/(\d{2})/(\d{2})\D+(\d{2}):(\d{2})", s or "")
    if not m:
        return None
    y, mo, d, h, mi = map(int, m.groups())
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


def _recall_at(ranked_ids: list[str], gold: set[str]) -> dict[str, float]:
    return {f"recall@{k}": (len(gold & set(ranked_ids[:k])) / len(gold)) for k in KS}


def _rank_ids(ml: Memlayer, q: str, as_of: str | None = None) -> list[str]:
    r = ml.store.recall(q, as_of=as_of, limit=max(KS), max_tokens=100_000)
    return [e["episode_id"] for e in r["evidence"]]


def _kw_rank(texts: list[str], ids: list[str], q: str) -> list[str]:
    kw = KeywordSearch()
    kw.ingest([Message(datetime.now(timezone.utc), t) for t in texts])
    words = [w for w in re.findall(r"[\w']+", q.lower()) if len(w) > 2]
    if not words:
        return []
    rows = kw.db.execute(
        "SELECT rowid FROM m WHERE m MATCH ? ORDER BY bm25(m) LIMIT ?",
        (" OR ".join(f'"{w}"' for w in words), max(KS)),
    ).fetchall()
    kw.close()
    return [ids[r[0] - 1] for r in rows]


def _mean(rows: list[dict[str, float]]) -> dict[str, float]:
    return {k: round(statistics.mean(r[k] for r in rows), 3) for k in rows[0]} if rows else {}


def locomo(path: str | Path, embedder=None, limit: int | None = None) -> dict[str, Any]:
    samples = json.loads(Path(path).read_text(encoding="utf-8"))[: limit or None]
    ml_rows, kw_rows = [], []
    by_cat: dict[str, list[dict[str, float]]] = {}
    for s in samples:
        conv = s["conversation"]
        msgs, dia = [], []
        n = 1
        while f"session_{n}" in conv:
            at = _locomo_date(conv.get(f"session_{n}_date_time", "")) or datetime(2023, 1, 1, tzinfo=timezone.utc)
            for turn in conv[f"session_{n}"]:
                text = turn.get("text", "")
                if turn.get("blip_caption"):
                    text += f" [shares a photo: {turn['blip_caption']}]"
                msgs.append(Message(at, f"{turn['speaker']}: {text}"))
                dia.append(turn["dia_id"])
            n += 1
        ml = Memlayer(embedder=embedder)
        ml.with_facts = False
        ml.ingest(msgs)
        id_of = dict(zip(dia, ml.ids))
        texts = [m.text for m in msgs]
        for qa in s.get("qa", []):
            gold_dia = [d for d in qa.get("evidence", []) if d in id_of]
            if not gold_dia or qa.get("category") == 5:  # category 5 is unanswerable by design
                continue
            gold = {id_of[d] for d in gold_dia}
            r = _recall_at(_rank_ids(ml, qa["question"]), gold)
            ml_rows.append(r)
            by_cat.setdefault(str(qa.get("category")), []).append(r)
            kw_rows.append(_recall_at(_kw_rank(texts, ml.ids, qa["question"]), gold))
        ml.close()
    names = {"1": "multi-hop", "2": "temporal", "3": "open-domain", "4": "single-hop"}
    return {
        "dataset": "LoCoMo", "conversations": len(samples), "questions": len(ml_rows),
        "memlayer (messages only)": _mean(ml_rows), "keyword search baseline": _mean(kw_rows),
        "memlayer by category": {names.get(c, c): _mean(v) for c, v in sorted(by_cat.items())},
    }


def longmemeval(path: str | Path, embedder=None, limit: int | None = None) -> dict[str, Any]:
    items = json.loads(Path(path).read_text(encoding="utf-8"))[: limit or None]
    sess_rows, turn_rows, kw_rows = [], [], []
    by_type: dict[str, list[dict[str, float]]] = {}
    for it in items:
        msgs, sess_of, gold_turns = [], [], []
        for sid, date, sess in zip(it["haystack_session_ids"], it["haystack_dates"], it["haystack_sessions"]):
            at = _lme_date(date) or datetime(2023, 1, 1, tzinfo=timezone.utc)
            for turn in sess:
                role = "assistant" if turn["role"] == "assistant" else "user"
                msgs.append(Message(at, turn["content"], role=role, origin=role))
                sess_of.append(sid)
                gold_turns.append(bool(turn.get("has_answer")))
        ml = Memlayer(embedder=embedder)
        ml.with_facts = False
        ml.ingest(msgs)
        ranked = _rank_ids(ml, it["question"])
        sess_by_id = dict(zip(ml.ids, sess_of))
        answer_sessions = set(it.get("answer_session_ids", []))
        if not answer_sessions or it["question_id"].endswith("_abs"):  # abstention questions have no answer
            ml.close()
            continue
        # Session level: is a message from an answer session among the top k?
        r = {f"recall@{k}": float(any(sess_by_id[i] in answer_sessions for i in ranked[:k])) for k in KS}
        sess_rows.append(r)
        by_type.setdefault(it.get("question_type", "?"), []).append(r)
        gold_ids = {i for i, g in zip(ml.ids, gold_turns) if g}
        if gold_ids:
            turn_rows.append(_recall_at(ranked, gold_ids))
        kw_ranked = _kw_rank([m.text for m in msgs], ml.ids, it["question"])
        kw_rows.append({f"recall@{k}": float(any(sess_by_id[i] in answer_sessions for i in kw_ranked[:k])) for k in KS})
        ml.close()
    return {
        "dataset": "LongMemEval", "questions": len(sess_rows),
        "memlayer (messages only), session recall": _mean(sess_rows),
        "memlayer (messages only), answer-turn recall": _mean(turn_rows),
        "keyword search baseline, session recall": _mean(kw_rows),
        "memlayer by question type": {k: _mean(v) for k, v in sorted(by_type.items())},
    }
