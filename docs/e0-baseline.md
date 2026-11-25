# E0 baseline evidence

E0 uses the official local-model starter's agent loop and task bridge with the fixed Qwen endpoint. Keep its prompts, tools, and model settings fixed across both repeats. Run the real model's `kit check` before scoring. The synthetic smoke and MCP results establish the protocol path.

| Task | Discipline | Evidence to examine |
| --- | --- | --- |
| `data-center-site-model` | Civil | Site-model constraints and completeness of the saved IFC |
| `data-hall-mep-routing` | Mechanical | Clearances, clashes, routing completeness, and saved geometry |
| `mv-conveyance-study` | Electrical | Circuit coverage and quantities and costs in the saved workbook |
| `wind-diaphragm-shear` | Structural | Governing loads, units, combinations, and arithmetic |

These four tasks use automated checks. `lv-cable-sizing` uses checks plus a judge, and `engineers-estimate-check` uses a rubric judge. Run those as the optional judge-backed extension using the same E0 runtime, once judge access and cost are confirmed. [PLE dev task manifest](https://github.com/google-research/ple/blob/5cf736f/eval/dev_set.yaml)

## Record observed results

- Use official `results.json` for each task's normalized score, measured status, failure status, elapsed seconds, and input, cache, and output token counts when reported. Record the deployed model and actual judge configuration. A measured zero is a valid score. Treat a missing score or a recorded harness crash or timeout as a failed pilot task. At least one score must exceed zero.
- On applicable design tasks, record `p` as the constraint fraction, `G` as satisfaction of every hard constraint, and `O` or `O′` as the grader's reported objective fields. For the paper's objective-graded items, `s = 0.4p + 0.6G O′`. When the grader exposes only an aggregate score, leave component fields blank. Use cost divided into its certified bound for cost-minimization tasks only when both values are reported. [PLE paper](https://arxiv.org/html/2610.30537v2) · [Kit scoring](https://github.com/google-research/ple/blob/5cf736f/docs/rules.md)
- Review the official verifier output and local task logs after the run. Record observed causes such as superseded source selection, unit mismatch, arithmetic inconsistency, spatial clearance, and early termination with missing files. Record a separate operational failure when the issue is endpoint, container, protocol, or grader related. Where evidence is ambiguous, mark the cause unknown.
- Check the serve log and trajectory for compaction events, context errors, and lost governing facts. Record provider cost when known and keep judge cost separate. For local inference record token usage and runtime even when there is no API charge. Preserve the run logs outside the submission repository.

Use each repeat's TSV and evidence to build a table with task, score, optional `p/G/O′`, tokens, runtime, and failure category. Compare per-task deltas and score spread before attributing an improvement to E1. Keep `--no-export` enabled for experiments.
