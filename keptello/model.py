"""Getting the local search model onto this computer, once, without ever making a save or a question wait.

Setup downloads it with a progress line. If that was skipped or failed, the Keptello server fetches it in a
separate process. Until it is there, search uses keywords. The model is kept in ~/.keptello/models: the
library's own default is the system's temp folder, which is emptied on restart.

The download runs in a child process that is stopped when no data arrives for a while. Without that, a
network that blocks one of the file servers makes the library wait for good.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import config

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
INDIAN = "keptello/indic-e5-small"  # Hindi, Hinglish and English
_INDIAN_SOURCE = ("cidcodes/indic-e5-small", "ffd733c5a6bf7176ac423d683da51a1fae3462a8")  # always this version
INDIAN_MB = 58
STALL_SECONDS = 45       # no new data for this long: give up on this way of downloading
RETRY_SECONDS = 3600     # after a failure, the background download waits this long
LOCK_STALE_SECONDS = 120


class ModelError(RuntimeError):
    pass


def chosen(language: str | None = None) -> str:
    """The search model for the languages picked at setup."""
    return INDIAN if (language or os.environ.get("KEPTELLO_LANGUAGE", "")).strip().lower() in ("hindi", "hinglish", "hi") else DEFAULT_MODEL


def text_model(name: str, cache_dir: str, local_files_only: bool = False, **kw):
    """The library's search model class, which has to be told about models it doesn't list."""
    from fastembed import TextEmbedding

    if name != INDIAN:
        return TextEmbedding(name, cache_dir=cache_dir, local_files_only=local_files_only, **kw)
    from fastembed.common.model_description import ModelSource, PoolingType
    from huggingface_hub import snapshot_download

    if not any(m["model"] == INDIAN for m in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(INDIAN, pooling=PoolingType.MEAN, normalization=True, dim=384,
                                       sources=ModelSource(hf=_INDIAN_SOURCE[0]), model_file="onnx/model_quantized.onnx",
                                       license="mit", size_in_gb=INDIAN_MB / 1000)
    path = snapshot_download(_INDIAN_SOURCE[0], revision=_INDIAN_SOURCE[1], cache_dir=cache_dir, local_files_only=local_files_only,
                             allow_patterns=["config.json", "tokenizer*.json", "onnx/model_quantized.onnx"])
    return TextEmbedding(INDIAN, specific_model_path=path, **kw)


def folder() -> Path:
    d = os.environ.get("KEPTELLO_MODEL_DIR") or os.environ.get("FASTEMBED_CACHE_PATH")
    return Path(d).expanduser() if d else config.path().parent / "models"


def _file(model: str, ext: str) -> Path:
    return folder() / f".{re.sub(r'[^A-Za-z0-9.-]+', '--', model)}.{ext}"


def _names(model: str) -> tuple[str, str]:
    """This name, and the one the same model had before the project was renamed."""
    return model, model.replace("keptello/", "memlayer/")


def ready(model: str) -> bool:
    """The model was downloaded and has answered a test here. Only this makes Keptello load it."""
    return any(_file(m, "ready").exists() for m in _names(model))


def forget_ready(model: str) -> None:
    for m in _names(model):
        _file(m, "ready").unlink(missing_ok=True)


def _read(p: Path) -> dict[str, Any]:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _age(p: Path) -> float:
    try:
        return time.time() - p.stat().st_mtime
    except OSError:
        return float("inf")


def state(model: str) -> dict[str, Any]:
    """{"state": ready | downloading | failed | missing, "done_mb", "total_mb", "error"}"""
    if ready(model):
        return {"state": "ready"}
    if _age(lock := _file(model, "fetching")) < LOCK_STALE_SECONDS:
        return {"state": "downloading", **_read(lock)}
    if (f := _file(model, "failed")).exists():
        return {"state": "failed", "error": _read(f).get("error", "unknown"), "ago": _age(f)}
    return {"state": "missing"}


def describe(model: str) -> str:
    s = state(model)
    if s["state"] == "downloading":
        done = f" ({s['done_mb']} of about {s['total_mb']} MB)" if s.get("total_mb") else ""
        return f"the search model is still downloading{done}"
    if s["state"] == "failed":
        return f"the search model could not be downloaded: {s['error']}"
    return "the search model isn't on this computer yet"


# ---------------------------------------------------------------- download


def _size(d: Path) -> int:
    n = 0
    for root, _, names in os.walk(d):
        for name in names:
            if name.endswith((".fetching", ".failed", ".ready")):  # our own notes, not data that arrived
                continue
            try:
                n += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return n


def _total_mb(model: str) -> int:
    from . import rerank

    if model == rerank.MODEL:
        return rerank.SIZE_MB
    if model == INDIAN:
        return INDIAN_MB
    try:
        from fastembed import TextEmbedding
    except ImportError as e:
        raise ModelError(f"the local model package is missing. To add it: {config.INSTALL}") from e
    known = {m["model"].lower(): m for m in TextEmbedding.list_supported_models()}
    if model.lower() not in known:
        raise ModelError(f"there is no local model called {model!r}. Check KEPTELLO_EMBED_MODEL")
    return max(1, round(known[model.lower()]["size_in_GB"] * 1000))


def _command(model: str, target: Path) -> list[str]:
    return [sys.executable, "-m", "keptello.model", "--child", model, str(target)]


def _attempt(model: str, d: Path, lock: Path, total: int, progress, plain: bool, stall: float) -> str | None:
    """One download in a child process. Returns None when it worked, else what went wrong."""
    env = {**os.environ, "HF_HUB_DISABLE_PROGRESS_BARS": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
           "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1"}  # a public file: no need to say who is asking
    if plain:
        env["HF_HUB_DISABLE_XET"] = "1"
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(_command(model, d), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, env=env)
        try:
            start = last = _size(d)
            moved = time.monotonic()
            while p.poll() is None:
                time.sleep(0.25)
                now = _size(d)
                if now != last:
                    last, moved = now, time.monotonic()
                done = min(round(now / 1e6), max(0, total - 1))
                lock.write_text(json.dumps({"done_mb": done, "total_mb": total, "pid": os.getpid()}), encoding="utf-8")
                if progress:
                    progress(done, total)
                if time.monotonic() - moved > stall:
                    return "no data arrived" if last == start else "the download stopped halfway"
            if p.returncode == 0:
                return None
            err.seek(0)
            lines = [ln.strip() for ln in err.read().decode(errors="replace").splitlines() if ln.strip()]
            return (lines[-1] if lines else f"it stopped with code {p.returncode}")[:200]
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()


def fetch(model: str, progress: Callable[[int, int], None] | None = None, stall: float | None = None) -> None:
    """Download the model and test it. Safe to call from several programs: one downloads, the others follow
    it. An interrupted download goes on where it stopped. Raises ModelError with a plain reason."""
    if ready(model):
        return
    d, lock, failed = folder(), _file(model, "fetching"), _file(model, "failed")
    d.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            os.close(os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            break
        except FileExistsError:
            if _age(lock) > LOCK_STALE_SECONDS:  # its owner crashed
                lock.unlink(missing_ok=True)
                continue
            if progress and (s := _read(lock)).get("total_mb"):
                progress(s["done_mb"], s["total_mb"])
            time.sleep(0.25)
            if ready(model):
                return
            if not lock.exists() and failed.exists() and _age(failed) < 5:
                raise ModelError(_read(failed).get("error", "unknown"))
    try:
        if ready(model):
            return
        try:
            total = _total_mb(model)
            if shutil.disk_usage(d).free < (total * 2 + 50) * 1e6:
                raise ModelError(f"not enough free disk space in {d} (about {total * 2 + 50} MB needed)")
            # The plain way first: it needs one file server fewer, and its progress can be seen on disk.
            problem = _attempt(model, d, lock, total, progress, True, stall or STALL_SECONDS)
            if problem:
                problem2 = _attempt(model, d, lock, total, progress, False, (stall or STALL_SECONDS) * 2)
                if problem2:
                    raise ModelError(f"{problem}. Check the connection; a company network may block huggingface.co")
        except ModelError as e:
            failed.write_text(json.dumps({"error": str(e)}), encoding="utf-8")
            raise
        failed.unlink(missing_ok=True)
        _file(model, "ready").write_text("", encoding="utf-8")
    finally:
        lock.unlink(missing_ok=True)


def fetch_in_background(model: str) -> bool:
    """Start the download in a process of its own, which goes on if this one ends. False if there is no need."""
    if ready(model) or os.environ.get("KEPTELLO_MODEL_DOWNLOAD", "1") == "0":
        return False
    s = state(model)
    if s["state"] == "downloading" or (s["state"] == "failed" and s["ago"] < RETRY_SECONDS):
        return False
    kw: dict[str, Any] = ({"creationflags": 0x00000008 | 0x08000000}  # detached, no window
                          if os.name == "nt" else {"start_new_session": True})
    try:
        subprocess.Popen([sys.executable, "-m", "keptello.model", "--quiet", "--name", model], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    except OSError:
        return False
    return True


def fetch_ranking(say: Callable[[str], None], out=None) -> str | None:
    """The small model that puts search results in a better order. Search works without it, so a failure is
    never a problem worth stopping for. Returns None when it is here or not wanted, else why not."""
    from . import rerank

    if rerank.from_env() is None or ready(rerank.MODEL):
        return None
    say(f"Downloading the ranking model, once ({rerank.SIZE_MB} MB). It puts the best results first.")
    return _follow(rerank.MODEL, out or sys.stderr)


def progress_line(out=None) -> Callable[[int, int], None]:
    """Progress on one line in a terminal; nothing elsewhere."""
    out = out or sys.stderr
    shown = [-1]

    def show(done: int, total: int) -> None:
        if out.isatty() and done != shown[0]:
            shown[0] = done
            print(f"\r  {done} of about {total} MB ", end="", file=out, flush=True)
    return show


def fetch_with_progress(model: str, say: Callable[[str], None], out=None) -> str | None:
    """For commands a person runs. Returns None when the model is ready, else why not."""
    if ready(model):
        return None
    out = out or sys.stderr
    say("Downloading the search model, once. After that it works without internet. (Ctrl+C to do it later)")
    return _follow(model, out)


def _follow(model: str, out) -> str | None:
    try:
        fetch(model, progress_line(out))
        return None
    except KeyboardInterrupt:
        return "skipped"
    except (ModelError, OSError) as e:
        return str(e)
    finally:
        if out.isatty():
            print("\r" + " " * 40 + "\r", end="", file=out, flush=True)


# ---------------------------------------------------------------- commands


def _child(model: str, target: str) -> None:
    from . import rerank

    try:
        if model == rerank.MODEL:
            n = len(list(rerank.cross_encoder(cache_dir=target).rerank("keptello", ["keptello"])))
        else:
            n = len(next(iter(text_model(model, target).query_embed("keptello"))))
    except Exception as e:
        # The library reports only "could not load"; its last known reason is more use.
        sys.exit(f"{type(e).__name__}: {e}".splitlines()[0])
    sys.exit(0 if n else "the model gave no answer")


def main(argv: list[str] | None = None) -> None:
    import argparse

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--child"]:
        return _child(argv[1], argv[2])
    ap = argparse.ArgumentParser(prog="keptello model", description="Download the local search model, or check that it is here.")
    ap.add_argument("--name", help=argparse.SUPPRESS)
    ap.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--again", action="store_true", help="check the files again, and download what is missing")
    a = ap.parse_args(argv)
    config.load()
    model = a.name or os.environ.get("KEPTELLO_EMBED_MODEL") or chosen()
    if a.quiet:
        try:
            fetch(model)
        except (ModelError, OSError):
            sys.exit(1)
        return
    if a.again:
        from . import rerank

        forget_ready(model)
        forget_ready(rerank.MODEL)
    problem = fetch_with_progress(model, lambda t: print(t, file=sys.stderr))
    if problem:
        sys.exit(f"keptello model: {'skipped; run it again to continue' if problem == 'skipped' else problem}")
    print(f"The search model is ready: {model}, in {folder()}")
    if problem := fetch_ranking(lambda t: print(t, file=sys.stderr)):
        print(f"The ranking model isn't here ({problem}). Search works without it; to try again: keptello model")


if __name__ == "__main__":
    main()
