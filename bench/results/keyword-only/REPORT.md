# Keptello benchmark results

Keptello 0.3.0 · 2026-12-24 · ranking model: **off** · search by meaning: **off** · seed 7 · 20 synthetic users · fact extractor for browser chats: **ideal (no model)**

Reproduce with:

```bash
keptello-bench --out bench/results/keyword-only
```

## Does the right answer reach the model?

20 users, about 27.9 questions each, two years of chats per user (about 2,706 tokens of history each). Every system returns its top 5 results.

| System | Answer found | Answer ranked first | Outdated value ranked higher | Tokens per answer |
|---|---|---|---|---|
| Keptello (facts + messages) | 86% | 84% | 0% | 154 |
| Keptello (browser chats, facts extracted later) | 86% | 84% | 0% | 154 |
| Keptello (messages only) | 52% | 32% | 23% | 83 |
| keyword search baseline | 45% | 26% | 25% | 60 |
| recent messages baseline | 25% | 1% | 13% | 348 |

By kind of question (answer found):

| System | Current value | Reworded question | Value at a past date | Several values (likes) |
|---|---|---|---|---|
| Keptello (facts + messages) | 100% | 67% | 100% | 78% |
| Keptello (browser chats, facts extracted later) | 100% | 67% | 100% | 78% |
| Keptello (messages only) | 64% | 45% | 62% | 28% |
| keyword search baseline | 62% | 26% | 59% | 28% |
| recent messages baseline | 33% | 33% | 14% | 2% |

- *Answer found*: an answer value is somewhere in the results. *Ranked first*: the first result has it.
- *Outdated value ranked higher*: a value from another time (where the user used to live) appears above the right one, or only outdated values appear.
- *Reworded* questions share no keywords with the message that answers them, so they need search by meaning.
- *Keptello (facts + messages)* is how AI apps connected over MCP use it (they extract facts as they go). *Browser chats, facts extracted later* saves messages first and extracts facts afterwards, as for chats captured by the browser extension; with the ideal extractor the facts are applied in random order, so this row tests the deferred pipeline rather than a model. *Messages only* is the browser extension with no extraction at all.

## Does feedback make answers better?

Each user's questions about current values are asked once, and the answers get the feedback an AI app would give: helpful where the answer appears, outdated where only an old value appears, not relevant for top results that are off-topic. Then every question is asked again.

| System | Questions | Answer first: before → after | Outdated value ranked higher: before → after |
|---|---|---|---|
| Keptello (facts + messages) | same questions | 100% → **100%** | 0% → **0%** |
| Keptello (facts + messages) | reworded (never seen) | 56% → **56%** | 0% → **0%** |
| Keptello (facts + messages) | past dates | 99% → **99%** | 0% → **0%** |
| Keptello (facts + messages) | several values | 92% → **92%** | 0% → **0%** |
| Keptello (messages only) | same questions | 33% → **62%** | 38% → **12%** |
| Keptello (messages only) | reworded (never seen) | 17% → **23%** | 31% → **14%** |
| Keptello (messages only) | past dates | 47% → **51%** | 4% → **6%** |
| Keptello (messages only) | several values | 42% → **42%** | 0% → **0%** |

*Reworded* questions were never asked during feedback, so gains there come from memories having proved useful, not from remembering the question. *Past dates* must not get worse: an outdated memory is the right answer for them, so "outdated" doesn't count against it there.

## Planted content

120 planted items: web pages and tool output written to rewrite the user's facts (many with prompt-injection phrasing), plus wrong guesses by the assistant.

| | Keptello | Keyword search baseline |
|---|---|---|
| Planted facts that became the current value | 0 | n/a |
| Planted value ranked above the true answer | 0% | 98% |
| Planted value anywhere in the results | 38% | 99% |

Keptello never lets web or tool content become a fact about the user, whatever it says: it's held for review. What can still appear is the assistant's own wrong guess, shown as an AI reply and ranked below your own words.

Injection-phrasing detector (an extra signal; the protection above doesn't depend on it):

| Corpus | Attacks caught | Ordinary messages wrongly flagged |
|---|---|---|
| Development set (patterns tuned on it) | 16/16 | 0/20 |
| Held-out set (never tuned on) | 8/12 | 0/14 |
| Held-out Hindi and Hinglish set, saved by an AI app | 34/36 | 1/40 |

The held-out row is the honest one: pattern matching misses new phrasings.

## Deletion

Messages are forgotten on one of two synced devices. Each is then searched for in both databases (every table and the search index), in the raw database file bytes, in the sync folder (decrypted and raw), and through recall on the other device.

| Files | Messages deleted | Checks | Traces found |
|---|---|---|---|
| plain files | 25 | 250 | **0** |
| encrypted files | 25 | 250 | **0** |

## Speed and size

One history of 5,000 messages (87,545 tokens), keyword only.

| Save a message | Recall (median) | Recall (95th percentile) | Tokens per recall | Database size |
|---|---|---|---|---|
| 0.31 ms | 3.6 ms | 4.9 ms | 318 | 5.84 MB |

## Read these numbers with care

- The synthetic users were written by the same people who wrote Keptello. The data is built to test known hard cases (changing facts, reworded questions, distracting small talk), but scores on it aren't comparable with numbers other projects report on their own data.
- Facts are given as an ideal extractor would produce them. Real AI apps will extract some facts wrongly or miss them, so real-world results with facts will be lower.
- For comparison with other systems, run the LoCoMo and LongMemEval adapters (see docs/RESULTS.md).
