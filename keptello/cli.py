"""The `keptello` command.

  keptello            start the MCP server (what your AI apps run)
  keptello setup      connect Keptello to your AI apps and browsers
  keptello doctor     check that everything works
  keptello start      bring in your chats and see what Keptello learned about you
  keptello inbox      see, review and correct your memory in your browser
  keptello backup     back up your memory now (this also happens every day); --list shows the backups
  keptello restore    go back to a backup
  keptello export F   write everything to a JSON file you own (not encrypted)
  keptello model      download the local search model, if setup didn't
  keptello uninstall  disconnect Keptello from your apps (keeps your memory)
  keptello import F   bring in your ChatGPT, Claude or Gemini history from a data export,
                      an export made by Keptello, or past sessions: keptello import claude-code
  keptello sync | encrypt | browser | extract | cleanup | bench   the individual tools
"""

from __future__ import annotations

import json
import sys

COMMANDS = {
    "serve": ("keptello.server", "main"),
    "setup": ("keptello.installer", "main"),
    "doctor": ("keptello.doctor", "main"),
    "sync": ("keptello.sync", "main"),
    "encrypt": ("keptello.dbcrypt", "main"),
    "browser": ("keptello.browser", "main"),
    "extract": ("keptello.extract", "main"),
    "cleanup": ("keptello.maintenance", "main"),
    "bench": ("keptello.bench.__main__", "main"),
    "import": ("keptello.importers", "main"),
    "hook": ("keptello.hooks", "main"),
    "backup": ("keptello.backup", "main"),
    "restore": ("keptello.backup", "restore_main"),
    "export": ("keptello.backup", "export_main"),
    "model": ("keptello.model", "main"),
    "inbox": ("keptello.inbox", "main"),
}


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if sys.platform == "win32":  # Windows would use its own encoding, which can't hold every language
        for s in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(s, "reconfigure"):
                s.reconfigure(encoding="utf-8", errors="replace")
    if not args:  # AI apps start Keptello with no arguments: run the MCP server on stdio
        from .server import main as serve

        serve()
        return
    cmd, rest = args[0], args[1:]
    if cmd in ("-h", "--help", "help"):
        print(__doc__.strip())
        return
    if cmd in ("-V", "--version", "version"):
        from . import __version__

        print(__version__)
        return
    if cmd == "uninstall":
        from .installer import uninstall

        print(json.dumps(uninstall(), indent=2))
        return
    if cmd == "start":
        cmd, rest = "inbox", ["--start", *rest]
    if cmd not in COMMANDS:
        print(f"Keptello: unknown command {cmd!r}\n\n{__doc__.strip()}", file=sys.stderr)
        sys.exit(2)
    import importlib

    mod, fn = COMMANDS[cmd]
    func = getattr(importlib.import_module(mod), fn)
    if cmd == "serve":
        func()
    else:
        func(rest)


if __name__ == "__main__":
    main()
