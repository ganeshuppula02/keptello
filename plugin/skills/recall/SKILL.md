---
name: recall
description: Look something up in the user's long-term memory (memlayer), across all their AI apps and past conversations. Use when the user asks what they said, decided or prefer, or refers to earlier work.
argument-hint: [question]
allowed-tools: mcp__plugin_memlayer_memlayer__recall mcp__plugin_memlayer_memlayer__memory_search mcp__plugin_memlayer_memlayer__memory_open mcp__plugin_memlayer_memlayer__explain mcp__plugin_memlayer_memlayer__memory_feedback
---

Answer from memlayer: $ARGUMENTS

1. Call `recall` with the question.
2. If the answer is only partly there, use `memory_open` on the best matching message to read the conversation
   around it, and `memory_search` with other words or filters (app, dates) if nothing matched.
3. Answer briefly. Say where each memory came from (app and date), and say plainly if memlayer has nothing on it.
   If a fact changed over time, give the current value and mention the earlier one.
4. Call `memory_feedback` with the recall_id, marking the memories you used as helpful and any the user says are
   wrong or out of date. Don't mark the rest.
