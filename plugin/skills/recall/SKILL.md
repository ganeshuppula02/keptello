---
name: recall
description: Look something up in the user's long-term memory (memlayer), across all their AI apps and past conversations. Use when the user asks what they said, decided or prefer, or refers to earlier work.
argument-hint: [question]
allowed-tools: mcp__plugin_memlayer_memlayer__recall mcp__plugin_memlayer_memlayer__memory_search mcp__plugin_memlayer_memlayer__memory_open mcp__plugin_memlayer_memlayer__correct
---

Answer from memlayer: $ARGUMENTS

1. Call `recall` with the question.
2. If the answer is only partly there, use `memory_open` on the best matching message to read the conversation
   around it, and `memory_search` with other words or filters (app, dates) if nothing matched.
3. Answer briefly. Say where each memory came from (app and date), and say plainly if memlayer has nothing on it.
   If a fact changed over time, give the current value and mention the earlier one (`memory_open` with a fact_id shows
   its full history).
4. If you recall again later, pass the ids that helped this time as `used`. If the user says a fact is wrong or out of
   date, use `correct`.
