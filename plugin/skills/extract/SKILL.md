---
name: extract
description: Extract facts from chat messages memlayer saved without facts (from the browser extension, imports, and Claude Code sessions). Use when memlayer reports messages awaiting extraction and the user isn't waiting on something else.
allowed-tools: mcp__plugin_memlayer_memlayer__memory_pending_extraction mcp__plugin_memlayer_memlayer__memory_save_extraction
---

Work through memlayer's extraction queue.

1. Call `memory_pending_extraction` (up to 20 messages at a time).
2. For each message, list the lasting facts it states about the user or their projects: who they are, where they live
   and work, what they use, preferences, decisions and their choices, relationships, corrections. Most messages have
   none. Use subject / predicate / value, reuse the known predicates it lists, and never invent or infer a value the
   message doesn't state. Never extract secrets.
3. Call `memory_save_extraction` with every message from the batch, with an empty `facts` list when there are none.
4. Repeat while messages remain, up to five batches, then tell the user in one line how many facts were added and
   how many messages are left.
