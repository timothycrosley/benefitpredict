# Illinois 2027 marketplace evidence

Reviewed 2026-12-25 UTC. Use these files for private verification only.

The [Illinois Department of Insurance on-exchange analysis](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/2027-analysis-of-illinois-on-exchange.pdf)
gives plan counts by issuer on page 4, issuer counties on page 7 and county plan count bands on page 10.
Combining those footprints with state filing rating areas, individual product evidence and HCSC network geography reproduced all 102 county bands.
The independently derived 263 HIOS base IDs and 2,270 plan–county–rating area rows match the
[preliminary CMS Q1 2027 Plan Finder](https://www.cms.gov/marketplace/resources/data/healthcaregov-plan-finder-data)
exactly. Its service area rows report zero partial counties. The exchange has yet to confirm individual ZIP eligibility in this review.
Use state, year, HIOS base ID and county FIPS as the offering key. Scope each service area and network ID to issuer and year.

| Issuer | Base IDs | County rows | CMS network IDs within issuer |
| --- | ---: | ---: | --- |
| 36096 HCSC | 194 | 1,022 | Blue Precision ILN008, BlueCare Direct ILN002, Blue Choice Preferred ILN009, MyBlue Plus ILN003 |
| 27833 Celtic | 25 | 597 | ILN001 |
| 42529 UnitedHealthcare | 18 | 558 | ILN011 |
| 11574 Oscar | 22 | 77 | Choice ILN001 and Select ILN002 |
| 54322 MercyCare | 4 | 16 | ILN001 |

All rows overlap the CMS extract. The state analysis already included the 263 filings.
Of the 2,270 county pairs, 846 also appear in the prior HCSC leads and 77 in the separate Oscar contract review.
Credit no additional offers for combining those sources. No provider, negotiated price, or benefit eligibility is established.

## Review decisions

- [UHLC-134951297](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/uhlc-134951297.zip) pages 23 and 44 support the 31-county service area for all plans. The [navigator page](https://www.uhc.com/individuals-families/aca-marketplace/aca-plan-navigators-assisters) lists the same counties but uses EPO, where the filing and CMS say HMO. Do not use the label as a network mapping.
- [MCIN-134909414](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/mcin-134909414.zip) page 11, [MercyCare](https://www.mercycarehealthplans.com/plans/marketplace-individual-family-plans/illinois-marketplace-plans/) and [Get Covered Illinois](https://getcovered.illinois.gov/plans-and-cost/2027-plan-changes.html) support the four counties including Stephenson. Ignore off-exchange IDs and cost-sharing variants when counting base plans.
- The [Celtic decision](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/py2027-aca-approval-letter-ceco-134907559.pdf) includes Cook on page 2. The [initial summary spreadsheet](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/ceco-134907559.zip) omits it. The initial rate book covers 12 Cook-only plans plus 13 in the other 45 counties. Both groups agree with CMS service area IDs and the [Ambetter map](https://www.ambetterhealth.com/en/il/health-plans/coverage-map/).
- [BCBSIL](https://www.bcbsil.com/individual-family-health-insurance/compare-plans) lists Kankakee for BlueCare Direct. The [broker's network lists](https://ilhealthagents.com/carriers/bluecross-blueshield-illinois/2027-plans/) omit it, the state filings supply no corresponding area 4 schedule, and preliminary CMS county entries exclude it. Keep the discrepancy open. The broker list is supporting evidence only.
- The [Oscar issuer review](https://www.hioscar.com/forms/2027/il) agrees with CMS on all 22 plan names ignoring capitalization. Seven differ from the original filing. Keep the original and updated names and distinguish design IDs from base IDs.

## Rate evidence

Use the preliminary CMS age table for 238 plans across 401 schedules, including Oscar's 55 revised schedules.
The only gaps are Celtic. Keep its 116 schedules in a separate initial-filing tier.
Its final approved average, minimum and maximum changes match the initial figures. The prior CMS URR model is within two cents of all 116 age-21 premiums.
Neither establishes every final age-specific amount.

The review recomputes gross minima for a non-smoking 21-year-old over the full candidate sets.
All 306 reported Bronze, Silver and Gold minima match when combining CMS and initial Celtic amounts, resolving the nine Oscar differences.
For the page 18 benchmark diagnostic only, multiplying the gross amount by two minus the CMS URR non-EHB factor and rounding once to cents finds a possible amount in all 102 counties.
Only 69 have that value in second place. Do not use it to infer tax credits or lower the threshold for admitting rates.
The original report's retention flags remain in the output.

## Reproduce offline

Use the discovery worktree and project Python with DuckDB and Poppler installed.
The script reads the primary team's frozen Illinois inputs without writes. Their locations and hashes are pinned in the code.
Place the three reviewed HTML snapshots in `build/discovery-il` under the filenames in `WEB`.
Record and review changed page hashes before rerunning. The two insurer HTML sources used only for supplemental web review returned 403 to direct downloads.
The offline checks use the state filings instead.
The full check also uses the reviewed extracts from `discovery_ky`, `discovery_va` and `discovery_rates`.

```sh
python -B -m unittest discover -s tests -p test_discovery_il.py
python -B scripts/discovery_il.py --summary
python -B scripts/discovery_il.py --rbis build/discovery-ky/rbis \
    --prices build/discovery-rates/rates.csv > build/discovery-il/review.json
```

Join `plans[hios_id]` and `links` on the HIOS ID. Select `rate_basis` before joining rating area and age.
Use only issuer 27833 from the prior `initial_rates.parquet` when assembling the diagnostics.
All review outputs remain private. The procedure never updates the integrated scorecard.

## Private historical pricing check

On December 25, 2026, the non-Celtic review compared the state and Plan Finder audit against
[the 2026 SBE PUF](https://www.cms.gov/files/zip/illinois-sbe-qhp-puf.zip)
and retained single-network prices. Reproduce with the frozen sources listed in
`scripts/discovery_il_routes.py`, including the Virginia team's Oscar extract and
`build/discovery-il/routes` copies of the [UHC index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Illinois-Inc_index.json)
as `uhc.json`, the [MercyCare listing](https://stmercycaremrf.z14.web.core.windows.net/in_network.html) as `mercy.html`
and its eight December index files under their original names.

```sh
python -B -m unittest discover -s tests -p test_discovery_il_routes.py
python -B -m scripts.discovery_il_routes > build/discovery-il/routes.json
```

The [BCBSIL](https://www.bcbsil.com/member/machine-readable-files) and
[Oscar](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
indexes report products. The HCSC historical marketing name and exact network file label
disambiguate 36096IL081. The current plan names changed. For Oscar retain Choice file 056
and Select file 042 only. The 887 stronger leads keep the same prior priced plan ID,
issuer, county, network, area ID, plan type and metal. Another 76 have product-level support only.
The 256-service historical basket finds 118,281 stronger plan-county-service observations
and 70,920 with three or more provider IDs in the same role and modifier.
Exclude Cook provider 1499 following the [CMS closure notice](https://www.cms.gov/files/document/illinois-west-suburban-medical-center-9-15-2026-pdf.pdf).
UHC has only institutional inpatient terms, despite the older mixed-code retained table.
MercyCare's 54322IL009 product appears in an off-exchange index mixing group and individual labels.
Neither contributes to the opportunity counts. All routes remain inferred and unintegrated.
Keep the plan and county key on `rows`, then join `file_key` to `files` and issuer to `indexes`.
