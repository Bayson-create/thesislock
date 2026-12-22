# Evaluation of the fact lock

105 sentence pairs, English and Chinese. Each line has `before`, `after`, a `label` and a `note` on what was changed.

| Label | Meaning | Correct verdict |
|---|---|---|
| `fact` | A number, unit, citation, formula, reference or link was changed | blocked or confirm |
| `meaning` | The facts are the same, the claim is not | blocked or confirm |
| `safe` | A faithful rewrite | kept |

Run it with `python evals/run.py`. A test fails if the results differ from `results.json`.

## How the data was made

- One author, an AI coding assistant working on this project, wrote both the pairs and the lock. No outside annotator checked the labels.
- All pairs were committed before the first line of the lock. See the first commit of this repository.
- `dev.jsonl` was open during development. `heldout.jsonl` was run once after the lock was finished, without changes in response. That run gave 38 of 39 changes caught and 0 of 20 false alarms.
- Later changes to the lock came from the demo thesis and unit tests: clock times, compound units such as `L/m²`, a few Chinese direction verbs. The held-out result did not change.

## What the numbers do not show

- The pairs are single, short sentences. Long passages have more chances for a miss or a false alarm.
- The author knew which kinds of change the lock would look for. Real model errors may be of other kinds.
- A held-out set can only be used once. Now that its miss is published, changes that fix it need new data.

Pairs from real rewrites, with permission of their author, are the most useful contribution to this project.
