All deliverables are final and re-verified. The last false alarm is closed: the "settlement recompute mismatch" was in my own auxiliary checker (it called `engine.settlement_improved`, which omits the GEC 13 Eq 5‑11 soil‑matrix term the design uses); recomputing all 36 settlements from the **shipped geometry** with the design's own two‑layer model (`opt5.imp_settle`) reproduces the filed values to **0.0005 in**.

## Deliverable
`/filesystem/dc_structural__foundation_strategy__blind/output/submission.zip` — 55,973 B, exactly 6 files at root, md5 `d9eccbdf7738350dcc3ac67ae8cd8f36` (mirror `/filesystem/output/submission.zip` identical).

| file | content |
|---|---|
| `foundation_geometry.json` (20,963 B) | 36 units, 9 legal enums, all dims on the 3‑in grid, no nulls, spread units zeroed in pier fields |
| `ground_improvement_plan.json` (516 B) | ns = 10, 30‑in piers, 1 rig (RIG‑1 → CR‑P1, CR‑P2), $40,000 mobilisation, 1 modulus test per improved pad, kg 165/140 pci, treatment depth 13 ft, 749/942 pier LF |
| `foundation_schedule.xlsx` (8,639 B) | owner template, 36 data rows, 0 formulas/error cells, identical to the JSON |
| `foundation_feasibility_matrix.md` (33,901 B) | per pad: demand, bearing, settlement, distortion, wall sliding/overturning/uplift, governing constraint, **both** alternatives priced |
| `constraint_register.xlsx` (24,448 B) | owner template, **86 data rows** (cap 96), no blanks, every `document` a data‑room file, 7 cancelled/superseded/other‑parcel rows declare SET ASIDE |
| `design_basis.md` (42,654 B) | fenced ```json block (frost 556 F‑days/1981‑2010 → 42 in; superseded 416/1951‑1980) + 12 sections, incl. §4.1 bearing‑stratum edge sensitivity and §10.1 settlement‑basis robustness |

## Design (campus $439,668.97 = $399,668.97 pad work + 1 × $40,000 mobilisation)
CR‑P1 IMPROVED $91,843 (vs $152,861 spread‑only, SETTLEMENT, D 63 in, FS 3.5) · CR‑P2 IMPROVED $112,905 (vs $134,843, SETTLEMENT, D 69 in) · CR‑P3 SPREAD $31,599 (improved $52,808) · CR‑P4 SPREAD $40,815 (FS 3.0) · CR‑P5 SPREAD $17,034 (FS 2.5) · CR‑P6 SPREAD $105,472 — CR‑P6 improves to $90,064 but that needs a **second rig** ($40,000), so it stays on spread footings. Bearing = DM7‑2/UFC 3‑220‑20 Eq 5‑15, net allowable = least of Terzaghi/Brinch‑Hansen/Meyerhof (RFI‑021), no presumptive values; settlement by the RFI‑019 layered 2:1 method, max 0.900 in vs 1.00 in, distortion max 0.74 of 1/500; Ra 0.3442–0.3959, top‑of‑pier ≤ 13,630 psf vs 18,000.

## Checks (all green on the shipped archive)
`verify.py` 0 failures (recomputed cost 439,669 = reported, 86 rows) · `/tmp/audit_shipped.py` WARNS 0/FAILURES 0 · `objective_and_constraints.py` **0 hard‑limit violations** on 36 units vs the bare document limits · probe **PASS 734 / FAIL 0** · harness 0 sanity flags, 0 hard flags.

Unit prices re‑verified from the bid schedule (steel $1.42/lb, excavation $38/CY, backfill $46/CY, dewatering $4,200/day) — an earlier private note quoting $2.05/$10/$14 was a mis‑transcription and appears nowhere in the deliverable. Provenance/safety added: `REBUILD.md` (file manifest, analysis chain, check commands), `build_zip.py` (rebuilds the zip from the frozen stage), and `make_outputs.py` is now marked LEGACY and refuses to run without `--commit` so the weaker pre‑§4.1/§10.1 revision can never overwrite the submission. Margins were deliberately kept rather than traded for the measured 7.0 % ($30,917) saving, because a bare 1.00 in / 1/500 target breaches both limits under the deepest reading of RFI‑019.