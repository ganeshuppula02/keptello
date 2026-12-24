"""keptello setup / doctor / uninstall, in a throwaway home folder with pretend apps installed."""

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from keptello import cli, clients, doctor, installer


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(h / ".config"))
    monkeypatch.setenv("KEPTELLO_CONFIG", str(h / ".keptello" / "config.json"))
    monkeypatch.delenv("KEPTELLO_HOME", raising=False)
    for k in list(os.environ):
        if k.startswith("KEPTELLO_") and k not in ("KEPTELLO_CONFIG",):
            monkeypatch.delenv(k, raising=False)
    # A stand-in `claude` command that records what it was asked to do.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text('#!/bin/sh\necho "$@" >> "$HOME/claude-calls.log"\n'
                    'case "$1 $2" in "mcp get") grep -q "mcp add keptello" "$HOME/claude-calls.log" && exit 0; exit 1;; esac\n')
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return h


APPS = "Library/Application Support" if sys.platform == "darwin" else ".config"  # where apps keep their settings


def pretend_installed(h, *apps):
    dirs = {"cursor": ".cursor", "claude-desktop": f"{APPS}/Claude", "windsurf": ".codeium/windsurf",
            "vscode": f"{APPS}/Code/User", "chromium": f"{APPS}/{'Chromium' if sys.platform == 'darwin' else 'chromium'}"}
    for a in apps:
        (h / dirs[a]).mkdir(parents=True, exist_ok=True)


COMMAND = [sys.executable, "-m", "keptello"]


def run_setup(**kw):
    kw.setdefault("embedder", "none")
    kw.setdefault("encrypt", False)
    kw.setdefault("sync_dir", "")
    kw.setdefault("extractor", "none")
    return installer.setup(installer.Options(yes=True, **kw), installer.Asker(assume_yes=True, out=open(os.devnull, "w")))


def steps(report):
    return {s["step"]: s["result"] for s in report["steps"]}


def test_connects_only_installed_apps_and_keeps_their_settings(home, monkeypatch):
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    pretend_installed(home, "cursor", "vscode")
    (home / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    r = steps(run_setup(browser=False))
    assert "added" in r["Cursor"] and "added" in r["VS Code"] and "added" in r["Claude Code"]
    assert "Windsurf" not in r and "Claude Desktop" not in r
    cur = json.loads((home / ".cursor" / "mcp.json").read_text())
    assert cur["theme"] == "dark" and cur["mcpServers"]["other"] == {"command": "x"}
    assert cur["mcpServers"]["keptello"] == {"command": COMMAND[0], "args": COMMAND[1:], "env": {"KEPTELLO_APP": "cursor"}}
    assert (home / ".cursor" / "mcp.json.keptello-backup").exists()
    vs = json.loads((home / APPS / "Code" / "User" / "mcp.json").read_text())
    assert vs["servers"]["keptello"]["type"] == "stdio"
    assert "mcp add keptello --scope user -e KEPTELLO_APP=claude-code" in (home / "claude-calls.log").read_text()


def test_running_twice_changes_nothing_twice(home, monkeypatch):
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    pretend_installed(home, "cursor")
    run_setup(browser=False)
    first = (home / ".cursor" / "mcp.json").read_text()
    run_setup(browser=False)
    assert (home / ".cursor" / "mcp.json").read_text() == first


def test_broken_app_config_is_reported_not_overwritten(home, monkeypatch):
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    pretend_installed(home, "cursor")
    (home / ".cursor" / "mcp.json").write_text("{not json")
    r = steps(run_setup(browser=False, clients=["cursor"]))
    assert r["Cursor"].startswith("failed") and "isn't valid JSON" in r["Cursor"]
    assert (home / ".cursor" / "mcp.json").read_text() == "{not json"


def test_settings_encryption_sync_and_browser(home, tmp_path, monkeypatch):
    pytest.importorskip("sqlcipher3")
    pytest.importorskip("cryptography")
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    pretend_installed(home, "chromium")
    pw = tmp_path / "pw"
    pw.write_text("a long passphrase")
    rep = run_setup(encrypt=True, sync_dir=str(tmp_path / "share"), sync_passphrase_file=str(pw), clients=[])
    r = steps(rep)
    assert r["encryption"].startswith("on") and "created a new" in r["sync"] and r["browsers"] == "chromium"
    assert "encrypted" in r["memory file"]
    cfg = json.loads((home / ".keptello" / "config.json").read_text())
    assert cfg["sync_dir"] == str(tmp_path / "share") and cfg["embedder"] == "none"
    assert (home / ".keptello" / "extension" / "manifest.json").exists()
    assert any("Load unpacked" in n for n in rep["next"])
    if "db_key_file" in cfg:
        assert oct(os.stat(cfg["db_key_file"]).st_mode & 0o777) == "0o600"
    assert steps(run_setup(encrypt=True, sync_dir=str(tmp_path / "share"), clients=[], browser=False))["sync"] == \
        f"on: {tmp_path / 'share'}"


def test_wrong_sync_passphrase_stops_setup(home, tmp_path):
    pytest.importorskip("cryptography")
    from keptello import sync

    sync.SyncFolder(tmp_path / "share", "the right passphrase", create=True)
    pw = tmp_path / "pw"
    pw.write_text("the wrong passphrase")
    with pytest.raises(sync.SyncError, match="Wrong sync passphrase"):
        run_setup(sync_dir=str(tmp_path / "share"), sync_passphrase_file=str(pw), clients=[], browser=False)


def test_uninstall_keeps_memory(home, monkeypatch):
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    pretend_installed(home, "cursor", "chromium")
    run_setup()
    out = installer.uninstall()
    assert "Cursor" in out["removed"] and out["removed"]["browsers"] == ["chromium"]
    assert "keptello" not in json.loads((home / ".cursor" / "mcp.json").read_text())["mcpServers"]
    assert (home / ".keptello" / "memory.db").exists()


def test_doctor_runs_the_real_server_and_browser_helper(home, monkeypatch):
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    pretend_installed(home, "cursor", "chromium")
    run_setup()
    checks = {c.name: c for c in doctor.run_checks(command=COMMAND)}
    assert checks["MCP server"].ok and "tools" in checks["MCP server"].detail
    assert checks["Cursor"].ok and checks["Claude Code"].ok
    assert checks["browser helper responds"].ok
    assert checks["sync"].ok is None and checks["encryption"].ok is None
    assert not [c for c in checks.values() if c.ok is False]


def test_doctor_spots_a_moved_command(home, monkeypatch):
    pretend_installed(home, "cursor")
    clients.add(clients.BY_KEY["cursor"], ["/nowhere/keptello"])
    checks = {c.name: c for c in doctor._client_checks(["/nowhere/keptello"])}
    assert checks["Cursor"].ok is False and "missing command" in checks["Cursor"].detail


def test_cli_dispatch(capsys):
    cli.main(["--version"])
    assert capsys.readouterr().out.strip() == __import__("keptello").__version__
    with pytest.raises(SystemExit):
        cli.main(["nonsense"])
    cli.main(["help"])
    assert "keptello setup" in capsys.readouterr().out


def test_server_command_prefers_installed_script(monkeypatch, tmp_path):
    script = tmp_path / "keptello"
    script.write_text("")
    monkeypatch.setattr(sys, "argv", [str(script), "setup"])
    assert installer.server_command() == [str(script.absolute())]


def with_plugin(home, plugin, on_update=None):
    """Make the stand-in `claude` report this plugin, or another one after an update."""
    script = next(Path(p) / "claude" for p in os.environ["PATH"].split(os.pathsep) if (Path(p) / "claude").exists())
    (home / "plugins.json").write_text(json.dumps(plugin))
    (home / "updated.json").write_text(json.dumps(on_update or plugin))
    script.write_text(script.read_text().replace('case "$1 $2" in', """case "$1 $2" in
"plugin list") cat "$HOME/plugins.json"; exit 0;;
"plugin update") cp "$HOME/updated.json" "$HOME/plugins.json"; exit 0;;
"plugin install") [ -n "$PLUGIN_FAILS" ] && { echo "no access" >&2; exit 1; }; cp "$HOME/updated.json" "$HOME/plugins.json"; exit 0;;"""))
    return lambda: (home / "claude-calls.log").read_text()


NEW = [{"id": "keptello@keptello", "enabled": True}]
OLD = [{"id": "keptello@keptello", "enabled": True, "mcpServers": {"keptello": {}}}]


def test_plugin_is_only_added_when_asked_for(home, monkeypatch):
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    log = with_plugin(home, [], NEW)
    rep = run_setup(browser=False, clients=["claude-code"])
    assert "plugin install" not in log() and any("--plugin" in n for n in rep["next"])
    monkeypatch.setenv("PLUGIN_FAILS", "1")
    r = steps(run_setup(browser=False, clients=["claude-code"], plugin=True))
    assert r["Claude Code plugin"] == "failed: no access" and "added" in r["Claude Code"]
    monkeypatch.delenv("PLUGIN_FAILS")
    r = steps(run_setup(browser=False, clients=["claude-code"], plugin=True))
    assert r["Claude Code plugin"] == "installed" and "added" in r["Claude Code"]
    assert "plugin marketplace add ganeshuppula02/keptello" in log()


def test_an_old_plugin_is_updated_or_else_not_doubled(home, monkeypatch):
    """Before 0.3 the plugin had its own connection to Keptello."""
    monkeypatch.setattr(installer, "server_command", lambda: COMMAND)
    log = with_plugin(home, OLD, NEW)
    r = steps(run_setup(browser=False, clients=["claude-code"]))
    assert r["Claude Code plugin"] == "installed" and "mcp add keptello" in log()
    (home / "claude-calls.log").unlink()
    (home / "plugins.json").write_text(json.dumps(OLD))
    (home / "updated.json").write_text(json.dumps(OLD))
    r = steps(run_setup(browser=False, clients=["claude-code"]))
    assert r["Claude Code"] == "connected through the Keptello plugin" and "mcp add" not in log()
    assert clients.status(clients.BY_KEY["claude-code"]) == {"configured": True, "via": "plugin"}
