"""The `memlayer` command.

  memlayer            start the MCP server (what your AI apps run)
  memlayer setup      connect memlayer to your AI apps and browsers
  memlayer doctor     check that everything works
  memlayer start      bring in your chats and see what memlayer learned about you
  memlayer inbox      see, review and correct your memory in your browser
  memlayer backup     back up your memory now (this also happens every day); --list shows the backups
  memlayer restore    go back to a backup
  memlayer export F   write everything to a JSON file you own (not encrypted)
  memlayer model      download the local search model, if setup didn't
  memlayer uninstall  disconnect memlayer from your apps (keeps your memory)
  memlayer import F   bring in your ChatGPT, Claude or Gemini history from a data export,
                      an export made by memlayer, or past sessions: memlayer import claude-code
  memlayer sync | encrypt | browser | extract | cleanup | bench   the individual tools
"""

from __future__ import annotations

import json
import sys

COMMANDS = {
    "serve": ("memlayer.server", "main"),
    "setup": ("memlayer.installer", "main"),
    "doctor": ("memlayer.doctor", "main"),
    "sync": ("memlayer.sync", "main"),
    "encrypt": ("memlayer.dbcrypt", "main"),
    "browser": ("memlayer.browser", "main"),
    "extract": ("memlayer.extract", "main"),
    "cleanup": ("memlayer.maintenance", "main"),
    "bench": ("memlayer.bench.__main__", "main"),
    "import": ("memlayer.importers", "main"),
    "hook": ("memlayer.hooks", "main"),
    "backup": ("memlayer.backup", "main"),
    "restore": ("memlayer.backup", "restore_main"),
    "export": ("memlayer.backup", "export_main"),
    "model": ("memlayer.model", "main"),
    "inbox": ("memlayer.inbox", "main"),
}


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if sys.platform == "win32":  # Windows would use its own encoding, which can't hold every language
        for s in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(s, "reconfigure"):
                s.reconfigure(encoding="utf-8", errors="replace")
    if not args:  # AI apps start memlayer with no arguments: run the MCP server on stdio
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
        print(f"memlayer: unknown command {cmd!r}\n\n{__doc__.strip()}", file=sys.stderr)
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
