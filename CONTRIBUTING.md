# Contributing

Issues and pull requests are welcome in English or Chinese.

```bash
(cd web && npm ci && npm run build)
pip install -e ".[dev]"
playwright install chromium

ruff check . && ruff format --check .
mypy
pytest --cov          # unit, property and security tests
pytest -m e2e         # the core flow in a browser
(cd web && npm test)
```

## Most wanted

**Sentence pairs that the lock gets wrong.** Open an issue with the original, the rewrite and the verdict you expected. Do not send text you may not publish.

## Rules for changes

- A bug fix comes with a test that fails without it.
- `core` stays pure: no files, no network, no clock.
- Every automatic fix must pass the lock. A test checks this.
- Do not tune the lock on `evals/heldout.jsonl`. Add new pairs instead.
- Every text exists in English and Chinese. A missing key fails the build.
- Pages carry no instructions on how to use them. If a control needs an explanation, change the control.
- A new dependency needs a reason in `docs/DECISIONS.md`.
