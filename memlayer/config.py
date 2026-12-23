"""One settings file for every memlayer entry point: ~/.memlayer/config.json (or MEMLAYER_CONFIG).

Programs started by something other than you, such as the browser helper, don't inherit your app
settings, so they read this file. Environment variables always win over the file.

Example:
  {"db": "~/.memlayer/memory.db", "embedder": "local", "sync_dir": "~/Dropbox/memlayer",
   "sync_passphrase_file": "~/.memlayer/sync-pass", "db_key_file": "~/.memlayer/db.key"}

Each key maps to the environment variable MEMLAYER_<KEY>, e.g. "sync_dir" -> MEMLAYER_SYNC_DIR.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

REPO = "https://github.com/ganeshuppula02/memlayer"
_RAW = "https://raw.githubusercontent.com/ganeshuppula02/memlayer/main"
# The one command that installs memlayer, updates it, or adds a part that is missing.
INSTALL = (f'powershell -ExecutionPolicy Bypass -c "irm {_RAW}/install.ps1 | iex"' if os.name == "nt"
           else f"curl -LsSf {_RAW}/install.sh | sh")

PATH_KEYS = {"db", "sync_dir", "sync_passphrase_file", "db_key_file", "backup_dir", "anthropic_key_file"}


def path() -> Path:
    return Path(os.environ.get("MEMLAYER_CONFIG", "~/.memlayer/config.json")).expanduser()


def load() -> dict[str, str]:
    """Apply settings from the config file as defaults for unset environment variables."""
    p = path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RuntimeError(f"Can't read memlayer config {p}: {e}") from e
    applied = {}
    for k, v in data.items():
        if v is None:
            continue
        name = k.upper() if k.upper().startswith("MEMLAYER_") else f"MEMLAYER_{k.upper()}"
        val = str(Path(str(v)).expanduser()) if k.lower().removeprefix("memlayer_") in PATH_KEYS else str(v)
        if name not in os.environ:
            os.environ[name] = val
            applied[name] = val
    return applied
