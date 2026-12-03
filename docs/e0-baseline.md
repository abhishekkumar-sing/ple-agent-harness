# E0 baseline evidence

E0 is the control that later experiments are compared against. Since 2026-11-28, runs use the same Qwen model through a second endpoint, `:3026`, which serves it as `qwen3.8-flash-next`. Earlier runs used `:3100`, which serves it as `Qwen/Qwen3.8-Flash-Next`; that server went down partway through `e1-recon-full-1b`. It is the official local-model starter at kit revision `5cf736f` with one opt-in change, `THINKING_TOKEN_BUDGET`, run on the local `Qwen/Qwen3.8-Flash-Next` endpoint. E0.1 adds a second opt-in change, `EXIT_CHECKS`. With both variables unset, the starter behaves as upstream.

## Current status (2026-11-27)

| Item | State |
| --- | --- |
| E0 repeats on the `full` suite | 0 of 2. Every run so far is a diagnostic. |
| Pilot gate (`scripts/summarize-e0.py`) | `site` passes, as `e0-qwen-site-3`. `small` fails, as `e0-qwen-small-1`. `full` has not been attempted. |
| Open blocker: PyPI | pypi.org times out from this network over IPv4 and IPv6, so the `data-hall-mep-routing` image cannot build. Retry on another network, then reuse the unchanged image from Docker's cache. Do not edit task Dockerfiles. |
| Open blocker: memory | Docker has 7.4 GiB. `mv-conveyance-study` and `wind-diaphragm-shear` need 8 GB task containers. The planned fix is `memory=11GB` in `.wslconfig`. |
| Open item: judge | `lv-cable-sizing` and `engineers-estimate-check` need a configured judge. |

## Settings and scope

| Setting | E0 | E0.1 |
| --- | --- | --- |
| `REASONING_EFFORT` | `xhigh` | `xhigh` |
| `THINKING_TOKEN_BUDGET` | 8,000 | 8,000 |
| `MAX_OUTPUT_TOKENS` | 32,000 | 32,000 |
| `EXIT_CHECKS` | 0 | 3 |

**Why E0 has a thinking budget.** In `e0-qwen-site-2` the model spent whole calls on hidden reasoning and never acted. That diagnosis is recorded below. The budget is the smallest change that keeps the control runnable on this endpoint.

**Why E0.1 exists.** In `e0-qwen-small-1` the model answered without a tool call in the middle of the task, and the starter ended the run. The exit check targets that one failure mode.

**Effort values.** The endpoint accepts only `xhigh`, `medium`, and `low` for `reasoning_effort`. It refuses the starter's non-Claude default, `high`, with a 400, and the kit counts a 400 as a harness failure. `scripts/run-e0.sh` therefore sends one probe request with the configured settings before `kit check`, and stops if the request is refused.

The `full` suite covers four disciplines, and every task in it is graded by automated checks. [PLE dev task manifest](https://github.com/google-research/ple/blob/5cf736f/eval/dev_set.yaml)

| Task | Discipline | Evidence to examine |
| --- | --- | --- |
| `data-center-site-model` | Civil | Site-model constraints and the completeness of the saved IFC |
| `data-hall-mep-routing` | Mechanical | Clearances, clashes, routing completeness, and saved geometry |
| `mv-conveyance-study` | Electrical | Circuit coverage, quantities, and costs in the saved workbook |
| `wind-diaphragm-shear` | Structural | Governing loads, units, combinations, and arithmetic |

`lv-cable-sizing` is graded by checks plus a judge, and `engineers-estimate-check` by a rubric judge. They form an optional extension once judge access and cost are confirmed.

## Diagnostic runs

All the runs below are diagnostics, listed in the order they ran. Evidence for each is in `runs/<run>/`. The E0.1 runs keep their original directory names, `e1-qwen-site-*`.

| Run | Commit | Setting | Task | Score | Input tokens | Output tokens | Runtime | Outcome |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `e0-qwen-site-1` | `4996c82` | Upstream, `xhigh`, 16k output | site | Unmeasured | – | – | – | Harbor's firewall sidecar failed, 3 attempts |
| `e0-qwen-site-2` | `b28f0b0` | Upstream, `xhigh`, 16k output | site | 0.000 | 54,061 | 48,340 | 5 min | Hidden reasoning used whole calls; no deliverable |
| `e0-qwen-site-3` | `58c754b` | E0 | site | 1.000 | 17,202,859 | 483,613 | 64 min | 17 of 17 constraints, `FEASIBLE` |
| `e0-qwen-small-1` | `60c9846` | E0 | site | 0.000 | 1,937,112 | 139,146 | 20 min | Text answer with no tool call at step 40; no deliverable |
| `e0-qwen-small-1` | `60c9846` | E0 | MEP | Unmeasured | – | – | – | Task image did not build: PyPI unreachable |
| `e1-qwen-site-1` | `6febfbc` | E0.1 | site | 0.000 | 28,082,817 | 948,853 | 109 min | IFC written but invalid: `no_body` for all 7 buildings |
| `e1-qwen-site-2` | `6febfbc` | E0.1 | site | 1.000 | 17,044,578 | 365,696 | 39 min | Passed |
| `e1-qwen-site-3` | `6febfbc` | E0.1 | site | – | – | – | – | Stopped when the Claude Code session ended |
| `e1-qwen-site-4` | `2fff3b6` | E0.1 | site | 0.000 | 36,770,524 | 517,701 | 77 min | IFC written but invalid: `SEMANTICS_INVALID`, empty storey elevations. One exit check at turn 134; the model resumed tool use |

### `e0-qwen-site-1`: firewall sidecar

Docker Desktop's earlier WSL kernel lacked `CONFIG_NFT_FIB_INET`, which Harbor needs for its task isolation rules. Upgrading to WSL 3.0.5 with kernel `6.18.58.1` resolved it. [Harbor network policy compatibility](https://github.com/harbor-framework/harbor/blob/main/examples/tasks/network-policy-matrix/README.md)

### `e0-qwen-site-2`: reasoning used whole calls

After reading `Task.md`, the model spent three consecutive calls entirely on hidden reasoning. Each request body grew only by the starter's "Continue the task" nudge. The starter does not keep a turn that has no visible text and no tool call, and it ends the run after two nudges. So the run ended before the agent wrote `submission/model.ifc`.

A replay of that context against the same endpoint reproduced the failure. The model was solving the whole layout by mental arithmetic, not looping.

| Settings | Finish | Output tokens | Tool call |
| --- | --- | ---: | --- |
| `xhigh`, 16,000 output | `length` | 16,000 | None |
| `low` or `medium`, 32,000 output | `length` | 32,000 | None |
| `low`, 16,000 output, stronger nudge | `length` | 16,000 | None |
| `low`, `thinking_token_budget` 4,000 | `tool_calls` | 4,093 | `bash` |
| `xhigh` or `medium`, `thinking_token_budget` 8,000 | `tool_calls` | about 8,100 | `bash` |
| Thinking disabled | `tool_calls` | 89 | `bash` |

### `e0-qwen-small-1`: text answer mid-task

At step 40, while the model was still revising `work/design.py`, it answered "No response requested." with no tool call. The starter treats any visible text without a tool call as the final answer, so the run ended before the deliverable existed. No compaction occurred. Five replays of the same context returned a tool call every time, so the stop is intermittent. The same E0 settings scored 1.000 in `e0-qwen-site-3` and 0.000 here.

### `e1-qwen-site-1`: invalid hand-written IFC

The task container has no IFC library, so the agent writes the STEP text itself. Each `IfcBuilding` it wrote had 11 attributes instead of IFC4's 12. That put the shape where the object placement belongs, and the grader found no body for any building. The agent's own parser had the same off-by-one, so its self-check passed. The task's `docs/example.ifc` shows the correct layout. The exit check worked as intended here: the agent wrote and checked the file before finishing. But it cannot catch a deliverable that is wrong.

`e1-qwen-site-4` repeated the bug in another entity. Each `IfcBuildingStorey` had 11 attributes instead of 10, which left the `Elevation` slot empty, and the grader failed the semantic gate for both data halls. Two of the three completed E0.1 runs therefore failed on the same thing: hand-written STEP records whose attribute counts differ from the task's `docs/example.ifc`.

### `e1-qwen-site-4`: compaction never worked

The run logged 106 context events: 52 cuts of old tool results, 1 successful compaction, and 53 compaction attempts that ended with "the notes came back empty". The starter compacts by asking the model for notes with tools refused. Qwen read "Write notes" as an instruction to save a file. Its reasoning ended with "Let me write a NOTES.md file", the refused tool call was removed, and the reply was empty. Each failed attempt re-sent the whole context, and the next turns stayed near the 90k threshold. That explains much of the 36.8M input tokens.

Replays of the notes request on this run's context returned empty text in 4 of 4 tries with the upstream wording. With "Answer with notes, as the text of this reply (do not call a tool or write a file)" they returned 5,900 to 7,300 characters of notes in 3 of 3 tries. `SUMMARY_PROMPT` in `serve.py` now uses that wording. Every run before this change had broken compaction. A failed notes call now also delays the next one by 5 turns, doubling with each consecutive failure up to 40, unless the context is actually full.

## What two repeats can show

One task scored 1.000 and 0.000 under identical settings, in both E0 and E0.1. Two repeats per task cannot separate an experiment's effect from that spread. Treat a two-repeat score delta as suggestive, and back it with counts of the failure itself:

- **E0.1 log lines.** Count the `exit_check sent=` and `exit_check outcome=` lines that `serve.py` writes to `agent/ple-agent-harness.txt`.
- **Final answers.** For each final answer, record whether the deliverable existed and the step it came at.
- **Replays.** Replay a decision point where a run stopped, such as step 40 of `e0-qwen-small-1`, many times with and without the change, using `scripts/replay-turn.py`.

## Recording results

`scripts/run-e0.sh` runs `scripts/summarize-e0.py`. That script is the source of truth for the per-task TSV (score, status, tokens, runtime, trial) and for the pilot gate. Record by hand only what it does not capture:

- **Failure category**, chosen from one of these: `no_deliverable`, `early_stop`, `invalid_format`, `constraint_violation`, `infrastructure`, `unknown`. A run under `infrastructure` was not started by the agent, so keep it out of comparisons between experiments.
- **Objective components.** Record `p`, `G`, and `O′` when the grader reports them. Leave them blank when it reports only a score. The definitions are in [kit scoring](https://github.com/google-research/ple/blob/5cf736f/docs/rules.md).
- **Run events.** Record compaction events, context errors, and the deployed model and judge. For local inference, record tokens and runtime even though there is no charge.

Keep `--no-export` on for experiments, and keep run logs out of the submission repository.
