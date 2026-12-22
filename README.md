# ThesisLock

**Let AI edit your sentences, not your facts.**

[简体中文](https://github.com/Bayson-create/thesislock/blob/main/README.zh-CN.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Bayson-create/thesislock/main/docs/assets/editor-dark.png">
  <img alt="A rewrite changed 0.3 °C to 0.2 °C. ThesisLock shows both values in one column and offers no accept button." src="https://raw.githubusercontent.com/Bayson-create/thesislock/main/docs/assets/editor-light.png">
</picture>

```bash
pip install thesislock
thesislock serve --demo
# open http://127.0.0.1:8765
```

No account and no API key. The demo is a fictional thesis and nothing is stored.

## What it does

You ask an AI to polish a sentence. It reads better, and `0.3 °C` has become `0.2 °C`.

ThesisLock compares every rewrite with the original before it reaches your text:

| Verdict | Meaning | Accept |
|---|---|---|
| **Facts kept** | Every recognised number, unit, citation, formula, cross-reference, link and figure is still there | One click |
| **Check meaning** | The facts are there, but a negation, a hedge, a cause, a scope, a bound, a direction, a name or the order changed | Only after you confirm |
| **Facts changed** | A fact is missing, new or different | Not possible |

The check is deterministic code, not a second model. The server applies it again at the moment you accept.

- **Works with any AI.** Copy the prompt, paste the answer. Or connect an OpenAI-compatible endpoint, including a local one.
- **Markdown, LaTeX and BibTeX**, in English and Chinese. Import and export a zip.
- **26 writing rules** for citations, structure and style. Many have an automatic fix, and every fix must pass the lock.
- **Every save is a version.** Compare and restore. A conflict never overwrites silently.
- **DOI lookup** at Crossref, only when you press the button, and only for an exact title and year.
- **A checklist that admits what it cannot judge.** It gives no score.

## In the terminal and in CI

```bash
thesislock guard before.md after.md     # exit code 1 if facts changed
thesislock check thesis/                # text, --format json or --format sarif
```

```yaml
- uses: Bayson-create/thesislock@v0.1.0
  with:
    path: thesis
```

## How good is the lock?

Three quarters of the changes, not all of them. Measured on labelled sentence pairs in [`evals/`](https://github.com/Bayson-create/thesislock/blob/main/evals/README.md):

| Set | Changes caught | Harmless edits flagged |
|---|---|---|
| **Blind** (written by a separate AI model session, measured once, never tuned on) | **38 of 50 (76%)** | **13 of 50 (26%)**, 4 of them blocked |
| Independent (two other AI sessions, later used for tuning) | 100 of 100 | 12 of 100, none blocked |
| Development and held out (by the author) | 68 of 69 | 0 of 36 |

Trust the first row. On its author's own sentences the first version caught 38 of 39; on a stranger's, 37 of 50. All pairs were written by AI models, so real edits may differ.

What it misses are changes that need understanding: who did what to whom, a plausible but wrong synonym, a condition that quietly disappears, “after 7 days” turned into “within 7 days”. **"Facts kept" means "nothing recognisable changed". Read the sentence before you accept it.**

## What it does not do

- It is version 0.1. Keep your own backup.
- It does not compile PDFs and has no real-time collaboration.
- It cannot know whether a fact is true, only whether a rewrite changed it.
- It has no login. Keep it on your own machine.

## Use your own model

```bash
export THESISLOCK_MODEL=your-model
export THESISLOCK_BASE_URL=http://127.0.0.1:11434/v1   # default: https://api.openai.com/v1
export THESISLOCK_API_KEY=...                          # if the endpoint needs one
thesislock serve
```

The key is read from the environment only. It is never stored, shown or logged. The passage you send, with 800 characters of context on each side, goes to that endpoint; a review sends the open file, up to about 48,000 characters.

Your work is stored in `~/.thesislock/thesislock.db`. Set `THESISLOCK_HOME` to move it.

## From source

Needs Python 3.10 or newer and Node 22 or newer.

```bash
git clone https://github.com/Bayson-create/thesislock && cd thesislock
(cd web && npm ci && npm run build)
pip install -e ".[dev]"
pytest
```

[Architecture](https://github.com/Bayson-create/thesislock/blob/main/docs/ARCHITECTURE.md) · [Decisions](https://github.com/Bayson-create/thesislock/blob/main/docs/DECISIONS.md) · [Threat model](https://github.com/Bayson-create/thesislock/blob/main/docs/THREAT_MODEL.md) · [Contributing](https://github.com/Bayson-create/thesislock/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/Bayson-create/thesislock/blob/main/CHANGELOG.md)

MIT licensed. Bundled fonts and libraries keep their own licences.
