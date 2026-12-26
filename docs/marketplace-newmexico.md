# New Mexico private 2027 comparison

Run `python -m scripts.marketplace_newmexico_osi` offline in the project
environment on the verified SSD. With the retained sources, this builds
`staging/national-coverage/nm-osi-*`. Use the combined folder alone. The
Presbyterian and BCBSNM standalone outputs overlap it.

The [New Mexico OSI page](https://www.osi.state.nm.us/en/insurance-professionals/life-and-health-division/resource-binder/premium-rate-instructions/)
links the [2027 individual market workbook](https://www.osi.state.nm.us/wp-content/uploads/2026/09/FY27-individual-market-premium-rate-sheets_broker-sheet.xlsx).
The audit selects the explicit On-Exchange columns and checks HIOS ID, SERFF,
issuer, metal and filed title against [CMS](https://www.cms.gov/files/zip/urr-puf-2027.zip).
The state calls all five Bronze plans Expanded Bronze. Both labels are retained.
The workbook lists 28 plans in rating areas 1 and 4 and 24 in areas 2, 3 and 5.
The [CMS geography](https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/nm-gra)
maps all 33 counties. This verifies county rating schedules. Household eligibility,
ZIP restrictions and provider network participation still require separate evidence.

| Issuer | Plans | County records | Records with reviewed benefits |
|---|---:|---:|---:|
| BCBSNM | 8 | 264 | 264 |
| Presbyterian | 8 | 152 | 152 |
| Molina | 5 | 165 | 0 |
| UnitedHealthcare | 7 | 231 | 0 |
| Total | 28 | 812 | 416 |

The 128 plan-area schedules contain 6,528 age rates per tobacco status.
Both published tobacco columns match in every case. County expansion gives
41,412 plan-county-age rows. All 15 second-lowest Silver benchmark amounts
and IDs match the workbook. CMS modeled differences range up to three cents.
Only OSI published figures populate the two monthly amounts in USD cents.
The source column is the Excel column on the corresponding Region sheet.

All 7,752 Presbyterian county-age values match its
[rate sheet](https://onbaseext.phs.org/PEL/DisplayDocument?ContentID=OB_000000054974).
The 21 SBCs include eight exchange base plans. Four Select plans are confined
to Bernalillo, Sandoval, Torrance, Valencia and Santa Fe counties. Six prior
HTML service failures were replaced in a separate cache by hash-checked PDFs.

The [BCBSNM index](https://www.bcbsnm.com/nm/documents/individual/summary-plan-nm-2027.pdf)
and 20 checked SBCs provide eight base IDs. The filing title includes
Off Exchange even though the explicit OSI and CMS exchange fields include
the plan. Each matched base SBC is labeled On Exchange with an exact -01 ID.
Each linked 2027 contract explicitly defines a statewide service area.
The issuer-only script records service and residence page numbers.

On December 25 UTC UnitedHealthcare returned HTTP 403 for the first SBC.
Molina returned an unsupported response for the policy PDF and an access
restriction inside HTTP 200 pages. These access restrictions were respected.
Keep unverified designs out of the benefit count. Preserve the 396 missing
benefit opportunities separately from the confirmed premium schedules.
