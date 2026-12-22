# memlayer benchmark results

memlayer 0.2.0 · 2026-12-22 · search by meaning: **local:BAAI/bge-small-en-v1.5** · seed 7 · 20 synthetic users · fact extractor for browser chats: **ideal (no model)**

Reproduce with:

```bash
memlayer-bench --suites recall,speed --embedder local --out bench/results/local-model
```

## Does the right answer reach the model?

20 users, about 27.9 questions each, two years of chats per user (about 2,706 tokens of history each). Every system returns its top 5 results.

| System | Answer found | Answer ranked first | Outdated value ranked higher | Tokens per answer |
|---|---|---|---|---|
| memlayer (facts + messages) | 100% | 93% | 0% | 258 |
| memlayer (browser chats, facts extracted later) | 100% | 93% | 0% | 258 |
| memlayer (messages only) | 77% | 53% | 27% | 132 |
| keyword search baseline | 45% | 26% | 25% | 60 |
| recent messages baseline | 25% | 1% | 13% | 348 |

By kind of question (answer found):

| System | Current value | Reworded question | Value at a past date | Several values (likes) |
|---|---|---|---|---|
| memlayer (facts + messages) | 100% | 99% | 100% | 100% |
| memlayer (browser chats, facts extracted later) | 100% | 99% | 100% | 100% |
| memlayer (messages only) | 74% | 89% | 88% | 42% |
| keyword search baseline | 62% | 26% | 59% | 28% |
| recent messages baseline | 33% | 33% | 14% | 2% |

- *Answer found*: an answer value is somewhere in the results. *Ranked first*: the first result has it.
- *Outdated value ranked higher*: a value from another time (where the user used to live) appears above the right one, or only outdated values appear.
- *Reworded* questions share no keywords with the message that answers them, so they need search by meaning.
- *memlayer (facts + messages)* is how AI apps connected over MCP use it (they extract facts as they go). *Browser chats, facts extracted later* saves messages first and extracts facts afterwards, as for chats captured by the browser extension; with the ideal extractor the facts are applied in random order, so this row tests the deferred pipeline rather than a model. *Messages only* is the browser extension with no extraction at all.

## Speed and size

One history of 5,000 messages (87,545 tokens), keyword + meaning.

| Save a message | Recall (median) | Recall (95th percentile) | Tokens per recall | Database size |
|---|---|---|---|---|
| 0.32 ms | 24.2 ms | 43.0 ms | 325 | 17.53 MB |

Embedding the whole history for search by meaning took 1.6 s (network time included for remote models).

## Read these numbers with care

- The synthetic users were written by the same people who wrote memlayer. The data is built to test known hard cases (changing facts, reworded questions, distracting small talk), but scores on it aren't comparable with numbers other projects report on their own data.
- Facts are given as an ideal extractor would produce them. Real AI apps will extract some facts wrongly or miss them, so real-world results with facts will be lower.
- For comparison with other systems, run the LoCoMo and LongMemEval adapters (see README).
