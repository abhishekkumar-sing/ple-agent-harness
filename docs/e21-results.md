# E2.1 results

E2.1 is E2 plus the probe's clash and stale-script checks, the checklist seed and reminder, probes on first save and every 15 turns, and the drawing-crop and rendered-preview rules. The run is `e21-nrl-qwen-2` at commit `e1aa0c9` on `Qwen/Qwen3.8-Flash-Next` (`:3100`, 500k context), with `OFFLOAD_OBS=0`. Evidence is in `runs/e21-nrl-qwen-2/`. The rubric tasks ran after it as `rubric-nrl-qwen-1`, judged by the same model through the judge proxy.

## Scores

| Task | E1 | E2 | E2.1 | E2 runtime | E2.1 runtime |
| --- | ---: | ---: | ---: | ---: | ---: |
| `data-hall-mep-routing` | 0.000 | 0.000 | 0.000 | 209 min | 91 min |
| `mv-conveyance-study` | 0.188 | 0.234 | 0.263 | 354 min | 154 min |
| `wind-diaphragm-shear` | 0.311 | 0.219 (server outage) | 0.263 (outage, then a rotated key) | 245 min | 204 min |

Both structural runs were cut short, so neither is a clean measurement. In E2.1 the model server restarted at about 3.4 hours; the harness retried as designed, then received `401` because the key had rotated, and stopped before its exit check.

| Rubric task | Discipline | Score | Runtime |
| --- | --- | ---: | ---: |
| `solar-supplemental-review` | Electrical | 1.000 (77 of 77) | 20 min |
| `fire-test-validation-memo` | Mechanical | 0.303 (63 of 208) | 89 min |
| `engineers-estimate-check` | Civil | 0.109 (5 of 46) | 27 min |

The official task score is `reward.txt`, which Harbor records as `verifier_result.rewards.reward` and `eval/run.py` reads. It follows `s = 0.4 p + 0.6 G O'` (`docs/rules.md` in the kit). `reward.delivered.txt` (0.093 electrical, 0.174 structural) is the grader's own number and is not used.

## Compaction

Failure rates count every notes call, successful or empty.

| Task | Notes calls | Empty | Rate |
| --- | ---: | ---: | ---: |
| `data-hall-mep-routing` | 12 | 2 | 17% |
| `mv-conveyance-study` | 24 | 8 | 33% |
| `wind-diaphragm-shear` | 29 | 14 | 48% |
| E2.1 total | 65 | 24 | 37% |
| `engineers-estimate-check` | 5 | 2 | 40% |

Cause, reproduced with `scripts/replay-turn.py --notes --raw` at the estimate's first failed call (step 82, the harness's notes settings: `xhigh`, thinking budget 2,000): the model drafts its notes inside its reasoning, reaches the thinking budget mid-sentence, and after the forced end of thinking emits `"\n\n"` and stops (`finish=stop`, 2,085 output tokens, no tool calls). `visible()` strips it to nothing. The judge's one-character answer (4,003 output tokens against a 4,000 budget) is the same failure.

## What limited each score

- Electrical and structural: no item met every hard constraint (`G = 0` on all items), so only `0.4 p` was paid. Structural's design objective was 0.72 and paid nothing.
- Mechanical: 6 hard clashes (151 in E2) fail the clash gate; 15 clear-height and 25 tray-stack-headroom violations; routes 33.5% over the optimum.
- Electrical cost families (`S01`–`S03`, `S05`, `S06` scored 0; 0.6 in E2): the take-off priced concrete, manholes, ground and tape at $0 material, left out the cable-pulling labor line, and used codes no project document defines (`PIT-HDD`, `STRING-L`). The recommended alternatives' labor and material fell far outside the 3% tolerance. The task accepts formulas without cached values, so the probe's uncached-formula defect does not apply to it.
- Fire memo: the agent saved both deliverables under `/app/output`, outside its workdir `/app/files`; the grader found no `output/` and graded the final message alone. The probe counted `/app/output` as a deliverable root and reported 0 defects.
- Estimate: the agent's structure take-off lists 10 manholes but bills 14 (`S-1`…`S-14`, whose `S-3`, `S-5`, `S-9`, `S-13` are curb inlets on C-8); the same count is in its reasoning at step 82, before either empty notes call.
