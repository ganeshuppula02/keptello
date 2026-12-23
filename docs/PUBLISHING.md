# Publishing memlayer

## 1. Choose the package name

"memlayer" is taken on PyPI by an unrelated project. The package is currently named `memlayer-mcp`
(`name` in `pyproject.toml`); the command stays `memlayer`. If you pick another name, change it there and in
the install commands in README.md, `memlayer/installer.py` and `memlayer/doctor.py` (search for
`memlayer-mcp`).

## 2. PyPI, through GitHub Actions (no token stored anywhere)

1. Create an account on pypi.org and turn on two-factor authentication.
2. Go to *Your account → Publishing → Add a new pending publisher*: owner and repository of this project,
   workflow `release.yml`, environment `pypi`.
3. In the GitHub repository: *Settings → Environments → New environment* named `pypi`.
4. Release: bump `version` in `pyproject.toml`, `memlayer/__init__.py`, `extension/manifest.json`, `server.json` and
   the two plugin files (section 4), commit,
   then tag and push:

   ```bash
   git tag v0.3.0
   ```

   ```bash
   git push origin v0.3.0
   ```

   The Release workflow checks the tag matches the version, builds, publishes to PyPI, and creates a GitHub
   release with the package and the Chrome Web Store zip.

Until then nothing in this project may tell people to install `memlayer-mcp` from PyPI: whoever registers a name
there first decides what runs on their computers. `install.sh` and `install.ps1` install from this GitHub
repository. After your first PyPI release, put `memlayer-mcp[all]` first in their list of sources, and update the
README's install section.

## 3. Chrome Web Store

1. Register as a Chrome Web Store developer (one-time fee) at the Chrome Web Store developer dashboard.
2. Build the zip (or take it from the GitHub release):

   ```bash
   python3 scripts/package_extension.py
   ```

3. Upload `dist/memlayer-extension-<version>.zip`, and fill in the listing:
   - **Summary:** Your own memory for ChatGPT, Claude and Gemini, stored on your computer.
   - **Category:** Productivity.
   - **Single purpose:** Save the user's AI chat messages to memlayer on their computer and show related
     memories next to the message box.
   - **Permission reasons:** `nativeMessaging`: talks to the memlayer program installed on the user's
     computer, which stores the memory. `storage`: keeps settings and messages waiting to be saved.
     `alarms`: retries saving messages when memlayer was unreachable. Host access (chatgpt.com,
     chat.openai.com, claude.ai, gemini.google.com): reads the message box and replies on those sites
     only, to save them and to insert memories the user picks.
   - **Data use:** collects website content (chat text) and stores it only on the user's computer; not
     sold, not used for unrelated purposes, not used for credit decisions.
   - **Privacy policy:** a public link to `PRIVACY.md` (the repository must be public, or host the file).
   - **Screenshots:** the memory panel and the popup (1280×800).
4. After approval, copy the store's extension ID into `STORE_EXTENSION_ID` in `memlayer/browser.py` and
   release a new version, so `memlayer setup` lets the store version connect.

## 4. Claude Code plugin

The repository is its own plugin marketplace: `.claude-plugin/marketplace.json` lists the plugin in
`plugin/`. Check it with the Claude Code CLI before each release:

```bash
claude plugin validate . --strict
```

```bash
claude plugin validate ./plugin --strict --profile directory
```

Keep `version` in `plugin/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` equal to the
package version (a test checks this).

**Anthropic's plugin directory** (reaches claude.ai, Cowork and Claude Code users): submit through the
developer portal at claude.ai/directory/manage, which needs a paid Claude plan. The directory requires a
license (the LICENSE file at the repository root counts) and uses the icon at
`plugin/.claude-plugin/icon.png`; the first submission fixes the listing icon. It also runs a safety scan
and policy review. Add `documentationUrl`, `supportUrl` and `privacyPolicyUrl` to plugin.json once those
pages are public.

## 5. MCP Registry and directories

`server.json` describes memlayer for the official MCP Registry (namespace `io.github.ganeshuppula02`). The
registry checks that the PyPI package belongs to you through the hidden `mcp-name:` line at the top of
README.md, so publish to PyPI first, then:

```bash
mcp-publisher login github
```

```bash
mcp-publisher publish
```

Update `version` in `server.json` with each release. If you rename the package, change `identifier`
there too.

Glama and Smithery list servers from public GitHub repositories: once the repository is public, add it
through their "add server" pages. claude-plugins.dev and similar sites pick up public plugin marketplaces.

## Before the first public release

- Try `install.sh` on a Mac and `install.ps1` on Windows: both have only been tested on Linux.
- Make the repository public, or host the privacy policy somewhere public.
- Turn on private security reports, which SECURITY.md tells people to use: in the GitHub repository's settings,
  open the security settings and enable *Private vulnerability reporting*. GitHub offers it for public
  repositories only, so do this right after making it public.
- Check the extension on the live ChatGPT, Claude and Gemini sites (`extension/adapters.js`).
