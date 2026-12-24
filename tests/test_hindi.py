"""Hindi and Hinglish: whole words in the search index, one key for many spellings, and the language setting.
No model is needed here; how well the model finds things is measured in the README."""

import json
import sqlite3
import time

import numpy as np
import pytest

from keptello import embed, hindi, installer, model, rerank
from keptello.maintenance import _key as value_key
from keptello.store import MemoryStore, _recall_query
from keptello.words import words


@pytest.fixture
def st(tmp_path):
    s = MemoryStore(tmp_path / "m.db", embedder=None)
    yield s
    s.close()


def found(st, q, **kw):
    return [e["excerpt"] if "excerpt" in e else e["text"] for e in st.recall(q, **kw)["evidence"]]


def test_words_keep_their_vowel_signs():
    assert words("मुझे चाय पसंद है") == ["मुझे", "चाय", "पसंद", "है"]
    assert words("எனக்கு காபி") == ["எனக்கு", "காபி"] and words("I don't") == ["i", "don't"]


def test_two_different_words_are_not_the_same_value():
    assert value_key("कल") != value_key("काल") != value_key("कुल")


@pytest.mark.parametrize("said, asked", [
    ("मुझे अदरक वाली चाय पसंद है", "मुझे कौन सी चाय पसंद है?"),
    ("मुझे अदरक वाली चाय पसंद है", "chaay kaunsi pasand hai"),
    ("mujhe adrak wali chai pasand hai", "मुझे कौन सी चाय पसंद है?"),
    ("meri behen ki shaadi february me hai", "bahan ki shadi kab hai"),
    ("मेरी नौकरी पुणे में है", "meri naukri kaha hai"),
    ("எனக்கு காபி பிடிக்கும்", "காபி"),
])
def test_found_across_alphabets_and_spellings(st, said, asked):
    for t in ("मुझे कल दफ्तर जाना है", "kal mujhe office jana hai", "I like green tea", "நான் வீட்டில் இருக்கிறேன்"):
        st.remember(t)
    st.remember(said)
    assert found(st, asked)[0] == said
    assert st.search_messages(asked)["results"][0]["excerpt"] == said if "results" in st.search_messages(asked) else True


def test_a_long_message_and_a_fact_too(st):
    st.remember("यह एक लंबी बात है। " * 120 + "मेरा डॉक्टर संजय है। " + "और कुछ नहीं। " * 100)
    assert "संजय" in found(st, "mera doctor sanjay")[0]
    st.remember("x", facts=[{"subject": "user", "predicate": "likes", "value": "चाय", "exclusive": False}])
    assert any("चाय" in f["text"] for f in st.recall("chai pasand hai kya")["facts"])


def test_small_words_do_not_decide():
    q = _recall_query("मेरी बहन का नाम क्या है")[0]
    assert "बहन" in q and "मेरी" not in q and "क्या" not in q
    assert '"kya"' not in _recall_query("meri behen ka naam kya hai")[0]


def test_english_is_left_alone(st):
    for t in ("Main St is closed", "He ate the par course", "The main reason is cost", "La casa de mi hermano", "Ne plus ultra"):
        assert not hindi.is_hinglish(t) and hindi.sounds(t) is None, t
    assert "OR sound" not in _recall_query("what is the main road called")[0]
    # an English word that happens to equal a sound key finds nothing by accident
    st.remember("चाय")
    assert found(st, "che") == []


@pytest.mark.parametrize("roman, native", [("mujhe neend nahi aati", "मुझे नींद नहीं आती"), ("meri behen ki shaadi", "मेरी बहन की शादी"),
                                           ("mera phone toot gaya", "मेरा phone टूट गया")])
def test_hinglish_to_hindi_script(roman, native):
    assert hindi.to_devanagari(roman) == native


def test_long_hostile_text_is_quick():
    t = time.time()
    for text in ("a" * 100_000, "hai " * 25_000, "ा" * 100_000, "aeiou" * 20_000 + " hai kya"):
        hindi.sounds(text)
        hindi.to_devanagari(text)
        hindi.is_hinglish(text)
    assert time.time() - t < 3


def test_forget_removes_every_trace(st):
    ep = st.remember("मेरा पासपोर्ट अलमारी में है")["episode_id"]
    st.forget(ids=[ep], dry_run=False)
    assert found(st, "passport almari", limit=5) == [] and found(st, "पासपोर्ट") == []
    assert st.db.execute("SELECT count(*) FROM episodes_fts").fetchone()[0] == 0


def test_an_older_file_is_upgraded(tmp_path):
    p = tmp_path / "old.db"
    st = MemoryStore(p, embedder=None, key=None)
    st.remember("मुझे चाय पसंद है", facts=[{"subject": "user", "predicate": "likes", "value": "चाय", "exclusive": False}])
    st.remember("लंबी बात " * 400 + "समोसा")
    st.recall("x")
    st.close()
    db = sqlite3.connect(p)  # as version 1 left it
    for table, cols, fill in (("episodes_fts", "id UNINDEXED, content", "SELECT id, content FROM episodes"),
                              ("facts_fts", "id UNINDEXED, text", "SELECT id, subject||' '||predicate||' '||value FROM facts"),
                              ("chunks_fts", "id UNINDEXED, episode_id UNINDEXED, text", "SELECT id, episode_id, text FROM chunks")):
        db.execute(f"DROP TABLE {table}")
        db.execute(f"CREATE VIRTUAL TABLE {table} USING fts5({cols}, tokenize='porter unicode61')")
        db.execute(f"INSERT INTO {table} {fill}")
    db.execute("PRAGMA user_version=1")
    db.commit()
    db.close()
    st = MemoryStore(p, embedder=None, key=None)
    assert found(st, "chai pasand hai")[0] == "मुझे चाय पसंद है" and "समोसा" in found(st, "samosa kya hai")[0]
    assert st.recall("chai pasand hai")["facts"]
    assert st.db.execute("PRAGMA user_version").fetchone()[0] == 2
    st.close()
    MemoryStore(p, embedder=None, key=None).close()


def test_ranking_model_leaves_hindi_and_hinglish_alone():
    assert rerank.readable("I like tea") and not rerank.readable("mujhe chai pasand hai") and not rerank.readable("मुझे चाय")


def test_language_setting(monkeypatch):
    pytest.importorskip("fastembed")
    monkeypatch.setenv("KEPTELLO_EMBEDDER", "local")
    assert type(embed.from_env()) is embed.LocalEmbedder
    monkeypatch.setenv("KEPTELLO_LANGUAGE", "hindi")
    e = embed.from_env()
    assert isinstance(e, embed.IndianEmbedder) and e.model_name == model.INDIAN
    monkeypatch.setenv("KEPTELLO_EMBED_MODEL", "BAAI/bge-small-en-v1.5")  # a model named by hand wins
    assert type(embed.from_env()) is embed.LocalEmbedder


def test_vectors_get_the_right_text_and_language():
    seen = []

    class Fake:
        def embed(self, texts):
            seen.extend(texts)
            return [np.ones(384) for _ in texts]
    e = embed.IndianEmbedder()
    e._model = Fake()
    v = e.embed(["mujhe neend nahi aati", "मुझे नींद नहीं आती", "I can't sleep"], "document")
    assert seen == ["query: मुझे नींद नहीं आती", "query: मुझे नींद नहीं आती", "query: I can't sleep"]
    assert v.shape == (3, 384) and np.allclose(np.linalg.norm(v, axis=1), 1) and not np.allclose(v[1], v[2])


def test_setup_suggests_hindi_to_those_who_write_it(st):
    for t in ("मुझे चाय पसंद है", "kal mujhe office jana hai", "meri behen ki shaadi hai"):
        st.remember(t)
    assert hindi.used_in(st.db) and installer._writes_hindi(__import__("pathlib").Path(st.path))
    for i in range(200):
        st.remember(f"Plain English message number {i}")
    assert not hindi.used_in(st.db)


def test_setup_saves_the_language(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    monkeypatch.setenv("KEPTELLO_CONFIG", str(cfg))
    monkeypatch.setattr(installer, "has", lambda m: m == "fastembed")
    asked = []
    monkeypatch.setattr(installer, "_get_model", lambda ask, report, name: asked.append(name) or "local, model ready")
    r = installer.setup(installer.Options(yes=True, clients=[], browser=False, plugin=False, embedder="local", language="hindi"))
    assert json.loads(cfg.read_text())["language"] == "hindi" and asked == [model.INDIAN]
    assert "Hindi" in next(s["result"] for s in r["steps"] if s["step"] == "search by meaning")
    installer.setup(installer.Options(yes=True, clients=[], browser=False, plugin=False))
    assert asked == [model.INDIAN] * 2  # kept
