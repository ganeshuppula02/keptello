---
name: remember
description: Save something to the user's long-term memory in memlayer. Use when the user asks to remember something, states a lasting preference or decision, or corrects an earlier fact.
argument-hint: [what to remember]
allowed-tools: mcp__memlayer__remember mcp__memlayer__recall mcp__memlayer__correct
---

Save to memlayer: $ARGUMENTS

1. If no text was given, save the most recent lasting fact, preference, decision or correction from this conversation.
2. Call `remember` with the user's own words as `content`, and the facts in them as subject / predicate / value
   (`user` for the user, `project <name>` for a project). Use `exclusive: false` for things that can have several
   values at once (likes, languages). Use this project's scope for project-specific facts.
3. If it corrects something memlayer already holds, `recall` it first and use `correct` on that fact instead.
4. Never save passwords, keys or other secrets.
5. Reply in one line with what was saved. If a fact was held for review, say why and that they can approve it in
   their memory inbox (`memlayer inbox`). Don't reword it to get it through.
