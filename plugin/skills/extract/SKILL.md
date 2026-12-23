---
name: extract
description: Find the facts in chat messages memlayer saved without facts (from the browser extension, imports, and Claude Code sessions). Use when memlayer reports waiting messages and the user isn't waiting on something else.
allowed-tools: mcp__plugin_memlayer_memlayer__memory_search mcp__plugin_memlayer_memlayer__remember
---

Work through the messages memlayer has not read for facts yet.

1. Call `memory_search` with `waiting: true` (20 messages at a time) and follow the rules in its `how`.
2. Call `remember` once per batch: `messages_read` lists the episode_id of every message in the batch, also those
   without facts, and `facts` holds what you found, each with its `episode_id`. Leave `content` empty.
3. Repeat while messages remain, up to five batches, then tell the user in one line how many facts were added and
   how many messages are left.
