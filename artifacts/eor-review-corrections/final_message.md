**Final deliverable (on disk, verified): `/filesystem/dc_structural__eor_revision__blind/output/submission.zip`** — 48,637 B, 7 top-level files, 105,885 B uncompressed (limits: 25 MB / 200 files / 100 MB). Identical backup: `/tmp/backup_final/submission_pass.zip`, md5 `702b9f0443d89c701bf62a68678a4bdc`.

**Contents**

| File | Size | Content |
|---|---|---|
| `disposition_register.csv` | 12,190 B | 34 comments (16 BP-2, 18 BP-3) × 14 schema columns |
| `sheet_index.csv` | 3,101 B | 56 rows (33 BP-2 + 23 BP-3) in AEC CAD R6.2 ¶2.4.4.2 order |
| `revision_log.csv` | 4,341 B | 43 rows: 20 BP-2 entries, 23 BP-3 rows stating no entry made |
| `issue_plan.csv` | 2,167 B | 43 sheet-to-file rows, 3 + 3 whole-discipline PDFs |
| `continuation_sheet.md` | 21,813 B | AMDT 0003 change documentation (ADD/REPLACE/DELETE + 00 01 15 list of drawings) and BP-3 no-amendment statement |
| `constraint_register.xlsx` | 25,511 B | 115 requirement rows × 9 template columns |
| `design_basis.md` | 36,762 B | exactly one ```json block + narrative (a)(b)(c), title-block defects, cost basis, rejected set-asides |

**Key results**
- **BP-2 = AMENDMENT, change "0003", 15-calendar-day back-check window** (advertised 2026-07-06, so only the post-advertisement course is lawful; deadline = bid opening 2026-09-28 minus the window = 2026-09-13). 20 in-issue sheets, 3 files, 14 production days, **D = 0**. Ledger 14,400 / 25,379.66 / 12,800 / 4,320 / 2,640 / 0 / 0 = **59,539.66 USD**.
- **BP-3 = PRE_ADVERTISEMENT_REISSUE, no change number, 30-calendar-day window** (advertisement 2026-11-09 per the CO memo, controlling over the 2026-10-12 export; bid opening 2026-11-12 minus 30 = 2026-10-10). 23 sheets, 3 files, 15 days, **D = 0**. Ledger 14,400 / 29,090.29 / 12,800 / 0 / 0 / 0 / 0 = **56,290.29 USD**. Combined **115,829.95 USD**.
- **28 comments CONCUR/INCORPORATED, 6 VOID** (EOR-2-017, EOR-3-022 off-roster authors; EOR-2-021, EOR-3-012 markups only on superseded prints; EOR-2-033, EOR-3-036 closed at the 60 % review), **0 non-concurrences** (each would cost 2,400 USD plus a day, and in BP-2 the extra day would trip D = 1 for another 2,740 USD).
- Sweep is transitive across disciplines (22 of the 41 in-issue sheets ride on reference alone); overflow **option 2** applied set-wide (3 full-block sheets with ≥3 drawing blocks = 2,640 USD, cheaper than option 1's 7 × 520 = 3,640); revision layers **G-ANNO-REVC + G-ANNO-REVS**, conflict resolved by FC 1-300-09N ¶12-3.3.4 precedence; 5 title-block defects in the issue (E-501 and M-101 seal/discipline mismatch, S-301 and T-101 CHK = DRW, A-501 CHK = DES) plus C-102 noted outside the issue.
- An independent enumeration model (`/tmp/opt/opt_model.py`: non-concurrence subsets × overflow option × issue state, with cap/throughput/window/delay constraints) reproduces **exactly** the submitted plan as the optimum (115,829.95 USD; BP-2 optimum 59,539.66 with option 2 and zero non-concurrences; BP-3 optimum 56,290.29 pre-advertisement).

**Self-checks all green on the saved zip**: schemas/column order/field enums; ledger recompute within max(0.5 %, $1); bundle caps ≤50 MB and ≤50 sheets; register clause audit `BAD: 0` over all 115 rows; licensing scan PASS (max verbatim run < 8 words); citation audit `suspicious 0` on all six text members.