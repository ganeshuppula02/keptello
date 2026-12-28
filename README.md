# <img src="https://raw.githubusercontent.com/ganeshuppula02/keptello/main/docs/images/logo.svg" alt="" width="36"> Keptello

<!-- mcp-name: io.github.ganeshuppula02/keptello -->

**Tell it once, it's kept.** One memory for all your AIs, on your own computer. Tell ChatGPT something, and Claude, Gemini,
Cursor or Claude Code can use it. Keptello saves your chats word for word, learns facts from them, and shows where each one came from.

![The Memory panel next to a message box, with three facts from earlier chats ready to insert](https://raw.githubusercontent.com/ganeshuppula02/keptello/main/docs/images/store-3-panel.png)

- **Works across apps.** ChatGPT, Claude, Gemini and [other AI sites you add](https://github.com/ganeshuppula02/keptello/blob/main/docs/GUIDE.md#other-ai-sites) in the browser, and Claude Code, Codex, Claude Desktop, Cursor, Windsurf,
  VS Code or any other [MCP](https://modelcontextprotocol.io) app.
- **Yours.** One file on your computer, which you can encrypt. No account, no Keptello server, no tracking.
- **Knows what changed.** "I moved to Bangalore" replaces "I live in Pune" and keeps it as history.
- **Keeps a project together.** Put the chats of one piece of work in a [project](https://github.com/ganeshuppula02/keptello/blob/main/docs/GUIDE.md#projects),
  from any of your AIs. One click opens a new chat in another AI with what you decided and the latest version of the work.
- **Notices when your AIs are out of step.** An old chat still says Pune? It offers the correction. A new version of an answer lost a date or a
  link? It lists what went missing.
- **Shows its reasons.** Every fact links to the message behind it. Undo, correct or delete it in one place.
- **Hard to trick.** Text from a web page can't become a fact about you, and doubtful facts wait for your yes.
- **English, Hindi and Hinglish.** Ask "when is my sister's wedding?" and it finds "meri behen ki shaadi february me hai".

Keptello is new. It installs on Windows, Mac and Linux test machines, but few people have used it yet, so please
[tell us](https://github.com/ganeshuppula02/keptello/issues) what breaks.

## Install

### Just your browser

The extension works by itself in ChatGPT, Claude, Gemini and other AI sites you add, with nothing else to install. It isn't in the Chrome Web Store yet, so:

1. [Download it](https://ganeshuppula02.github.io/keptello/keptello-extension.zip) and extract the zip into a folder you will keep.
2. In Chrome, Edge or Brave, open `chrome://extensions` and turn on **Developer mode**.
3. Click **Load unpacked** and choose the `keptello-extension` folder. (If you install the program as well, load the folder its setup names
   instead: only that one is updated with the program.)

Your memory stays in that browser, on your computer. **Removing the extension deletes it**, so download a backup now and then from its
memory page. You can bring in your old chats there too, from the export file of ChatGPT, Claude or Gemini. It searches by words, not by meaning, and finds facts only in plain English sentences like "I live in Pune".

### Everywhere

The full program adds Claude Code, Cursor and other apps, search by meaning, Hindi, encryption, daily backups and sync. If you
started with the extension, your memory moves into it by itself.

macOS and Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.sh | sh
```

Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -c "(irm https://raw.githubusercontent.com/ganeshuppula02/keptello/main/install.ps1) -join [char]10 | iex"
```

It finds your AI apps and browsers, asks before connecting each, and keeps a backup of every settings file it changes. It
needs no administrator rights and no Python: it installs [uv](https://docs.astral.sh/uv/) from astral.sh if you don't have
it. Read it first if you like: [install.sh](https://github.com/ganeshuppula02/keptello/blob/main/install.sh), [install.ps1](https://github.com/ganeshuppula02/keptello/blob/main/install.ps1). Run it again to update.

Then bring in your past chats and see what Keptello learned about you:

```bash
keptello start
```

If something doesn't work, `keptello doctor` says what and how to fix it. To disconnect everything: `keptello uninstall`.

**In Claude Code**, you can start with the plugin instead, which offers to install the rest:

```text
/plugin install keptello --marketplace ganeshuppula02/keptello
```

Keptello isn't on PyPI yet, so please don't install it from there.

## How well it works

How much of the messages that hold the answer is in the top 5 results, on
[LongMemEval](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) questions, which others wrote:

| | Found in the top 5 |
|---|---|
| Search by meaning, with the ranking model (the default) | **89%** (48 questions) |
| Keyword search, with the ranking model | **82%** (422 questions) |

In our own tests, 0 of 120 planted texts (from web pages, tools and wrong AI guesses) became a fact about the user, and deleted messages left no trace in
500 checks. These measure finding, not whether an AI then answers well. How we tested, Hindi results and weak spots:
[results](https://github.com/ganeshuppula02/keptello/blob/main/docs/RESULTS.md).

## What to know first

- Keptello needs facts to be drawn from your chats. An AI app you connect does it as you use it, or you can turn on an
  extractor that uses your own API key. Until then it still finds the messages themselves.
- Your AI apps see the memories they look up, under their own privacy rules.
- The browser extension isn't in the Chrome Web Store yet, so you load it by hand once. It is off until
  you agree to what it saves.
- It works by finding things you said. It can miss some, so check what matters.

## More

- [Guide](https://github.com/ganeshuppula02/keptello/blob/main/docs/GUIDE.md): everything it does, all settings, sync, encryption, backups
- [Results](https://github.com/ganeshuppula02/keptello/blob/main/docs/RESULTS.md) · [Security](https://github.com/ganeshuppula02/keptello/blob/main/SECURITY.md) · [Privacy](https://github.com/ganeshuppula02/keptello/blob/main/PRIVACY.md)
- [Contributing](https://github.com/ganeshuppula02/keptello/blob/main/CONTRIBUTING.md): how to run the tests, and what comes next

Licensed under the [Apache License 2.0](https://github.com/ganeshuppula02/keptello/blob/main/LICENSE). The Hindi and English word lists in
[keptello/data](https://github.com/ganeshuppula02/keptello/blob/main/keptello/data/README.md) come from wordfreq and are under CC BY-SA 4.0. Keptello is an independent
project, not made or endorsed by OpenAI, Anthropic, Google or the makers of the other apps it works with.
