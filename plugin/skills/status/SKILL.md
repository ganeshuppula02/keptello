---
name: status
description: Check that memlayer works on this computer and show what it holds.
disable-model-invocation: true
allowed-tools: Bash(memlayer doctor:*) Bash(memlayer doctor)
---

Run `memlayer doctor` with the Bash tool and summarise the result for the user in a few lines: what works, what
doesn't, and the fix for each problem. If the `memlayer` command isn't found, tell them to install it with
`uv tool install 'memlayer-mcp[all]'` and then run `memlayer setup`.
