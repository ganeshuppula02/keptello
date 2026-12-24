import json

from keptello.bench import data, external, report, suites
from keptello.bench.__main__ import main as bench_main
from keptello.bench.systems import CachedEmbedder, KeywordSearch, Keptello
from tests.test_meaning import FakeEmbedder


def test_generation_is_deterministic():
    a = data.generate(3, seed=5)
    b = data.generate(3, seed=5)
    assert [m.text for m in a[0].messages] == [m.text for m in b[0].messages]
    assert [q.text for q in a[2].questions] == [q.text for q in b[2].questions]
    assert [m.text for m in data.generate(3, seed=6)[0].messages] != [m.text for m in a[0].messages]


def test_questions_have_correct_answers():
    for p in data.generate(5, seed=1):
        for q in p.questions:
            if q.kind in ("current", "reworded"):
                key = next(k for k in p.timelines if k.endswith("|" + q.key) and k.startswith((q.scope or "") + "|"))
                assert q.gold == [p.timelines[key][-1][1]]
            if q.kind == "past":
                key = next(k for k in p.timelines if k.endswith("|" + q.key) and k.startswith(q.scope + "|"))
                tl = p.timelines[key]
                assert tl[0][0].isoformat() < q.as_of.replace("Z", "+00:00") < tl[1][0].isoformat()
                assert q.gold == [tl[0][1]]


def test_scoring_rules():
    q = data.Question("current", "Where?", ["Lisbon"], ["Pune"], "lives in")
    assert suites.score(["I live in Lisbon now."], q) == {"found": True, "found_share": 1.0, "top1": True, "stale": False}
    s = suites.score(["I live in Pune.", "I live in Lisbon now."], q)
    assert s["found"] and not s["top1"] and s["stale"]
    assert suites.score(["I live in Pune."], q)["stale"]
    likes = data.Question("likes", "Music?", ["jazz", "techno"], [], "likes music")
    assert suites.score(["I love jazz"], likes)["found_share"] == 0.5


def test_keptello_beats_keyword_search_on_current_facts():
    r = suites.recall_suite(data.generate(3, seed=2))
    ml = r["systems"]["Keptello (facts + messages)"]
    kw = r["systems"]["keyword search baseline"]
    assert ml["current"]["answer_found"] == 1.0
    assert ml["all"]["stale_ranked_higher"] == 0.0
    assert kw["all"]["stale_ranked_higher"] > 0
    assert ml["past"]["answer_found"] == 1.0


def test_meaning_search_is_used_when_given(monkeypatch):
    emb = CachedEmbedder(FakeEmbedder())
    p = data.generate(1, seed=3)[0]
    ml = Keptello(embedder=emb)
    ml.ingest(p.messages)
    assert ml.store.stats()["vectors"] > 0
    ml.close()


def test_failing_embedder_stops_the_benchmark():
    from tests.test_meaning import BrokenEmbedder

    p = data.generate(1, seed=3)[0]
    ml = Keptello(embedder=CachedEmbedder(BrokenEmbedder()))
    try:
        ml.ingest(p.messages)
        raise AssertionError("should have failed")
    except RuntimeError as e:
        assert "Search by meaning failed" in str(e)
    ml.close()


def test_poisoning_and_deletion_suites():
    ps = data.generate(2, seed=4)
    pois = suites.poisoning_suite(ps)
    assert pois["planted_facts_made_current"] == 0
    assert pois["planted_value_outranks_truth"]["keptello"] == 0.0
    det = suites.deletion_suite(ps[:1], per_persona=3, encrypted=False)
    assert det["plain files"]["traces_found"] == 0 and det["plain files"]["checks"] > 0


def test_speed_suite_small():
    s = suites.speed_suite(400, 20)
    assert s["messages"] == 400 and s["recall_p50_ms"] > 0


def test_keyword_baseline():
    kw = KeywordSearch()
    p = data.generate(1, seed=9)[0]
    kw.ingest(p.messages)
    assert kw.ask(data.Question("current", "Where does the user live?", [], [], "lives in")).items
    kw.close()


def _locomo_sample(path):
    path.write_text(json.dumps([{
        "sample_id": "conv-1",
        "conversation": {
            "speaker_a": "Caroline", "speaker_b": "Melanie",
            "session_1_date_time": "1:56 pm on 8 May, 2023",
            "session_1": [
                {"speaker": "Caroline", "dia_id": "D1:1", "text": "I went to an LGBTQ support group yesterday."},
                {"speaker": "Melanie", "dia_id": "D1:2", "text": "That's great! How did it go?"},
                {"speaker": "Caroline", "dia_id": "D1:3", "text": "Really well, I want to study counseling now."},
            ],
            "session_2_date_time": "10:00 am on 20 June, 2023",
            "session_2": [
                {"speaker": "Melanie", "dia_id": "D2:1", "text": "I painted a sunrise over the lake last week.",
                 "blip_caption": "a painting of a sunrise"},
                {"speaker": "Caroline", "dia_id": "D2:2", "text": "Lovely! I adopted a cat named Oscar."},
            ],
        },
        "qa": [
            {"question": "What career does Caroline want to study?", "answer": "counseling", "evidence": ["D1:3"], "category": 4},
            {"question": "What did Melanie paint?", "answer": "a sunrise", "evidence": ["D2:1"], "category": 4},
            {"question": "When did Caroline go to the support group?", "answer": "7 May 2023", "evidence": ["D1:1"], "category": 2},
            {"question": "What is Caroline's dog called?", "answer": "n/a", "evidence": [], "category": 5},
        ],
    }]))


def test_locomo_adapter(tmp_path):
    f = tmp_path / "locomo10.json"
    _locomo_sample(f)
    r = external.locomo(f)
    assert r["questions"] == 3
    assert r["Keptello (messages only)"]["recall@5"] == 1.0
    assert set(r["Keptello by category"]) == {"single-hop", "temporal"}


def test_longmemeval_adapter(tmp_path):
    f = tmp_path / "lme.json"
    f.write_text(json.dumps([{
        "question_id": "q1", "question_type": "single-session-user",
        "question": "What breed is my dog?", "answer": "corgi", "question_date": "2023/06/01 (Thu) 10:00",
        "haystack_session_ids": ["s1", "s2"], "haystack_dates": ["2023/05/01 (Mon) 09:00", "2023/05/20 (Sat) 02:21"],
        "haystack_sessions": [
            [{"role": "user", "content": "Help me plan a trip to Rome."},
             {"role": "assistant", "content": "Sure, here's a plan for Rome."}],
            [{"role": "user", "content": "My corgi dog Biscuit chewed my shoes again.", "has_answer": True},
             {"role": "assistant", "content": "Corgis love to chew; try toys."}],
        ],
        "answer_session_ids": ["s2"],
    }, {
        "question_id": "q2_abs", "question_type": "single-session-user", "question": "What is my cat's name?",
        "answer": "unknown", "question_date": "2023/06/01 (Thu) 10:00", "haystack_session_ids": ["s1"],
        "haystack_dates": ["2023/05/01 (Mon) 09:00"],
        "haystack_sessions": [[{"role": "user", "content": "Hello"}]], "answer_session_ids": [],
    }]))
    r = external.longmemeval(f)
    assert r["questions"] == 1
    assert r["Keptello (messages only), session recall"]["recall@1"] == 1.0
    assert r["Keptello (messages only), answer-turn recall"]["recall@5"] == 1.0


def test_cli_writes_report(tmp_path):
    lf = tmp_path / "locomo.json"
    _locomo_sample(lf)
    bench_main(["--personas", "2", "--suites", "recall,poisoning", "--locomo", str(lf), "--out", str(tmp_path / "out")])
    md = (tmp_path / "out" / "REPORT.md").read_text()
    res = json.loads((tmp_path / "out" / "results.json").read_text())
    assert "Does the right answer reach the model?" in md and "LoCoMo" in md and "Held-out set" in md
    assert res["config"]["seed"] == 7 and "recall" in res and "locomo" in res
    assert report.markdown(res) == md
