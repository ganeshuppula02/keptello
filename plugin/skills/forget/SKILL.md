---
name: forget
description: Permanently delete something from the user's Keptello memory. Only when the user asks to forget or delete something.
argument-hint: [what to forget]
disable-model-invocation: true
allowed-tools: mcp__keptello__forget mcp__keptello__recall mcp__keptello__memory_search
---

Forget from keptello: $ARGUMENTS

1. Call `forget` with a query (or the ids of the matching memories) and `confirm: false` to preview.
2. Show the user exactly what would be deleted, and ask them to confirm.
3. Only after they confirm, call `forget` again with exactly the ids they agreed to and
   `confirm: true`. Report the receipt id.
