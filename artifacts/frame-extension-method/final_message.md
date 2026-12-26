The package is complete and verified. Final state:

**Deliverable:** `/filesystem/field_eng__constructability_4d__blind/output/submission.zip` (40,824 B, 6 members, each byte-identical to the loose file in `output/`; mirrored at `/filesystem/output/submission.zip`). Harness probe: 0 sanity flags, 0 hard_flags.

| file | content |
|---|---|
| `construction_sequence.csv` | 294 rows — every issued activity, issued ids/durations/crews/crane-hours/logic carried unchanged, 28 added TWP-09 7.2 links in an extra column, `finish_day = start_day + duration_days`, `workspace_volume_cf` from the 7.1 geometry |
| `stability_check.csv` | 42 rows (one per zone-lift), demand = max(12 psf × exposed sf, 2 % × vertical) per 6.2, `temporary_bracing`, verdict `pass` |
| `occupancy_report.csv` | 42 rows recomputed from my own sequence (occupancy/shoring windows, 500.55 crane h total, laydown units) |
| `temporary_works.json` | designer / drawing_reference / attribution + 42 lifts × shoring, resshore, scaffold, bracing, crane — all verifier fields present (0 gaps), all enums legal |
| `constraint_register.csv` | **220 rows / 25 documents** — all 39 TWP-09 **rev C** clauses, one row per rev C parameter, 57 CFR rows (451/703/1408/250/34), catalogue/model/site/programme records; zero rows citing the superseded rev B, the rev A baseline or the MS-14 facade scope |
| `method_note.md` | 7,195 words — governing document per internal disagreement, striking/reshoring method, per-zone governing constraint, margins, price, LivingBIM CC BY 4.0 attribution |

**Key results:** makespan **223 d** (deadline 250 → 27 d float); Σ zone-lift finishes **4,468 d**; price **47,989 u** = 30,117 temporary works (10.1) + 4 × 4,468 (10.2). Daily peaks, identical under the 3.2 half-open and inclusive readings: crane **9.52/10 h**, **6/8** gangs, soffit **3,581.57/3,600 sf** (18.43 sf clear), face **111.06/120 ft**, laydown **12/16**, egress cores shored **1/1**. SP-16 shores at 3.5–4.0 ft (6,000 lb rated, 6.1), RS-16 reshores at 8 ft to the 28 d age (6.3/6.4), SF-3/SF-5 tied per 4.4, XB-1 bracing 2–3 bays, crane on Option (3) with the 10 ft Table A approach (34.5 kV line).

**This session:** re-annealed the admission order with `work/hill4.py` (decision variable = permutation of 42 zone-lifts; objective = Σ per-lift price; hard constraints 3.1/6.3/7.2/7.3/8.1–8.4/3.3, envelope no looser than the shipped peaks) → 4,469 → **4,468**, makespan 224 → 223, second 388 s run found nothing further; regenerated every deliverable from that plan; added 7 genuine in-scope register rows (1926.1408 (i)(1)(ii), (i)(2), (d)(1), (g)(1); 1926.250 (i)(i)/(ii)/(iv)); fixed the earlier revision-B misquote in the Preamble row and added the §11b regression check. All three independent readers pass on the saved bytes: `check.py` 0 failures, `audit.py` 0 errors, `final_check.py` **4,886 checks, 0 failures, 162 doc/clause citation pairs all traced**.