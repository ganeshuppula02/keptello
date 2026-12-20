"""Where each AI app keeps its MCP server settings, and how to add or remove memlayer there.

Every edit backs up the original file first (once, as <file>.memlayer-backup) and leaves every other
setting in the file untouched.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

NAME = "memlayer"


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
    app_name: str                       # MEMLAYER_APP, shown in citations and the audit log
    config_file: Callable[[], Path] | None
    servers_key: str = "mcpServers"     # VS Code uses "servers"
    detect: Callable[[], bool] | None = None
    cli: str | None = None              # configured through its own command line instead of a file

    def installed(self) -> bool:
        if self.detect:
            return self.detect()
        f = self.config_file() if self.config_file else None
        return bool(f and f.parent.exists())


CLIENTS = [
    Client("claude-code", "Claude Code", "claude-code", None, cli="claude",
           detect=lambda: shutil.which("claude") is not None),
    Client("claude-desktop", "Claude Desktop", "claude-desktop",
           lambda: _user_dir("Claude") / "claude_desktop_config.json"),
    Client("cursor", "Cursor", "cursor", lambda: Path.home() / ".cursor" / "mcp.json"),
    Client("windsurf", "Windsurf", "windsurf", lambda: Path.home() / ".codeium" / "windsurf" / "mcp_config.json"),
    Client("vscode", "VS Code", "vscode", lambda: _user_dir("Code") / "User" / "mcp.json", servers_key="servers"),
]
BY_KEY = {c.key: c for c in CLIENTS}


def server_entry(client: Client, command: list[str]) -> dict[str, Any]:
    entry: dict[str, Any] = {"command": command[0], "args": command[1:], "env": {"MEMLAYER_APP": client.app_name}}
    if client.servers_key == "servers":
        entry = {"type": "stdio", **entry}
    return entry


def _read(path: Path) -> dict[str, Any]:
    if not path.exists() or not path.read_text().strip():
        return {}
    try:
        data = json.loads(path.read_text())
    except ValueError as e:
        raise RuntimeError(f"{path} isn't valid JSON ({e}); fix or move it, then run setup again") from e
    if not isinstance(data, dict):
        raise RuntimeError(f"{path} doesn't hold a JSON object")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + ".memlayer-backup")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    tmp = path.with_name(path.name + ".memlayer-tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def claude_plugin_installed() -> bool:
    """Is the memlayer Claude Code plugin installed and enabled? (It brings its own MCP server.)"""
    if not shutil.which("claude"):
        return False
    try:
        p = subprocess.run(["claude", "plugin", "list", "--json"], capture_output=True, text=True, timeout=30)
        plugins = json.loads(p.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False
    return any(isinstance(x, dict) and str(x.get("id", "")).startswith(f"{NAME}@") and x.get("enabled", True)
               for x in plugins)


def _manual_claude_entry(client: Client) -> bool:
    try:
        p = subprocess.run([client.cli, "mcp", "get", NAME], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0


def status(client: Client) -> dict[str, Any]:
    """Is memlayer configured in this app, and does its command still exist?"""
    if client.cli:
        if not shutil.which(client.cli):
            return {"configured": False}
        try:
            manual = _manual_claude_entry(client)
        except Exception:
            return {"configured": False, "error": "couldn't ask the claude command"}
        if claude_plugin_installed():
            out = {"configured": True, "via": "plugin"}
            if manual:
                out["duplicate"] = True  # both the plugin and a hand-added entry: every tool would appear twice
            return out
        return {"configured": manual}
    path = client.config_file()
    try:
        entry = _read(path).get(client.servers_key, {}).get(NAME)
    except RuntimeError as e:
        return {"configured": False, "error": str(e)}
    if not entry:
        return {"configured": False, "file": str(path)}
    cmd = entry.get("command", "")
    return {"configured": True, "file": str(path), "command": cmd,
            "command_exists": bool(shutil.which(cmd) or Path(cmd).exists())}


def add(client: Client, command: list[str]) -> str:
    if client.cli and claude_plugin_installed():
        # The plugin already runs memlayer for Claude Code; a second entry would double every tool.
        subprocess.run([client.cli, "mcp", "remove", NAME, "--scope", "user"], capture_output=True, timeout=30)
        return "connected through the memlayer plugin"
    if client.cli:
        # Replace any earlier entry so the command path stays current.
        subprocess.run([client.cli, "mcp", "remove", NAME, "--scope", "user"], capture_output=True, timeout=30)
        p = subprocess.run(
            [client.cli, "mcp", "add", NAME, "--scope", "user", "-e", f"MEMLAYER_APP={client.app_name}", "--", *command],
            capture_output=True, text=True, timeout=30)
        if p.returncode != 0:
            raise RuntimeError(f"claude mcp add failed: {(p.stderr or p.stdout).strip()[:300]}")
        return "added with `claude mcp add` (user scope)"
    path = client.config_file()
    data = _read(path)
    servers = data.setdefault(client.servers_key, {})
    if not isinstance(servers, dict):
        raise RuntimeError(f"{path}: '{client.servers_key}' isn't an object")
    servers[NAME] = server_entry(client, command)
    _write(path, data)
    return f"added to {path}"


def remove(client: Client) -> str | None:
    if client.cli:
        if not shutil.which(client.cli):
            return None
        p = subprocess.run([client.cli, "mcp", "remove", NAME, "--scope", "user"], capture_output=True, timeout=30)
        return "removed" if p.returncode == 0 else None
    path = client.config_file()
    data = _read(path)
    if NAME not in data.get(client.servers_key, {}):
        return None
    del data[client.servers_key][NAME]
    _write(path, data)
    return f"removed from {path}"
