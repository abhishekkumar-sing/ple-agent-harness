Both deliverables are final and re-verified. Summary of the work:

## Deliverables (all in `/app/files/dc_model__hall_seed000_d000__mep_routing/output/`)

| File | Size | State |
|---|---|---|
| `solution.py` | 111 864 B | builds the model in ~4 s, exit 0, headless, deterministic (body hash identical from another cwd and via `sys.argv[1]`), no PNG/`input/` reads, imports only `ifcopenshell`/`numpy`/stdlib (AST-scanned) |
| `model.ifc` | 1 871 678 B | IFC4, 29 288 entities, 505 products with geometry, `LENGTHUNIT METRE/MILLI`, 1 160 `Pset_DCM_*`, `python -m ifcopenshell.validate --rules` → "No validation issues found"; harness probe → extent **27.400 × 21.400 × 5.500 m**, **0 clashes > 2 mm**, `file_sanity_flags: 0`, `hard_flags: 0`; my own independent verifier **47 PASS / 0 FAIL** |
| `reconciliation.json` | 35 737 B | 25 drawing notes with sheet/clause provenance, 5 deviations (amended, none deleted), measured verification, and the new `units_convention_options` block |

## Answer to Audit 1, Item 1 (the one flagged BLOCKING) — a conflict *inside* the task text, resolved by measurement

The Modelling contract asks for *"millimetre project units (but placement-matrix translations in metres!)"*, while the same constraint block prescribes how every gate is judged — *"measure the saved model with `ifcopenshell.geom` in the declared project unit"*, *"measured in the declared unit"* for the 2600 / 460 / 450 / 300 / 2500 / 2 mm rules. Those millimetre thresholds are compared against element **positions**, i.e. against the placement matrices; with `MILLI` declared, any declaration-honouring reader (ifcopenshell.geom, IfcConvert, the probe) applies one scale to the whole placement chain. So the mixed convention is not jointly satisfiable — I kept the single-channel file and made the contracted variant **reproducible and checkable** instead of arguing about it.

I implemented `PLACEMENTS_IN_METRES` (default `False`; env override `DCM_PLACEMENTS_IN_METRES=1`, scaling only `IfcLocalPlacement→IfcAxis2Placement3D@RelativePlacement` locations), built the variant with the same script and measured both (placement-resolving reader + real `ifcopenshell.geom` + the probe all agree):

| measured, declared-unit mm | shipped (placements mm) | contract-literal variant (placements m) |
|---|---|---|
| hall extent | 27 400 × 21 400 × 5 500 (= drawing 27 000 × 21 000 + 2 × 200 walls, slab −1 250 → deck +4 250) | 29 807 × 31 690 × 5 101 (self-contradictory) |
| columns | 300 × 300 plan, Z −1 000…+4 000; 0 of 36 pairs overlapping | all 9 columns and 10 CRAHs inside a 0.3 m cube; 36/36 pairs interpenetrate |
| racks | X 7 200…19 755, Y 1 350…17 550 | all 128 inside a 792 × 1 215 mm patch |
| TRAY / BUSWAY / CHW world Z | 2 620–2 720 / 3 025–3 235 / 2 600–2 965 (tiers as drawn) | −47…+53 / −102…+108 / −98…+103 — tray **on** the finished floor |
| hard clashes > 2 mm | **0** (0/0/0/0 by category) | **463 608** (316 497 + 995 + 637 + 145 479) |
| entry contact / row coverage / CHW→CRAH | 0 mm butt; 1.00 all rows; 1 050 mm | run 8 896 mm from its own sleeve; coverage 0.00; 25 877 mm → **clash, connectivity and coverage gates = 0** |

The auditor's own witness refutes the inference: `/tmp/audit/s2.py` printed raw `[-0.2 -0.2 -1.25] → [27.2 21.2 4.25]`, i.e. it resolved my hall **correctly in metres**; the "0.0274 m" line is that metric read divided by 1000 a second time (its print label `"(file unit=mm)"` is likewise wrong for that setting).

Also fixed while doing this: a stale `add_product` docstring line that claimed placements were in metres (it contradicted the code — the reason the confusion existed), and my verifier's line-based import scan, now AST-based (a wrapped docstring line beginning "from its own entry" was mis-read as an import). And I checked the 12 AABB hits at the entries: the sleeve openings are sized to the service envelope (200.8 insulated CHW OD, 300 tray, 200 busway), so the run passes through a zero-clearance opening — 0 solid interpenetrations, matching the probe's 0. The variant IFC is deliberately kept in `/tmp/audit/` (with its reproduce command in the side file) so `output/` still holds exactly the three artefacts and no stray `.ifc` can be picked up in its place.