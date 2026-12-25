---
name: setup
description: Install the Keptello program that this plugin needs, or repair its connection. Use when the user agrees to install Keptello, or asks to set it up.
---

Install Keptello on this computer, only with the user's agreement.

1. Unless they already said yes to exactly this, tell the user in a few short lines what will happen, and ask:
   - it downloads and runs the installer from the Keptello project on GitHub, which also installs `uv` (from
     astral.sh) if it is missing. No administrator rights are needed;
   - it connects Keptello to the AI apps it finds (Claude Code, Codex, Claude Desktop, Cursor, Windsurf, VS Code)
     and to Chromium browsers, keeping a backup of each settings file;
   - memory is kept in `~/.keptello` on this computer, encrypted when the computer has a keychain for the key;
   - it downloads two small search models, about 90 MB in all;
   - this plugin then saves their Claude Code conversations to that memory.
   If the user writes Hindi or Hinglish, add `--language hindi` to the options: it picks a search model that knows
   Hindi, Hinglish and English. To connect fewer apps, add `--apps claude-code` (or a comma-separated list) and `--no-browser` to the options.
2. After a yes, run the command for their system with a timeout of 10 minutes.
   macOS and Linux:
   ```bash
   curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.sh | sh -s -- --yes
   ```
   Windows, from Git Bash:
   ```bash
   KEPTELLO_SETUP_ARGS="--yes" powershell -ExecutionPolicy Bypass -c "(irm https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.ps1) -join [char]10 | iex"
   ```
3. Say in a few lines what was connected and any step it lists under "Next". If it failed, show the reason; don't
   try to install Keptello another way (it isn't on PyPI, so a package with that name there wouldn't be ours).
4. Tell the user to restart Claude Code, then try `/keptello:recall`. `keptello start` in a terminal brings in
   their past chats.
