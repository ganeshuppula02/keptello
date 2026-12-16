# memlayer

A portable, user-owned memory layer for AI apps, served over [MCP](https://modelcontextprotocol.io).
One memory shared by Claude Code, Cursor, Claude Desktop and any other MCP client.

**What makes it different**

- **Evidence first.** Every message is kept word for word. Every fact links back to the message it came from.
- **Facts have a timeline.** "I moved to Bangalore" replaces "I live in Pune" but keeps it as history.
  Ask `as_of: 2025-01-01` and you get the answer as it was then.
- **Trust by origin.** Text from web pages or tools can't become a trusted fact about you. It is held for
  your review. An assistant's guess can't overwrite something you said.
- **Secrets never stored.** API keys, passwords, tokens and card numbers are redacted before writing.
- **Deletion you can prove.** `forget` previews first, then removes the text, derived facts, search
  index entries and related audit rows, overwrites freed disk pages, and returns a hash-only receipt.
- **Search by meaning.** "What vehicle do I have?" finds "I drive a Tesla", with no shared words.
  Keyword and meaning results are combined, and it runs on your device by default.
- **Cleans itself up daily, without losing history.** Duplicates merge, unused facts fade in ranking,
  stale review items expire, and each project gets a short summary. Nothing is deleted.
- **Readable and yours.** An inbox of what was learned, an audit log of which app recalled what, and a
  one-call JSON export. Everything lives in one local SQLite file.

## Install

Requires Python 3.11+.

```bash
cd memlayer
uv venv && uv pip install -e ".[local,dev]"
```

The `local` extra adds on-device search by meaning (fastembed, about 70 MB model downloaded once from
Hugging Face). Leave it out for keyword search only.

Run the tests:

```bash
.venv/bin/python -m pytest -q
```

## Connect it to your AI apps

Every app points at the same database file, so they share one memory. Set `MEMLAYER_APP` per app
so recalls show where each memory came from.

**Claude Code**

```bash
claude mcp add memlayer --scope user -e MEMLAYER_APP=claude-code -- /ABSOLUTE/PATH/memory-layer/.venv/bin/memlayer
```

**Cursor** (`~/.cursor/mcp.json`) and **Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "memlayer": {
      "command": "/ABSOLUTE/PATH/memory-layer/.venv/bin/memlayer",
      "env": { "MEMLAYER_APP": "cursor" }
    }
  }
}
```

| Variable | Default | Meaning |
|---|---|---|
| `MEMLAYER_DB` | `~/.memlayer/memory.db` | Where memory is stored |
| `MEMLAYER_APP` | `unknown` | Name of the app, shown in citations and the audit log |
| `MEMLAYER_SCOPE` | `personal` | Default memory space |
| `MEMLAYER_EMBEDDER` | `auto` | `auto` (local model if installed), `local`, `gemini` (opt-in, sends memory text to Google; needs `GEMINI_API_KEY`) or `none` |
| `MEMLAYER_EMBED_MODEL` | `BAAI/bge-small-en-v1.5` / `gemini-embedding-001` | Embedding model |
| `MEMLAYER_AUTO_CLEANUP` | `1` | Run the cleanup automatically when due (`0` turns it off) |
| `MEMLAYER_CLEANUP_HOURS` | `24` | How often the automatic cleanup runs |
| `MEMLAYER_MIN_SIMILARITY` | 0.62 local, 0.64 Gemini | Meaning-only matches below this are treated as unrelated |

## Tools

| Tool | What it does |
|---|---|
| `remember` | Save the original text plus extracted facts (subject / predicate / value) |
| `recall` | Search memory; returns current facts with sources and the original messages, within a token budget. Supports `as_of` and `scope` |
| `explain` | Full history of a fact, with the source message for each value |
| `correct` | Fix or retract a wrong memory; history is kept |
| `forget` | Preview, then permanently delete by id or query; returns a receipt |
| `memory_inbox` | What was learned recently; facts awaiting review come first |
| `review` | Approve or reject a fact held for review |
| `memory_audit` | Which app recalled what, plus totals |
| `memory_profile` | Short summary of a memory space: key facts and recent changes. Call at session start |
| `memory_cleanup` | Run the cleanup now, or preview it with `dry_run` |
| `export_memory` | Export everything to a JSON file |

## How it works

```
app ──remember──▶ redact secrets ─▶ tag origin / injection check ─▶ raw log (episodes)
                                                               └─▶ fact timeline (valid_from / valid_to)
app ◀──recall──── budget + cite ◀─ fuse (RRF) × recency × trust ◀─ keyword search (SQLite FTS5)
                                                                └─ meaning search (embeddings)
```

- **Search by meaning.** Every message and fact gets a vector. Recall runs keyword and meaning search, then
  merges them with reciprocal rank fusion, so items found by both rank first. Each result says how it
  matched (`keyword`, `meaning`, or both). A fact also matches when its source message does, because short
  facts like "user allergy peanuts" embed poorly. If the embedder is down, recall falls back to keywords
  and says so. Memories saved before meaning search was on are embedded on the next recall.

- `episodes` is the raw evidence log. `facts` is the timeline: a new value for an exclusive fact closes
  the old one (`valid_to`) instead of deleting it.
- Trust ranks: user 3, assistant 2, tool and web 1. A lower-ranked source can only *propose* a change.
- The calling model does the fact extraction (the server tells it how), so the server needs no API key
  and no network.

## Daily cleanup

The cleanup runs by itself on the first tool call after 24 hours have passed, so it needs no setup.
Each step changes a fact's status, never deletes it, so `explain` still shows the full history:

| Step | What it does |
|---|---|
| Unify subjects | "me", "I", "the user" all become `user` (also done on every new fact) |
| Merge duplicates | The same fact in different words folds into the oldest copy (exact after normalising, or 0.93+ meaning similarity). Never across scopes or subjects |
| Expire proposals | Facts held for review and not reviewed within 30 days are marked expired |
| Salience | Scores each fact 0–1 from origin, confirmations, how often it is recalled, and time idle (half-life 120 days). Fading facts rank lower but still appear |
| Summaries | Builds the `memory_profile` digest per scope: top facts and changes in the last 30 days |
| Housekeeping | Embeds anything missing, removes orphan vectors, optimises search indexes |

To run it on a schedule outside the server instead, for example from cron at 3:17 every night:

```bash
17 3 * * * /ABSOLUTE/PATH/memlayer/.venv/bin/memlayer-cleanup --if-due
```

`memlayer-cleanup --dry-run` prints what would change without changing anything.

## Roadmap

- [x] Search by meaning alongside keyword search (local by default, Gemini opt-in)
- [ ] Split long messages into chunks before embedding; approximate-nearest-neighbour index past ~100k memories
- [x] Daily cleanup: merge duplicates, fade unused facts, expire stale proposals, summaries per project
- [ ] Optional summaries written by an AI model (today's summaries are structured lists of facts)
- [ ] Merge different wordings of the same relation ("lives in" vs "home city")
- [ ] Streamable HTTP mode with auth, for sync across devices
- [ ] Encryption at rest (SQLCipher)
- [ ] Browser extension for ChatGPT, Claude and Gemini web
- [ ] Open benchmark harness: LongMemEval, stale-fact rate, poisoning, deletion
