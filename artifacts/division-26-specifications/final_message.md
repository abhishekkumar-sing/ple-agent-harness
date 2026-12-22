Both audit findings are resolved and the final package is verified on disk.

## Final summary

**Deliverable:** `/filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip` — 386,451 B, valid ZIP (CRC `testzip` = None), exactly 7 entries: `specs/` (six `.docx`) + `design_basis.xlsx`.

**Contents (all re-opened from the saved zip):**
- **Six tailored UFGS sections** (26 05 73 / 121 paras, 26 20 00 / 801, 26 24 13 / 448, 26 32 15 / 1235, 26 36 23 / 258, 26 51 00 / 420): guide text byte-retained (render_match ×6, DOCX OVERALL PASS), literal `SECTION nn nn nn` / PART headers / typed article numbering / `-- End of Section --`, no unresolved choices, SOW Table 2 codes correct (DO for switchboard/engine-generator/ATS shop drawings & factory tests; AE for studies, luminaire drawings, lighting control; RO catch-all), inch-pound units only.
- **design_basis.xlsx:** Sections 6 · Feeders 17 (max fill 34.0 % ≤ 40 %; VD ≤ 1.45 %, emergency ≤ 2 %) · ShortCircuit 11 · Photometric 36 (whole-building LPD 0.2847 ≤ 0.285; all spaces meet IES-26 11.6) · StepLoad 2 (10.22 %/10.25 % dips ≤ 15 %, 1.42 s ≤ 3 s) · Register 106 (sorted by req_id, unique, no blanks) · Findings 24.

**Audit item 1 (ShortCircuit/MSB):** recomputed all buses from first principles — MSB duty **17.71 kA** (16.67 kA symmetrical from 250 MVA X/R 12 source + 5.75 % transformer + 6/300-kcmil/251.5 ft secondary with cable ohms properly converted to per unit at Z_base 0.2304 Ω, + 1.04 kA motor contribution at MSB and upstream per SCB-01 para 4) → **18 kA** is the next standard rating; the reviewer's ≥18.83 kA/22 kA expectation was arithmetically wrong (added cable ohms directly to a per-unit sum; the 20.9 kA transformer-alone figure is an infinite-bus bound, not the duty). My previously shipped 15.31 kA was stale and is corrected; every bus now has specified ≥ available (18/14/10 kA tiers unchanged); the "42 kA" contradiction in the Sections sheet and all stale duty quotations in four sections were corrected (final scan: 0 stale strings).

**Audit item 2 (R-053):** confirmed and fixed — R-053 now carries the IES-26 11.1 + OPR Rev B 5.6 colour requirement ("3500 K; CRI 80 minimum", applies 26 51 00); the misplaced generator data now sits in new row R-106 (GEN-1 data sheet; IES-26 10.2/10.7; applies 26 32 15; 26 36 23; 26 24 13); Register rows are sorted by req_id (the misplaced R-105 ordering eliminated).

`/tmp/checklist.md` (51 items, all ticked) and `/tmp/summary.md` are current.