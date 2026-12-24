"""Where each AI app keeps its MCP server settings, and how to add or remove Keptello there.

Every edit backs up the original file first (once, as <file>.keptello-backup) and leaves every other
setting in the file untouched.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import config

NAME = "keptello"
OLD_NAME = "memlayer"  # what this project was called; setup moves such connections to the new name


def _plat() -> str:
    return "windows" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))


def _user_dir(app: str) -> Path:
    """The per-user settings folder of an Electron app such as Claude Desktop or VS Code."""
    return {
        "mac": Path.home() / "Library" / "Application Support" / app,
        "windows": _appdata() / app,
        "linux": Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / app,
    }[_plat()]


@dataclass
class Client:
    key: str
    label: str
    app_name: str                       # KEPTELLO_APP, shown in citations and the audit log
    config_file: Callable[[], Path] | None
    servers_key: str = "mcpServers"     # VS Code uses "servers"
    detect: Callable[[], bool] | None = None
    toml: bool = False                  # Codex: a TOML file with an [mcp_servers.NAME] table
    cli: str | None = None              # configured through its own command line instead of a file

    def installed(self) -> bool:
        if self.detect:
            return self.detect()
        f = self.config_file() if self.config_file else None
        return bool(f and f.parent.exists())


CLIENTS = [
    Client("claude-code", "Claude Code", "claude-code", None, cli="claude",
           detect=lambda: shutil.which("claude") is not None),
    Client("codex", "Codex", "codex",
           lambda: Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml",
           servers_key="mcp_servers", toml=True,
           detect=lambda: shutil.which("codex") is not None or (Path.home() / ".codex").is_dir()),
    Client("claude-desktop", "Claude Desktop", "claude-desktop",
           lambda: _user_dir("Claude") / "claude_desktop_config.json"),
    Client("cursor", "Cursor", "cursor", lambda: Path.home() / ".cursor" / "mcp.json"),
    Client("windsurf", "Windsurf", "windsurf", lambda: Path.home() / ".codeium" / "windsurf" / "mcp_config.json"),
    Client("vscode", "VS Code", "vscode", lambda: _user_dir("Code") / "User" / "mcp.json", servers_key="servers"),
]
BY_KEY = {c.key: c for c in CLIENTS}


def server_entry(client: Client, command: list[str]) -> dict[str, Any]:
    entry: dict[str, Any] = {"command": command[0], "args": command[1:], "env": {"KEPTELLO_APP": client.app_name}}
    if client.servers_key == "servers":
        entry = {"type": "stdio", **entry}
    return entry


def _read(path: Path) -> dict[str, Any]:
    if not path.exists() or not path.read_text(encoding="utf-8").strip():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise RuntimeError(f"{path} isn't valid JSON ({e}); fix or move it, then run setup again") from e
    if not isinstance(data, dict):
        raise RuntimeError(f"{path} doesn't hold a JSON object")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    _save(path, json.dumps(data, indent=2) + "\n")


def _save(path: Path, text: str) -> None:
    path = path.resolve()  # settings kept elsewhere through a link stay linked
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + ".keptello-backup")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    tmp = path.with_name(path.name + ".keptello-tmp")
    tmp.write_text(text, encoding="utf-8")
    if path.exists():
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def _run(*args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """Run an app's own command. Found by its full path: on Windows it can be a .cmd file, which only starts that way."""
    exe = shutil.which(args[0])
    if not exe:
        raise OSError(f"the {args[0]} command was not found")
    return subprocess.run([exe, *args[1:]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL)


def claude_plugin(name: str = NAME) -> dict[str, Any] | None:
    """The Keptello plugin in Claude Code, if it is installed and enabled. It saves conversations and loads
    memory at the start; the connection to Keptello itself is made by setup."""
    try:
        plugins = json.loads(_run("claude", "plugin", "list", "--json").stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return next((x for x in plugins if isinstance(x, dict) and str(x.get("id", "")).startswith(f"{name}@")
                 and x.get("enabled", True)), None)


def plugin_connects() -> bool:
    """Plugins from before version 0.3 brought their own connection. A second one would double every tool."""
    return bool((claude_plugin() or {}).get("mcpServers"))


def add_claude_plugin(update: bool = False) -> None:
    repo = config.REPO.removeprefix("https://github.com/")
    for args in ((("marketplace", "update", NAME), ("update", f"{NAME}@{NAME}")) if update else
                 (("marketplace", "add", repo), ("install", f"{NAME}@{NAME}"))):
        try:
            p = _run("claude", "plugin", *args, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(str(e)) from e
        if p.returncode != 0:
            raise RuntimeError((p.stderr or p.stdout).strip().splitlines()[-1][:300] if (p.stderr or p.stdout).strip() else "no reason given")


def _manual_claude_entry(client: Client, name: str = NAME) -> bool:
    try:
        return _run(client.cli, "mcp", "get", name).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# --- Codex keeps its settings in a TOML file, shared by its command line, app and editor extension. Python can
# read TOML but not write it, so only Keptello's own lines are touched, and the result is read back before saving.


def _toml_read(path: Path) -> tuple[str, dict[str, Any]]:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    try:
        return text, tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise RuntimeError(f"{path} isn't valid TOML ({e}); fix or move it, then run setup again") from e


def _toml_entry(path: Path, entry: dict[str, Any] | None, name: str = NAME) -> None:
    """Put Keptello's entry in the file, or take it out (None)."""
    text, want = _toml_read(path)
    kept, ours = [], False
    for line in text.splitlines(keepends=True):
        if re.match(r"\s*\[", line):
            ours = bool(re.match(rf"""\s*\[\s*mcp_servers\s*\.\s*["']?{name}["']?\s*[.\]]""", line))
        if not ours:
            kept.append(line)
    new = "".join(kept).rstrip("\n") + "\n" if "".join(kept).strip() else ""
    servers = want.setdefault("mcp_servers", {})
    old = servers.pop(name, None) or {}
    if entry:
        q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  (a JSON string or list is valid TOML)
        # What the user set for Keptello themselves, such as a timeout or approvals, stays.
        extra = {k: v for k, v in old.items() if k not in ("command", "args", "env") and isinstance(v, (str, int, float, bool, list))}
        new += (("\n" if new else "") + f"[mcp_servers.{name}]\n"
                + "".join(f"{k} = {q(v)}\n" for k, v in {"command": entry["command"], "args": entry["args"], **extra}.items())
                + f"\n[mcp_servers.{name}.env]\n" + "".join(f"{k} = {q(v)}\n" for k, v in entry["env"].items()))
        servers[name] = {**entry, **extra}
    if not servers:
        del want["mcp_servers"]
    try:
        got = tomllib.loads(new)
        if not got.get("mcp_servers", True):
            del got["mcp_servers"]
        ok = got == want
    except tomllib.TOMLDecodeError:
        ok = False
    if not ok:
        raise RuntimeError(f"{path} is written in a way setup can't change safely, so it was left alone. Run: "
                           f"codex mcp {'add ' + NAME + ' -- ' + ' '.join([entry['command'], *entry['args']]) if entry else 'remove ' + name}")
    _save(path, new)


def status(client: Client) -> dict[str, Any]:
    """Is Keptello configured in this app, and does its command still exist?"""
    if client.cli:
        if not shutil.which(client.cli):
            return {"configured": False}
        try:
            manual = _manual_claude_entry(client)
        except Exception:
            return {"configured": False, "error": "couldn't ask the claude command"}
        if plugin_connects():
            out = {"configured": True, "via": "plugin"}
            if manual:
                out["duplicate"] = True  # both the plugin and a hand-added entry: every tool would appear twice
            return out
        return {"configured": manual}
    path = client.config_file()
    try:
        data = _toml_read(path)[1] if client.toml else _read(path)
        entry = data.get(client.servers_key, {}).get(NAME)
    except RuntimeError as e:
        return {"configured": False, "error": str(e)}
    if not entry:
        return {"configured": False, "file": str(path)}
    cmd = entry.get("command", "")
    return {"configured": True, "file": str(path), "command": cmd,
            "command_exists": bool(shutil.which(cmd) or Path(cmd).exists())}


def has_old_name(client: Client) -> bool:
    """Is this app still connected under the project's old name?"""
    try:
        if client.cli:
            return bool(shutil.which(client.cli)) and (_manual_claude_entry(client, OLD_NAME) or bool(claude_plugin(OLD_NAME)))
        path = client.config_file()
        return OLD_NAME in (_toml_read(path)[1] if client.toml else _read(path)).get(client.servers_key, {})
    except RuntimeError:
        return False


def add(client: Client, command: list[str]) -> str:
    """Connect the app, and drop a connection under the old name: both would show every tool twice."""
    was = has_old_name(client)
    done = _add(client, command)
    if was:
        _remove_entry(client, OLD_NAME)
        done += " (it was connected as memlayer)"
    return done


def _add(client: Client, command: list[str]) -> str:
    if client.cli and plugin_connects():
        _run(client.cli, "mcp", "remove", NAME, "--scope", "user")
        return "connected through the Keptello plugin"
    if client.cli:
        # Replace any earlier entry so the command path stays current.
        _run(client.cli, "mcp", "remove", NAME, "--scope", "user")
        p = _run(client.cli, "mcp", "add", NAME, "--scope", "user", "-e", f"KEPTELLO_APP={client.app_name}", "--", *command)
        if p.returncode != 0:
            raise RuntimeError(f"claude mcp add failed: {(p.stderr or p.stdout).strip()[:300]}")
        return "added with `claude mcp add` (user scope)"
    path = client.config_file()
    if client.toml:
        _toml_entry(path, server_entry(client, command))
        return f"added to {path}"
    data = _read(path)
    servers = data.setdefault(client.servers_key, {})
    if not isinstance(servers, dict):
        raise RuntimeError(f"{path}: '{client.servers_key}' isn't an object")
    servers[NAME] = server_entry(client, command)
    _write(path, data)
    return f"added to {path}"


def _remove_entry(client: Client, name: str) -> bool:
    if client.cli:
        return _run(client.cli, "mcp", "remove", name, "--scope", "user").returncode == 0
    path = client.config_file()
    data = _toml_read(path)[1] if client.toml else _read(path)
    if name not in data.get(client.servers_key, {}):
        return False
    if client.toml:
        _toml_entry(path, None, name)
    else:
        del data[client.servers_key][name]
        _write(path, data)
    return True


def remove_claude_plugin(name: str = NAME) -> bool:
    return bool(claude_plugin(name)) and _run("claude", "plugin", "uninstall", f"{name}@{name}").returncode == 0


def remove(client: Client) -> str | None:
    if client.cli and not shutil.which(client.cli):
        return None
    entry = [_remove_entry(client, n) for n in (NAME, OLD_NAME)]
    if not client.cli:
        return f"removed from {client.config_file()}" if any(entry) else None
    plugin = [remove_claude_plugin(n) for n in (NAME, OLD_NAME)]
    removed = [w for w, did in (("connection", any(entry)), ("plugin", any(plugin))) if did]
    return " and ".join(removed) + " removed" if removed else None
