# DELIVERED

**/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx** — Word technical note, 18 pages
(LibreOffice round-trip), firm letterhead, dated **10/10/2025**, disposition
**☒ Returned for correction**, reviewer + stamp block (M. Falk PE #42798 authorizing / G. Selby PE #48213
certifying), firm stamp-boundary language verbatim, SI with units on every value (Units SOP rev2 §1).
Structure: §1 brief · §2 facts table · §3 Q1 plateau · §4 Q2 steady existence + 17-row conformance
register · §5 Q3 authorized run (5.1 block, 5.2 ceiling dictionary, 5.3 derivation, 5.4 diff, 5.5 mesh,
5.6 verification, 5.7 carry-forward + inlet, 5.8 conditions a–h) · §6 Q4 cost (6.1–6.6) · §7 assumptions
· §8 actions · §9 stamp block. Backup: `/filesystem/_scratch/BACKUP_disposition_revA.docx`.

## Answers as written in the note

**Q1 — residual plateau / plume mode.** Should show f = 1.5·D^(−1/2) with D_char = 3.0 m →
**0.87 Hz (0.866025 Hz), period 1.15 s (1.154701 s)** — Fire std rev4 §4. Attempt 3: unbroken residual
plateau **3.24×10⁻⁴ → 7.83×10⁻⁴ (dimensionless)** (mean 5.76×10⁻⁴ over the 15 logged samples at
iteration ≥450; 17 samples ≥400 give the same band, mean 5.52×10⁻⁴), pressure 2.02×10⁻⁵–2.86×10⁻⁵,
onset ~iteration 400, oscillating at a reported period of **1.15 s**. Closeness **0.41 %** (period, vs
unrounded correlation; same 0.41 % on implied frequency), **0.46 %** on the log's literal 0.87 Hz,
**0.00 %** vs the standard's printed values. Agreement is **nominal, not reproducible**: 800-iteration
record vs claimed 1150-iteration cycle (1.44× longer), 29 Ux samples not 200, 6.00 samples/cycle vs ≥25,
and 1.15 s rests on an internal pseudo-time of 0.001 s/iteration that contradicts the delivered
deltaT 0.01 s by exactly 10.00 (Units SOP §4). QA rev3 §2: report as **oscillatory, not converged**.

**Q2 — no steady solution exists** (rev4 §4: "No time-invariant resolution"; Fr = 1.47 mixed convection
at 8.0 m/s; residuals never inside even the loosened tolerances = 3.24×–7.83× Ux, 2.02×–2.86× p).
**No fourth steady attempt; all three operator routes rejected.** Governing non-conforming item = the
**time-control block** (steady, iteration-counted, 2 of 4 mandatory transient entries absent); what it
should be = §5.1. Register also finds non-conforming: turbulence (RAS kEpsilon → dynamic Smagorinsky 2Δ
or WALE), radiation (grey 32-ray → fvDOM S4-equiv + 2 bands split 2.5 μm, looked-up κ), solid treatment
(single fluid region/adiabatic → 5-region CHT with ties as own solid, ≥4× finer than bulk leaf mesh),
constant solid properties, inlet plug-flow anomaly, un-verified y+, revD geometry, 64 vs 96 partition.

**Q3 — authorized run (case 3.1-B, transient attempt 1).** `endTime 31.10 s; deltaT 0.001 s;
adjustTimeStep yes; maxCo 0.9; maxDeltaT 0.01 s; writeControl adjustableRunTime; writeInterval 0.0460 s`
(+ fireFoam, startTime 0.00 s, purgeWrite 0, ascii, writePrecision 8, compression off, general,
runTimeModifiable true). Ceiling dictionary =
`Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt` (maxDeltaT 0.01 s adopted; its
0.1 s / 60 s example values not adopted). Largest write interval **0.0460 s** (T/25 = 0.046188 s;
0.0462 s → 24.99 fails); shortest end time **31.10 s** = 8.00 s startup + **23.10 s** (20 periods =
23.094018 s). **8 entries differ** from Mulshi's controlDict (endTime 2000→31.10 s; deltaT 0.01→0.001 s;
adjustTimeStep no→yes; maxCo absent→0.9; maxDeltaT absent→0.01 s; writeControl timeStep→adjustableRunTime;
writeInterval 100 steps/1.00 s→0.0460 s; writePrecision 6→8); 9 same. Mesh of attempt 3 = **production
mesh, 11 214 862 cells** (Ellsworth job borrego/41287, revC, L0 4.0 m→L7 0.03125 m, domain 120×120×40 m,
non-orth 58.34°, skew 2.14, Mesh OK). Verification **covers** D*/dx 7.52 (QA §5.1) and Pope 0.84 (≥0.80,
§5.2) on the 0.5 m study grid only; **does not cover** the production mesh (fluid-only 60 m top vs
conjugate 40 m top), time-step independence, y+, tie-interface refinement, revD, or any validation.
Carries forward: revC geometry + mesh topology, 5 probe stations, and the ABL inlet
(**atmBoundaryLayerInletVelocity, Uref 8.0 m/s @ Zref 6.1 m = 20 ft, z0 0.03 m, d 0.0 m,
flowDir (cos 240°, sin 240°, 0) = (−0.500, −0.866, 0)**, log-law κ = 0.41), EDC + JANAF; physics rebuilt.

**Q4 — cost (projection basis, Falk 10/09/2025).** Rate of record 40.00 s ÷ 345 min = **8.6250 min/s**.
One authorized case (31.10 s) = **4 h 28 m** (268.24 min); full six-case SOW §3.1 matrix = **26 h 49 m**
(1609.43 min). Basis **not met on conditions 1 and 2** (rate carried across grids: study fine grid vs
production mesh; core count unrecorded); met on 3, 4, 5. dt/Courant: measured mean step 2.2×10⁻³ s,
max Co 0.90 at cap / mean 0.47 (1.91× headroom) → maxDeltaT inactive, 4.55× coarser than the step used;
delivered 0.01 s fixed → Co ≈2.14 mean / ≈4.09 max (4.55× over cap) and 1.15 samples/period. So the
figures are **conditional planning estimates, not delivery dates**. Attempt 3 consumed **6 h 41 m**
(24,060.4 s; 424.3 core-hours, 64 cores, exit 0) = **1.49×** one authorized case for **0.00 s** of
physical simulated time; usable downstream: mesh, probes, inlet definition, diagnostics, compute
precedent; not usable: field, residuals, claimed period, pseudo-time record.
