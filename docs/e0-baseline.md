# E0 baseline evidence

E0 uses the official local-model starter's agent loop and task bridge with the fixed Qwen endpoint. Keep its prompts, tools, and model settings fixed across both repeats. Run the real model's `kit check` before scoring. The synthetic smoke and MCP results establish the protocol path.

## Measured one-task diagnostic

The `e0-qwen-site-2` rerun used commit `91b0ae2`, kit revision `5cf736f`, and the same `Qwen/Qwen3.8-Flash-Next` settings as the first attempt. After upgrading to WSL 3.0.5 with kernel `6.18.58.1`, Harbor's firewall check passed. The real Qwen build, model, listen, smoke, and MCP checks also passed.

| Task | Score | Input tokens | Output tokens | Agent runtime |
| --- | ---: | ---: | ---: | ---: |
| `data-center-site-model` | 0.000 | 54,061 | 48,340 | 5 min 5 s |

The agent ended normally after eight tool requests. The capture contained no changed deliverable files. The verifier reported `EXTRACTION_FAILED` with `file:no_buildings`. The result is measured, and the pilot still needs a positive score and the remaining planned tasks.

Local evidence is saved in `runs/e0-qwen-site-2/` as `results.json`, `e0-summary.tsv`, `e0-revisions.txt`, and `kit-check.json`.

### Cause of the zero score

After reading `Task.md`, the model spent three consecutive calls entirely on hidden reasoning. The egress log shows three requests of about 1.5 MB of streamed output each, and each request body grew only by the starter's "Continue the task" nudge. The starter drops a turn with no visible text or tool call and ends the run after two nudges, so the agent stopped before writing `submission/model.ifc`.

A replay of that context against the same endpoint reproduced the failure. The saved reasoning was not repetitive: the model tried to solve the full layout by mental arithmetic before calling any tool.

| Settings | Finish | Output tokens | Tool call |
| --- | --- | ---: | --- |
| `xhigh`, 16,000 output | `length` | 16,000 | None |
| `low` or `medium`, 32,000 output | `length` | 32,000 | None |
| `low`, 16,000 output, stronger nudge | `length` | 16,000 | None |
| `low`, `thinking_token_budget` 4,000 | `tool_calls` | 4,093 | `bash` |
| `xhigh` or `medium`, `thinking_token_budget` 8,000 | `tool_calls` | about 8,100 | `bash` |
| Thinking disabled | `tool_calls` | 89 | `bash` |

The endpoint accepts only `xhigh`, `medium`, and `low` for `reasoning_effort`. It refuses the starter's non-Claude default `high` with a 400 that the starter's `drop_effort` pattern does not match. Keep `REASONING_EFFORT` set explicitly.

### First positive score

The `e0-qwen-site-3` run used commit `4951bbe` with `xhigh` effort, a thinking budget of 8,000 tokens, and a 32,000-token output limit. The real Qwen `kit check` passed every stage.

| Task | Score | Constraints | Input tokens | Output tokens | Agent runtime |
| --- | ---: | ---: | ---: | ---: | ---: |
| `data-center-site-model` | 1.000 | 17 of 17 | 17,202,859 | 483,613 | 64 min 2 s |

The verifier reported `FEASIBLE` with seven extracted buildings and passing schema and geometry layers. Its objective fields were 246.4 m of MV cable against a 145.6 m lower bound, 379.0 m of road, and a weighted total of 360.1; the task score is the constraint result. The agent made 171 model requests over 140 trajectory steps. It iterated on layout scripts under `work/` and had not written `model.ifc` 34 minutes in. It first validated a written model at step 75 and finished after rechecking it at step 139. Evidence is saved in `runs/e0-qwen-site-3/`. This one-task run passes the pilot gate, and the remaining E0 tasks and the second repeat are still to run.

### Repeat with the same settings

The `e0-qwen-small-1` run used commit `00c519b` with the same model settings as `e0-qwen-site-3`.

| Task | Score | Input tokens | Output tokens | Agent runtime | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| `data-center-site-model` | 0.000 | 1,937,112 | 139,146 | 19 min 31 s | Ended early with `EXTRACTION_FAILED` and `file:no_buildings` |
| `data-hall-mep-routing` | Unmeasured | – | – | – | The task image did not build |

At step 40, while it was still revising `work/design.py`, the model answered "No response requested." with no tool call. The starter treats any visible text without a tool call as the final answer, so the run ended before the agent wrote `submission/model.ifc`. No compaction occurred. Five replays of the same context, three with an 8,000-token thinking budget and two with 16,000, all returned a tool call, so the early stop is intermittent rather than reproducible. The same settings scored 1.000 and 0.000 on consecutive runs.

The MEP image failed at `pip install` because pypi.org timed out from this network over IPv4 and IPv6, from the host as well as from Docker, while other sites responded.

E0 therefore adds one opt-in starter change: `THINKING_TOKEN_BUDGET` sends vLLM's `thinking_token_budget` request field and is dropped if an endpoint refuses it. With the variable unset, the starter behaves as upstream. E0 uses `xhigh`, a budget of 8,000, and a 32,000-token output limit. Runs before this change are diagnostics and are not part of the E0 repeats.

## Initial infrastructure failure

The `e0-qwen-site-1` diagnostic ran from commit `a1cafa4` with `Qwen/Qwen3.8-Flash-Next` and reasoning effort `xhigh`. The official kit passed build, model connectivity, WebSocket listen, smoke, and MCP checks with the real endpoint.

| Task | Attempts | Measured score | Task token usage | Outcome |
| --- | ---: | --- | --- | --- |
| `data-center-site-model` | 3 | Unmeasured | Unavailable | Harbor's nftables sidecar failed before the agent phase. |

The evaluator counts the unmeasured task as zero in its mean. Docker Desktop's previous WSL kernel lacked `CONFIG_NFT_FIB_INET`, which Harbor needs for its task isolation rules. The WSL update resolved that issue. The MEP task image still needs PyPI connectivity for its pinned dependencies. [Harbor network policy compatibility](https://github.com/harbor-framework/harbor/blob/main/examples/tasks/network-policy-matrix/README.md)

Local evidence is saved under `runs/e0-qwen-site-1/` in `results.json`, `e0-summary.tsv`, `e0-revisions.txt`, and `kit-check.json`. The pilot gate remains open until there are measured results.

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
