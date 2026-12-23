"""Shared by the MCP server and the browser helper: one store, plus sync and daily cleanup when due."""

from __future__ import annotations

import atexit
import os
import threading
import time
from pathlib import Path
from typing import Any

from . import backup, config, embed, extract, maintenance, model, rerank, sync
from .store import MemoryStore

config.load()

DB_PATH = os.environ.get("MEMLAYER_DB", str(Path.home() / ".memlayer" / "memory.db"))
DEFAULT_SCOPE = os.environ.get("MEMLAYER_SCOPE", "personal")
AUTO_CLEANUP = os.environ.get("MEMLAYER_AUTO_CLEANUP", "1") != "0"
CLEANUP_HOURS = float(os.environ.get("MEMLAYER_CLEANUP_HOURS", "24"))
SYNC_SECONDS = float(os.environ.get("MEMLAYER_SYNC_SECONDS", "30"))

_store: MemoryStore | None = None
_folder: sync.SyncFolder | None = None
_last_sync = 0.0
sync_error: str | None = None
_extractor: extract.Extractor | None | bool = False  # False: not looked up yet


def store() -> MemoryStore:
    global _store
    if _store is None:
        ms = os.environ.get("MEMLAYER_MIN_SIMILARITY")
        _store = MemoryStore(DB_PATH, embedder=embed.from_env(), min_similarity=float(ms) if ms else None)
        _store.interactive = True
        _store.reranker = rerank.from_env()
        _get_model()
    return _store


def sync_now(force: bool = False) -> dict[str, Any] | None:
    """Sync with other devices if a sync folder is configured and SYNC_SECONDS have passed."""
    global _folder, _last_sync, sync_error
    if not os.environ.get("MEMLAYER_SYNC_DIR"):
        return None
    if not force and time.monotonic() - _last_sync < SYNC_SECONDS:
        return None
    _last_sync = time.monotonic()
    try:
        if _folder is None:
            _folder = sync.from_env(store())
        report = sync.sync(store(), _folder)
        sync_error = None
        return report
    except Exception as e:  # never let sync problems break memory itself
        sync_error = f"{type(e).__name__}: {e}"[:300]
        return {"error": sync_error}


def extractor() -> extract.Extractor | None:
    global _extractor
    if _extractor is False:
        _extractor = extract.from_env()
    return _extractor  # type: ignore[return-value]


def maybe_extract() -> bool:
    """If an extractor is configured and messages are waiting, extract facts in the background."""
    ex = extractor()
    if ex is None or store().pending_count() == 0:
        return False
    shared_embedder = store().embedder
    return extract.run_in_background(lambda: MemoryStore(DB_PATH, embedder=shared_embedder), ex)


def _get_model() -> None:
    """Fetch the local models in a separate process if setup didn't: the one search needs, then the ranking one."""
    e = store().embedder
    if isinstance(e, embed.LocalEmbedder) and not model.ready(e.model_name):
        model.fetch_in_background(e.model_name)
    elif store().reranker:
        model.fetch_in_background(rerank.MODEL)


_indexing = threading.Lock()


def index_in_background() -> bool:
    """Make memories that were saved without waiting findable by meaning."""
    s = store()
    e = s.embedder
    if e is None or (isinstance(e, embed.LocalEmbedder) and not model.ready(e.model_name)) or not s.unindexed():
        return False
    if not _indexing.acquire(blocking=False):
        return False

    def work():
        st = None
        try:
            st = MemoryStore(DB_PATH, embedder=e)
            while _claim_index(st) and st._embed_pending(32):
                pass
        except Exception:
            pass  # tried again at the next request
        finally:
            if st is not None:
                st.close()
            _indexing.release()

    threading.Thread(target=work, name="memlayer-index", daemon=True).start()
    return True


def _claim_index(st: MemoryStore) -> bool:
    """One app at a time does this work, so four open apps don't all compute the same thing."""
    me, now = f"{os.getpid()}", time.time()
    with st.db:
        st.db.execute("INSERT INTO sync_meta VALUES('indexing', ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v "
                      "WHERE v LIKE ? OR CAST(substr(v, instr(v,' ')+1) AS REAL) < ?", (f"{me} {now}", f"{me} %", now - 60))
        return st.db.execute("SELECT v FROM sync_meta WHERE k='indexing'").fetchone()[0].startswith(f"{me} ")


def tick() -> None:
    """Sync when due, the daily backup and cleanup when due, and background fact extraction when configured."""
    _get_model()
    sync_now()
    backup.daily(store())  # before the cleanup changes anything
    e = store().embedder
    # The cleanup compares facts by meaning. Rather than load the model while someone waits, do it a little later.
    waiting = isinstance(e, embed.LocalEmbedder) and model.ready(e.model_name) and not e.instant
    if AUTO_CLEANUP and not waiting and maintenance.due(store(), CLEANUP_HOURS):
        with embed.hurry():
            maintenance.run(store())
    index_in_background()
    try:
        maybe_extract()
    except extract.ExtractionError:
        pass  # misconfigured extractor: memory keeps working, status shows the backlog


@atexit.register
def _push_on_exit() -> None:
    if _store is not None:
        sync_now(force=True)
