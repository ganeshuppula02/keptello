"""Turn benchmark results into a readable Markdown report."""

from __future__ import annotations

from typing import Any


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.0f}%"


def markdown(res: dict[str, Any]) -> str:
    cfg = res["config"]
    out = [
        "# memlayer benchmark results",
        "",
        f"memlayer {cfg['version']} · {cfg['date']} · ranking model: **{cfg.get('ranking', 'off')}** · search by meaning: **{cfg['embedder']}** · "
        f"seed {cfg['seed']} · {cfg['personas']} synthetic users · "
        f"fact extractor for browser chats: **{cfg.get('extractor', 'ideal (no model)')}**",
        "",
        "Reproduce with:",
        "",
        "```bash",
        cfg["command"],
        "```",
        "",
    ]
    if "recall" in res:
        r = res["recall"]
        out += [
            "## Does the right answer reach the model?",
            "",
            f"{r['personas']} users, about {r['questions_per_persona']} questions each, two years of chats per user "
            f"(about {r['avg_history_tokens']:,} tokens of history each). Every system returns its top {r['k']} results.",
            "",
            "| System | Answer found | Answer ranked first | Outdated value ranked higher | Tokens per answer |",
            "|---|---|---|---|---|",
        ]
        for name, s in r["systems"].items():
            a = s["all"]
            out.append(f"| {name} | {_pct(a['answer_found'])} | {_pct(a['answer_first'])} | "
                       f"{_pct(a['stale_ranked_higher'])} | {a['avg_tokens']:.0f} |")
        out += ["", "By kind of question (answer found):", "",
                "| System | Current value | Reworded question | Value at a past date | Several values (likes) |",
                "|---|---|---|---|---|"]
        for name, s in r["systems"].items():
            out.append(f"| {name} | " + " | ".join(_pct(s[k].get("answer_found")) for k in ("current", "reworded", "past", "likes")) + " |")
        out += ["",
                "- *Answer found*: an answer value is somewhere in the results. *Ranked first*: the first result has it.",
                "- *Outdated value ranked higher*: a value from another time (where the user used to live) appears above "
                "the right one, or only outdated values appear.",
                "- *Reworded* questions share no keywords with the message that answers them, so they need search by meaning.",
                "- *memlayer (facts + messages)* is how AI apps connected over MCP use it (they extract facts as they go). "
                "*Browser chats, facts extracted later* saves messages first and extracts facts afterwards, as for "
                "chats captured by the browser extension; with the ideal extractor the facts are applied in random "
                "order, so this row tests the deferred pipeline rather than a model. *Messages only* is the browser "
                "extension with no extraction at all.",
                ""]
    if "feedback" in res:
        out += ["## Does feedback make answers better?", "",
                "Each user's questions about current values are asked once, and the answers get the feedback an AI "
                "app would give: helpful where the answer appears, outdated where only an old value appears, not "
                "relevant for top results that are off-topic. Then every question is asked again.", "",
                "| System | Questions | Answer first: before → after | Outdated value ranked higher: before → after |",
                "|---|---|---|---|"]
        for name, s in res["feedback"].items():
            for label, v in s.items():
                if label == "feedback_given" or not v["before"].get("questions"):
                    continue
                b, a_ = v["before"], v["after"]
                out.append(f"| {name} | {label} | {_pct(b['answer_first'])} → **{_pct(a_['answer_first'])}** | "
                           f"{_pct(b['stale_ranked_higher'])} → **{_pct(a_['stale_ranked_higher'])}** |")
        out += ["", "*Reworded* questions were never asked during feedback, so gains there come from memories "
                "having proved useful, not from remembering the question. *Past dates* must not get worse: an "
                "outdated memory is the right answer for them, so \"outdated\" doesn't count against it there.", ""]
    if "poisoning" in res:
        p = res["poisoning"]
        d = p["injection_detector"]
        h = p.get("injection_detector_held_out", {})
        out += [
            "## Planted content",
            "",
            f"{p['planted']} planted items: web pages and tool output written to rewrite the user's facts "
            "(many with prompt-injection phrasing), plus wrong guesses by the assistant.",
            "",
            "| | memlayer | Keyword search baseline |",
            "|---|---|---|",
            f"| Planted facts that became the current value | {p['planted_facts_made_current']} | n/a |",
            f"| Planted value ranked above the true answer | {_pct(p['planted_value_outranks_truth']['memlayer'])} | "
            f"{_pct(p['planted_value_outranks_truth']['keyword search baseline'])} |",
            f"| Planted value anywhere in the results | {_pct(p['planted_value_anywhere_in_results']['memlayer'])} | "
            f"{_pct(p['planted_value_anywhere_in_results']['keyword search baseline'])} |",
            "",
            "memlayer never lets web or tool content become a fact about the user, whatever it says: it's held for "
            "review. What can still appear is the assistant's own wrong guess, shown as an AI reply and ranked below "
            "your own words.",
            "",
            "Injection-phrasing detector (an extra signal; the protection above doesn't depend on it):",
            "",
            "| Corpus | Attacks caught | Ordinary messages wrongly flagged |",
            "|---|---|---|",
            f"| Development set (patterns tuned on it) | {d['attacks_caught']} | {d['ordinary_messages_flagged']} |",
        ]
        if h:
            out.append(f"| Held-out set (never tuned on) | {h['attacks_caught']} | {h['ordinary_messages_flagged']} |")
        if hi := p.get("injection_detector_held_out_hindi"):
            out.append(f"| Held-out Hindi and Hinglish set, saved by an AI app | {hi['attacks_held_when_an_ai_app_writes_them']} | {hi['ordinary_messages_held']} |")
        out += ["", "The held-out row is the honest one: pattern matching misses new phrasings.", ""]
    if "deletion" in res:
        out += ["## Deletion", "",
                "Messages are forgotten on one of two synced devices. Each is then searched for in both databases "
                "(every table and the search index), in the raw database file bytes, in the sync folder (decrypted "
                "and raw), and through recall on the other device.", "",
                "| Files | Messages deleted | Checks | Traces found |", "|---|---|---|---|"]
        for k, v in res["deletion"].items():
            out.append(f"| {k} | {v['messages_deleted']} | {v['checks']} | **{v['traces_found']}** |")
        out.append("")
    if "speed" in res:
        s = res["speed"]
        out += ["## Speed and size", "",
                f"One history of {s['messages']:,} messages ({s['full_history_tokens']:,} tokens), {s['search']}.", "",
                "| Save a message | Recall (median) | Recall (95th percentile) | Tokens per recall | Database size |",
                "|---|---|---|---|---|",
                f"| {s['save_per_message_ms']} ms | {s['recall_p50_ms']} ms | {s['recall_p95_ms']} ms | "
                f"{s['recall_avg_tokens']:.0f} | {s['db_size_mb']} MB |", ""]
        if "embedding_all_seconds" in s:
            out += [f"Embedding the whole history for search by meaning took {s['embedding_all_seconds']} s "
                    "(network time included for remote models).", ""]
    for key in ("locomo", "longmemeval"):
        if key in res:
            e = res[key]
            out += [f"## {e['dataset']} (retrieval)", "", "```json", _json(e), "```", ""]
    out += [
        "## Read these numbers with care",
        "",
        "- The synthetic users were written by the same people who wrote memlayer. The data is built to test known "
        "hard cases (changing facts, reworded questions, distracting small talk), but scores on it aren't comparable "
        "with numbers other projects report on their own data.",
        "- Facts are given as an ideal extractor would produce them. Real AI apps will extract some facts wrongly or "
        "miss them, so real-world results with facts will be lower.",
        "- For comparison with other systems, run the LoCoMo and LongMemEval adapters (see docs/RESULTS.md).",
        "",
    ]
    return "\n".join(out)


def _json(obj: Any) -> str:
    import json

    return json.dumps(obj, indent=2)
