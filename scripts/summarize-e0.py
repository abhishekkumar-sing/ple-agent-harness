"""Summarize observed evaluator results and enforce the E0 pilot gate."""

import argparse
import csv
import json
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--tasks", required=True, help="Comma-separated expected task IDs")
    args = parser.parse_args()

    saved = json.loads(args.results.read_text(encoding="utf-8"))
    expected = args.tasks.split(",")
    rows = {row["id"]: row for row in saved["tasks"]}
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("task", "score", "status", "input_tokens", "cache_tokens",
                     "output_tokens", "runtime_s", "trial"))
    passed = len(rows) == len(saved["tasks"]) == len(expected)
    positive = False
    for task in expected:
        row = rows.get(task, {})
        score = row.get("score") if row.get("measured") else None
        usable = type(score) in (int, float) and 0 <= score <= 1
        tokens = row.get("tokens") or {}
        writer.writerow((task, score, row.get("status", "missing"),
                         tokens.get("input"), tokens.get("cache"), tokens.get("output"),
                         row.get("seconds"), row.get("trial")))
        passed &= usable and row.get("kind") == "ok"
        positive |= usable and score > 0

    passed &= positive
    print(f"E0 pilot gate: {'PASS' if passed else 'FAIL'}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
