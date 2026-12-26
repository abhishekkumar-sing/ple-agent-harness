The package is complete and all seven verification gates pass on the saved file. Final state:

**Deliverable** — `/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip` (458,206 B, byte-identical mirror at `/filesystem/output/submission.zip`), containing `conveyance_study.xlsx`, `conveyance_study_report.md` (159,906 B), `fig1_site_routes.png`, `fig2_mb1_c05.png` at the zip root.

**Workbook** (template sheet names, header row 1, template sheet order): Items 7 · Segments 37 · Structures 33 · Pulls 40 · Alternatives 34 (7 site items × CEDB/UEDB/DBC/HDD/OH + C05 × RMC/EMT/TRAY-EN/TRAY-LD, one `recommended`=Y each, all priced per RFI-04) · Takeoff 708 lines · LaborRates 9 · EquipmentRates 10 · Markups 9 · Register 69 · Findings 8. 568 live formula cells (Alternatives K→U, LaborRates `loaded_rate_usd`, Markups `bond_rate_pct`, Items I/J), all with cached values, 0 error cells, only ROUND/SUM/SUMIFS/MIN/MAX/IF used.

**Recommendations (total project cost, RFP 3.6 basis; Σ = $2,175,548.62)**

| item | type | length | tpc | $/LF | deciding basis |
|---|---|---|---|---|---|
| C01 | CEDB 2×500 kcmil | 916.49 | 444,935.43 | 485.48 | IEDS 4.1/4.2/4.3 – no OH, no open pavement cut, UEDB/DBC excluded |
| C02 | CEDB 2×500 kcmil | 1,210.00 | 516,190.33 | 426.60 | as C01 (bus B) |
| C03 | CEDB 1×500 kcmil | 496.69 | 171,948.19 | 346.19 | IEDS 4.1 (crosses MB-1 paving) |
| C04 | CEDB 1×250 kcmil | 1,320.50 | 396,945.05 | 300.60 | IEDS 4.1 (crosses Mission Dr/RR-SPUR-2 → HDD) |
| C05 | RMC 2×250 kcmil | 400.00 | 213,013.23 | 532.53 | UFGS 26 20 00 3.1.6.7 / 3.1.6.2 a–c (hazardous, wet, concealed) |
| C06 | OH, 1/0 ACSR + tails | 1,907.86 | 265,534.86 | 139.18 | IEDS 4.1 permits a pole line in the drive margin |
| C07 | CEDB 1×250 kcmil | 680.00 | 166,981.53 | 245.56 | UFC 3-550-01 3-11.4.1 (no open cut under Perimeter Rd → HDD) |

Cheaper but inadmissible designs are priced and rejected explicitly (e.g. C01 OH $98,507, C05 TRAY-LD $95,390). Markups: JOOH 9.5 %, HOOH 4.5 %, profit 7.9496 %, bond 1.1926 % (live graduated surety formula), escalation 1.019388 (PPI, midpoint 2027-08-18), contingency 5 %, SIOH 5.7 %, ACF 1 (no REA add-on), WD CA20260022 Mod 5.

**Report** — per item: evaluation table, full roll-up, a "Cable quantity" paragraph reproducing the RFP 3.7 circuit-foot/conductor-foot arithmetic (generated only where it equals the priced lines), ampacity trace from the TD-15AL-133 tables, route/cover/duct/spare/reinforcement/protective-system/dewatering statements, every pull with tension, sidewall, jam and fill, plus 8 findings (sidewall 1,000 vs 600 lb/ft; template ACF 1.16; superseded Mod-2 wage determination; one-line load, CUP-1 LF; 480 V kVA; MH-3 tree conflict) and the 69-row register as an appendix.

Late correction worth noting: the cable/pulling quantities had not carried the RFP 3.7 slack (6 ft/manhole, 18 ft/terminal, 40 ft/riser pole, 2×10 ft for C05); that is now applied to every priced alternative and re-verified, and all gates (3,972 checks) pass on the rebuilt file.