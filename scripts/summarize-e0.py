"""Summarize observed evaluator results and enforce the E0 pilot gate.

Writes one TSV row per task with its score, tokens and runtime, plus harness
counts read from the trial's agent log: exit checks sent and resumed, accepted
final answers, compactions that succeeded or came back empty, and probe runs
with the last defect count. On stderr it prints the gate and the mean weighted
to the hidden test mix (23 mechanical, 18 electrical, 9 civil, 6 structural),
over the disciplines present.
"""

import argparse
import csv
import json
from pathlib import Path
import re
import sys

import yaml

HIDDEN_MIX = {"Mechanical": 23, "Electrical": 18, "Civil": 9, "Structural": 6}


def harness_counts(log: Path) -> dict[str, int | None]:
    """Counts harness events in a trial's agent log; empty when there is none."""
    keys = ("exit_checks", "resumed", "accepted_final", "compactions_ok", "compactions_empty",
            "probes", "last_defects")
    if not log.exists():
        return dict.fromkeys(keys)
    text = log.read_text(encoding="utf-8", errors="replace")
    defects = re.findall(r"^harness: probe chars=\d+ defects=(\d+)", text, re.M)
    return {
        "exit_checks": len(re.findall(r"^harness: exit_check sent=", text, re.M)),
        "resumed": len(re.findall(r"^harness: exit_check outcome=resumed_tools", text, re.M)),
        "accepted_final": len(re.findall(r"^harness: exit_check outcome=accepted_final", text, re.M)),
        "compactions_ok": len(re.findall(r"^harness: context: replaced \d+ messages with notes", text, re.M)),
        "compactions_empty": len(re.findall(r"^harness: context: the notes came back empty", text, re.M)),
        "probes": len(re.findall(r"^harness: probe chars=", text, re.M)),
        "last_defects": int(defects[-1]) if defects else None,
    }


def weighted_mean(scores: dict[str, float], disciplines: dict[str, str]) -> tuple[float | None, str]:
    """Mean of per-discipline means, weighted by HIDDEN_MIX over those present."""
    by = {}
    for task, score in scores.items():
        by.setdefault(disciplines.get(task, "?"), []).append(score)
    means = {d: sum(v) / len(v) for d, v in by.items() if d in HIDDEN_MIX}
    if not means:
        return None, "no task with a known discipline"
    weight = sum(HIDDEN_MIX[d] for d in means)
    missing = [d for d in HIDDEN_MIX if d not in means]
    note = ", ".join(f"{d} {m:.3f}" for d, m in sorted(means.items()))
    return sum(HIDDEN_MIX[d] * m for d, m in means.items()) / weight, note + (
        f"; missing {', '.join(missing)}" if missing else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--tasks", required=True, help="Comma-separated expected task IDs")
    parser.add_argument("--dev-set", type=Path,
                        default=Path(__file__).resolve().parent.parent.parent / "ple" / "eval" / "dev_set.yaml")
    args = parser.parse_args()

    saved = json.loads(args.results.read_text(encoding="utf-8"))
    disciplines = {t["id"]: t["domain"].split()[0] for t in yaml.safe_load(args.dev_set.read_text())["tasks"]}
    expected = args.tasks.split(",")
    rows = {row["id"]: row for row in saved["tasks"]}
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    counts_keys = ("exit_checks", "resumed", "accepted_final", "compactions_ok", "compactions_empty",
                   "probes", "last_defects")
    writer.writerow(("task", "discipline", "score", "status", "input_tokens", "cache_tokens",
                     "output_tokens", "runtime_s", "trial") + counts_keys)
    passed = len(rows) == len(saved["tasks"]) == len(expected)
    positive = False
    scores = {}
    for task in expected:
        row = rows.get(task, {})
        score = row.get("score") if row.get("measured") else None
        usable = type(score) in (int, float) and 0 <= score <= 1
        tokens = row.get("tokens") or {}
        trial = row.get("trial")
        counts = harness_counts(args.results.parent / trial / "agent" / "ple-agent-harness.txt") if trial else {}
        writer.writerow((task, disciplines.get(task), score, row.get("status", "missing"),
                         tokens.get("input"), tokens.get("cache"), tokens.get("output"),
                         row.get("seconds"), trial) + tuple(counts.get(k) for k in counts_keys))
        passed &= usable and row.get("kind") == "ok"
        positive |= usable and score > 0
        if usable:
            scores[task] = score

    passed &= positive
    mean, note = weighted_mean(scores, disciplines)
    print(f"hidden-mix weighted mean: {'n/a' if mean is None else f'{mean:.3f}'} ({note})", file=sys.stderr)
    print(f"E0 pilot gate: {'PASS' if passed else 'FAIL'}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
