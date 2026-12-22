"""Shared by the MCP server and the browser helper: one store, plus sync and daily cleanup when due."""

from __future__ import annotations

import atexit
import os
import time
from pathlib import Path
from typing import Any

from . import backup, config, embed, extract, maintenance, sync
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


def tick() -> None:
    """Sync when due, the daily backup and cleanup when due, and background fact extraction when configured."""
    sync_now()
    backup.daily(store())  # before the cleanup changes anything
    if AUTO_CLEANUP and maintenance.due(store(), CLEANUP_HOURS):
        maintenance.run(store())
    try:
        maybe_extract()
    except extract.ExtractionError:
        pass  # misconfigured extractor: memory keeps working, status shows the backlog


@atexit.register
def _push_on_exit() -> None:
    if _store is not None:
        sync_now(force=True)
