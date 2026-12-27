"""keptello setup / keptello uninstall: connect Keptello to your AI apps and browsers in one step.

Safe to run again: it shows what's already set up, changes only what you choose, and backs up any app
config file before editing it. Nothing is ever deleted from your memory.
"""

from __future__ import annotations

import getpass
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import browser, clients, config


def home() -> Path:
    return config.path().parent


def has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def server_command() -> list[str]:
    """How AI apps should start Keptello: the installed `keptello` command, by absolute path."""
    argv0 = Path(sys.argv[0])
    if argv0.name in ("keptello", "keptello.exe") and argv0.exists():
        return [str(argv0.absolute())]
    found = shutil.which("keptello")
    if found:
        return [found]
    return [sys.executable, "-m", "keptello"]


def extension_source() -> Path | None:
    here = Path(__file__).resolve().parent
    for p in (here / "_extension", here.parent / "extension"):  # installed package, or a source checkout
        if (p / "manifest.json").exists():
            return p
    return None


def install_extension_files() -> Path | None:
    """Copy the extension to ~/.keptello/extension: a folder that stays put across upgrades, so the
    browser keeps loading it from the same place."""
    src = extension_source()
    if not src:
        return None
    dst = home() / "extension"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    # After an update made while the browser was closed, it goes on running its stored copy of background.js.
    # Another file name for each version makes it take the new one.
    m = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
    worker = f"background-{m['version']}.js"
    (dst / "background.js").rename(dst / worker)
    m["background"]["service_worker"] = worker
    (dst / "manifest.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return dst


def read_config() -> dict[str, Any]:
    p = config.path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            raise SystemExit(f"{p} isn't valid JSON ({e}). Fix or move it, then run setup again.") from e
    return {}


def write_config(cfg: dict[str, Any]) -> Path:
    p = config.path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.touch(mode=0o600)
    p.chmod(0o600)
    p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return p


def write_secret(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")


# ---------------------------------------------------------------- asking


@dataclass
class Asker:
    """Asks questions on a terminal; with --yes (or no terminal) takes each default."""

    assume_yes: bool = False
    out: Any = field(default_factory=lambda: sys.stderr)

    @property
    def interactive(self) -> bool:
        return not self.assume_yes and sys.stdin.isatty()

    def say(self, text: str = "") -> None:
        print(text, file=self.out)

    def yes(self, question: str, default: bool = True) -> bool:
        if not self.interactive:
            return default
        hint = "Y/n" if default else "y/N"
        while True:
            a = input(f"{question} [{hint}] ").strip().lower()
            if not a:
                return default
            if a in ("y", "yes", "n", "no"):
                return a.startswith("y")

    def choose(self, question: str, options: list[str], default: str) -> str:
        if not self.interactive:
            return default
        while True:
            a = input(f"{question} ({'/'.join(options)}) [{default}] ").strip().lower()
            if not a:
                return default
            if a in options:
                return a

    def text(self, question: str, default: str = "") -> str:
        if not self.interactive:
            return default
        a = input(f"{question}{f' [{default}]' if default else ''} ").strip()
        return a or default

    def secret(self, question: str) -> str:
        if not self.interactive:
            raise SystemExit("A sync passphrase is needed: pass --sync-passphrase-file in non-interactive mode.")
        while True:
            a = getpass.getpass(f"{question}: ")
            if len(a) < 10:
                self.say("Use at least 10 characters; a few random words works well.")
                continue
            if getpass.getpass("Type it again: ") == a:
                return a
            self.say("They didn't match. Try again.")


# ---------------------------------------------------------------- steps


@dataclass
class Options:
    yes: bool = False
    clients: list[str] | None = None     # None: every detected app
    browser: bool | None = None
    plugin: bool | None = None           # the Claude Code plugin
    embedder: str | None = None          # local | gemini | none
    language: str | None = None          # english | hindi
    encrypt: bool | None = None
    sync_dir: str | None = None          # "" to turn sync off
    sync_passphrase_file: str | None = None
    extractor: str | None = None         # none | claude | gemini


def setup(opts: Options, ask: Asker | None = None) -> dict[str, Any]:
    ask = ask or Asker(assume_yes=opts.yes)
    report: dict[str, Any] = {"steps": [], "next": []}
    step = lambda name, result: report["steps"].append({"step": name, "result": result})  # noqa: E731
    cfg = read_config()
    first_time = not cfg
    ask.say("keptello setup" + (" (first run)" if first_time else " (updating your existing setup)"))
    ask.say()
    if (home() / "extension").exists():  # already in use: update it whatever is answered below
        install_extension_files()
    cfg.setdefault("db", str(home() / "memory.db"))
    db = Path(os.path.expanduser(cfg["db"]))

    # Meaning search
    default_emb = cfg.get("embedder") or ("local" if has("fastembed") else "none")
    emb = opts.embedder or ask.choose(
        "Search by meaning? local runs on this computer; gemini sends text to Google; none uses keywords only",
        ["local", "gemini", "none"], default_emb)
    if emb == "local" and not has("fastembed"):
        report["next"].append(f"Search by meaning needs a part that isn't installed. Add it with: {config.INSTALL}")
    cfg["embedder"] = emb
    if emb == "local" and has("fastembed"):
        from . import model

        lang = opts.language or ask.choose(
            "Which languages do you chat in? hindi covers Hindi, Hinglish and English; english is best for English only",
            ["english", "hindi"], cfg.get("language") or ("hindi" if _writes_hindi(db) else "english"))
        if lang != cfg.get("language", "english"):
            report["next"].append("Restart your AI apps, so they all search in the new language setting. Your memories are "
                                  "prepared for it in the background; a big memory takes a while.")
        cfg["language"] = lang
        step("search by meaning", _get_model(ask, report, os.environ.get("KEPTELLO_EMBED_MODEL") or model.chosen(lang))
             + (", Hindi and English" if lang == "hindi" else ""))
    else:
        step("search by meaning", emb)

    # Encryption
    enc_available = has("sqlcipher3")
    from . import dbcrypt

    state = dbcrypt.is_encrypted(db)
    if state:
        step("encryption", "already encrypted")
    else:
        want = opts.encrypt if opts.encrypt is not None else (
            enc_available and ask.yes("Encrypt your memory file, with the key kept in your OS keychain?", True))
        if want and not enc_available:
            step("encryption", "skipped: the encryption part isn't installed")
            report["next"].append(f"To encrypt, add the missing part with: {config.INSTALL}")
        elif want:
            step("encryption", _encrypt(db, cfg, state))
        else:
            step("encryption", "off")

    # Sync
    sync_dir = opts.sync_dir if opts.sync_dir is not None else ask.text(
        "Sync with your other devices through a folder you already sync (Dropbox, iCloud Drive...)? "
        "Folder path, or leave empty to skip:", cfg.get("sync_dir", ""))
    if sync_dir.strip().lower() in ("n", "no", "none", "skip", "off", "y", "yes"):
        sync_dir = ""  # an answer to "Sync?", not a folder name
    if sync_dir:
        step("sync", _sync(sync_dir, opts, cfg, ask))
    else:
        if opts.sync_dir == "":
            cfg.pop("sync_dir", None)
            cfg.pop("sync_passphrase_file", None)
        step("sync", "on: " + cfg["sync_dir"] if cfg.get("sync_dir") else "off")

    # Fact extraction for browser chats
    ex = opts.extractor or ask.choose(
        "Extract facts from browser chats on their own? none lets your AI apps do it for free; "
        "claude or gemini sends your messages to that provider", ["none", "claude", "gemini"],
        cfg.get("extractor", "none"))
    cfg["extractor"] = ex
    if ex == "claude" and not has("anthropic"):
        report["next"].append(f"The Claude extractor needs a part that isn't installed ({config.INSTALL}), then: ant auth login")
    step("fact extraction", ex)

    report["config"] = str(write_config(cfg))
    for k, v in cfg.items():  # this process uses the new settings too
        os.environ[f"KEPTELLO_{k.upper()}"] = str(Path(os.path.expanduser(str(v)))) if k in config.PATH_KEYS else str(v)

    # Create (or open) the database so problems show up now rather than in an app.
    from .store import MemoryStore

    st = MemoryStore(db)
    step("memory file", f"{db} ({'encrypted' if st.encrypted else 'not encrypted'}, {st.stats()['episodes']} messages)")
    st.close()

    # AI apps
    command = server_command()
    ask.say()
    for c in clients.CLIENTS:
        wanted = opts.clients is None or c.key in opts.clients
        if not wanted:
            continue
        if not c.installed():
            if opts.clients is not None:
                step(c.label, "not found on this computer")
            continue
        # Already connected under the old name: that was agreed to, so only the name changes.
        if opts.clients is None and not clients.has_old_name(c) and not ask.yes(f"Connect {c.label}?", True):
            step(c.label, "skipped")
            continue
        # Before connecting: an old version of the plugin brings its own connection.
        plugin = _plugin(opts, ask, report) if c.key == "claude-code" else None
        try:
            step(c.label, clients.add(c, command))
        except (RuntimeError, OSError) as e:
            step(c.label, f"failed: {e}")
        if plugin:
            step("Claude Code plugin", plugin)
    if not any(s["step"] in {c.label for c in clients.CLIENTS} for s in report["steps"]):
        report["next"].append("No AI apps were found. Install Claude Code, Codex, Claude Desktop, Cursor, Windsurf "
                              "or VS Code, then run keptello setup again.")

    # Browsers
    if opts.browser if opts.browser is not None else browser.has_old_name() or ask.yes("Connect the browser extension (ChatGPT, Claude, Gemini)?", True):
        ext = install_extension_files()
        res = browser.install()
        step("browsers", ", ".join(res["installed"]) or "no Chromium browser found")
        if ext and res["installed"]:
            report["extension"] = str(ext)
            report["next"].append(
                f"Load the extension once: open chrome://extensions, turn on Developer mode, click Load unpacked, "
                f"and choose {ext}. Then click Agree and turn on in the page that opens. "
                f"Loaded it from another folder before? Do this too, without removing the old one: only this folder is updated")
    if done := _remove_old_program(opts):
        step("old version", done)
    report["command"] = command
    report["next"].append("Restart your AI apps so they start Keptello, then run: keptello doctor")
    report["next"].append("Bring in your past chats and see what Keptello learned about you: keptello start")
    return report


def _remove_old_program(opts: Options) -> str | None:
    """Remove the program installed under the old name, memlayer, once nothing uses it. Memory is kept."""
    if not shutil.which("memlayer") or not (uv := shutil.which("uv")):
        return None
    if any(c.installed() and clients.has_old_name(c) for c in clients.CLIENTS) or (opts.browser is False and browser.has_old_name()):
        return "memlayer is still used by an app; run keptello setup again to move it over"
    try:
        run = lambda *a: subprocess.run([uv, "tool", *a], capture_output=True, text=True, timeout=60)  # noqa: E731
        if not any(line.startswith("memlayer-mcp ") for line in run("list").stdout.splitlines()):
            return None
        ok = run("uninstall", "memlayer-mcp").returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return "memlayer removed (it is called Keptello now)" if ok else "could not be removed; run: uv tool uninstall memlayer-mcp"


def _plugin(opts: Options, ask: Asker, report: dict[str, Any]) -> str | None:
    """The plugin saves whole conversations, so it is only added when the user says so."""
    if clients.claude_plugin(clients.OLD_NAME):  # they did, under the old name
        try:
            if not clients.claude_plugin():
                clients.add_claude_plugin()
            clients.remove_claude_plugin(clients.OLD_NAME)
        except (RuntimeError, OSError) as e:
            return f"still the memlayer version; run keptello setup again later to change it ({e})"
        return "installed (it replaced the memlayer version)"
    if clients.claude_plugin():
        if clients.plugin_connects():
            try:
                clients.add_claude_plugin(update=True)
            except RuntimeError as e:
                return f"an older version, which could not be updated: {e}"
        return "installed"
    hint = "To save your Claude Code conversations and load memory at the start of each: keptello setup --plugin"
    if opts.plugin is None and not ask.interactive:
        report["next"].append(hint)
        return None
    if not (opts.plugin if opts.plugin is not None else ask.yes(
            "Also save your Claude Code conversations, and load your memory when a session starts?", True)):
        return "skipped"
    try:
        clients.add_claude_plugin()
    except RuntimeError as e:
        report["next"].append(hint)
        return f"failed: {e}"
    return "installed"


def _writes_hindi(db: Path) -> bool:
    """To suggest the right language to someone who already has memories."""
    from . import hindi
    from .store import MemoryStore

    if not db.exists():
        return False
    try:
        st = MemoryStore(db)
        try:
            return hindi.used_in(st.db)
        finally:
            st.close()
    except Exception:  # e.g. the key isn't available: just don't suggest
        return False


def _get_model(ask: Asker, report: dict[str, Any], name: str) -> str:
    """Download the search model now, while the user is watching, rather than at their first save."""
    from . import model

    problem = model.fetch_with_progress(name, ask.say, ask.out)
    if not problem:
        if model.fetch_ranking(ask.say, ask.out):
            report["next"].append("Search works. The small model that puts the best results first isn't here yet; Keptello "
                                  "gets it while your apps use it.")
        return "local, model ready"
    report["next"].append("Search by meaning starts when its model is here. Keptello keeps trying while your apps "
                          "use it; to do it yourself: keptello model")
    return "local, model download skipped" if problem == "skipped" else f"local, but the model isn't here yet: {problem}"


def _encrypt(db: Path, cfg: dict[str, Any], state: bool | None) -> str:
    from . import dbcrypt

    key_file = home() / "db.key"
    if state is False:  # an existing, plain file
        try:
            out = dbcrypt.encrypt(db)
            return f"encrypted, key in {out['key_saved_in']}"
        except dbcrypt.EncryptionError:
            out = dbcrypt.encrypt(db, key_file=str(key_file))
            cfg["db_key_file"] = str(key_file)
            return f"encrypted, key in {key_file} (no OS keychain available)"
    key = dbcrypt.new_key()  # no file yet: it will be created encrypted
    try:
        dbcrypt.keychain_set(db, key)
        if dbcrypt.keychain_get(db) == key:
            return "on, key in the OS keychain"
    except dbcrypt.EncryptionError:
        pass
    write_secret(key_file, key)
    cfg["db_key_file"] = str(key_file)
    return f"on, key in {key_file} (no OS keychain available)"


def _sync(sync_dir: str, opts: Options, cfg: dict[str, Any], ask: Asker) -> str:
    from . import sync

    folder = Path(os.path.expanduser(sync_dir)).resolve()  # apps start in other folders
    pass_file = Path(os.path.expanduser(opts.sync_passphrase_file or cfg.get("sync_passphrase_file")
                                        or str(home() / "sync-pass")))
    if pass_file.exists():
        pw = pass_file.read_text(encoding="utf-8").strip()
    else:
        new = not (folder / sync.CONFIG).exists()
        pw = ask.secret("Choose a sync passphrase (you'll enter it on your other devices)" if new
                        else "Sync passphrase (the one you chose on your first device)")
        write_secret(pass_file, pw)
    existed = (folder / sync.CONFIG).exists()
    already = cfg.get("sync_dir") == str(folder)
    sync.SyncFolder(folder, pw, create=True)  # checks the passphrase on an existing folder
    cfg["sync_dir"] = str(folder)
    cfg["sync_passphrase_file"] = str(pass_file)
    if already:
        return f"on: {folder}"
    return f"on: {folder} ({'joined an existing' if existed else 'created a new'} sync folder)"


def uninstall(ask: Asker | None = None) -> dict[str, Any]:
    ask = ask or Asker(assume_yes=True)
    removed = {}
    for c in clients.CLIENTS:
        try:
            r = clients.remove(c)
        except (RuntimeError, OSError) as e:
            r = f"failed: {e}"
        if r:
            removed[c.label] = r
    removed["browsers"] = browser.uninstall()["removed"]
    return {"removed": removed,
            "kept": f"Your memory and settings are still in {home()}. Delete that folder to remove them too."}


# ---------------------------------------------------------------- command line


def print_report(report: dict[str, Any], ask: Asker) -> None:
    ask.say()
    for s in report.get("steps", []):
        ask.say(f"  {s['step']:<20} {s['result']}")
    if report.get("next"):
        ask.say("\nNext:")
        for i, n in enumerate(report["next"], 1):
            ask.say(f"  {i}. {n}")


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser(prog="keptello setup", description="Connect Keptello to your AI apps and browsers.")
    ap.add_argument("--yes", "-y", action="store_true", help="don't ask; take the defaults")
    ap.add_argument("--apps", help=f"comma-separated, from: {', '.join(clients.BY_KEY)} (default: every one found)")
    ap.add_argument("--no-browser", action="store_true")
    plug = ap.add_mutually_exclusive_group()
    plug.add_argument("--plugin", action="store_true", default=None,
                      help="also save your Claude Code conversations, through the Keptello plugin")
    plug.add_argument("--no-plugin", dest="plugin", action="store_false")
    ap.add_argument("--search", choices=["local", "gemini", "none"], help="search by meaning")
    ap.add_argument("--language", choices=["english", "hindi"],
                    help="what you chat in; hindi covers Hindi, Hinglish and English")
    enc = ap.add_mutually_exclusive_group()
    enc.add_argument("--encrypt", action="store_true", default=None)
    enc.add_argument("--no-encrypt", dest="encrypt", action="store_false")
    ap.add_argument("--sync-dir", help="folder synced between your devices ('' turns sync off)")
    ap.add_argument("--sync-passphrase-file")
    ap.add_argument("--extractor", choices=["none", "claude", "gemini"])
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args(argv)
    apps = [x.strip() for x in a.apps.split(",")] if a.apps else None
    for x in apps or []:
        if x not in clients.BY_KEY:
            ap.error(f"unknown app {x!r}")
    opts = Options(yes=a.yes, clients=apps, browser=False if a.no_browser else None, plugin=a.plugin, embedder=a.search,
                   language=a.language,
                   encrypt=a.encrypt, sync_dir=a.sync_dir, sync_passphrase_file=a.sync_passphrase_file,
                   extractor=a.extractor)
    ask = Asker(assume_yes=a.yes)
    report = setup(opts, ask)
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report, ask)
        if ask.interactive and ask.yes("\nOpen the page that brings in your chats now?", True):
            from .inbox import main as inbox

            inbox(["--start"])
