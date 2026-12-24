# Contributing

Bug reports and fixes are welcome. **Never put real memories, chats or keys in an issue**: use made-up ones. For a security
problem, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Run the tests

```bash
uv venv && uv pip install -e ".[all,dev]"
```

```bash
.venv/bin/python -m pytest -q
```

The browser extension has its own end-to-end test, which needs Node.js and Playwright:

```bash
PYTHON=.venv/bin/python node tests/browser/extension.e2e.js
```

Releasing to PyPI and the Chrome Web Store is described in [docs/PUBLISHING.md](docs/PUBLISHING.md).

The most common thing to break is a chat site changing its page. Everything site-specific is in
[extension/adapters.js](extension/adapters.js), which is a good first fix.

## What comes next

- A faster index for search by meaning, past about 100,000 memories
- Optional summaries written by an AI model (today's summaries are structured lists of facts)
- Optional hosted sync relay, for people without a synced folder
- Firefox and Safari versions of the extension; Chrome Web Store listing
- Publish LoCoMo results
- Measure answer accuracy end to end with a model writing and grading answers

By contributing, you agree that your work is licensed under the [Apache License 2.0](LICENSE).
