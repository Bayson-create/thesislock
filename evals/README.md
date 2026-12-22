# Evaluation of the fact lock

405 sentence pairs, English and Chinese. Each line has `before`, `after`, a `label` and a `note` on what was changed.

| Label | Meaning | Correct verdict |
|---|---|---|
| `fact` | A number, unit, citation, formula, reference or link was changed | blocked or confirm |
| `meaning` | The facts are the same, the claim is not | blocked or confirm |
| `changed` | One of the two above, not told apart (independent sets) | blocked or confirm |
| `safe` | A faithful rewrite | kept |

Run it with `python evals/run.py`. A test fails if the results differ from `results.json`.

## How the data was made

| File | Author | Use |
|---|---|---|
| `dev.jsonl` | The author of the lock, before the lock existed | Tuning |
| `heldout.jsonl` | The author of the lock, before the lock existed | First check. 38 of 39 caught, 0 of 20 false alarms |
| `independent.jsonl` | Two writers who had not seen the lock, 100 pairs each | Tuning, after one measurement each |
| `blind.jsonl` | A third such writer, 100 pairs | Measured once after the last rule change. **Never tune on it** |

All writers were AI models. The three independent ones worked in separate contexts and were told not to open this repository. Each checked its own labels; no human annotator did.

## What happened

| Measured at first sight | Changes caught | Harmless edits flagged | of these blocked |
|---|---|---|---|
| Held out (own author) | 38 of 39 | 0 of 20 | 0 |
| Independent, pairs 1–100 | 37 of 50 | 15 of 50 | 4 |
| Independent, pairs 101–200, after fixing the first hundred | 39 of 50 | 22 of 50 | 8 |
| Blind, after fixing both | 38 of 50 | 13 of 50 | 4 |

The lock looked almost perfect on sentences by its own author. It never was. Each round of tuning reached 100% on the known pairs, while the rate on new pairs stayed near three in four. That is the level to expect. More rules will not lift it much; what they missed needs an understanding of the sentence.

Pairs from real rewrites, with permission of their author, are the most useful contribution to this project.
