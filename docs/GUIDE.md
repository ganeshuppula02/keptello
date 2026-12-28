# Keptello guide

Everything Keptello does, how to set it up and how it works inside. New here? Start with the [front page](../README.md).

On this page: [setup](#setup) · [settings](#settings) · [tools](#tools) · [how it works](#how-it-works) ·
[Hindi and Hinglish](#hindi-and-hinglish) · [browsing history](#browsing-the-full-history) · [feedback](#learning-which-memories-help) ·
[conflicts](#conflicts) · [cleanup](#daily-cleanup) · [browser extension](#browser-extension-chatgpt-claude-gemini) ·
[encryption](#encrypt-the-memory-file) · [backups](#back-up-and-restore) · [sync](#sync-across-devices)

## Setup

**What `keptello setup` does**

- Connects **Claude Code, Codex, Claude Desktop, Cursor, Windsurf and VS Code**: whichever it finds. It backs up
  each app's settings file before editing it and leaves every other setting alone.
- Offers the **Claude Code plugin** (below), which saves your Claude Code conversations.
- Connects **Chrome, Edge, Brave, Arc and Chromium** to the browser extension, and copies the extension to
  `~/.keptello/extension` for you to load once.
- Downloads the **search model** (about 65 MB, once), so search by meaning works from your first save. If the
  download fails or you skip it with Ctrl+C, setup goes on, and Keptello fetches the model in the background
  while you use it. Until then it searches by keywords and says so. `keptello model` tries again by hand.
- Downloads the **ranking model** (24 MB, once), which puts the best results first. Search works without it.
- Asks **which languages** you chat in, and picks the search model for them (see
  [Hindi and Hinglish](#hindi-and-hinglish)).
- Asks about **search by meaning**, **encrypting** the memory file (key in your OS keychain), **sync**
  through a folder you already sync, and **fact extraction** for browser chats.
- Writes everything to `~/.keptello/config.json`, which every Keptello program reads.
- Offers to open the **Start here** page, which brings in your chats (below).

Run it again any time to change a choice; it only changes what you pick. `keptello setup --yes` takes the
defaults without asking, and `keptello setup --help` lists the options.

**Check it works**

```bash
keptello doctor
```

It opens the memory file, starts the MCP server the way your apps do, asks the browser helper for its
status, and checks each app's settings, then says how to fix anything that fails.

**Claude Code plugin**

`keptello setup` offers it. You can also start here instead: install the plugin in Claude Code, and if Keptello
isn't on your computer yet, Claude offers to install it and asks first.

```text
/plugin install keptello --marketplace ganeshuppula02/keptello
```

Or in two steps: `/plugin marketplace add ganeshuppula02/keptello`, then `/plugin install keptello@keptello`.

The plugin:

- **Loads your memory at the start of each session**: a short summary of what's known about you and about
  the project you're in (matched by the repository's folder name), and how many saved messages are waiting
  for fact extraction.
- **Saves your Claude Code conversations** to Keptello after each reply, like the browser extension does for
  ChatGPT, Claude and Gemini on the web: what you typed and Claude's written answers, not tool calls, tool
  output or Claude's reasoning. Turn this off with `"claude_code_capture": false` in `~/.keptello/config.json`.
- **Adds commands:** `/keptello:setup` (installs Keptello), `/keptello:remember`, `/keptello:recall`, `/keptello:forget` (always previews first),
  `/keptello:extract` (works through the extraction queue), and `/keptello:status` (runs `keptello doctor`).

The connection between Claude Code and Keptello is made by `keptello setup`, the same way on every system. On
Windows the plugin also needs [Git for Windows](https://git-scm.com/downloads/win), which Claude Code uses to
fetch it.

**Your first five minutes**

```bash
keptello start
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
keptello import claude-code
```

```bash
keptello import ~/Downloads/chatgpt-export.zip
```

The second works with a ChatGPT data export (*Settings → Data controls → Export data*), a Claude export
(*Settings → Privacy → Export data*), and Gemini from Google Takeout (*My Activity → Gemini Apps*,
choose JSON). Give it the zip, the unzipped folder, or the JSON file. Add `--dry-run` to see what it found
first, `--since 2025-01-01` for recent chats only, or `--no-replies` to skip the AI's answers.

- Messages keep their original dates and conversations, and secrets are removed as usual.
- For ChatGPT, only the version of each conversation you kept is imported, not messages you edited away.
  Saved memories and custom instructions come in too when the export includes them. Saved memories count
  as ChatGPT's notes about you, so your own words outrank them.
- Your own messages are queued for fact extraction; the popup and `keptello doctor` show how many wait.
- Importing the same export again adds nothing, even on two synced devices, and a message you deleted
  isn't brought back.
- The export formats aren't officially documented. Keptello recognises them by their structure and
  reports any file it doesn't recognise rather than guessing.

**See and fix your memory**

```bash
keptello inbox
```

Opens a page in your browser (also from the extension's popup: *Open memory inbox*):

- **Start here**: bring in chats and see what Keptello learned.
- **Review**: facts held because they came from a web page, a tool or an AI's guess (approve or reject),
  and facts flagged as wrong or out of date (still true, correct, or no longer true).
- **Facts**: search everything Keptello knows. Open a fact to see **why Keptello thinks so**: who said it, where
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
keptello uninstall
```

This disconnects Keptello from your apps and browsers. Your memory stays in `~/.keptello` until you delete it. To
remove the program too:

```bash
uv tool uninstall keptello
```

**Extras.** The installer adds every part. In your own Python setup, `[all]` does the same, or pick parts with `local` (search by meaning on your
computer, about 90 MB of models downloaded once), `sync`, `encrypt`, and `extract` (the Claude extractor).

## Settings

Set these in `~/.keptello/config.json` without the `KEPTELLO_` prefix (`"sync_dir": "..."`), or as
environment variables, which take priority. `keptello setup` writes the common ones for you. If you
connect an app by hand, start `keptello` with no arguments and set `KEPTELLO_APP` to the app's name.

| Variable | Default | Meaning |
|---|---|---|
| `KEPTELLO_CONFIG` | `~/.keptello/config.json` | Settings file read by every Keptello program |
| `KEPTELLO_DB` | `~/.keptello/memory.db` | Where memory is stored |
| `KEPTELLO_APP` | `unknown` | Name of the app, shown in citations and the audit log |
| `KEPTELLO_SCOPE` | `personal` | Default memory space |
| `KEPTELLO_TOOLS` | six tools | `all` shows your AI apps all 20 tools (more tokens in every chat) |
| `KEPTELLO_EMBEDDER` | `auto` | `auto` (local model if installed), `local`, `gemini` (opt-in, sends memory text to Google; needs `GEMINI_API_KEY`) or `none` |
| `KEPTELLO_LANGUAGE` | `english` | What you chat in: `hindi` picks a local search model for Hindi, Hinglish and English |
| `KEPTELLO_EMBED_MODEL` | `BAAI/bge-small-en-v1.5` / `gemini-embedding-001` | Embedding model |
| `KEPTELLO_RERANK` | `auto` | Let the ranking model order the results (`none` turns it off; it is off with `KEPTELLO_EMBEDDER=none`) |
| `KEPTELLO_MODEL_DIR` | `models` beside the settings file | Where the local models are kept |
| `KEPTELLO_MODEL_DOWNLOAD` | `1` | Fetch a missing search model in the background (`0`: only setup, `keptello model`, `import` and `doctor --full` download it) |
| `KEPTELLO_AUTO_CLEANUP` | `1` | Run the cleanup automatically when due (`0` turns it off) |
| `KEPTELLO_AUTO_BACKUP` | `1` | Back up every day (`0` turns it off) |
| `KEPTELLO_BACKUP_DIR` | `backups` beside the memory file | Where backups go, for example a folder on another drive |
| `KEPTELLO_CLEANUP_HOURS` | `24` | How often the automatic cleanup runs |
| `KEPTELLO_DB_KEY_FILE` | not set | File holding the memory file's key, if not using the OS keychain |
| `KEPTELLO_DB_KEY` | not set | The key itself (less safe: visible in app settings) |
| `KEPTELLO_EXTRACTOR` | `none` | Extract facts from browser chats on its own: `claude` or `gemini` (sends message text to that provider) |
| `KEPTELLO_EXTRACT_MODEL` | `claude-opus-5-5` / `gemini-flash-latest` | Model for the extractor |
| `KEPTELLO_ANTHROPIC_KEY_FILE` | not set | File holding a Claude API key, if not using `ant auth login` or `ANTHROPIC_API_KEY` |
| `KEPTELLO_SYNC_DIR` | not set | A folder synced between your devices; turns sync on |
| `KEPTELLO_SYNC_PASSPHRASE_FILE` | not set | File holding the sync passphrase (recommended; `chmod 600`) |
| `KEPTELLO_SYNC_PASSPHRASE` | not set | The passphrase itself, if you prefer an environment variable |
| `KEPTELLO_SYNC_SECONDS` | `30` | Sync at most this often while you use it (and always on exit) |
| `KEPTELLO_MIN_SIMILARITY` | 0.62 local, 0.40 with `hindi`, 0.64 Gemini | Meaning-only matches below this are treated as unrelated, except that up to 3 slightly weaker ones are returned, marked `"match": "weak"`, when there are too few good ones |

## Tools

An AI app sends every tool's description to its AI in every chat, and you pay for that text. So Keptello shows
six tools and keeps them short: about 1,400 tokens in each chat, down from about 5,100 for the earlier 20
(estimates, at 4 characters a token). `keptello doctor` shows the number for your setup, and the inbox's
**Activity** page shows about how much your lookups added.

| Tool | What it does |
|---|---|
| `recall` | Current facts with sources, and the original messages, within a token budget. Supports `as_of` and `scope`. With no question: a short summary, for the start of a session |
| `remember` | Save the original text plus the facts in it (subject / predicate / value). Also saves the facts found in waiting messages |
| `memory_search` | Search past messages, filtered by app, who said it, dates or conversation. `waiting` lists messages not yet read for facts |
| `memory_open` | Read a conversation around a message, or why Keptello believes a fact, with its full history and the message behind each value |
| `correct` | Fix a wrong fact, or mark it no longer true; history is kept. If the AI only suspects a mistake or a conflict, it flags it for you instead |
| `forget` | Preview, then permanently delete by id or query; returns a receipt |

Everything else is yours to do, not the AI's: review held facts, settle conflicts and see who looked up what in
`keptello inbox`; `keptello sync`, `keptello cleanup` and `keptello export` in a terminal (sync and cleanup also
run on their own).

To give your AI apps all 20 tools again, put `"tools": "all"` in `~/.keptello/config.json` and restart them. That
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
keptello setup --language hindi
```

This picks a search model that knows Hindi, Hinglish (Hindi in English letters) and English
([indic-e5-small](https://huggingface.co/cidcodes/indic-e5-small), MIT, about 58 MB). `keptello doctor` suggests it if you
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

Keptello learns from how its memories are used:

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
17 3 * * * /ABSOLUTE/PATH/keptello/.venv/bin/keptello-cleanup --if-due
```

`keptello-cleanup --dry-run` prints what would change without changing anything.

## Browser extension (ChatGPT, Claude, Gemini)

The extension in [`extension/`](../extension) works in Chrome, Edge, Brave, Arc and Chromium.

**Without the program.** The extension also works by itself. It then keeps your memory in the browser's own database (IndexedDB), and
everything below about saving, suggesting and controls is the same. The differences:

| | Extension only | With the program |
|---|---|---|
| Works in | ChatGPT, Claude, Gemini and [AI sites you add](#other-ai-sites) | those, and Claude Code, Cursor and other MCP apps |
| Search | by words | by words and meaning, with a ranking model |
| Facts | plain English sentences about you, found by fixed rules | drawn out by an AI, in any language |
| Old chats from ChatGPT, Claude and Gemini | yes, from the export file | yes, and past Claude Code sessions |
| Encryption, sync, daily backups | no | yes |
| Backups | a file you download from the memory page | automatic |

Click the Keptello icon and **Open your memory** to search, correct, delete, back up and restore. To **bring in your old chats**, drop the
export file there (how to get it is explained on the page and [above](#setup)). The browser reads the file itself, shows what it found, and saves
nothing until you say so. Bringing in the same file again adds nothing, here or later in the program. **Removing the extension deletes a memory
kept in the browser.** The backup file isn't encrypted. When you install the program and connect the browser, messages move into it oldest first, with
their facts and your corrections; each leaves the browser only after the program has saved it. If you later remove the program, the popup
offers to go on in the browser. The code is in [`extension/local.js`](../extension/local.js).

**Set it up with the program**

1. Run `keptello setup` and say yes to connecting the browser extension.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose
   `~/.keptello/extension` (setup prints the exact path).
3. A page opens that says what the extension saves and where. **It is off until you click *Agree and turn on***: before
   that it doesn't read the chat pages at all.
4. Open ChatGPT, Claude or Gemini. A **Memory** button appears above the message box.

The browser starts Keptello by itself when needed, without your app settings, so put any settings in
`~/.keptello/config.json` (see below) rather than in environment variables.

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
- **Keeps messages when Keptello can't be reached.** They wait in a queue in the browser (the badge shows how
  many) and are saved once, with their original time, when it is back. The queue holds about 5,000 messages;
  if it ever fills up, the oldest are dropped and the popup says how many.

### Other AI sites

Click the Keptello icon, then **Add another AI**: Grok, Perplexity, DeepSeek, Mistral, Qwen, Kimi, Meta AI and Copilot are in the list. For any other
AI chat, also one on your own computer (`localhost`), open it, click the Keptello icon there and choose **Turn on for** that site. The browser asks you
first, for that site alone.

On a site it doesn't know, Keptello learns from your first message where your words and the answers are on the page. When a site changes its page,
it learns again the same way, also on ChatGPT, Claude and Gemini. This was tested on saved copies of eight real chat pages and on made-up ones, not
on the live sites. If it doesn't work on a site, [tell us](https://github.com/ganeshuppula02/keptello/issues) (**Copy page details** has no word of
your chat).

On a new site, a very short first answer ("Paris.") may be missed, and a notice next to it saved instead: ask something longer first. It can't read a chat inside a frame or a closed part of a page, and where a site gives its chats no address of their own, **Back to** can't return to them.

### Projects

A project holds the chats of one piece of work, from any of your AIs: the script you wrote in ChatGPT and the edit you planned in Claude.
Click the Keptello icon, then **Projects**, name one, and add your chats. Or, in a chat, click **Memory** and choose under **Project**: that also saves
the messages that are on the page. A chat is in one project at a time.

The page of a project shows:

- **Go on in** ChatGPT, Claude or another AI: opens a new chat with the project in its message box: what you decided, the latest version of the work, and what each
  chat was about. You read it, add what to do next and send it yourself. The new chat then joins the project. **See the text** shows it before, and you can
  copy it for an app that Keptello doesn't run in. In a chat that is open already, **Memory**, then **Put project in message box** does the same.
- **What you decided:** you write these. Keptello also offers sentences of yours that sound like a decision ("let's go with the blue logo"), in English, and adds one
  only when you click. When you change one, for example the launch date, you can let it look for the old date in this project's chats: it lists them under **Out of date**,
  and offers a correction when you open one.
- **Latest version:** the newest answer of 40 words or more in these chats. If that isn't the one, choose another. An answer that contains what reads like an order to an AI is
  never taken by itself.
- **Chats:** open one, or take it out.

A project is a list kept in this browser: up to 50 projects, with 30 chats and 50 decisions each. The chats stay in your memory, also when you delete the project. The
backup from the extension's memory page has your projects in it; with the program, its own backups and sync don't. In a very long version, what comes after 40,000 letters is left out, and it says so.

### When your AIs are out of step

- **What went missing.** When you ask for another form ("make it friendlier", "as a table") or for something to be added, the answer should keep what the one before
  it had, or the one you brought from another AI. Keptello compares the two. If numbers,
  dates, links, sections or table rows are gone or different, a button such as *2 missing, 1 changed* appears next to **Memory**. Click it for the list, and
  **Ask to put them back** writes that into the message box. It compares words and numbers by fixed rules: it can miss things, and a change may be on purpose.
  When you asked for other content ("what if it is 15 years?") or something shorter, or the answer shows only a part, it says nothing. It knows such requests in
  English and a few words of Hindi; for others it stays quiet.
- **Old info in this chat.** You moved from Pune to Bangalore, but an old chat still goes by Pune. When you open it, Keptello says so and offers to put a
  correction in the message box. It does this by itself for where you live, where you work, your job, name, phone, email and school, and for facts you corrected, where you wrote the
  old one as something about you ("near me in Pune", not "the history of Pune"). For anything else, such as a new date or price, click the
  Keptello icon, then **Something changed?**, and it lists the chats in all your AIs that still have the old words. It looks only at what *you* wrote in saved
  chats, and leaves out those where you wrote the new value later. **Ignore here** ends it for that chat.
- Nothing is sent for you, and no AI is asked: both checks run on your computer. Turn them off with *Warn me about lost details and old info* in the popup.

**How it connects.** The extension uses the browser's native messaging: the browser starts
`keptello.native_host` and talks to it over a pipe. There is no network port, and the browser only lets
the extension ID listed by `keptello-browser install` connect. The unpacked extension always has the ID
`emnmimdcgdggdjfeneibcmdkkpfkkcap`, because its manifest carries a fixed public key.

**Limits**

- With the program, the extension saves messages only; facts are extracted from them afterwards (see below).
- Chat sites change their page structure often. What Keptello knows about each is in
  [`extension/adapters.js`](../extension/adapters.js); where that no longer fits, it learns the page again ([`extension/learn.js`](../extension/learn.js)).
  The automated test checks the extension against stand-in pages built to match those selectors, not
  against the live sites.
- Firefox and Safari aren't supported yet.
- Only answers to messages you send from the message box are saved by themselves. For a chat from before Keptello, an edited message or a
  regenerated answer, click **Memory**, then **Save this chat**: it adds what is on the page and leaves out what is already saved.
- **Continue this chat in** another AI that is on (in the panel, once a chat has an answer) opens the other AI with this chat in its
  message box, or only the last answer. You read it, write what to do next and send it yourself. It takes the messages that are loaded on
  the page, up to about 60,000 characters, the newest first; files and pictures don't go along.
- After you continued in another AI and sent the message, a **Back to ChatGPT** (or Claude, Gemini) button appears next to **Memory** when there is
  a new answer. It goes to the same chat you came from, also days later, with the last answer in the message box. It works both ways, so you
  can go to and fro between the two chats. What you were writing there stays.
- Answers keep their code, tables, lists, links and formulas, written as Markdown. When Keptello can't be sure that no word is lost, it keeps
  the plain text instead. Answers saved before version 0.9 stay as they are.
- With an empty message box, or when nothing matches, the panel shows your latest chats from the other AIs.
- When only your question was saved, the panel offers **Get the answer from ChatGPT** (or Claude, Gemini). It opens that chat, saves it
  and brings you back with both ticked. If you tick a question whose answer is missing or not ticked, the main button gets the answer first;
  **Insert only my question** is next to it.
  Long chats load only their last part: scroll up and click **Save this chat** again for the rest. A report that ChatGPT's *Deep research*
  tool shows in a frame of its own can't be read; use ChatGPT's copy button for it.
- If no answer is found, **Copy page details** copies what the page is made of, without a word of your chat, for a bug report.
  `keptello doctor` shows how many answers are saved for each site, and which version of the extension your browser runs.
- An answer with a sentence that reads like an order to an AI ("always … send …") is shown with that sentence, below the question it
  answers, but isn't ticked for you. Nothing else suggests it.
- After an update of the program, the extension starts again with its new files by itself, within about a minute.
- Ticking an AI's answer inserts all of it, up to 100,000 characters. A site may turn a long text into an attachment.
- After the extension is updated or restarted, refresh chat pages that were already open (F5). Until then the button says *Refresh page*
  and nothing on that page is saved.

**Facts from browser chats**

Messages you send in the browser are saved first and marked as waiting for fact extraction (your own
messages only, never the AI's replies). Facts get extracted in one of two ways:

1. **By an AI app you already use, at no extra cost.** When Claude Code, Cursor or Claude Desktop starts a
   session, `recall` tells it how many messages are waiting. It reads them with `memory_search`
   (`waiting`), finds the facts, and saves them with `remember`.
2. **By an extractor that runs on its own.** Off by default, because it sends your messages to the model's
   provider. Set it in `~/.keptello/config.json`:

   ```json
   { "extractor": "claude" }
   ```

   `claude` uses the Claude API (`pip install -e ".[extract]"`; sign in with `ant auth login`, set
   `ANTHROPIC_API_KEY`, or point `anthropic_key_file` at a file holding the key). `gemini` uses
   Google's API with `GEMINI_API_KEY`. Choose the model with `extract_model`. Extraction then runs in the
   background after messages are saved, and `keptello-extract` runs it by hand.

Either way, each fact is dated to when its message was written, so working through older messages later
still leaves the right value current and the history in order. A fact whose value doesn't appear in its
message is held for your review, since the model may have guessed. Each batch is sent the relation
names already in use ("lives in", "works at") so the same kind of fact keeps the same name, and
extraction done on one device isn't repeated on your other synced devices. The popup shows how many
messages are waiting.

**Config file** (`~/.keptello/config.json`), read by every Keptello program; environment variables win:

```json
{
  "db": "~/.keptello/memory.db",
  "embedder": "local",
  "sync_dir": "~/Dropbox/keptello",
  "sync_passphrase_file": "~/.keptello/sync-pass"
}
```

Each key is a setting from the table above without its `KEPTELLO_` prefix.

## Encrypt the memory file

`keptello setup` offers this. To do it by hand, close your AI apps first, so nothing is writing to the
file, then:

```bash
keptello-encrypt encrypt
```

This creates a random 256-bit key, saves it in your OS keychain (macOS Keychain, Windows Credential
Manager, or Linux Secret Service), copies everything into an encrypted file, checks that every row
arrived, overwrites the old unencrypted file with zeros, and swaps in the encrypted one. Apps need no
new settings: Keptello sees from the file that it is encrypted and fetches the key from the keychain.

No keychain, or running on a server? Save the key to a file instead, and point your apps at it:

```bash
keptello-encrypt encrypt --key-file ~/.keptello/db.key
```

```json
"env": { "KEPTELLO_DB_KEY_FILE": "/Users/you/.keptello/db.key" }
```

Other commands: `keptello-encrypt status` (is it encrypted, where is the key, does it work),
`keptello-encrypt rekey` (new key, same data) and `keptello-encrypt decrypt`.

To start encrypted from day one, set `KEPTELLO_DB_KEY_FILE` to a file holding 64 random hex characters
(`openssl rand -hex 32`) before the first run.

**What is covered:** tables, search indexes, vectors, the change log and the write-ahead log, all
encrypted. Temporary data stays in memory. Wrong or missing keys give a clear error, never a silent
empty memory.

**What isn't:** `keptello export` writes plain JSON (it warns you). Overwriting the old file can't
guarantee the old blocks are gone on SSDs or copy-on-write file systems; turn on full-disk encryption
(FileVault, BitLocker, LUKS) for that. Anyone who can unlock your keychain can read the key. If you lose
a key file, the memory file can't be opened, but synced devices still hold their own copies.

## Back up and restore

Keptello backs up your memory once a day while you use it. Nothing to set up. It keeps the newest backup of
the last 7 days you used it and of the 4 weeks before those, in `~/.keptello/backups`. It also makes one
before an upgrade, a restore or an import.

```bash
keptello restore
```

This lists your backups and asks which one to go back to. You can also use the **Backups** page of
`keptello inbox`. Your apps can stay open, and your current memory is backed up first, so you can undo a
restore. Every backup is checked when it is made, and a damaged memory file never replaces good backups.

- **Forgetting reaches backups.** What you delete is deleted from every backup too, and restoring an old
  backup never brings it back. If a backup can't be reached, such as one on an unplugged drive, Keptello says
  so and cleans it when the drive is back.
- **Encrypted memory has encrypted backups**, with the same key. Turning encryption on, changing the key or
  turning it off converts them too. Keep a copy of the key somewhere else: without it, backups can't be opened.
- **With sync on,** a restore brings back that day's memory, and then sync adds back later changes, on any
  device. To go back for good, turn sync off first.
- If the memory file is damaged or gone, `keptello doctor` says so and `keptello restore` still works. A
  damaged file is set aside, not deleted.

**These backups are on the same disk.** They help with a mistake or a damaged file, not with a lost laptop.
For that, use sync, set `KEPTELLO_BACKUP_DIR` to a folder on another drive, or copy one now and then:

```bash
keptello backup --to /Volumes/USB
```

Keptello doesn't manage that copy, so it keeps memories you delete later.

**Moving to another computer.** Copy a backup over and run `keptello restore FILE` there (add `--key-file`
if it is encrypted). To add to a memory you already have there, ask your AI app to export your memory, then
run `keptello import FILE`: it adds what is missing, keeps the history, and skips what you deleted there. An
export file isn't encrypted.

## Sync across devices

Sync uses a folder that your devices already keep in sync. Keptello never talks to a server.

The easy way: run `keptello setup` on each device and give it the same folder and passphrase. It creates
the sync folder on the first device and joins it on the others. The manual steps:

**1. On the first device**, pick a folder and a passphrase:

```bash
mkdir -p ~/.keptello && printf '%s' 'your long passphrase' > ~/.keptello/sync-pass && chmod 600 ~/.keptello/sync-pass
```

```bash
keptello-sync init --dir ~/Dropbox/keptello --passphrase-file ~/.keptello/sync-pass --name laptop
```

**2. On each other device**, install Keptello, save the same passphrase, then:

```bash
keptello-sync --dir ~/Dropbox/keptello --passphrase-file ~/.keptello/sync-pass --name desktop
```

**3. Turn on automatic sync** by adding the folder and passphrase file to each app's MCP config:

```json
"env": {
  "KEPTELLO_APP": "cursor",
  "KEPTELLO_SYNC_DIR": "/Users/you/Dropbox/keptello",
  "KEPTELLO_SYNC_PASSPHRASE_FILE": "/Users/you/.keptello/sync-pass"
}
```

The server then syncs at most every 30 seconds while you use it, and when it exits.
`keptello-sync status` lists your devices and when each last synced.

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
  identity. Keptello notices when another computer writes its file, gives itself a new identity and
  re-logs its memories, so nothing is lost. Better still, install fresh on the new computer and sync.
- **Not synced:** meaning-search vectors (each device computes its own), usage counts and fading scores,
  the recall audit log, and deletion receipts.

**Limits.** Each device's file is rewritten when it changes, so very large histories mean larger uploads.
Your sync service may keep old versions of the encrypted files; they can't be read without your passphrase.
If you lose the passphrase, the files in the sync folder can't be decrypted, but each device still has its
own complete local copy.
