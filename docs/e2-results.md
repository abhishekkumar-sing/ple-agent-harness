# E2 results

E2 is E1 plus `VERIFY`. When an exit check fires, the harness runs a read-only probe over the saved deliverables and appends its report. The system prompt gains rules for a checklist in `/tmp/checklist.md`, measuring against a known quantity, spacing counts, the governing criterion, cached formula values, and backups. A warning arrives with 15 minutes left. Recon covers the project roots and skips task tool servers.

The run is `e2-verify-1` at commit `4c9345c` on `qwen3.8-flash-next` at `:3026`, with the same model settings as E1. Evidence is in `runs/e2-verify-1/`.

## Scores

| Task | E1 | E2 | Input tokens | Output tokens | Runtime | Valid |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `data-hall-mep-routing` | 0.000 | 0.000 | 24,550,942 | 701,823 | 209 min | Yes |
| `mv-conveyance-study` | 0.188 | 0.234 | 70,114,522 | 1,151,046 | 354 min | Yes |
| `wind-diaphragm-shear` | 0.311 | 0.219 | 38,812,125 | 761,631 | 245 min | No; the model server went down mid-run |

No hard gate passed in E2. E2 ran three tasks and left out civil: `data-center-site-model` scored 1.000 in E0, E0.1 and E1, where the four-discipline hidden-mix mean was 0.254 (`docs/e1-results.md`). The E2 summary's weighted mean, 0.118, covers mechanical, electrical and structural only and is not comparable. On the two valid tasks, E2 removed the specific failure each one had in E1, and the task now fails on the next one.

## Mechanical: the unit error is fixed; clashes are the new gate failure

| | E1 | E2 |
| --- | --- | --- |
| Routed length measured by the grader | 132 mm | 237,141 mm (optimum 260,602 mm) |
| Connectivity gate | Failed | Passed |
| Hard-clash gate | Passed (0) | Failed (151 clashes, 63.7 per 100 m of route) |
| Rule violations | 23 clear height | 24 clear height and 5 tray-stack headroom |

The agent created `/tmp/checklist.md` about 2.3 hours in. Item two was the units contract: "IFC4, mm project units, placement translations in METRES". All 37 items were still unticked about an hour later. One exit check fired with 174 minutes left; the probe returned 788 characters and the agent resumed tool use. The agent's own `reconciliation.json` reported "hard_clashes_over_2mm: 0" against the grader's 151, so its clash check disagreed with the grader, as its scale check had in E1. The probe did not measure clashes in E2.

Since then, with E2.1's clash check, the agent's model was rebuilt by running its saved `solution.py` (the run saved no IFC). Every counting mode finds no overlap over 2 mm: the probe's intersection test of flow elements, all MEP elements, all 410 solids against each other at 0 mm, collision with touching counted, and plain bounding boxes. The grader's output gives only the count (151, 63.7 per 100 m) and no breakdown. The model is clean against itself, so the clashes must be against something it does not contain: the hall background from the drawings, or envelopes such as the 25.4 mm insulation that the task says count (`instruction.md:21,38`). This is an inference; the grader source is not read. The verify rules now ask for the background and envelopes to be checked against zoomed crops and a rendered preview of the drawings (`41ce09d`, `4e1cb8a`).

## Electrical: cost totals now score; the register still forfeits the gate

| | E1 | E2 |
| --- | ---: | ---: |
| Constraint fraction `p` | 0.487 | 0.608 |
| Labor, equipment, material, and roll-up families | 0 | 0.6 each |
| Water depth, pickup, and tree-survey findings | 0 | 0.8 each |
| Hard register rows missing | 15 | 16 |
| Circuits with the register forfeited | 5 of 5 | 4 of 5 |

The agent wrote the `Items` cost totals as values this time, which is consistent with the cost families now scoring. But 553 formulas in `Alternatives` and `LaborRates` still had no cached value. The probe reported this at the only exit check, which fired with 7.5 minutes left: the agent worked until the deadline, and the wrap-up warning was sent. A probe that runs only when the agent tries to finish can come too late to act on.

## Structural: cut short by the server outage

At about 4.1 hours the `:3026` server went down. The harness retried for about 4 minutes, then ended with `APIConnectionError`. The grader scored the last zip saved, which was written mid-revision; no exit check or probe ran. The score is therefore not an E2 measurement. `G11_EMBED_SPACING` and `D1_GOVERNING` still failed in all 7 scenarios, so the spacing and governing rules did not change those choices up to that point. The retry schedule now waits up to about 18 minutes (`b5774ab`).

## Compaction telemetry

MEP logged two empty notes replies. One was 1,934 output tokens with 4,797 reasoning characters, the other 2,242 tokens with 5,044. About 1,000 tokens in each went neither to reasoning nor to visible text, which is consistent with a tool call suppressed by `tool_choice="none"`.

## Next pass

- Run the probe when a deliverable is first written and with the 15-minute warning, not only at exit checks.
- Add a generic clash check to the probe: overlapping solids in an IFC.
- Seed `/tmp/checklist.md` during recon, remind the agent once if it is untouched, and report its state in the probe.
- Flag a deliverable script that is newer than the outputs it generates.
- Recover notes from a suppressed tool call during compaction.
- E3 cost controls: electrical used 70M input tokens.
