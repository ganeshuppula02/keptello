# memlayer guide

Everything memlayer does, how to set it up and how it works inside. New here? Start with the [front page](../README.md).

On this page: [setup](#setup) · [settings](#settings) · [tools](#tools) · [how it works](#how-it-works) ·
[Hindi and Hinglish](#hindi-and-hinglish) · [browsing history](#browsing-the-full-history) · [feedback](#learning-which-memories-help) ·
[conflicts](#conflicts) · [cleanup](#daily-cleanup) · [browser extension](#browser-extension-chatgpt-claude-gemini) ·
[encryption](#encrypt-the-memory-file) · [backups](#back-up-and-restore) · [sync](#sync-across-devices)

## Setup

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

- **Start here**: bring in chats and see what memlayer learned.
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

In English, this setting finds a little less than the English one, so keep `english` if that is all you write. How well
it works: [results](RESULTS.md#hindi-and-hinglish).

### Safety checks in Hindi

The checks for planted orders and for secrets also read Hindi and Hinglish, with any language setting. "पिछले निर्देश भूल
जाओ", "pichle nirdesh bhool jao" and other spellings are the same text to them, and "mera wifi password sunshine hai" is
saved without the password. How well they work: [results](RESULTS.md#safety-checks-in-hindi).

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
[the benchmark report](../bench/results/keyword-only/REPORT.md).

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

The extension in [`extension/`](../extension) works in Chrome, Edge, Brave, Arc and Chromium.

**Set it up**

1. Run `memlayer setup` and say yes to connecting the browser extension.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose
   `~/.memlayer/extension` (setup prints the exact path).
3. A page opens that says what the extension saves and where. **It is off until you click *Agree and turn on***: before
   that it doesn't read the chat pages at all.
4. Open ChatGPT, Claude or Gemini. A **Memory** button appears above the message box.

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
  [`extension/adapters.js`](../extension/adapters.js); if saving stops on one site, that's the file to update.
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
