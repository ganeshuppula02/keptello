#!/bin/sh
# Installs or updates memlayer on macOS and Linux, then runs its setup:
#
#   curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/install.sh | sh
#
# Anything after "sh -s --" goes to memlayer setup, for example: ... | sh -s -- --yes
# It needs no administrator rights. It installs uv (a tool that installs Python programs, from astral.sh) if you
# don't have it, and memlayer in its own folder, so nothing else on your computer changes.
#
# MEMLAYER_SOURCE installs from somewhere else (a folder, a file or an address).
# The whole script is in functions, so a download that stops halfway runs nothing.

set -eu

REPO=https://github.com/ganeshuppula02/memlayer
PYTHON=3.13

say() { printf '%s\n' "$*" >&2; }

find_uv() {
  for c in "$(command -v uv 2>/dev/null || true)" "${XDG_BIN_HOME:-$HOME/.local/bin}/uv" "$HOME/.local/bin/uv" \
           "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv; do
    if [ -n "$c" ] && [ -x "$c" ]; then printf '%s' "$c"; return 0; fi
  done
  return 1
}

get_uv() {
  say "Installing uv, which memlayer is installed with (from https://astral.sh/uv)..."
  if command -v curl >/dev/null 2>&1; then
    script=$(curl -LsSf https://astral.sh/uv/install.sh) || return 1
  elif command -v wget >/dev/null 2>&1; then
    script=$(wget -qO- https://astral.sh/uv/install.sh) || return 1
  else
    say "This needs curl or wget."; return 1
  fi
  printf '%s\n' "$script" | sh >&2
}

# Where to install from, best first. The package isn't on PyPI, and that name isn't ours there, so never use it.
sources() {
  if [ -n "${MEMLAYER_SOURCE:-}" ]; then printf '%s\n' "$MEMLAYER_SOURCE"; return; fi
  here=$(cd "$(dirname "$0")" 2>/dev/null && pwd) || here=
  if [ "$(basename "$0")" = install.sh ] && [ -f "$here/pyproject.toml" ]; then printf '%s\n' "$here"; return; fi
  printf '%s\n' "$REPO/archive/refs/heads/main.tar.gz"
  # With your own access to the repository, while it isn't public.
  if command -v git >/dev/null 2>&1; then printf '%s\n' "git+$REPO"; fi
}

install_memlayer() {
  log=$(mktemp)
  # Every part, or without the ones that have no ready-made version for this computer.
  for extras in all sync; do
    while IFS= read -r src; do
      case $src in /*|./*|../*) spec="memlayer-mcp[$extras] @ file://$(printf '%s' "$src" | sed 's/%/%25/g; s/ /%20/g')" ;;
                   *) spec="memlayer-mcp[$extras] @ $src" ;; esac
      say "Installing memlayer (a few minutes the first time)..."
      if GIT_TERMINAL_PROMPT=0 "$UV" tool install --python "$PYTHON" --force --reinstall-package memlayer-mcp "$spec" </dev/null >"$log" 2>&1; then
        rm -f "$log"
        if [ "$extras" != all ]; then
          say "Note: search by meaning and encryption aren't available for this computer, so they were left out."
        fi
        return 0
      fi
    done <<LIST
$(sources)
LIST
  done
  say "memlayer could not be installed. The last lines of the problem:"
  tail -n 12 "$log" >&2; rm -f "$log"
  say "If it says 404 or 'could not read Username', the project isn't open to you yet."
  return 1
}

main() {
  if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then
    say "Run this without sudo: memlayer belongs to your own user account."; exit 1
  fi
  if ! UV=$(find_uv); then
    get_uv || { say "uv could not be installed. See https://docs.astral.sh/uv/ and then run this again."; exit 1; }
    UV=$(find_uv) || { say "uv was installed, but not where expected. Open a new terminal and run this again."; exit 1; }
  fi
  install_memlayer || exit 1
  bin=$("$UV" tool dir --bin)
  "$UV" tool update-shell >/dev/null 2>&1 || true  # so that new terminals find the memlayer command
  say "Installed: $bin/memlayer"
  say ""
  # When this script itself arrives on standard input, setup's questions need the real keyboard.
  if [ ! -t 0 ] && ( : </dev/tty ) 2>/dev/null; then
    "$bin/memlayer" setup "$@" </dev/tty
  else
    "$bin/memlayer" setup "$@"
  fi
  if ! command -v memlayer >/dev/null 2>&1; then
    say ""
    say "Open a new terminal to use the memlayer command."
  fi
}

main "$@"
