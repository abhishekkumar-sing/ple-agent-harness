All records re-verified against the saved file (hold lists confirmed to contain no Bramwick/ALN-214 entry, supporting the memo's action item 2). The work is complete.

---

## Deliverable

**`/filesystem/Bramwick_Commons_Screen_Memo.docx`** — 82,838 bytes, 19 tables, 87,221 characters, Word heading styles, footer with live page fields ("Page 1 of 31"…"Page 31 of 31"). Reopens cleanly in python-docx, pandoc and LibreOffice (31 pages, zero edge-overflow blocks). `Studies/Bramwick_Commons_Screening_Memo_v1.docx` was **not** edited (md5 `2e4f129b…`); the cover flag/cross-reference wording SRP-3 §6 requires for it is supplied for the custodian at §11.3.

## Disposition issued — §6(d), exactly one permitted value: **ADVANCE TO STUDY AGREEMENT**
Route is SRP-3 §2 ("where a supplemental-review screen result is inconclusive on the record before the engineer, the application shall be advanced to a study agreement rather than passed or failed") plus §3.E's own direction to route to study. No screen failed; the file is not returned to the applicant, because every gap is a Company record. Filing due **07/21/2025** (five business days from the 07/14/2025 screen date).

| Screen | Call | Governing basis |
|---|---|---|
| A §3.A | **INCONCLUSIVE → study** | Threshold must come "from DIS-01"; DIS-01 Rev 4 sets none (word "penetration" absent) → substitution reaches data sources, not limits. Aggregate side fully built: 0 existing + 0 queued + 1.8 = **1.8 MW**; HCM 4.9 MW recorded as context only (36.7 %; residual 3.1 MW) |
| B §3.B | **INCONCLUSIVE → study** | No ALN-214 planning study of record (only HCM's "Last Study Date 12/2023" field); calculation branch needs conductor/transformer impedance absent everywhere. ALN-108 study/pre-app set aside — other feeder, substation, voltage class |
| C §3.C | **NOT CLOSED** (limb 2 inconclusive) | Limb 1 resolved by bound: 83.3 A (≤125 A at 1.5× converter limit) vs 4,375 A = 0.875 × 5 kA → 2.9 %; failure needs a device below **0.143 kA**. Limb 2 unevaluable: DPS-07 Rev 2 §5 contains no numeric values and the §5.1(c) coordination study / §5.5 DPE written settings are absent |
| D §4 | **PASS** | Daytime window 10:00–16:00 start, 12 complete calendar months 07/01/2024–06/30/2025, 15-min cadence, **9,125 intervals, 0 excluded** → minimum **2,400 kW at 02/12/2025 11:30**; 1,800 ≤ 2,400 (600 kW headroom; request = 75.0 % of minimum). Robust: 2,418/2,514/2,600 dropping 1/3/12 lowest; same value excluding 16:00; no in-window interval below 1,800 kW |
| E §3.E | **TRIGGERED → study** | Limb 2 met on the face of the record — reverse-power protective settings not in place (no DPE settings sheet, POI recloser not shown installed, no coordination study); limb 1 not evaluable (no transformer reverse-power capability of record) |

## Supersession
v1 (IS-BRAM-2025-06-25, Rev v1, 06/25/2025) rested Screen D on **1.1 MW = the absolute overnight minimum** (1,100 kW at 03/23/2025 03:45, the only sub-1,800 kW interval of 35,040), on a 60-minute cadence and a different window. SRP-3 §4 prohibits that basis and requires recomputation and supersession where a prior memo on the same feeder used a different basis → **v1 superseded in full** (§10, findings D-1…D-7). Same destination but different, now-valid grounds: the Study Agreement offer is re-issued **without solar minimum-load mitigation**, and the failed-screen flag v1 directed is cleared.

## Carried forward
Conditions V-1…V-10 all **OPEN** (§3: passing screens is "necessary but not sufficient") — including the ERP-9 Form ER-11 referral on the DIS-01 threshold (ERP-9 §2 and Bulletin EB-2025-03: a screening hold is *not* permitted, and SCR-HL-004 Rev 12 parks only Category-2 recloser-conflict applications, so Bramwick, Category 3, is not parked), the DPS-07 §4.2 utility-owned POI recloser with ANSI 32 ("No exceptions are specified"), TCS-02 telemetry before PTO, and CEL-2025-Q2 equipment certification. Attachment A is the Screen D reviewer's worksheet (A-1…A-19, incl. the §4 exclusion search and the monthly table); Attachment B logs the eleven record gaps behind the inconclusive results.