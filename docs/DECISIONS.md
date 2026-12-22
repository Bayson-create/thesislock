# Decisions

Each entry says what was chosen, what else was considered, and what it costs.

## 1. Deterministic lock instead of a second model

A model that checks a model gives different answers on different days and cannot be tested line by line. Patterns can. The cost: the lock only knows the kinds of change it was written for. Known misses are published in `evals/`.

## 2. Three verdicts instead of a score

A changed number is never acceptable, so it is blocked. A changed hedge may be intended, so the author decides. A percentage would hide that difference.

## 3. Refuse instead of guess

When a passage occurs twice or has changed, accepting fails with a reason. Fuzzy matching would sometimes edit the wrong sentence, and the author might never notice.

## 4. Existing tools

| Tool | Licence | Why not built on it |
|---|---|---|
| Overleaf | AGPL-3.0 | Collaborative LaTeX compiler. A different product, and its licence would extend to this one |
| Vale, textlint | MIT | Good prose linters. They judge one text and do not compare two versions, which is the point here |
| CodeMirror 6 | MIT | Used as the editor |

The rules in `core/rules.py` are few and tied to theses. For house styles, run Vale next to ThesisLock.

## 5. SQLite from the standard library

One user, one machine. One connection behind a lock is enough. Moving to several users would need a login first.

## 6. Own zip body instead of a form upload

`POST /api/import` takes the raw zip. That avoids a multipart parser as a dependency, and the size limit applies while the body arrives.

## 7. The web client ships inside the wheel

`pip install` is enough, without Node. The cost: the built files are not in Git, so a checkout needs one build step.

## 8. The checklist does not judge quality

Whether a contribution is new or a source supports a claim needs a reader. The checklist lists these items as “not judged”.

## 9. English spelling, one variant

Mixed spelling is reported as a hint. ThesisLock proposes the variant the thesis already uses more often and has no opinion about which is right.
