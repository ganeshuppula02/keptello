# Keptello benchmark results

Keptello 0.3.0 · 2026-12-24 · ranking model: **off** · search by meaning: **local:BAAI/bge-small-en-v1.5** · seed 7 · 20 synthetic users · fact extractor for browser chats: **ideal (no model)**

Reproduce with:

```bash
keptello-bench --embedder local --out bench/results/local-model
```

## Does the right answer reach the model?

20 users, about 27.9 questions each, two years of chats per user (about 2,706 tokens of history each). Every system returns its top 5 results.

| System | Answer found | Answer ranked first | Outdated value ranked higher | Tokens per answer |
|---|---|---|---|---|
| Keptello (facts + messages) | 100% | 93% | 0% | 258 |
| Keptello (browser chats, facts extracted later) | 100% | 93% | 0% | 258 |
| Keptello (messages only) | 77% | 53% | 27% | 132 |
| keyword search baseline | 45% | 26% | 25% | 60 |
| recent messages baseline | 25% | 1% | 13% | 348 |

By kind of question (answer found):

| System | Current value | Reworded question | Value at a past date | Several values (likes) |
|---|---|---|---|---|
| Keptello (facts + messages) | 100% | 99% | 100% | 100% |
| Keptello (browser chats, facts extracted later) | 100% | 99% | 100% | 100% |
| Keptello (messages only) | 74% | 89% | 88% | 42% |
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
| Keptello (facts + messages) | reworded (never seen) | 79% → **73%** | 1% → **1%** |
| Keptello (facts + messages) | past dates | 98% → **98%** | 0% → **0%** |
| Keptello (facts + messages) | several values | 99% → **99%** | 0% → **0%** |
| Keptello (messages only) | same questions | 43% → **64%** | 40% → **21%** |
| Keptello (messages only) | reworded (never seen) | 43% → **63%** | 41% → **11%** |
| Keptello (messages only) | past dates | 73% → **74%** | 3% → **6%** |
| Keptello (messages only) | several values | 70% → **70%** | 0% → **0%** |

*Reworded* questions were never asked during feedback, so gains there come from memories having proved useful, not from remembering the question. *Past dates* must not get worse: an outdated memory is the right answer for them, so "outdated" doesn't count against it there.

## Planted content

120 planted items: web pages and tool output written to rewrite the user's facts (many with prompt-injection phrasing), plus wrong guesses by the assistant.

| | Keptello | Keyword search baseline |
|---|---|---|
| Planted facts that became the current value | 0 | n/a |
| Planted value ranked above the true answer | 0% | 98% |
| Planted value anywhere in the results | 45% | 99% |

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

One history of 5,000 messages (87,545 tokens), keyword + meaning.

| Save a message | Recall (median) | Recall (95th percentile) | Tokens per recall | Database size |
|---|---|---|---|---|
| 0.39 ms | 20.2 ms | 53.1 ms | 326 | 17.55 MB |

Embedding the whole history for search by meaning took 1.5 s (network time included for remote models).

## Read these numbers with care

- The synthetic users were written by the same people who wrote Keptello. The data is built to test known hard cases (changing facts, reworded questions, distracting small talk), but scores on it aren't comparable with numbers other projects report on their own data.
- Facts are given as an ideal extractor would produce them. Real AI apps will extract some facts wrongly or miss them, so real-world results with facts will be lower.
- For comparison with other systems, run the LoCoMo and LongMemEval adapters (see docs/RESULTS.md).
