# memlayer

<!-- mcp-name: io.github.ganeshuppula02/memlayer -->

**One memory for all your AIs, kept on your computer.** Tell ChatGPT something, and Claude, Gemini, Cursor or Claude Code
can use it. memlayer saves your chats word for word, learns facts from them, and shows where each one came from.

![The Memory panel next to a message box, with three facts from earlier chats ready to insert](https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/docs/images/store-1-panel.png)

- **Works across apps.** ChatGPT, Claude and Gemini in the browser, and Claude Code, Codex, Claude Desktop, Cursor, Windsurf,
  VS Code or any other [MCP](https://modelcontextprotocol.io) app.
- **Yours.** One file on your computer, which you can encrypt. No account, no memlayer server, no tracking.
- **Knows what changed.** "I moved to Bangalore" replaces "I live in Pune" and keeps it as history.
- **Shows its reasons.** Every fact links to the message behind it. Undo, correct or delete it in one place.
- **Hard to trick.** Text from a web page can't become a fact about you, and doubtful facts wait for your yes.
- **English, Hindi and Hinglish.** Ask "when is my sister's wedding?" and it finds "meri behen ki shaadi february me hai".

memlayer is new. It is tested on Linux, and hasn't been tried on a real Mac or Windows computer yet, so please
[tell us](https://github.com/ganeshuppula02/memlayer/issues) what breaks.

## Install

macOS and Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/install.sh | sh
```

Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/install.ps1 | iex"
```

It finds your AI apps and browsers, asks before connecting each, and keeps a backup of every settings file it changes. It
needs no administrator rights and no Python: it installs [uv](https://docs.astral.sh/uv/) from astral.sh if you don't have
it. Read it first if you like: [install.sh](https://github.com/ganeshuppula02/memlayer/blob/main/install.sh), [install.ps1](https://github.com/ganeshuppula02/memlayer/blob/main/install.ps1). Run it again to update.

Then bring in your past chats and see what memlayer learned about you:

```bash
memlayer start
```

If something doesn't work, `memlayer doctor` says what and how to fix it. To disconnect everything: `memlayer uninstall`.

**In Claude Code**, you can start with the plugin instead, which offers to install the rest:

```text
/plugin install memlayer --marketplace ganeshuppula02/memlayer
```

memlayer isn't on PyPI yet. The package named `memlayer` there is a different project.

## How well it works

How much of the messages that hold the answer is in the top 5 results, on
[LongMemEval](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) questions, which others wrote:

| | Found in the top 5 |
|---|---|
| Search by meaning, with the ranking model (the default) | **89%** (48 questions) |
| Keyword search, with the ranking model | **82%** (422 questions) |

In our own tests, 0 of 120 planted texts (from web pages, tools and wrong AI guesses) became a fact about the user, and deleted messages left no trace in
500 checks. These measure finding, not whether an AI then answers well. How we tested, Hindi results and weak spots:
[results](https://github.com/ganeshuppula02/memlayer/blob/main/docs/RESULTS.md).

## What to know first

- memlayer needs facts to be drawn from your chats. An AI app you connect does it as you use it, or you can turn on an
  extractor that uses your own API key. Until then it still finds the messages themselves.
- Your AI apps see the memories they look up, under their own privacy rules.
- The browser extension isn't in the Chrome Web Store yet, so you load it by hand once; setup shows how. It is off until
  you agree to what it saves.
- It works by finding things you said. It can miss some, so check what matters.

## More

- [Guide](https://github.com/ganeshuppula02/memlayer/blob/main/docs/GUIDE.md): everything it does, all settings, sync, encryption, backups
- [Results](https://github.com/ganeshuppula02/memlayer/blob/main/docs/RESULTS.md) · [Security](https://github.com/ganeshuppula02/memlayer/blob/main/SECURITY.md) · [Privacy](https://github.com/ganeshuppula02/memlayer/blob/main/PRIVACY.md)
- [Contributing](https://github.com/ganeshuppula02/memlayer/blob/main/CONTRIBUTING.md): how to run the tests, and what comes next

Licensed under the [Apache License 2.0](https://github.com/ganeshuppula02/memlayer/blob/main/LICENSE). The Hindi and English word lists in
[memlayer/data](https://github.com/ganeshuppula02/memlayer/blob/main/memlayer/data/README.md) come from wordfreq and are under CC BY-SA 4.0. memlayer is an independent
project, not made or endorsed by OpenAI, Anthropic, Google or the makers of the other apps it works with.
