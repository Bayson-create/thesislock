"""Measure the fact lock on the labelled sentence pairs in this folder.

    python evals/run.py [--split NAME] [--write]

"Detected" means the lock did not wave the edit through: blocked or sent to the author for confirmation.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
# "blind" is the honest number: nobody may tune the lock on it.
SPLITS = ["dev", "heldout", "independent", "blind"]
sys.path.insert(0, str(HERE.parent / "src"))

from thesislock.core.lock import compare  # noqa: E402


def evaluate(split: str) -> dict[str, object]:
    rows = [json.loads(line) for line in (HERE / f"{split}.jsonl").read_text("utf-8").splitlines()]
    verdicts = [(row, compare(row["before"], row["after"]).verdict) for row in rows]
    changed = [(r, v) for r, v in verdicts if r["label"] != "safe"]
    safe = [(r, v) for r, v in verdicts if r["label"] == "safe"]
    facts = [(r, v) for r, v in verdicts if r["label"] == "fact"]
    detected = [r for r, v in changed if v != "kept"]
    alarms = [r for r, v in safe if v != "kept"]
    return {
        "split": split,
        "pairs": len(rows),
        "changed": len(changed),
        "safe": len(safe),
        "recall": round(len(detected) / len(changed), 3),
        "precision": round(len(detected) / (len(detected) + len(alarms)), 3),
        "fact_changes_blocked": f"{sum(v == 'blocked' for _, v in facts)}/{len(facts)}",
        "safe_edits_blocked": f"{sum(v == 'blocked' for _, v in safe)}/{len(safe)}",
        "safe_edits_needing_confirmation": f"{sum(v == 'confirm' for _, v in safe)}/{len(safe)}",
        "missed": [r["id"] for r, v in changed if v == "kept"],
        "false_alarms": [f"{r['id']} ({v})" for r, v in safe if v != "kept"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=SPLITS)
    parser.add_argument("--write", action="store_true", help="update evals/results.json")
    args = parser.parse_args()
    results = [evaluate(s) for s in ([args.split] if args.split else SPLITS)]
    text = json.dumps(results, ensure_ascii=False, indent=2)
    print(text)
    if args.write:
        (HERE / "results.json").write_text(text + "\n", "utf-8", newline="\n")


if __name__ == "__main__":
    main()
