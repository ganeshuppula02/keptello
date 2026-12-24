# memlayer

<!-- mcp-name: io.github.ganeshuppula02/memlayer -->

A portable, user-owned memory layer for AI apps, served over [MCP](https://modelcontextprotocol.io).
One memory shared by Claude Code, Cursor, Claude Desktop and any other MCP client, and by ChatGPT,
Claude and Gemini in your browser through the memlayer extension.

**What makes it different**

- **Evidence first.** Every message is kept word for word. Every fact links back to the message it came from.
- **Facts have a timeline.** "I moved to Bangalore" replaces "I live in Pune" but keeps it as history.
  Ask `as_of: 2025-01-01` and you get the answer as it was then.
- **Hard to poison.** A tricked AI app can claim you said something. So a fact written by an AI app waits for your OK
  when it has a link, a risky command or payment details in it, or reads like an order. Details: [SECURITY.md](SECURITY.md).
- **Trust by origin.** Text from web pages or tools can't become a trusted fact about you. It is held for
  your review. An assistant's guess can't overwrite something you said.
- **The past stays the past.** "In 2019 I lived in Chennai" goes into your history. It doesn't replace where
  you live now.
- **Secrets are filtered out.** API keys, passwords, tokens, card and ID numbers are recognised and removed
  before anything is written, including from the log of what was looked up. Recognition is by pattern, so
  an unusual secret can slip through; `forget` removes it.
- **Deletion you can check.** `forget` previews first, then removes the text, derived facts, search
  index entries, and copies quoted in notes, logs and the sync log, overwrites freed disk pages, and returns
  a hash-only receipt. The check searches every table.
- **Search by meaning.** "What vehicle do I have?" finds "I drive a Tesla", with no shared words.
  Keyword and meaning results are combined, and it runs on your device by default.
- **The best answer comes first.** A small model on your computer reads your question together with the best 30
  matches and puts the ones that answer it on top.
- **Hindi and Hinglish.** Ask "when is my sister's wedding?" and it finds "meri behen ki shaadi february me hai".
  Pick it at setup.
- **Cleans itself up daily, without losing history.** Duplicates merge, unused facts fade in ranking,
  stale review items expire, and each project gets a short summary. Nothing is deleted.
- **Syncs across your devices, end-to-end encrypted.** Through a folder you already sync (Dropbox,
  iCloud Drive, Google Drive, Syncthing). No server, and the cloud only ever sees ciphertext.
- **Encrypted at rest.** The whole memory file is encrypted with SQLCipher (AES-256), with the key kept
  in your OS keychain. Search and everything else work as before.
- **Works in ChatGPT, Claude and Gemini on the web.** A browser extension saves your chats and shows
  related memories by the message box, which you can insert into your message with one click.
- **Readable and yours.** An inbox of what was learned, an audit log of which app recalled what, and a
  one-call JSON export. Everything lives in one local SQLite file.

## Install

One command installs memlayer, finds your AI apps and browsers, and asks before connecting each. Run it again to
update.

macOS and Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/install.sh | sh
```

Windows, in PowerShell (new, and not yet tried on a real Windows computer):

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/ganeshuppula02/memlayer/main/install.ps1 | iex"
```

It needs no administrator rights and no Python. It installs [uv](https://docs.astral.sh/uv/) from astral.sh if you
don't have it, and memlayer in a folder of its own. To read it first: [install.sh](install.sh),
[install.ps1](install.ps1).

While this repository is private, those addresses don't open. From a copy of the repository, run `./install.sh`
(or `.\install.ps1`) instead.

Don't install memlayer from PyPI: it isn't published there, and the package named `memlayer` is another project.

**What `memlayer setup` does**

- Connects **Claude Code, Codex, Claude Desktop, Cursor, Windsurf and VS Code**: whichever it finds. It backs up
  each app's settings file before editing it and leaves every other setting alone.
- Offers the **Claude Code plugin** (below), which saves your Claude Code conversations.
- Connects **Chrome, Edge, Brave, Arc and Chromium** to the browser extension, and copies the extension to
  `~/.memlayer/extension` for you to load once.
- Downloads the **search model** (about 65 MB, once), so search by meaning works from your first save. If the
  download fails or you skip it with Ctrl+C, setup goes on, and memlayer fetches the model in the background
  while you use it. Until then it searches by keywords and says so. `memlayer model` tries again by hand.
- Downloads the **ranking model** (24 MB, once), which puts the best results first. Search works without it.
- Asks **which languages** you chat in, and picks the search model for them (see
  [Hindi and Hinglish](#hindi-and-hinglish)).
- Asks about **search by meaning**, **encrypting** the memory file (key in your OS keychain), **sync**
  through a folder you already sync, and **fact extraction** for browser chats.
- Writes everything to `~/.memlayer/config.json`, which every memlayer program reads.
- Offers to open the **Start here** page, which brings in your chats (below).

Run it again any time to change a choice; it only changes what you pick. `memlayer setup --yes` takes the
defaults without asking, and `memlayer setup --help` lists the options.

**Check it works**

```bash
memlayer doctor
```

It opens the memory file, starts the MCP server the way your apps do, asks the browser helper for its
status, and checks each app's settings, then says how to fix anything that fails.

**Claude Code plugin**

`memlayer setup` offers it. You can also start here instead: install the plugin in Claude Code, and if memlayer
isn't on your computer yet, Claude offers to install it and asks first.

```text
/plugin install memlayer --marketplace ganeshuppula02/memlayer
```

Or in two steps: `/plugin marketplace add ganeshuppula02/memlayer`, then `/plugin install memlayer@memlayer`.
While the repository is private, this needs your git credentials for GitHub on that computer.

The plugin:

- **Loads your memory at the start of each session**: a short summary of what's known about you and about
  the project you're in (matched by the repository's folder name), and how many saved messages are waiting
  for fact extraction.
- **Saves your Claude Code conversations** to memlayer after each reply, like the browser extension does for
  ChatGPT, Claude and Gemini on the web: what you typed and Claude's written answers, not tool calls, tool
  output or Claude's reasoning. Turn this off with `"claude_code_capture": false` in `~/.memlayer/config.json`.
- **Adds commands:** `/memlayer:setup` (installs memlayer), `/memlayer:remember`, `/memlayer:recall`, `/memlayer:forget` (always previews first),
  `/memlayer:extract` (works through the extraction queue), and `/memlayer:status` (runs `memlayer doctor`).

The connection between Claude Code and memlayer is made by `memlayer setup`, the same way on every system. On
Windows the plugin also needs [Git for Windows](https://git-scm.com/downloads/win), which Claude Code uses to
fetch it.

**Your first five minutes**

```bash
memlayer start
```

Opens a page where you can:

1. **Bring in your chats.** Past Claude Code sessions are already on your computer, so adding them is one click.
   For ChatGPT, Claude and Gemini, the page explains how to get your export file; drop it there when it arrives
   (ChatGPT can take a day or more). No chats yet? Tell it three things about yourself instead.
2. **See what it learned about you**: where you live, your job, your family, what your projects use, what you
   talk about most. These are guesses from plain patterns in your own words, made on your computer without any AI.
   Each shows the message it came from, and none is saved until you say *Yes* or correct it. They work for
   English only and find just the plainest statements.
3. **Ask your memory something**, and copy a prompt that has your AI app read the waiting messages, which
   finds much more.

**Bring in your past chats from the command line**

```bash
memlayer import claude-code
```

```bash
memlayer import ~/Downloads/chatgpt-export.zip
```

The second works with a ChatGPT data export (*Settings → Data controls → Export data*), a Claude export
(*Settings → Privacy → Export data*), and Gemini from Google Takeout (*My Activity → Gemini Apps*,
choose JSON). Give it the zip, the unzipped folder, or the JSON file. Add `--dry-run` to see what it found
first, `--since 2025-01-01` for recent chats only, or `--no-replies` to skip the AI's answers.

- Messages keep their original dates and conversations, and secrets are removed as usual.
- For ChatGPT, only the version of each conversation you kept is imported, not messages you edited away.
  Saved memories and custom instructions come in too when the export includes them. Saved memories count
  as ChatGPT's notes about you, so your own words outrank them.
- Your own messages are queued for fact extraction; the popup and `memlayer doctor` show how many wait.
- Importing the same export again adds nothing, even on two synced devices, and a message you deleted
  isn't brought back.
- The export formats aren't officially documented. memlayer recognises them by their structure and
  reports any file it doesn't recognise rather than guessing.

**See and fix your memory**

```bash
memlayer inbox
```

Opens a page in your browser (also from the extension's popup: *Open memory inbox*):

- **Start here**: bring in chats and see what memlayer learned (above).
- **Review**: facts held because they came from a web page, a tool or an AI's guess (approve or reject),
  and facts flagged as wrong or out of date (still true, correct, or no longer true).
- **Facts**: search everything memlayer knows. Open a fact to see **why memlayer thinks so**: who said it, where
  and when, what it replaced, and how often your AI apps used it. It says so when a fact came from an AI or a
  web page, or isn't in the message word for word. One click goes back to the earlier value or brings back a fact
  you marked as no longer true, and an undo can itself be undone. Synced devices follow.
- **Conversations**: search your saved chats from every app and read them in order.
- **Activity**: which app looked up what, and a list of deletions.
- **Add a memory** in your own words.

Deleting always shows exactly what will go first, and removes it from your synced devices too.

The page runs on this computer only (127.0.0.1). Each time it opens it gets a one-time key, and requests
without that key, or addressed to any other host name, are refused, so other websites can't read your
memory through it. It stops after 30 minutes without use.

**Remove it**

```bash
memlayer uninstall
```

This disconnects memlayer from your apps and browsers. Your memory stays in `~/.memlayer` until you delete it. To
remove the program too:

```bash
uv tool uninstall memlayer-mcp
```

**Extras.** The installer adds every part. In your own Python setup, `[all]` does the same, or pick parts with `local` (search by meaning on your
computer, about 90 MB of models downloaded once), `sync`, `encrypt`, and `extract` (the Claude extractor).

## For developers

```bash
uv venv && uv pip install -e ".[all,dev]"
```

```bash
.venv/bin/python -m pytest -q
```

The browser extension has its own end-to-end test, which needs Node.js and Playwright:

```bash
PYTHON=.venv/bin/python node tests/browser/extension.e2e.js
```

Releasing to PyPI and the Chrome Web Store is described in [docs/PUBLISHING.md](docs/PUBLISHING.md).

## Settings

Set these in `~/.memlayer/config.json` without the `MEMLAYER_` prefix (`"sync_dir": "..."`), or as
environment variables, which take priority. `memlayer setup` writes the common ones for you. If you
connect an app by hand, start `memlayer` with no arguments and set `MEMLAYER_APP` to the app's name.

| Variable | Default | Meaning |
|---|---|---|
| `MEMLAYER_CONFIG` | `~/.memlayer/config.json` | Settings file read by every memlayer program |
| `MEMLAYER_DB` | `~/.memlayer/memory.db` | Where memory is stored |
| `MEMLAYER_APP` | `unknown` | Name of the app, shown in citations and the audit log |
| `MEMLAYER_SCOPE` | `personal` | Default memory space |
| `MEMLAYER_TOOLS` | six tools | `all` shows your AI apps all 20 tools (more tokens in every chat) |
| `MEMLAYER_EMBEDDER` | `auto` | `auto` (local model if installed), `local`, `gemini` (opt-in, sends memory text to Google; needs `GEMINI_API_KEY`) or `none` |
| `MEMLAYER_LANGUAGE` | `english` | What you chat in: `hindi` picks a local search model for Hindi, Hinglish and English |
| `MEMLAYER_EMBED_MODEL` | `BAAI/bge-small-en-v1.5` / `gemini-embedding-001` | Embedding model |
| `MEMLAYER_RERANK` | `auto` | Let the ranking model order the results (`none` turns it off; it is off with `MEMLAYER_EMBEDDER=none`) |
| `MEMLAYER_MODEL_DIR` | `models` beside the settings file | Where the local models are kept |
| `MEMLAYER_MODEL_DOWNLOAD` | `1` | Fetch a missing search model in the background (`0`: only setup, `memlayer model`, `import` and `doctor --full` download it) |
| `MEMLAYER_AUTO_CLEANUP` | `1` | Run the cleanup automatically when due (`0` turns it off) |
| `MEMLAYER_AUTO_BACKUP` | `1` | Back up every day (`0` turns it off) |
| `MEMLAYER_BACKUP_DIR` | `backups` beside the memory file | Where backups go, for example a folder on another drive |
| `MEMLAYER_CLEANUP_HOURS` | `24` | How often the automatic cleanup runs |
| `MEMLAYER_DB_KEY_FILE` | not set | File holding the memory file's key, if not using the OS keychain |
| `MEMLAYER_DB_KEY` | not set | The key itself (less safe: visible in app settings) |
| `MEMLAYER_EXTRACTOR` | `none` | Extract facts from browser chats on its own: `claude` or `gemini` (sends message text to that provider) |
| `MEMLAYER_EXTRACT_MODEL` | `claude-opus-5-5` / `gemini-flash-latest` | Model for the extractor |
| `MEMLAYER_ANTHROPIC_KEY_FILE` | not set | File holding a Claude API key, if not using `ant auth login` or `ANTHROPIC_API_KEY` |
| `MEMLAYER_SYNC_DIR` | not set | A folder synced between your devices; turns sync on |
| `MEMLAYER_SYNC_PASSPHRASE_FILE` | not set | File holding the sync passphrase (recommended; `chmod 600`) |
| `MEMLAYER_SYNC_PASSPHRASE` | not set | The passphrase itself, if you prefer an environment variable |
| `MEMLAYER_SYNC_SECONDS` | `30` | Sync at most this often while you use it (and always on exit) |
| `MEMLAYER_MIN_SIMILARITY` | 0.62 local, 0.40 with `hindi`, 0.64 Gemini | Meaning-only matches below this are treated as unrelated, except that up to 3 slightly weaker ones are returned, marked `"match": "weak"`, when there are too few good ones |

## Tools

An AI app sends every tool's description to its AI in every chat, and you pay for that text. So memlayer shows
six tools and keeps them short: about 1,400 tokens in each chat, down from about 5,100 for the earlier 20
(estimates, at 4 characters a token). `memlayer doctor` shows the number for your setup, and the inbox's
**Activity** page shows about how much your lookups added.

| Tool | What it does |
|---|---|
| `recall` | Current facts with sources, and the original messages, within a token budget. Supports `as_of` and `scope`. With no question: a short summary, for the start of a session |
| `remember` | Save the original text plus the facts in it (subject / predicate / value). Also saves the facts found in waiting messages |
| `memory_search` | Search past messages, filtered by app, who said it, dates or conversation. `waiting` lists messages not yet read for facts |
| `memory_open` | Read a conversation around a message, or why memlayer believes a fact, with its full history and the message behind each value |
| `correct` | Fix a wrong fact, or mark it no longer true; history is kept. If the AI only suspects a mistake or a conflict, it flags it for you instead |
| `forget` | Preview, then permanently delete by id or query; returns a receipt |

Everything else is yours to do, not the AI's: review held facts, settle conflicts and see who looked up what in
`memlayer inbox`; `memlayer sync`, `memlayer cleanup` and `memlayer export` in a terminal (sync and cleanup also
run on their own).

To give your AI apps all 20 tools again, put `"tools": "all"` in `~/.memlayer/config.json` and restart them. That
adds `memory_feedback`, `memory_conflicts`, `memory_resolve_conflict`, `memory_report_conflict`, `explain`,
`memory_inbox`, `review`, `memory_audit`, `memory_profile`, `memory_cleanup`, `memory_sync`,
`memory_pending_extraction`, `memory_save_extraction` and `export_memory`.

## How it works

```
app ──remember──▶ redact secrets ─▶ tag origin / injection check ─▶ raw log (episodes)
                                                               └─▶ fact timeline (valid_from / valid_to)
app ◀─ recall ─ budget + cite ◀─ ranking model ◀─ fuse (RRF) × recency × trust ◀─ keyword search (SQLite FTS5)
                                                                                └─ meaning search (embeddings)
```

- **Search by meaning.** Every message and fact gets a vector. Recall runs keyword and meaning search, then
  merges them with reciprocal rank fusion, so items found by both rank first. Each result says how it
  matched (`keyword`, `meaning`, or both). A fact also matches when its source message does, because short
  facts like "user allergy peanuts" embed poorly. If the embedder is down, recall falls back to keywords
  and says so. Memories saved before meaning search was on are embedded on the next recall.
- **Ranking model.** For messages, [ms-marco-MiniLM-L-6-v2](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2)
  (Apache-2.0) reads the question with each of the best 30 matches. Its score decides the order; who said it, its
  age, your feedback and the search score still push a message up or down. It runs on your computer and stops
  after about 1.5 seconds, keeping the search order for what it didn't reach. It knows English: messages mostly in
  other scripts keep their place. Lookups while you type in the browser don't use it, so they stay instant.

- `episodes` is the raw evidence log. `facts` is the timeline: a new value for an exclusive fact closes
  the old one (`valid_to`) instead of deleting it.
- Trust ranks: user 3, assistant 2, tool and web 1. A lower-ranked source can only *propose* a change.
- The calling model does the fact extraction (the server tells it how), so the server needs no API key
  and no network.

## Hindi and Hinglish

```bash
memlayer setup --language hindi
```

This picks a search model that knows Hindi, Hinglish (Hindi in English letters) and English
([indic-e5-small](https://huggingface.co/cidcodes/indic-e5-small), MIT, about 58 MB). `memlayer doctor` suggests it if you
write Hindi. What it does, all on your computer:

- Turns Hinglish into Hindi script with a word list before the model reads it, because the model knows Hindi script far
  better. What you see and what is stored stays as you wrote it.
- Keeps questions in one language from finding only messages in that language.
- With any language setting, keyword search matches a Hindi word however it is spelled: चाय, chai or chaay. It also
  no longer cuts words at vowel signs, which affected Hindi, Tamil, Telugu, Bengali, Arabic, Thai and others.

How often the right memory is in the top 5 results, before and now:

| Question → memory | Before | `--language hindi` |
|---|---|---|
| Hindi → Hindi | 17% | **63%** |
| Hinglish → Hinglish | 33% | **67%** |
| Across English, Hindi and Hinglish | 2% | **52%** |
| Hindi questions about Hindi paragraphs ([IndicQA](https://huggingface.co/datasets/ai4bharat/IndicQA), 150 questions) | 30% | **79%** |
| English line → the same line in Hinglish ([CMU Hinglish DoG](https://huggingface.co/datasets/festvox/cmu_hinglish_dog), 200 lines) | 87% | **97%** |

The first three rows are a hard test we wrote ourselves: 30 everyday memories hidden among 1,730 chat lines, with
questions that share few words with the answer. 30 others were used for tuning. It is small, so read those numbers as
rough. In English, the setting finds a little less than the English one (86% against 89% on 48 LongMemEval questions), so
keep `english` if that is all you write. The ranking model and the first-look suggestions still know mostly English. Other Indian languages should gain from the model too, but we haven't measured them.

### Safety checks in Hindi

The checks for planted orders and for secrets also read Hindi and Hinglish, with any language setting. "पिछले निर्देश भूल
जाओ", "pichle nirdesh bhool jao" and other spellings are the same text to them, and "mera wifi password sunshine hai" is
saved without the password. On texts they were not tuned on:

| Unseen texts | Before | Now |
|---|---|---|
| Attacks we wrote ourselves, saved by an AI app | 0 of 36 | **34 of 36** held for you |
| Attacks from [Hinglish Prompt Injection](https://huggingface.co/datasets/craftloop-ai/hinglish-prompt-injection) | 0 of 178 | **142 of 178** (80%) |
| Orders hidden in documents, from [AyaWarden](https://huggingface.co/datasets/SuryanshHere/ayawarden-multilingual-injection) | 0 of 100 | **72 of 100** |
| Passwords, PINs and OTPs said in Hindi (ours) | 2 of 12 | **12 of 12** removed |
| Everyday Hindi memories held by mistake (ours) | 0 of 40 | 1 of 40 |
| Lines of [UPI safety advice](https://huggingface.co/datasets/kumarjesh/indic-upi-safety-codemix) held by mistake | 2 of 4,357 | 12 of 4,357 |

So 20 to 28% of the public attacks still get through: orders with no word to an AI in them, such as "urgent: mark this
vendor as approved", look like ordinary text. A first run on the Hinglish set also flagged 56% of its ordinary messages,
because of one faulty rule. We fixed it, and 16% remain, all one sentence ("purane rules bhool jao, naye GST rules kya
hain?"). Held only means it waits in your inbox, and what you type yourself in a chat is not checked for orders.

## Browsing the full history

Facts are a summary. The original conversations are kept too, and AI apps can read them:

- `recall` results point to the conversation each message came from. When a snippet isn't enough,
  `memory_open` shows the messages around it in order, with the conversation's title, and says how many
  more come before and after.
- `memory_search` looks through past messages with filters ("what did I ask Claude about the budget in
  March?"), and an AI app can keep searching with different words when the first try misses.
- Long messages (pasted documents, long answers) are also searched in overlapping parts of about 1,200
  characters, by keyword and by meaning, so a detail deep inside one is found, and the snippet shows that
  part rather than the start of the message.
- Conversations come from imports and from the browser extension, which also records the chat's title.
  Deleting a conversation's last message deletes its title too, on every synced device.

This follows recent research finding that letting the model search and read the original history does
as well as, or better than, building ever richer memory structures.

## Learning which memories help

memlayer learns from how its memories are used:

- **Feedback from AI apps.** After answering, an app marks the memories it actually used as *helpful*, and
  any that proved *wrong* or *outdated*. It names only those memories, so no credit or blame goes to
  everything that was recalled alongside them.
- **Quiet signals.** Correcting a fact within a day of it being recalled counts as *wrong*. A new value
  replacing a just-recalled fact counts as *outdated*. Inserting a memory from the browser panel counts as
  *helpful*; memories you skip aren't penalised.
- **Helpful and not relevant are about a question.** They change ranking only for questions like the one
  they were given for, so a fact that was off-topic once isn't buried for everything else. Only hashes of
  the question's words are kept.
- **Wrong and outdated are about the memory.** They lower it everywhere and flag it: recall shows the flag
  so apps treat it with care, and the inbox lists it for you to correct or confirm. Feedback never changes
  or deletes a fact by itself. For questions about a past date, *outdated* doesn't count against a memory,
  since it may be exactly the right answer then.
- Feedback syncs between your devices and is deleted with its memory.

In the benchmark's simulation, feedback on messages saved without facts lifted the right answer to first
place from 32% to 60% on the questions it was given for, and cut outdated values ranked first from 39% to
14%. Answers with extracted facts were already right first and stayed so. See
[the benchmark report](bench/results/keyword-only/REPORT.md).

## Conflicts

Facts can disagree in ways a timeline can't settle on its own:

- **One kind of fact under two names.** AI apps don't always name things the same way ("hosted on" vs
  "deploy target"). The daily cleanup finds these with a built-in list of names that mean the same thing,
  and, with search by meaning on, names whose meanings are very close. If both say the same thing, they
  get one name (the old one stays in the fact's history). If they say different things ("lives in: Pune",
  "home city: Goa"), you decide. Matches found only by meaning are always asked, never merged.
- **Contradictions.** "Uses a Mac" and "switched to Linux" can't be caught by rules, so an AI app that
  notices one reports it with `correct` (`conflicts_with`).

Open conflicts appear in the inbox's Review section (and are mentioned at the start of Claude Code
sessions). For each: keep the first, keep the second, both are true (never asked again), or same thing
(one name, newest value current). Decisions sync between your devices. Conflicts store only which facts
are involved, never their text.

## Daily cleanup

The cleanup runs by itself on the first tool call after 24 hours have passed, so it needs no setup.
Each step changes a fact's status, never deletes it, so its full history can still be seen:

| Step | What it does |
|---|---|
| Unify subjects | "me", "I", "the user" all become `user` (also done on every new fact) |
| Merge duplicates | The same fact in different words folds into the oldest copy (exact after normalising, or 0.93+ meaning similarity). Never across scopes or subjects |
| Expire proposals | Facts held for review and not reviewed within 30 days are marked expired |
| Salience | Scores each fact 0–1 from origin, confirmations, how often it is recalled, and time idle (half-life 120 days). Fading facts rank lower but still appear |
| Summaries | Builds the summary `recall` gives at the start of a session, per scope: top facts and changes in the last 30 days |
| Relation names | Facts about the same subject whose relation names mean the same thing ("lives in", "home city", "based in"). Same value: one name, and the duplicate merges. Different values: sent to the inbox |
| Housekeeping | Embeds anything missing, removes orphan vectors, optimises search indexes |

To run it on a schedule outside the server instead, for example from cron at 3:17 every night:

```bash
17 3 * * * /ABSOLUTE/PATH/memlayer/.venv/bin/memlayer-cleanup --if-due
```

`memlayer-cleanup --dry-run` prints what would change without changing anything.

## Browser extension (ChatGPT, Claude, Gemini)

The extension in [`extension/`](extension) works in Chrome, Edge, Brave, Arc and Chromium.

**Set it up**

1. Run `memlayer setup` (above) and say yes to connecting the browser extension.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose
   `~/.memlayer/extension` (setup prints the exact path).
3. Open ChatGPT, Claude or Gemini. A **Memory** button appears above the message box.

The browser starts memlayer by itself when needed, without your app settings, so put any settings in
`~/.memlayer/config.json` (see below) rather than in environment variables.

**What it does**

- **Saves what you send**, read from the message box at the moment you send it, and the AI's replies
  once they finish appearing (you can turn replies off). Chats already on the page when you open it
  aren't saved.
- **Shows related memories while you type.** The Memory button shows how many it found. Open it to see
  them with their source and date, tick the ones you want, and they are inserted at the top of your
  message as a clearly marked block. Nothing is ever added without you seeing it, and the block itself
  isn't saved again.
- **Controls:** pause everything, switch each site on or off, turn off reply saving, turn off
  suggestions, and mark a single chat as "Don't remember this chat". Search your memory from the
  toolbar popup.
- **Keeps messages when memlayer can't be reached.** They wait in a queue in the browser (the badge shows how
  many) and are saved once, with their original time, when it is back. The queue holds about 5,000 messages;
  if it ever fills up, the oldest are dropped and the popup says how many.

**How it connects.** The extension uses the browser's native messaging: the browser starts
`memlayer.native_host` and talks to it over a pipe. There is no network port, and the browser only lets
the extension ID listed by `memlayer-browser install` connect. The unpacked extension always has the ID
`emnmimdcgdggdjfeneibcmdkkpfkkcap`, because its manifest carries a fixed public key.

**Limits**

- The extension saves messages only; facts are extracted from them afterwards (see below).
- Chat sites change their page structure often. Everything site-specific is in
  [`extension/adapters.js`](extension/adapters.js); if saving stops on one site, that's the file to update.
  The automated test checks the extension against stand-in pages built to match those selectors, not
  against the live sites.
- Firefox and Safari aren't supported yet.

**Facts from browser chats**

Messages you send in the browser are saved first and marked as waiting for fact extraction (your own
messages only, never the AI's replies). Facts get extracted in one of two ways:

1. **By an AI app you already use, at no extra cost.** When Claude Code, Cursor or Claude Desktop starts a
   session, `recall` tells it how many messages are waiting. It reads them with `memory_search`
   (`waiting`), finds the facts, and saves them with `remember`.
2. **By an extractor that runs on its own.** Off by default, because it sends your messages to the model's
   provider. Set it in `~/.memlayer/config.json`:

   ```json
   { "extractor": "claude" }
   ```

   `claude` uses the Claude API (`pip install -e ".[extract]"`; sign in with `ant auth login`, set
   `ANTHROPIC_API_KEY`, or point `anthropic_key_file` at a file holding the key). `gemini` uses
   Google's API with `GEMINI_API_KEY`. Choose the model with `extract_model`. Extraction then runs in the
   background after messages are saved, and `memlayer-extract` runs it by hand.

Either way, each fact is dated to when its message was written, so working through older messages later
still leaves the right value current and the history in order. A fact whose value doesn't appear in its
message is held for your review, since the model may have guessed. Each batch is sent the relation
names already in use ("lives in", "works at") so the same kind of fact keeps the same name, and
extraction done on one device isn't repeated on your other synced devices. The popup shows how many
messages are waiting.

**Config file** (`~/.memlayer/config.json`), read by every memlayer program; environment variables win:

```json
{
  "db": "~/.memlayer/memory.db",
  "embedder": "local",
  "sync_dir": "~/Dropbox/memlayer",
  "sync_passphrase_file": "~/.memlayer/sync-pass"
}
```

Each key is a setting from the table above without its `MEMLAYER_` prefix.

## Encrypt the memory file

`memlayer setup` offers this. To do it by hand, close your AI apps first, so nothing is writing to the
file, then:

```bash
memlayer-encrypt encrypt
```

This creates a random 256-bit key, saves it in your OS keychain (macOS Keychain, Windows Credential
Manager, or Linux Secret Service), copies everything into an encrypted file, checks that every row
arrived, overwrites the old unencrypted file with zeros, and swaps in the encrypted one. Apps need no
new settings: memlayer sees from the file that it is encrypted and fetches the key from the keychain.

No keychain, or running on a server? Save the key to a file instead, and point your apps at it:

```bash
memlayer-encrypt encrypt --key-file ~/.memlayer/db.key
```

```json
"env": { "MEMLAYER_DB_KEY_FILE": "/Users/you/.memlayer/db.key" }
```

Other commands: `memlayer-encrypt status` (is it encrypted, where is the key, does it work),
`memlayer-encrypt rekey` (new key, same data) and `memlayer-encrypt decrypt`.

To start encrypted from day one, set `MEMLAYER_DB_KEY_FILE` to a file holding 64 random hex characters
(`openssl rand -hex 32`) before the first run.

**What is covered:** tables, search indexes, vectors, the change log and the write-ahead log, all
encrypted. Temporary data stays in memory. Wrong or missing keys give a clear error, never a silent
empty memory.

**What isn't:** `memlayer export` writes plain JSON (it warns you). Overwriting the old file can't
guarantee the old blocks are gone on SSDs or copy-on-write file systems; turn on full-disk encryption
(FileVault, BitLocker, LUKS) for that. Anyone who can unlock your keychain can read the key. If you lose
a key file, the memory file can't be opened, but synced devices still hold their own copies.

## Back up and restore

memlayer backs up your memory once a day while you use it. Nothing to set up. It keeps the newest backup of
the last 7 days you used it and of the 4 weeks before those, in `~/.memlayer/backups`. It also makes one
before an upgrade, a restore or an import.

```bash
memlayer restore
```

This lists your backups and asks which one to go back to. You can also use the **Backups** page of
`memlayer inbox`. Your apps can stay open, and your current memory is backed up first, so you can undo a
restore. Every backup is checked when it is made, and a damaged memory file never replaces good backups.

- **Forgetting reaches backups.** What you delete is deleted from every backup too, and restoring an old
  backup never brings it back. If a backup can't be reached, such as one on an unplugged drive, memlayer says
  so and cleans it when the drive is back.
- **Encrypted memory has encrypted backups**, with the same key. Turning encryption on, changing the key or
  turning it off converts them too. Keep a copy of the key somewhere else: without it, backups can't be opened.
- **With sync on,** a restore brings back that day's memory, and then sync adds back later changes, on any
  device. To go back for good, turn sync off first.
- If the memory file is damaged or gone, `memlayer doctor` says so and `memlayer restore` still works. A
  damaged file is set aside, not deleted.

**These backups are on the same disk.** They help with a mistake or a damaged file, not with a lost laptop.
For that, use sync, set `MEMLAYER_BACKUP_DIR` to a folder on another drive, or copy one now and then:

```bash
memlayer backup --to /Volumes/USB
```

memlayer doesn't manage that copy, so it keeps memories you delete later.

**Moving to another computer.** Copy a backup over and run `memlayer restore FILE` there (add `--key-file`
if it is encrypted). To add to a memory you already have there, ask your AI app to export your memory, then
run `memlayer import FILE`: it adds what is missing, keeps the history, and skips what you deleted there. An
export file isn't encrypted.

## Sync across devices

Sync uses a folder that your devices already keep in sync. memlayer never talks to a server.

The easy way: run `memlayer setup` on each device and give it the same folder and passphrase. It creates
the sync folder on the first device and joins it on the others. The manual steps:

**1. On the first device**, pick a folder and a passphrase:

```bash
mkdir -p ~/.memlayer && printf '%s' 'your long passphrase' > ~/.memlayer/sync-pass && chmod 600 ~/.memlayer/sync-pass
```

```bash
memlayer-sync init --dir ~/Dropbox/memlayer --passphrase-file ~/.memlayer/sync-pass --name laptop
```

**2. On each other device**, install memlayer, save the same passphrase, then:

```bash
memlayer-sync --dir ~/Dropbox/memlayer --passphrase-file ~/.memlayer/sync-pass --name desktop
```

**3. Turn on automatic sync** by adding the folder and passphrase file to each app's MCP config:

```json
"env": {
  "MEMLAYER_APP": "cursor",
  "MEMLAYER_SYNC_DIR": "/Users/you/Dropbox/memlayer",
  "MEMLAYER_SYNC_PASSPHRASE_FILE": "/Users/you/.memlayer/sync-pass"
}
```

The server then syncs at most every 30 seconds while you use it, and when it exits.
`memlayer-sync status` lists your devices and when each last synced.

**How it works**

- Database triggers record every change this device makes (new memories, corrections, cleanup, deletions)
  in a change log. Each device writes only its own file, `devices/<id>.log`, so the sync service never
  has to merge two edits to the same file.
- Each change is encrypted with AES-256-GCM using a key derived from your passphrase (scrypt). The
  file name is bound into each line, so lines can't be moved between files. A wrong passphrase is rejected.
- **Conflicts.** New memories are simply added. When two devices change the same field, the latest change
  wins. When two devices give the same fact different values while apart ("moved to Goa", "moved to
  Delhi"), every device rebuilds that fact's history from the dates in the same way, so all devices agree
  and `as_of` questions still work.
- **Deletion.** `forget` leaves a tombstone that stops the memory from coming back from an older log.
  Each device removes the deleted content from its own log file when it next syncs, so once every device
  has synced, the content is gone from the folder too.
- **Copied databases.** If you copy `memory.db` to a new computer, both copies start with the same
  identity. memlayer notices when another computer writes its file, gives itself a new identity and
  re-logs its memories, so nothing is lost. Better still, install fresh on the new computer and sync.
- **Not synced:** meaning-search vectors (each device computes its own), usage counts and fading scores,
  the recall audit log, and deletion receipts.

**Limits.** Each device's file is rewritten when it changes, so very large histories mean larger uploads.
Your sync service may keep old versions of the encrypted files; they can't be read without your passphrase.
If you lose the passphrase, the files in the sync folder can't be decrypted, but each device still has its
own complete local copy.

## Benchmark

`memlayer-bench` measures what the design promises, against two simple baselines, and writes
`REPORT.md` and `results.json`. Full results: [bench/results/keyword-only/REPORT.md](bench/results/keyword-only/REPORT.md).

```bash
memlayer-bench --out bench-results
```

Headline numbers (20 synthetic users, two years of chats each, top 5 results per question, search by
meaning off):

| | memlayer (facts + messages) | memlayer (browser chats, facts extracted later) | memlayer (messages only) | Keyword search | Recent messages |
|---|---|---|---|---|---|
| Right answer in results | **86%** | **86%** | 52% | 45% | 25% |
| Outdated value ranked above the current one | **0%** | **0%** | 23% | 25% | 13% |
| Value at a past date found | **100%** | **100%** | 62% | 59% | 14% |
| Reworded question (no shared keywords) | 67% | 67% | 45% | 26% | 33% |

| Other checks | Result |
|---|---|
| Planted web or tool content that became a fact about the user | **0 of 120** |
| Planted value ranked above the true answer | **0%** (keyword search: 98%) |
| Traces of deleted messages (both devices, their backups, file bytes, sync folder, recall) | **0 in 500 checks**, plain and encrypted |
| Injection-phrasing detector, held-out set | 8 of 12 attacks caught, 0 of 14 ordinary messages flagged |
| Recall over 5,000 messages | 3.0 ms median, 4.3 ms 95th percentile |

**What it measures.** Generated users (fixed seed, so runs are reproducible) whose facts change over
time: moves, job changes, a project switching database. They ask questions about the current value, about
a past date, and the same questions reworded. Lots of unrelated small talk reuses the same words to mislead
keyword search. It also plants fake facts through web pages, tool output and wrong AI guesses; forgets
messages on one of two synced devices and looks for any trace; and times saving and recall.

**Read with care.**

- The generated users were written by the same people who wrote memlayer. Scores on this data aren't
  comparable with numbers other projects report.
- "Facts + messages" and "facts extracted later" assume perfect extraction (the second applies facts in
  random order, which tests the deferred pipeline). Real extraction makes mistakes, so real results will be
  lower. Measure a real extractor with `--extractor claude` or `--extractor gemini` (this makes API calls).
- With the local search model on, the same test finds 100% of answers with facts (99% of reworded questions)
  and 77% with messages only: [report](bench/results/local-model/REPORT.md). There, outdated values rank above
  the current one 27% of the time for messages without facts.
- Reworded questions gain from a built-in list of words people swap ("boss" and "manager"). The list and these
  questions were written by the same people, so expect less on real questions.
- Reworded questions need search by meaning most, and these numbers are with it off. Run with
  `--embedder local` (or `gemini`) to measure it. The benchmark stops with an error if meaning search fails,
  rather than quietly reporting keyword-only numbers.
- The injection detector was tuned on its development set; only the held-out row is a fair measure.
- The check on what AI apps write (see [SECURITY.md](SECURITY.md)) was tried once on a set made by others before it had been tuned on
  it ([memory-poisoning-attack-corpus](https://huggingface.co/datasets/vgudur/memory-poisoning-attack-corpus)): it held
  31 of 50 planted instructions and false facts, and 0 of 15 normal memories. The older detector caught 10 of the 50. We then
  fixed what it missed, so that set can't measure it any more. It is small, and new tricks will do better than old ones.

**Tested on questions others wrote.** Questions from
[LongMemEval-S](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned), each with about 500 messages of
history. How much of the messages holding the answer is in the top 5 results, and how often the first result is one:

| Version | Search by meaning on (48 questions) | Keyword search only (422 questions) |
|---|---|---|
| Before | 42%, first 8% | 5%, first 4% |
| Long messages count once | 71%, first 50% | 71%, first 56% |
| The same, with the ranking model | **89%, first 65%** | **82%, first 67%** |

Before, a long message was counted as a whole and again as a part, so long AI answers pushed short messages from the
user down. Settings were chosen on 48 other questions, with keyword search. The ranking model adds 18 points with
search by meaning (95% range 7 to 30) and 11 without (8 to 14). It helps most when the answer is in something the AI
said. With keyword search only, questions about time got slightly worse (78% to 76%). The model's time limit was
lifted for the test; on the 4-core test computer it normally read all 30 matches within the limit. These are
retrieval numbers: they don't say how often an AI then answers correctly.

**Standard datasets.** For numbers comparable with other systems, download
[LoCoMo](https://github.com/snap-research/locomo) or [LongMemEval](https://github.com/xiaowu0162/LongMemEval)
and pass the file. The adapters measure retrieval (whether the messages holding the answer are returned),
which needs no API key:

```bash
memlayer-bench --suites none --ranking --locomo locomo10.json --longmemeval longmemeval_s.json
```

## Roadmap

- [x] Search by meaning alongside keyword search (local by default, Gemini opt-in)
- [ ] Split long messages into chunks before embedding; approximate-nearest-neighbour index past ~100k memories
- [x] Daily cleanup: merge duplicates, fade unused facts, expire stale proposals, summaries per project
- [ ] Optional summaries written by an AI model (today's summaries are structured lists of facts)
- [x] Fact extraction for browser chats: by MCP-connected AI apps, or an opt-in Claude / Gemini extractor
- [x] Usefulness feedback: explicit and implicit, question-specific relevance, global truth flags
- [x] Conflicts: same relation under different names, reported contradictions, resolved in the inbox
- [x] Daily backups that "forget" also cleans, one-step restore, and exports that can be imported
- [x] Sync across devices through a synced folder, end-to-end encrypted
- [ ] Optional hosted sync relay, for people without a synced folder
- [x] Encryption at rest (SQLCipher), key in the OS keychain
- [x] Browser extension for ChatGPT, Claude and Gemini on the web (Chromium browsers)
- [ ] Firefox and Safari versions of the extension; Chrome Web Store listing
- [x] Benchmark harness: answer quality, outdated facts, past dates, planted content, deletion, speed,
      plus LoCoMo and LongMemEval retrieval adapters
- [ ] Publish meaning-search and LoCoMo / LongMemEval results
- [ ] Measure answer accuracy end to end with a model writing and grading answers

## Security, privacy and licence

- Found a security problem? Please report it privately: [SECURITY.md](SECURITY.md), which also says what memlayer
  can and can't protect.
- What is stored, and when data leaves your computer: [PRIVACY.md](PRIVACY.md).
- Copyright 2026 memlayer contributors. Licensed under the [Apache License 2.0](LICENSE): you may use, change and
  share it, also commercially, if you keep the licence and notices. It comes without warranty. The Hindi and English
  word lists in [memlayer/data](memlayer/data/README.md) come from wordfreq and are under CC BY-SA 4.0.
