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
- **Readable and yours.** An inbox of what was learned, an audit log of which app recalled what, and a
  one-call JSON export. Everything lives in one local SQLite file.

## Install

Requires Python 3.11+.

```bash
cd memory-layer
uv venv && uv pip install -e ".[dev]"
```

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
| `export_memory` | Export everything to a JSON file |

## How it works

```
app ──remember──▶ redact secrets ─▶ tag origin / injection check ─▶ raw log (episodes)
                                                               └─▶ fact timeline (valid_from / valid_to)
app ◀──recall──── budget + cite ◀─ rank: BM25 × recency × trust ◀─ full-text search (SQLite FTS5)
```

- `episodes` is the raw evidence log. `facts` is the timeline: a new value for an exclusive fact closes
  the old one (`valid_to`) instead of deleting it.
- Trust ranks: user 3, assistant 2, tool and web 1. A lower-ranked source can only *propose* a change.
- The calling model does the fact extraction (the server tells it how), so the server needs no API key
  and no network.

## Roadmap

- [ ] Vector search alongside keyword search (local embeddings), for recall by meaning
- [ ] Nightly cleanup: merge near-duplicates, fade unused facts, build summaries per project
- [ ] Streamable HTTP mode with auth, for sync across devices
- [ ] Encryption at rest (SQLCipher)
- [ ] Browser extension for ChatGPT, Claude and Gemini web
- [ ] Open benchmark harness: LongMemEval, stale-fact rate, poisoning, deletion
