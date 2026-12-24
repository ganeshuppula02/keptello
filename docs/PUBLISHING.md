# Publishing memlayer

## First launch, in this order

Each step needs the one before it.

1. **Make the repository public:** *Settings → General → Danger Zone → Change visibility*. The install command, the plugin and
   the website's links start working. GitHub Actions are free for public repositories, and the tests then also run on macOS
   and Windows on each push.
2. **Turn on private security reports:** *Settings → Advanced Security → Private vulnerability reporting → Enable*. SECURITY.md
   sends people there.
3. **Turn on the website:** *Settings → Pages → Deploy from a branch → `main`, folder `/docs`*. It appears at
   `https://ganeshuppula02.github.io/memlayer/`. Put that address in the repository's *About* box.
4. **Run the tests:** *Actions → CI → Run workflow*. Wait until macOS and Windows are green.
5. **Install it on a real Mac and a real Windows computer** with the public command, and try ChatGPT, Claude and Gemini with the
   extension. The automatic tests use stand-in pages, not the live sites (`extension/adapters.js`).
6. **Claim the package name** on PyPI (section 2) before you tell many people: until then, someone else could take it.
7. **Submit the extension** to the Chrome Web Store (section 3).
8. **Let about ten people install it** while you watch or they tell you where they got stuck. Fix that first.
9. Then announce it, and list it in the MCP Registry and the plugin directory (sections 4 and 5).

## 1. Choose the package name

"memlayer" is taken on PyPI by an unrelated project. The package is currently named `memlayer-mcp`
(`name` in `pyproject.toml`); the command stays `memlayer`. If you pick another name, change it there and in
`memlayer/installer.py` and `memlayer/doctor.py` (search for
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

1. Register at the [developer dashboard](https://chrome.google.com/webstore/devconsole): a one-time $5 fee, 2-step verification
   on the Google account, and a choice between *trader* and *non-trader* (traders' name and address are shown).
2. Build the zip:

   ```bash
   python3 scripts/package_extension.py
   ```

3. Upload `dist/memlayer-extension-<version>.zip` as a new item, **and don't submit it yet**. The store gives it an ID, shown
   in the dashboard's address and on the item's page (32 letters).
4. Put that ID in `STORE_EXTENSION_ID` in `memlayer/browser.py` and push to `main`. **Do this before you submit.** The browser
   lets only listed extensions talk to memlayer, so without it the store's reviewer sees an extension that can't connect.
5. Fill in the tabs from [STORE_LISTING.md](STORE_LISTING.md), and submit. The repository must be public by then: the privacy
   policy, the source and the reviewer's install command are all there.
6. Once it is approved, link to it from README.md, `docs/index.html` and the setup messages in `memlayer/installer.py`.

Chrome's rules since August 2026 ask every extension to show what it collects and get a clear yes first. That is
`extension/welcome.html`. If the extension ever collects something new, change that page and ask again.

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
