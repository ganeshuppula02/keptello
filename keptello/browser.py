"""Connect the Keptello browser extension to this computer: keptello-browser install | uninstall | status

Installing writes a small launcher script and a native messaging "host manifest" for each Chromium
browser. The manifest names the only extensions allowed to talk to Keptello:
the one loaded by hand, and Keptello in the browser stores.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

from . import config

HOST_NAME = "com.keptello.host"
OLD_HOST_NAME = "com.memlayer.host"  # an extension loaded before the project was renamed asks for this one
# The extension's manifest carries a fixed public key, so the unpacked extension always has this ID.
EXTENSION_ID = "emnmimdcgdggdjfeneibcmdkkpfkkcap"
# Each store assigns its own ID. Put it here before the listing is submitted.
STORE_EXTENSION_IDS = [
    "fpngadnoohoflipjkebgplajgdkoehlo",  # Microsoft Edge Add-ons
]
DEFAULT_IDS = [EXTENSION_ID, *STORE_EXTENSION_IDS]

_MAC = "~/Library/Application Support"
_DIRS = {
    "darwin": {
        "chrome": f"{_MAC}/Google/Chrome/NativeMessagingHosts",
        "chromium": f"{_MAC}/Chromium/NativeMessagingHosts",
        "edge": f"{_MAC}/Microsoft Edge/NativeMessagingHosts",
        "brave": f"{_MAC}/BraveSoftware/Brave-Browser/NativeMessagingHosts",
        "arc": f"{_MAC}/Arc/User Data/NativeMessagingHosts",
    },
    "linux": {
        "chrome": "~/.config/google-chrome/NativeMessagingHosts",
        "chromium": "~/.config/chromium/NativeMessagingHosts",
        "edge": "~/.config/microsoft-edge/NativeMessagingHosts",
        "brave": "~/.config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
    },
}
_WIN_KEYS = {
    "chrome": r"Software\Google\Chrome\NativeMessagingHosts",
    "chromium": r"Software\Chromium\NativeMessagingHosts",
    "edge": r"Software\Microsoft\Edge\NativeMessagingHosts",
    "brave": r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
}


def _platform() -> str:
    return "windows" if os.name == "nt" else ("darwin" if sys.platform == "darwin" else "linux")


def home_dir() -> Path:
    h = os.environ.get("KEPTELLO_HOME")
    return Path(h).expanduser() if h else config.home()


def write_launcher(python: str | None = None) -> Path:
    """Browsers run the manifest's path with no arguments, so point it at a tiny script."""
    python = python or sys.executable
    d = home_dir()
    d.mkdir(parents=True, exist_ok=True)
    if _platform() == "windows":
        p = d / "native-host.bat"
        p.write_text(f'@echo off\r\n"{python}" -m keptello.native_host %*\r\n')
    else:
        p = d / "native-host.sh"
        p.write_text(f'#!/bin/sh\nexec "{python}" -m keptello.native_host "$@"\n', encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return p


def manifest(launcher: Path, extension_ids: list[str]) -> dict[str, Any]:
    return {
        "name": HOST_NAME,
        "description": "Keptello: your own memory for AI chats",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{i}/" for i in extension_ids],
    }


def install(browsers: list[str] | None = None, extension_ids: list[str] | None = None,
            extra_dirs: list[str] | None = None) -> dict[str, Any]:
    ids = extension_ids or DEFAULT_IDS
    launcher = write_launcher()
    data = manifest(launcher, ids)
    plat = _platform()
    done: dict[str, str] = {}
    if plat == "windows":
        import winreg  # type: ignore[import-not-found]

        mpath = home_dir() / f"{HOST_NAME}.json"
        mpath.write_text(json.dumps(data, indent=2), encoding="utf-8")
        for b in browsers or list(_WIN_KEYS):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{_WIN_KEYS[b]}\\{HOST_NAME}") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(mpath))
            done[b] = str(mpath)
    else:
        dirs = {b: d for b, d in _DIRS[plat].items() if browsers is None or b in browsers}
        for b, d in dirs.items():
            target = Path(d).expanduser()
            # Only browsers that are installed (their profile folder exists), unless asked by name.
            if browsers is None and not target.parent.exists():
                continue
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{HOST_NAME}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
            done[b] = str(target / f"{HOST_NAME}.json")
    for d in extra_dirs or []:
        target = Path(d).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        (target / f"{HOST_NAME}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        done[str(target)] = str(target / f"{HOST_NAME}.json")
    return {"launcher": str(launcher), "extension_ids": ids, "installed": done,
            "next": "Load the extension (chrome://extensions → Developer mode → Load unpacked → the extension folder), "
                    "click Agree and turn on in the page that opens, then open ChatGPT, Claude or Gemini."}


def has_old_name() -> bool:
    """Was a browser connected before the project was renamed? Its launcher is in the same folder."""
    if _platform() == "windows":
        return (home_dir() / f"{OLD_HOST_NAME}.json").exists()
    return any((Path(d).expanduser() / f"{OLD_HOST_NAME}.json").exists() for d in _DIRS[_platform()].values())


def uninstall() -> dict[str, Any]:
    removed = []
    if _platform() == "windows":
        import winreg  # type: ignore[import-not-found]

        for b, key in _WIN_KEYS.items():
            for name in (HOST_NAME, OLD_HOST_NAME):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, f"{key}\\{name}")
                    removed.append(b)
                except OSError:
                    pass
    else:
        for b, d in _DIRS[_platform()].items():
            for name in (HOST_NAME, OLD_HOST_NAME):
                f = Path(d).expanduser() / f"{name}.json"
                if f.exists():
                    f.unlink()
                    removed.append(b)
    return {"removed": list(dict.fromkeys(removed))}


def status() -> dict[str, Any]:
    out: dict[str, Any] = {"host": HOST_NAME, "extension_id": EXTENSION_ID, "browsers": {}}
    if _platform() != "windows":
        for b, d in _DIRS[_platform()].items():
            f = Path(d).expanduser() / f"{HOST_NAME}.json"
            if f.exists():
                m = json.loads(f.read_text(encoding="utf-8"))
                out["browsers"][b] = {"manifest": str(f), "launcher_exists": Path(m["path"]).exists(),
                                      "allowed": m["allowed_origins"]}
    return out


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser(prog="keptello-browser", description="Connect the Keptello browser extension.")
    ap.add_argument("command", choices=["install", "uninstall", "status"])
    ap.add_argument("--browser", action="append", choices=["chrome", "chromium", "edge", "brave", "arc"],
                    help="only these browsers (default: every installed one)")
    ap.add_argument("--extension-id", action="append",
                    help=f"allow this extension ID (default: {EXTENSION_ID}, the unpacked extension, and the store versions)")
    ap.add_argument("--manifest-dir", action="append", help=argparse.SUPPRESS)  # extra dirs, for tests
    a = ap.parse_args(argv)
    if a.command == "install":
        out = install(a.browser, a.extension_id, a.manifest_dir)
    else:
        out = {"uninstall": uninstall, "status": status}[a.command]()
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
