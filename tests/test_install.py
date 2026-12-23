"""The one-command installers, with a pretend uv, and connecting Codex."""

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from memlayer import clients, config

ROOT = Path(__file__).resolve().parent.parent
PWSH = os.environ.get("PWSH") or shutil.which("pwsh")

# Records its arguments. "tool install" puts a pretend memlayer in ~/.local/bin, unless told to fail.
UV = r"""#!/bin/sh
printf '%s\n' "$*" >> "$HOME/uv.log"
case "$1 $2 $3" in
  "tool dir --bin") echo "$HOME/.local/bin" ;;
  "tool install "*)
    for f in $UV_FAILS; do case "$*" in *"$f"*) echo "error: $f does not work here" >&2; exit 2 ;; esac; done
    mkdir -p "$HOME/.local/bin"
    printf '#!/bin/sh\necho "memlayer $*"\n' > "$HOME/.local/bin/memlayer"; chmod +x "$HOME/.local/bin/memlayer" ;;
esac
"""


@pytest.fixture
def box(tmp_path):
    home, bin_dir = tmp_path / "my home", tmp_path / "bin"
    home.mkdir()
    bin_dir.mkdir()
    env = {"HOME": str(home), "PATH": f"{bin_dir}:/usr/bin:/bin", "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1"}

    def program(name, text):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)

    def log():
        f = home / "uv.log"
        return [l for l in f.read_text().splitlines() if l.startswith("tool install")] if f.exists() else []

    return type("Box", (), {"home": home, "env": env, "program": staticmethod(program), "log": staticmethod(log)})


def sh(box, *args, piped=False, **env):
    cmd = ["sh", "-s", "--", *args] if piped else ["sh", str(ROOT / "install.sh"), *args]
    return subprocess.run(cmd, input=(ROOT / "install.sh").read_text() if piped else "", capture_output=True, text=True,
                          env={**box.env, **env}, timeout=60, start_new_session=True, cwd=box.home)


def ps(box, piped=False, **env):
    if not PWSH:
        pytest.skip("PowerShell isn't installed")
    f = ROOT / "install.ps1"
    cmd = ["-c", f"Get-Content -Raw '{f}' | iex"] if piped else ["-File", str(f)]
    return subprocess.run([PWSH, "-NoProfile", *cmd], capture_output=True, text=True, env={**box.env, **env}, timeout=60, cwd=box.home)


RUN = {"sh": lambda box, **kw: sh(box, "--yes", **kw), "ps1": lambda box, **kw: ps(box, MEMLAYER_SETUP_ARGS="--yes", **kw)}


@pytest.mark.parametrize("kind", RUN)
def test_installs_from_the_copy_beside_the_script(box, kind):
    box.program("uv", UV)
    r = RUN[kind](box)
    assert r.returncode == 0, r.stderr
    assert "memlayer setup --yes" in r.stdout and "Open a new terminal" in r.stdout + r.stderr
    (line,) = box.log()
    assert f"memlayer-mcp[all] @ file://{ROOT}" in line and "--python 3.13" in line


@pytest.mark.parametrize("kind", RUN)
def test_a_downloaded_script_uses_our_repository_never_pypi(box, kind):
    box.program("uv", UV)
    box.program("git", "#!/bin/sh\n")
    r = RUN[kind](box, piped=True, UV_FAILS="archive")
    assert r.returncode == 0 and "memlayer setup --yes" in r.stdout
    assert [l.split(" @ ")[1] for l in box.log()] == [f"{config.REPO}/archive/refs/heads/main.tar.gz", f"git+{config.REPO}"]


@pytest.mark.parametrize("kind", RUN)
def test_leaves_out_parts_this_computer_cannot_have(box, kind):
    box.program("uv", UV)
    r = RUN[kind](box, UV_FAILS="[all]")
    assert r.returncode == 0 and "were left out" in r.stdout + r.stderr
    assert ["[all]" in l for l in box.log()] == [True, False]


@pytest.mark.parametrize("kind", RUN)
def test_says_why_when_it_fails(box, kind):
    box.program("uv", UV)
    r = RUN[kind](box, UV_FAILS="memlayer-mcp")
    out = r.stdout + r.stderr
    assert "does not work here" in out and "could not be installed" in out and "memlayer setup" not in out
    assert kind != "sh" or r.returncode == 1


def test_gets_uv_when_it_is_missing(box):
    box.program("curl", f"#!/bin/sh\necho \"$*\" >> \"$HOME/curl.log\"\ncat <<'EOS'\nmkdir -p \"$HOME/.local/bin\"\n"
                        f"cat > \"$HOME/.local/bin/uv\" <<'EOU'\n{UV}EOU\nchmod +x \"$HOME/.local/bin/uv\"\nEOS\n")
    r = sh(box, "--yes")
    assert r.returncode == 0 and "memlayer setup --yes" in r.stdout, r.stderr
    assert "https://astral.sh/uv/install.sh" in (box.home / "curl.log").read_text()
    box.program("curl", "#!/bin/sh\nexit 22\n")
    shutil.rmtree(box.home / ".local")
    r = sh(box, "--yes")
    assert r.returncode == 1 and "uv could not be installed" in r.stderr


def test_a_script_cut_off_halfway_does_nothing(box):
    box.program("uv", UV)
    text = (ROOT / "install.sh").read_text()
    for cut in (len(text) // 3, len(text) // 2, len(text) - 12):
        subprocess.run(["sh"], input=text[:cut], text=True, capture_output=True, env=box.env, cwd=box.home, timeout=30)
    assert not (box.home / "uv.log").exists()


def test_nothing_sends_people_to_the_unclaimed_package_name():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not files:
        pytest.skip("not a git checkout")
    for f in files:
        if f.endswith((".md", ".py", ".sh", ".ps1", ".json")) or f.startswith("plugin/"):
            if f != "tests/test_install.py" and (ROOT / f).exists():
                t = (ROOT / f).read_text(encoding="utf-8", errors="replace")
                assert not re.search(r"(uvx|pipx? install|pipx inject|tool install)[^\n]*memlayer(?!-mcp\[\$)", t.replace("--reinstall-package memlayer-mcp", "")), f


# ---------------------------------------------------------------- Codex


@pytest.fixture
def codex(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    f = tmp_path / "codex" / "config.toml"
    f.parent.mkdir()
    return f


C = clients.BY_KEY["codex"]


def test_codex_keeps_everything_else(codex):
    before = '# my notes\nmodel = "x"  # fast\n\n[mcp_servers.other]\ncommand = "y"\n\n[projects."/a b"]\ntrust_level = "trusted"\n'
    codex.write_text(before)
    clients.add(C, ["/opt/my apps/memlayer"])
    data = tomllib.loads(codex.read_text())
    assert data["mcp_servers"]["memlayer"] == {"command": "/opt/my apps/memlayer", "args": [], "env": {"MEMLAYER_APP": "codex"}}
    assert codex.read_text().startswith(before)
    first = codex.read_text()
    clients.add(C, ["/opt/my apps/memlayer"])
    assert codex.read_text() == first
    assert clients.status(C)["configured"] and clients.status(C)["command_exists"] is False
    assert clients.remove(C) and codex.read_text() == before and clients.remove(C) is None


def test_codex_updates_in_the_middle_and_keeps_your_choices(codex):
    codex.write_text('[mcp_servers."memlayer"]\ncommand = "/old"\nstartup_timeout_sec = 30\nenabled = true\n'
                     '[mcp_servers.memlayer.env]\nA = "1"\n\n[tui]\ntheme = "dark"\n[[hooks]]\nx = 1\n')
    clients.add(C, ["C:\\Users\\José\\memlayer.exe", "-m"])
    data = tomllib.loads(codex.read_text(encoding="utf-8"))
    assert data["mcp_servers"]["memlayer"] == {"command": "C:\\Users\\José\\memlayer.exe", "args": ["-m"], "startup_timeout_sec": 30,
                                               "enabled": True, "env": {"MEMLAYER_APP": "codex"}}
    assert data["tui"] == {"theme": "dark"} and data["hooks"] == [{"x": 1}]


@pytest.mark.parametrize("text,why", [
    ('mcp_servers = { memlayer = { command = "x" } }\n', "can't change safely"),
    ('note = """\n[mcp_servers.memlayer]\n"""\n', "can't change safely"),
    ("model = \n", "isn't valid TOML"),
])
def test_codex_leaves_alone_what_it_cannot_change(codex, text, why):
    codex.write_text(text)
    with pytest.raises(RuntimeError, match=why):
        clients.add(C, ["/m"])
    assert codex.read_text() == text


def test_codex_from_nothing_and_through_a_link(codex, tmp_path):
    clients.add(C, ["/m"])
    assert clients.remove(C) and codex.read_text() == ""
    real = tmp_path / "dotfiles.toml"
    real.write_text('model = "x"\n')
    codex.unlink()
    codex.symlink_to(real)
    clients.add(C, ["/m"])
    assert codex.is_symlink() and "memlayer" in real.read_text()
    assert json.dumps(tomllib.loads(real.read_text()))
