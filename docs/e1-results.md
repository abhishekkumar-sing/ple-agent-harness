# E1 results

E1 is E0.1 plus `RECON` (a workspace inventory and format rules), the compaction notes fix, and the notes backoff. The table is the first run across all four disciplines. Every run used `qwen3.8-flash-next` with `xhigh` effort, an 8,000-token thinking budget, a 32,000-token output limit, and `EXIT_CHECKS=3`. The site and MEP tasks ran on the `:3100` endpoint, at commit `3dbe1d8`, in run `e1-recon-full-1`. The electrical and structural tasks ran on `:3026`, at commit `4dc5bd8`, in run `e1-recon-full-1c`. The `:3100` server went down during `e1-recon-full-1b`, so its electrical score of 0.117 is excluded. Evidence for each run is in `runs/<run>/`.

## Scores

| Discipline | Task | Score | Input tokens | Output tokens | Runtime | What limited the score |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Civil | `data-center-site-model` | 1.000 | 16,765,804 | 609,159 | 71 min | Nothing; 17 of 17 constraints passed |
| Mechanical | `data-hall-mep-routing` | 0.000 | 28,689,550 | 696,681 | 127 min | Unit error, hidden by the agent's own checker |
| Electrical | `mv-conveyance-study` | 0.188 | 33,336,186 | 688,814 | 205 min | Unfiled register rows and formulas with no cached values |
| Structural | `wind-diaphragm-shear` | 0.311 | 58,810,482 | 909,525 | 297 min | Two hard rules failed in every wind scenario |

The unweighted mean is 0.375. Weighted by the hidden test set mix of 23 mechanical, 18 electrical, 9 civil, and 6 structural tasks, it is (23 × 0.000 + 18 × 0.188 + 9 × 1.000 + 6 × 0.311) / 56 = 0.254. No non-civil task passed its hard gate (0 of 3). This is one run per task, so it shows failure modes, not a stable score.

## Harness behaviour

| Task | Recon (chars) | Exit checks | Compaction ok / empty | Notes |
| --- | ---: | --- | --- | --- |
| Civil | 502 | 1, resumed tools | 6 / 1 | Input tokens fell 54% against `e1-qwen-site-4`, which had broken compaction. |
| Mechanical | 512 | 1, resumed tools | 8 / 3 | |
| Electrical | 13,116 | 1, resumed tools | 9 / 2 | `clip` dropped 12 file lines, including the tree survey CSV. The agent found every dropped source through its own searches. |
| Structural | 9,223 | 1, resumed tools | 11 / 8 | About 480 of 872 requests came after the deliverable first appeared, and its size barely changed. |

## Failure analysis

**Mechanical: unit error the agent's checker hid.** The modelling contract asks for millimetre project units with placement translations in metres. The agent's `solution.py` wrote profile and extrusion lengths in metres as well, so every run became 1,000 times too short. The grader measured 132 mm of routing against an optimum of about 260,600 mm, found nothing within 2,500 mm of the service entry, and failed the connectivity gate. The model had no hard clashes.

At step 369 the agent measured the real file with `ifcopenshell.geom` and got a 0.027 m by 0.021 m slab for a 27 m by 21 m hall. At steps 374 and 375 it changed its own checker's `SCALE` from `1000.0` to `1e6`, with the comment "ifcopenshell.geom output (raw metres / 1000)", and its checks then agreed. A test with ifcopenshell 0.8.4.post1 in the task image shows that `ifcopenshell.geom` returns SI metres, so the measurement had been correct. Its `reconciliation.json` reported the intended design, about 196 m of overhead routing, rather than measured geometry.

**Electrical: omissions and formulas with no cached values.** The score is `0.4p + 0.6·G·O′` with `p` = 0.487 and `G` = 0 on all five circuits. The register held 35 rows with no wrong rows, but 15 of the 39 required hard requirements were never filed: R02, R04, R07, R10, R13, R14, R22, R25, R26, R28, R31, R32, R33, R36, and R37. The grader noted "register forfeit on 5/5 circuits."

The workbook had 11 populated sheets and 567 formulas, and none of them had a cached value: 14 in `Items`, including `total_project_cost_usd`; 544 in `Alternatives`; and 9 in `LaborRates`. `openpyxl` writes formulas without evaluating them, and the container has no LibreOffice. The live-formula family scored 1.0 while every cost family scored 0, so a reader of cached values sees empty totals. This is likely but unconfirmed, because the grader code was not read. Engineering families improved over the outage run: methods permitted, ampacity, redundancy, short-circuit, and the report reached 1.0.

**Structural: one rule misread consistently.** `p` was 0.778 and the raw objective 0.654, but `G` = 0, so the objective earned nothing. `G11_EMBED_SPACING` and `D1_GOVERNING` failed in all seven wind scenarios, and `F11_LINELOAD_AGREE` failed in two. Hard register recall was 0.879. A consistent failure across scenarios points to a misread rule or governing case, not scattered arithmetic errors.

## What E2 targets

All three failures produced a deliverable that looked valid, with an error the agent's own checks did not catch. E2 adds four generic pieces:

1. **Read-only probe in `EXIT_CHECK`.** A fixed harness script reports facts about the saved deliverables, recursing into `.zip`:
   - For `.ifc`: units and SI extents.
   - For `.dxf`: `$INSUNITS` and extents.
   - For `.xlsx`: formulas with no cached value and error cells.
   - For `.pdf` and `.docx`: page and text counts.
2. **Prompt rules.**
   - Measure the saved artifact against a known dimension from the inputs.
   - Treat a round-factor mismatch as a bug in the deliverable, and never rescale a check.
   - Keep live formulas with cached values.
3. **A checklist on disk.** It lists every required item, register ID, and input fact with its source, and is checked before exit.
4. **Folder-aware recon.** Summarize large folders, so `clip` cannot drop a drawing or CSV.

A budget rule for refinement after the deliverable stabilizes is a candidate for a later experiment, because of structural's token cost.
