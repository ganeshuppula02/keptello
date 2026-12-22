"""Downloading the search model: during setup, never during a save, and never hanging."""

import json
import os
import sys
import threading
import time
import types

import numpy as np
import pytest

from memlayer import doctor, embed, installer, model, runtime
from memlayer.store import MemoryStore

M = model.DEFAULT_MODEL

GOOD = """
import os, sys, time
f = open(os.path.join(sys.argv[1], "weights.incomplete"), "ab")
for _ in range(5):
    f.write(b"x" * 300_000); f.flush(); time.sleep(0.1)
open(os.path.join(sys.argv[1], "runs"), "a").write("x")
"""
STUCK = "import time; time.sleep(60)"
HALF = "import sys, time; open(sys.argv[1] + '/half', 'ab').write(b'x' * 5); time.sleep(60)"
BROKEN = "import sys; print('noise', file=sys.stderr); sys.exit('ConnectError: no route')"


@pytest.fixture
def child(tmp_path, monkeypatch):
    """Replace the real download with a script; child(first, second) for the two ways of downloading."""
    monkeypatch.setenv("MEMLAYER_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setattr(model, "_total_mb", lambda m: 2)

    def use(*scripts):
        left = list(scripts)
        monkeypatch.setattr(model, "_command", lambda m, d: [sys.executable, "-c", left.pop(0) if len(left) > 1 else left[0], str(d)])
    use(GOOD)
    return use


class FakeTextEmbedding:
    made = []

    def __init__(self, name, cache_dir, local_files_only):
        assert local_files_only  # loading must never go to the network
        FakeTextEmbedding.made.append(cache_dir)

    def passage_embed(self, texts):
        return [np.array([1.0, 0.0] if "match" in t else [0.0, 1.0]) for t in texts]

    def query_embed(self, texts):
        return [np.array([1.0, 0.0])]


@pytest.fixture
def fake_library(monkeypatch):
    FakeTextEmbedding.made = []
    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=FakeTextEmbedding))


def test_download_shows_progress_and_happens_once(child):
    seen = []
    assert model.state(M)["state"] == "missing"
    model.fetch(M, lambda d, t: seen.append((d, t)))
    assert model.ready(M) and seen[-1][1] == 2 and max(d for d, _ in seen) == 1  # never claims to be done early
    model.fetch(M)
    d = model.folder()
    assert (d / "runs").read_text() == "x" and not list(d.glob("*.fetching"))


def test_a_download_that_hangs_is_stopped_and_the_other_way_is_tried(child):
    child(STUCK, GOOD)
    t = time.monotonic()
    model.fetch(M, stall=1)
    assert model.ready(M) and time.monotonic() - t < 15


@pytest.mark.parametrize("script,why", [(STUCK, "no data arrived"), (HALF, "stopped halfway"), (BROKEN, "ConnectError: no route")])
def test_failure_has_a_reason_and_the_background_waits(child, script, why, monkeypatch):
    child(script)
    with pytest.raises(model.ModelError, match=why):
        model.fetch(M, stall=0.8)
    assert model.state(M)["state"] == "failed" and why in model.describe(M)
    monkeypatch.setenv("MEMLAYER_MODEL_DOWNLOAD", "1")
    monkeypatch.setattr(model.subprocess, "Popen", lambda *a, **k: pytest.fail("retried at once"))
    assert model.fetch_in_background(M) is False


def test_background_download_starts_when_allowed(child, monkeypatch):
    started = []
    monkeypatch.setattr(model.subprocess, "Popen", lambda *a, **k: started.append(a[0]))
    assert model.fetch_in_background(M) is False  # tests turn it off, as a user can
    monkeypatch.setenv("MEMLAYER_MODEL_DOWNLOAD", "1")
    assert model.fetch_in_background(M) and M in started[0]


def test_two_programs_download_once(child):
    ts = [threading.Thread(target=model.fetch, args=(M,)) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert model.ready(M) and (model.folder() / "runs").read_text() == "x"


def test_a_crashed_download_doesnt_block_the_next(child):
    lock = model._file(M, "fetching")
    lock.parent.mkdir(parents=True)
    lock.write_text("{}")
    os.utime(lock, (1, 1))
    model.fetch(M)
    assert model.ready(M)


def test_full_disk_and_unknown_model(child, monkeypatch):
    monkeypatch.setattr(model.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=1000))
    with pytest.raises(model.ModelError, match="disk space"):
        model.fetch(M)
    monkeypatch.undo()
    pytest.importorskip("fastembed")
    with pytest.raises(model.ModelError, match="no local model called"):
        model._total_mb("nobody/nothing")


def test_ctrl_c_stops_the_download_and_keeps_what_arrived(child):
    def stop(done, total):
        if (model.folder() / "weights.incomplete").exists():
            raise KeyboardInterrupt
    child(GOOD.replace("range(5)", "range(500)"))
    with pytest.raises(KeyboardInterrupt):
        model.fetch(M, stop)
    size = (model.folder() / "weights.incomplete").stat().st_size
    time.sleep(0.4)
    assert (model.folder() / "weights.incomplete").stat().st_size == size  # the child is gone
    assert model.state(M)["state"] == "missing"


def test_saving_without_the_model_is_instant_and_catches_up(child, fake_library, tmp_path):
    s = MemoryStore(tmp_path / "m.db", embedder=embed.LocalEmbedder())
    s.interactive = True
    s.remember("a match")
    r = s.recall("zebra")
    assert r["evidence"] == [] and r["search_note"] == "Keyword search only: the search model isn't on this computer yet"
    assert FakeTextEmbedding.made == []
    model._file(M, "fetching").parent.mkdir(parents=True, exist_ok=True)
    model._file(M, "fetching").write_text(json.dumps({"done_mb": 1, "total_mb": 2}))
    assert "downloading (1 of about 2 MB)" in s.recall("zebra")["search_note"]
    model._file(M, "fetching").unlink()
    model.fetch(M)
    assert [e["excerpt"] for e in s.recall("zebra")["evidence"]] == ["a match"]  # without a restart
    assert FakeTextEmbedding.made == [str(model.folder())]
    s.close()


def test_damaged_model_is_fetched_again(child, monkeypatch):
    def broken(*a, **k):
        raise ValueError("bad file")
    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=broken))
    model.fetch(M)
    with pytest.raises(RuntimeError, match="could not load"):
        embed.LocalEmbedder().embed(["x"], "query")
    assert model.state(M)["state"] == "missing"


class Slow:
    name, min_similarity = "fake:slow", 0.5

    def __init__(self, instant):
        self.instant, self.calls = instant, 0

    def embed(self, texts, kind):
        self.calls += 1
        time.sleep(0.05 * len(texts))
        return np.array([[1.0, 0.0] if kind == "query" or "match" in t else [0.0, 1.0] for t in texts], np.float32)


def test_an_app_never_waits_for_a_backlog(tmp_path, monkeypatch):
    s = MemoryStore(tmp_path / "m.db")
    for i in range(80):
        s.remember(f"message {i}")
    s.embedder = e = Slow(instant=False)
    s.interactive = True
    s.remember("one more")
    assert e.calls == 0  # not for a save
    e.instant = True
    t = time.monotonic()
    s.remember("a match")
    assert time.monotonic() - t < 1.5 and 0 < s.unindexed() < 80
    assert s.recall("zebra")["evidence"][0]["excerpt"] == "a match"  # the newest are indexed first
    monkeypatch.setattr(runtime, "_store", s)
    monkeypatch.setattr(runtime, "DB_PATH", s.path)
    s.db.execute("INSERT INTO sync_meta VALUES('indexing', ?)", (f"999999 {time.time()}",))
    s.db.commit()
    left = s.unindexed()
    assert left and runtime.index_in_background()  # another app is at it: leave it to that one
    runtime._indexing.acquire(timeout=20), runtime._indexing.release()
    assert s.unindexed() == left
    s.db.execute("UPDATE sync_meta SET v=? WHERE k='indexing'", (f"999999 {time.time() - 100}",))
    s.db.commit()
    assert runtime.index_in_background()
    runtime._indexing.acquire(timeout=20), runtime._indexing.release()
    assert s.unindexed() == 0 and runtime.index_in_background() is False
    monkeypatch.setattr(runtime, "_store", None)
    s.close()


def test_a_silent_provider_gets_one_short_try(monkeypatch):
    tries = []

    def down(req, timeout):
        tries.append(timeout)
        raise TimeoutError("slow")
    monkeypatch.setattr(embed.urllib.request, "urlopen", down)
    g = embed.GeminiEmbedder(api_key="x")
    with embed.hurry():
        for _ in range(3):
            with pytest.raises(Exception):
                g.embed(["x"], "query")
    assert tries == [8]
    monkeypatch.setattr(embed.time, "sleep", lambda s: None)
    monkeypatch.setenv("MEMLAYER_EMBED_RETRIES", "2")
    with pytest.raises(TimeoutError):
        g.embed(["x"], "document")  # background work stays patient
    assert tries == [8, 60, 60, 60]


@pytest.mark.parametrize("script,result", [(GOOD, "local, model ready"), (BROKEN, "isn't here yet: ConnectError")])
def test_setup_downloads_and_goes_on_if_it_cant(child, script, result, tmp_path, monkeypatch, capsys):
    pytest.importorskip("fastembed")
    child(script)
    monkeypatch.setenv("MEMLAYER_CONFIG", str(tmp_path / "config.json"))
    (tmp_path / "config.json").write_text(json.dumps({"db": str(tmp_path / "m.db")}))
    r = installer.setup(installer.Options(yes=True, clients=[], browser=False, embedder="local", encrypt=False, sync_dir="",
                                          extractor="none"))
    assert result in next(s["result"] for s in r["steps"] if s["step"] == "search by meaning")
    assert "Downloading the search model" in capsys.readouterr().err
    assert (script is GOOD) != any("memlayer model" in n for n in r["next"])
    assert (tmp_path / "m.db").exists()  # setup finished either way
    c = doctor._search_check(full=False)
    assert c.ok is (script is GOOD) and (c.ok or c.fix == "Run memlayer model")


def test_command(child, monkeypatch, capsys):
    model.main([])
    assert "ready" in capsys.readouterr().out
    child(BROKEN)
    with pytest.raises(SystemExit, match="no route"):
        model.main(["--again"])
