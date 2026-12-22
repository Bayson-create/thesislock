# Architecture

[简体中文](ARCHITECTURE.zh-CN.md)

```mermaid
flowchart LR
  web[React client] -->|HTTP on 127.0.0.1| api
  cli --> core
  cli -->|serve| api
  api --> service
  subgraph app
    service --> store[(SQLite)]
    service --> archive
    service -.->|on request| crossref
    service -.->|on request| model
  end
  service --> core
```

| Layer | Holds | May import |
|---|---|---|
| `core` | `lock`, `anchor`, `rules`, `rubric`, `bib`. Pure functions, no input or output | nothing outside `core` |
| `app` | use cases, SQLite, zip, Crossref, model | `core` |
| `api`, `cli` | validation, headers, output formats | `app`, `core` |

`tests/test_core.py` parses the imports and fails when a layer reaches outwards.

## The path of a rewrite

1. The client sends a selection as offsets, with the version of the file it saw.
2. The service refuses if that version is no longer current. Otherwise it stores the original passage, the rewrite and the offset.
3. `core.lock.compare` returns a verdict with every fact and its position. The client uses the positions to draw both sides in aligned columns.
4. On accept, the service runs `compare` again. A blocked rewrite is refused whatever the client sends. A rewrite whose meaning may have changed needs `confirm: true`.
5. `core.anchor.locate` finds the passage. If the file has changed since, the passage must occur exactly once. Ambiguous or missing means refused, never guessed.
6. The new text, its version and the state of the suggestion are written in one transaction.

A rewrite from a model takes the same path as one pasted by hand. The model can only propose.

## The lock

`protected_tokens` scans in a fixed order: math, figures, links, citations, references, dates, times, numbers, number words. Whatever a step recognises is blanked, so `2020` in `[@smith2020]` is not also a number. Values are normalised: `1,240` equals `1240`, `5 ms to 10 ms` equals `5–10 ms`, `百分之十五` equals `15%`.

Both sides are compared as multisets, so reordering a sentence is allowed. If the order of numbers or citations changes, the verdict is “confirm”, because “A took 5 s, B took 9 s” may have become its opposite.

`meaning_risks` counts negations and compares the categories of hedges, causes, scopes, bounds, directions, effects, statistics and names. It also looks for two things that traded places, for one changed Chinese character in a name, and for content that appeared or vanished. These checks are heuristics. [`evals/`](../evals/README.md) records how often they fail.

## Data

`projects` → `files` → `versions` and `suggestions`, with cascading deletes. A file holds its current text and version number. Every write adds a row to `versions`; a restore is a new version, so nothing is ever rewritten.

Python counts code points and JavaScript counts UTF-16 units. The client converts at its border (`web/src/text.ts`).

## Wording

Terminal and page read the same `messages.json`. Page texts live in `web/src/i18n.ts`, where the Chinese dictionary is typed by the keys of the English one. A missing key fails the build.
