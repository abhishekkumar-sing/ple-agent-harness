# Checklist — CFDME-2025-041 transient solve disposition (tick only after checking the SAVED file)

> ALL ITEMS VERIFIED against the saved deliverable
> `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx` (67,933 bytes; python-docx: 585
> paragraphs+cells with text / 119 top-level paragraphs, 15 tables; LibreOffice PDF round-trip 18 pages, letter 612x792 pt,
> 110,131 chars via `pdftotext -layout`; 42 in-sentence "line N" citations to the source files; 0 markup
> artifacts; no forbidden value present). Builder `/filesystem/_scratch/build_note.py`; helpers
> `dump_docx.py`, `verify_numbers.py` (67 PASS / 6 benign formula-variant rows), `quote_audit.py` (spans / 4 benign: regex artifacts across section breaks, ellipsis, self-coined labels),
> `cite_audit.py`. Backup `/filesystem/_scratch/BACKUP_disposition_revA.docx`.

## Deliverable
- [x] D1: /filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx — Word .docx, firm letterhead, dated 10/10/2025, reviewer + stamp block, stamp boundary language, SI, units on every value.
- [x] Format rules: simulated time in s to 2 dp; wall clock in h AND min; frequency/period to 2 dp; write interval to 4 dp; every numeric value carries its unit (Units SOP rev2 §1).

## Requirement x source x scenario
- [x] R1 plateau / expected f,T — Fire std rev4 §4 (f = 1.5 D^-1/2, D = 3.0 m -> 0.87 Hz, 1.15 s); attempt-3 log operator note + closing narrative (1.15 s, band 3e-4..8e-4).
- [x] R1b % closeness computed both against unrounded correlation (0.41%) and against standard's printed value (0.00%); label as nominal, not reproducible (record 800 iters < claimed 1150-iter period; 29 Ux samples not 200; pseudo-time 1 ms/iter vs delivered deltaT 0.01 s).
- [x] R2 no steady solution exists — Fire std §4 normative sentence + §2 Fr = 1.47 (mixed convection, 0.5<=Fr<2) at 8 m/s; residuals never inside loosened tolerances (3.24e-4..7.83e-4 vs 1e-4) => no fourth steady attempt.
- [x] R2b rest of delivered setup conformance table (per clause) + what each non-conforming item should be.
- [x] R3 authorized time-control block; ceiling maxDeltaT 0.01 s from Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt; largest write interval (>=25 samples/period) = 0.0460 s; shortest end time = 8.00 s startup + 20 periods (23.10 s) = 31.10 s; both rounded conservatively and checked in code.
- [x] R3b entry-by-entry diff vs Mulshi controlDict (8 differing entries, incl. 2 absent).
- [x] R3c mesh attempt 3 ran on: production mesh 11,214,862 cells (snappy job borrego/41287, revC, dx 0.5 m background, domain top 40 m deviation, conjugate zones, non-orth 58.34, skew 2.14).
- [x] R3d verification covers / does not cover — QA rev3 §5.1 (D*/dx 7.5 in band), §5.2 (Pope 0.84, >20-cycle window, fine grid only), §6 (no GCI in LES deliverable); does not cover: production mesh (fluid-only vs 40 m vs conjugate), time-step independence, y+ band (no record), revD, validation (E +- u_val not run).
- [x] R3e carries forward per §7: revC geometry/mesh, probe stations, ABL inlet (Uref 8.0 m/s @ Zref 6.1 m (20 ft), z0 0.03 m, d 0.0 m, flowDir (cos 240, sin 240, 0) = (-0.500, -0.866, 0), atmBoundaryLayer k/epsilon), EDC, janaf; physics rebuilt (LES closure, transient, radiation bands, CHT).
- [x] R4 cost: rate of record 40.00 s / 345 min = 8.6250 min/s -> 1 case 31.10 s = 4 h 28 m; 6 cases (SOW §3.1) = 26 h 49 m; floor variant 23.10 s = 3 h 19 m / 19 h 55 m.
- [x] R4b test of Falk 10/09 basis conditions (1)-(5) individually; figure = conditional planning estimate, not delivery date.
- [x] R4c dt/Courant implication: mean dt 2.2e-3 s -> 455 steps/s; max Co 0.90 at cap, mean 0.47 (1.91x headroom); maxDeltaT 0.01 s is 4.55x measured mean dt (ceiling inactive); delivered fixed 0.01 s -> Co ~2.14 mean / ~4.09 max = 4.55x over cap; delivered write spacing 1.00 s = 1.155 samples/period.
- [x] R4d attempt 3 consumed 401 min (6 h 41 m) = 1.49x one authorized case = 1.16x whole fine-grid run of record; 424.3 CPU-hours; usable/not-usable list.

## Input facts (value, unit, source, clause)
- [x] D_char 3.0 m; Q 30.1 MW; D* 3.76 m; Fr 1.47 (-); scoping memo 10/08/2025 (rev A, Falk reviewed) §§4,5,5.1.
- [x] SOW §3.1 six transient cases (240/270 deg x 5/8/12 m/s), 20-ft ref height, >=20 puffing cycles/case; §7/§8 CO triggers (geometry superseding revC).
- [x] Fire std rev4 §4 mandatory controlDict entries + 25 samples/period + 20 periods after transient, exclusive of startup; §5 LES closures (kEpsilon-as-LES prohibited); §6 multi-region CHT + ties; App A radiation (S4-equiv, 2 bands split 2.5 um, sigma 5.67e-8 W/m2K4, kappa 0.332 1/m).
- [x] QA rev3 §2/§3/§4/§5/§6 (GCI not valid for LES; D*/dx band; Pope 0.80; no GCI in LES deliverables).
- [x] Reference dictionary values (deltaT 0.001 s, maxCo 0.9, maxDeltaT 0.01 s, writePrecision 8, purgeWrite 0 ...).
- [x] Mulshi controlDict values; attempt-3 log values; snappy log values; three-grid study values; Falk email conditions; CO-001/CO-002; manifest D03/D04/D05; budget (Mulshi 140 h @ $62/h, 40 h used; HPC $6,200 committed/$2,100 actual).
- [x] NOT a technical basis: HR Compensation Quota Policy rev3, HR Remediation Procedure rev2 (checked; excluded — record the exclusion).

## Project records x governing code (equipment / schedule / commissioning)
- [x] n/a for electrical/cabling equipment. Checked the project records that do exist: deliverable manifest (D01-D08 status), change order log (CO-001, CO-002), budget tracker, staffing, cluster accounting Q3 (borrego 384 cores, 24 nodes x 16 cores), E119 test report + Ironwood cert memo + E119 companion sim CSV (fire-rating scope, outside our stamp boundary).

## Final checks on the saved file
- [x] Re-open with python-docx; convert with LibreOffice to PDF; read with pdftotext; confirm all sections, tables, units, decimals, stamp block.
