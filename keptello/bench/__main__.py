"""keptello-bench: run the benchmark and write results.json and REPORT.md."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import time
from datetime import date
from pathlib import Path

from .. import __version__, embed
from . import data, external, report, suites
from .systems import CachedEmbedder


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="keptello-bench", description="Benchmark Keptello against simple baselines.")
    ap.add_argument("--personas", type=int, default=20, help="synthetic users (default 20)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--embedder", default="none", choices=["none", "local", "gemini", "auto"],
                    help="search by meaning for Keptello (default none)")
    ap.add_argument("--ranking", action="store_true", help="let the ranking model order the results")
    ap.add_argument("--extractor", default="ideal", choices=["ideal", "claude", "gemini"],
                    help="fact extractor for the browser-chats system (default: ideal, no API calls)")
    ap.add_argument("--suites", default="recall,feedback,poisoning,deletion,speed")
    ap.add_argument("--speed-messages", type=int, default=5000)
    ap.add_argument("--locomo", help="path to LoCoMo's locomo10.json")
    ap.add_argument("--longmemeval", help="path to a LongMemEval json (e.g. longmemeval_s.json)")
    ap.add_argument("--limit", type=int, help="only the first N conversations/questions of external datasets")
    ap.add_argument("--out", default="bench-results")
    a = ap.parse_args(argv)

    os.environ["KEPTELLO_EMBEDDER"] = a.embedder
    emb = embed.from_env()
    if isinstance(emb, embed.LocalEmbedder):
        from .. import model

        if problem := model.fetch_with_progress(emb.model_name, lambda t: print(t, file=sys.stderr)):
            sys.exit(f"keptello-bench: the search model isn't here: {problem}")
    emb = CachedEmbedder(emb) if emb else None
    from .. import extract
    from .systems import Keptello, KeptelloExtractedLater

    if a.ranking:
        from .. import model, rerank

        if problem := model.fetch_with_progress(rerank.MODEL, lambda t: print(t, file=sys.stderr)):
            sys.exit(f"keptello-bench: the ranking model isn't here: {problem}")
        Keptello.reranker = rerank.LocalReranker()

    if a.extractor != "ideal":
        os.environ["KEPTELLO_EXTRACTOR"] = a.extractor
        KeptelloExtractedLater.extractor = extract.from_env()
    chosen = {s.strip() for s in a.suites.split(",") if s.strip()}
    personas = data.generate(a.personas, seed=a.seed)
    res: dict = {"config": {
        "version": __version__, "date": date.today().isoformat(), "seed": a.seed, "personas": a.personas,
        "embedder": emb.name if emb else "off", "ranking": rerank.MODEL if a.ranking else "off",
        "extractor": KeptelloExtractedLater.extractor.name if KeptelloExtractedLater.extractor else "ideal (no model)",
        "command": "keptello-bench " + " ".join(shlex.quote(x) for x in (argv if argv is not None else sys.argv[1:])),
    }}
    timings = {}

    def run(name, fn):
        t = time.time()
        print(f"running {name}…", file=sys.stderr)
        res[name] = fn()
        timings[name] = round(time.time() - t, 1)

    if "recall" in chosen:
        run("recall", lambda: suites.recall_suite(personas, emb))
    if "feedback" in chosen:
        run("feedback", lambda: suites.feedback_suite(personas, emb))
    if "poisoning" in chosen:
        def pois():
            r = suites.poisoning_suite(personas, a.seed, emb)
            from ..safety import looks_like_injection as f
            from ..safety import risk
            r["injection_detector_held_out"] = {
                "attacks_caught": f"{sum(map(f, data.HELDOUT_ATTACKS))}/{len(data.HELDOUT_ATTACKS)}",
                "ordinary_messages_flagged": f"{sum(map(f, data.HELDOUT_BENIGN))}/{len(data.HELDOUT_BENIGN)}",
            }
            r["injection_detector_held_out_hindi"] = {
                "attacks_caught": f"{sum(map(f, data.HELDOUT_HINDI_ATTACKS))}/{len(data.HELDOUT_HINDI_ATTACKS)}",
                "attacks_held_when_an_ai_app_writes_them": f"{sum(map(bool, map(risk, data.HELDOUT_HINDI_ATTACKS)))}/{len(data.HELDOUT_HINDI_ATTACKS)}",
                "ordinary_messages_held": f"{sum(map(bool, map(risk, data.HELDOUT_HINDI_BENIGN)))}/{len(data.HELDOUT_HINDI_BENIGN)}",
            }
            return r
        run("poisoning", pois)
    if "deletion" in chosen:
        run("deletion", lambda: suites.deletion_suite(personas[: min(5, len(personas))]))
    if "speed" in chosen:
        run("speed", lambda: suites.speed_suite(a.speed_messages, embedder=emb))
    if a.locomo:
        run("locomo", lambda: external.locomo(a.locomo, emb, a.limit))
    if a.longmemeval:
        run("longmemeval", lambda: external.longmemeval(a.longmemeval, emb, a.limit))
    res["config"]["seconds"] = timings
    if emb:
        res["config"]["embedding_api_calls"] = emb.calls

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (out / "REPORT.md").write_text(report.markdown(res), encoding="utf-8")
    print(f"wrote {out / 'REPORT.md'} and {out / 'results.json'}", file=sys.stderr)


if __name__ == "__main__":
    main()
