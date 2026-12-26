All checks pass on the final saved package. Closing verification: `PROBLEMS: 0` from both independent readers (ezdxf/openpyxl/csv) run against the files extracted **from the zip itself**, and the harness probe reports `file_sanity_flags: 0, hard_flags: 0`.

## Delivered

**`/filesystem/final_batch4__mechanical_task3_ct_heat_lcc__blind/output/submission.zip`** (129,382 B, md5 `742a6f0ed177b8be7cd126635938f97d`; md5-identical mirror at `/filesystem/output/submission.zip`) — 8 entries: `CT_SCHEDULE_{CUP,ANNEX,LAB}.dxf`, `CT_CALC_{CUP,ANNEX,LAB}.xlsx`, `constraint_register.csv` (74 rows × 6 exact columns, 0 empty, 0 rows citing a superseded/cancelled/non‑adopted authority), `design_basis.md`.

| plant | design | setpoint | COC | design CWS / range / approach | annual makeup vs allocation | peak demand vs MCC spare | LCC | **NS** |
|---|---|---|---|---|---|---|---|---|
| CUP | 4 × CTX‑0600‑S, 1,804 gpm (451/cell) | 72 °F floor / 10 °F offset | 3.68 (≤3.70) | 90.0 / 12.8 / 10.0 °F | 8,770 ≤ 10,300 kgal | 503.8 ≤ 528.00 kW | $5,825,754 | **+$195,630** |
| ANNEX | 4 × CTX‑0900‑S, 2,760 gpm (690/cell) | 76 °F / 8 °F | 4.20 (≤4.25) | 88.0 / 9.0 / 8.0 °F | 13,033 vs 12,600 kgal (**−3.44 %**) | 576.9 ≤ 590.00 kW | $8,308,646 | **−$219,565** |
| LAB | 3 × CTX‑0900‑S, 2,028 gpm (676/cell) | 60 °F / 9 °F | 3.62 (≤3.66) | 89.0 / 14.7 / 9.0 °F | 14,864 ≤ 17,400 kgal | 626.3 ≤ 641.14 kW | $7,881,511 | **+$334,865** |

`GOVERNING CONSTRAINT` lines: CUP tower capability (0.0099); ANNEX water allocation (−0.0344); LAB tower capability (0.0110) — each independently confirmed as the smallest of the six DC‑02 Table 3 margins (design basis Appendix F).

## Key engineering positions recorded in the design basis
- **Weather basis conflict resolved**: sizing wet bulb 80.0 °F (0.4 %/20‑yr, DC‑02 5.2 + UFC 3‑410‑01), redundancy wet bulb 81.0 °F, 99.6 % dry bulb 41.0 °F → freeze determination says basin heaters **not** required (`BASINHEATER NO`); Phoenix INTL LCD POR 2022‑24, Tucson station and cancelled UFC 3‑400‑02 excluded.
- **Evaporation formulation declared `LOSS‑FACTOR`** on both the DXF (`EVAPMETHOD`) and the workbook (`EvaporationMethod`), used consistently; water still *priced* on saturated‑exit per EC‑01 ¶6.
- **ANNEX allocation breach is structural, not a selection error**: a 1,056‑design sweep (Appendix E) shows every ANNEX design that meets the 12,600 kgal/yr allocation needs CWS ≥ 90.5 °F, which pushes peak coincident demand past the 590 kW MCC‑R2 spare; the minimum‑breach, strictly MCC‑compliant design was adopted and the breach reported rather than concealed.
- All siting, structural (117.0/116.7 psf vs 120–126 psf), clearance (6 ft inlet envelopes inside the Rev C zones, ≥25 ft to every OAI), sound (94/97 dBA ≤ 102), motor (10 CFR 431 Premium + VFD), drift (DE‑2 0.002 %) and material (SS‑304) limits are met, with WFR strictly inside 0.75–1.25 in the design point, every one of the 180 scenario bins and the n‑1 redundancy case.