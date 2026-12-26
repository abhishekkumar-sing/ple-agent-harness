Final state verified — here is the wrap-up.

## Deliverables (all in `/app/files/dc_model__hall_seed005_d100__mep_routing/output/`)

| file | bytes | note |
|---|---|---|
| `solution.py` | 142 315 | self-contained builder (os/sys/math/json/datetime/numpy/ifcopenshell only); headless, **3.5 s**, deterministic (DATA byte-identical across runs; only the FILE_NAME stamp moves); writes `sys.argv[1]` else `output/model.ifc`, then `reconciliation.json`, then self-audits (`== audit: 0 failure(s) ==`, `AUDIT RESULT: PASS`). Verified to produce identical geometry when given an explicit path. |
| `model.ifc` | 1 517 151 | IFC4, **MILLIMETRE** project units, metre placement translations, 2D profile points only, Project→Site→Building→Storey with 642/642 solids contained; `validate(express_rules=True)` → **0 messages**; no duplicate property names. |
| `reconciliation.json` | 27 245 | 33 numeric drawing notes over all 7 sheets (note → baked-as → how applied), model totals, tiers, diagnostics, `audit_failures: []`. |

## Gates (three independent readers of the saved file)
- **Clash gate: 0** hard clashes > 2 mm (hand-rolled per-solid reader over 205 761 pairs; ifcopenshell **geom kernel**; harness probe `hard_flags: 0`). Columns full clear height −750…3900.
- **Connectivity: PASS** — tray 11 / bus 5 / CHW 6 routed solids (49/63/92 including drops), **one component each**, each abutting its west-wall service entry; **row coverage 100 %** for all 4 rows × 3 services (≥ 80 %, within 2500 mm); CHW worst-to-CRAH **1590 mm** (< 2500, incl. the 4 perimeter units).
- **Code: PASS** — lowest routed soffit **2600.0 mm**; nothing within 460 mm below any deflector (min measured under-head clearance **850 mm**; tighter tier-based measure 465 mm); widest run 450 mm (< 1200 → no extra heads); pendent heads under all 4 containment-roof panels; tray↔busway min **350 mm** on one axis (pairs closer in plan are 2750 mm apart in Z); **0** CHW intrusions in the 1800 mm PDU spaces; 25.4 mm insulation in the 219.2 mm clash envelope; under-floor plenum used, clash-free.
- Score input: **L_yours = 195 005.8 mm** centreline (tray 57 900 / bus 53 600 / CHW 83 505.8); swept-solid equivalent 193 686.6 mm, kernel-measured from the file to <1 mm.

## This session's work (diagnostic polish; geometry untouched, re-verified after each edit)
Built a fourth, independent verifier (`/tmp/verify4.py`) that recomputes every stored clearance from kernel geometry — tolerance 1.0 mm, and it **found a real reporting ambiguity**: three pendent heads inside containment sit at deflector z 1950, *below* the routed tiers, so "nearest run in plan" ≠ "nearest run that could pass under". I fixed the **builder**, not the check:
- Heads now carry, for each of tray/busway/CHW: `ServicePassesUnderHead_x` (yes/no), `NearestRunPlanOffsetAnyElevation_x_mm`, `NearestRunPlanOffsetBelowDeflector_x_mm`, and signed `VerticalGapToNearestRun_x_mm` / `…RunSoffit_x_mm` — **numeric for all 104 heads × 3 services**; `VerticalClearanceTo*_mm` stays numeric where a run genuinely passes under (5 head/service cases, min 850 mm) and states the case that does not arise otherwise.
- PDUs now carry numeric `NearestCHWPlanOffset_mm` (2576.2/1560.4/1878.7/1890.4), `DirectClearanceToNearestCHW_mm` (2734.1/1809.3/2090.0/2100.5), `VerticalComponentToNearestCHW_mm` (915.8 ×4), `CHWAboveDedicatedVolume=no`.
- Supports 126 (worst spacing 1450 ≤ 1500 mm, E-101), drops/taps/terminations 60, zone split per service stored in `Pset_DCM_ServiceSegment` with `UnderFloor + Overhead == Length` asserted in code and re-checked on the saved file (0 inconsistent of 642). All definitions/conventions recorded in `reconciliation.json`.