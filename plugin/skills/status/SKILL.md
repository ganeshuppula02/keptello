---
name: status
description: Check that Keptello works on this computer and show what it holds.
disable-model-invocation: true
allowed-tools: Bash(keptello doctor:*) Bash(keptello doctor)
---

Run `keptello doctor` with the Bash tool and summarise the result for the user in a few lines: what works, what
doesn't, and the fix for each problem. If the `keptello` command isn't found, offer the
`/keptello:setup` skill.
