"""One settings file for every Keptello entry point: ~/.keptello/config.json (or KEPTELLO_CONFIG).

Programs started by something other than you, such as the browser helper, don't inherit your app
settings, so they read this file. Environment variables always win over the file.

Example:
  {"db": "~/.keptello/memory.db", "embedder": "local", "sync_dir": "~/Dropbox/keptello",
   "sync_passphrase_file": "~/.keptello/sync-pass", "db_key_file": "~/.keptello/db.key"}

Each key maps to the environment variable KEPTELLO_<KEY>, e.g. "sync_dir" -> KEPTELLO_SYNC_DIR.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

REPO = "https://github.com/ganeshuppula02/keptello"
_RAW = "https://raw.githubusercontent.com/ganeshuppula02/keptello/main"
# The one command that installs Keptello, updates it, or adds a part that is missing.
INSTALL = (f'powershell -ExecutionPolicy Bypass -c "(irm {_RAW}/install.ps1) -join [char]10 | iex"' if os.name == "nt"
           else f"curl -LsSf {_RAW}/install.sh | sh")

PATH_KEYS = {"db", "sync_dir", "sync_passphrase_file", "db_key_file", "backup_dir", "anthropic_key_file"}


def home() -> Path:
    """Where memory and settings are kept. Memory saved while this was called memlayer stays where it is:
    the key in the OS keychain, running apps and the loaded extension all refer to that folder."""
    new, old = Path("~/.keptello").expanduser(), Path("~/.memlayer").expanduser()
    used = lambda d: (d / "config.json").exists() or (d / "memory.db").exists()  # noqa: E731
    return old if used(old) and not used(new) else new


def path() -> Path:
    f = os.environ.get("KEPTELLO_CONFIG")
    return Path(f).expanduser() if f else home() / "config.json"


def db_path() -> str:
    return os.environ.get("KEPTELLO_DB") or str(home() / "memory.db")


def load() -> dict[str, str]:
    """Apply settings from the config file as defaults for unset environment variables."""
    p = path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RuntimeError(f"Can't read Keptello config {p}: {e}") from e
    applied = {}
    for k, v in data.items():
        if v is None:
            continue
        key = k.lower().removeprefix("keptello_").removeprefix("memlayer_")
        name = f"KEPTELLO_{key.upper()}"
        val = str(Path(str(v)).expanduser()) if key in PATH_KEYS else str(v)
        if name not in os.environ:
            os.environ[name] = val
            applied[name] = val
    return applied
