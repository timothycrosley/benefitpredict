# 2027 service-area dependency audit

Run `python -B -m scripts.discovery_area_dependencies` with the private retained CMS extracts, Highmark audit and a read-only inventory. Run `python -B -m unittest tests.test_discovery_area_dependencies` for synthetic collision and ZIP drift tests. The December 25 snapshot of `build/discovery-ky/area-dependencies.json` has SHA-256 `4e860ace2aaefd429b189fc00d7b7624caffd8474a6f0febebea0dcdf1e2c69b`. Each state records its sorted canonical plan-county key digest. Inventory refreshes can change that digest and the overlap counts.

## Scope and controls

The [October CMS Plan Finder archive](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) supplies plan, network, issuer service-area and rating-area records. Restrict to the same state, year and individual market. Bind each HIOS ID to its issuer and service area. Retain the network, partial-county flag and exact ZIP list. The checker compares canonical inventory keys after county-specific identity corrections, including 21 Nevada and 516 New Jersey changes. It tests the existing extracts without reopening the large archive.

Across 11 states, 16,298 preliminary plan-county keys also occurred in the inventory. A further 2,821 preliminary keys were absent. For plans represented in the extract, no inventory county fell outside the preliminary footprint. The 2,456 inventory rows for plans absent from this extract require separate sources. Agreement alone cannot establish sales, prices or ZIP eligibility. In particular, the integrations already use this same archive.

Each simulation unions counties for all plans sharing the indicated fields within a state. The counts below show extra distinct plan-county rows that would result from dropping other fields. They measure hypothetical errors and cannot be added across columns.

| State | Preliminary | Shared | Area alone | Network and area | Issuer and network | Issuer and product | Issuer and area |
|---|---:|---:|---:|---:|---:|---:|---:|
| KY | 4,632 | 4,056 | 0 | 0 | 1,728 | 5,184 | 0 |
| IL | 2,270 | 2,126 | 733 | 733 | 11,189 | 11,525 | 0 |
| ME | 128 | 0 | 0 | 0 | 256 | 256 | 0 |
| PA | 2,993 | 2,993 | 3,508 | 999 | 406 | 591 | 0 |

* [Kentucky](discovery-ky.md) uses KYN001 for two issuers. The 576 Transition pairs remain outside this inventory. Network maps and issuer rate areas cannot uniquely divide its four service areas. Prior-year checks filter to issuer 36239 before resolving codes.
* [Illinois](discovery-il.md) has ILN001 and ILS001 in common across 11574, 27833 and 54322. The initial priced areas and issuer maps constrain candidates. The comparison still uses CMS to resolve plan assignments. All 144 missing rows belong to 36096. Broad issuer presence does not fill that gap.
* [Maine](discovery-me-twins.md) has only 48396 in the active preliminary extract. MEN002 spans three areas. Its historical service-area check first filters to that issuer. All 128 rows remain outside the inventory. The three cohorts share contracts, which cannot independently confirm the county division.
* Pennsylvania reuses PAN001 and PAS001 across six issuers and PAN002 with PAS001 or PAS002 across additional issuers. The [UPMC review](discovery-upmc.md) requires the explicit 16322 to 16481 migration. The inventory also contains 878 rows outside this extract from 22444, 45127 and 75729. It excludes the seven disputed Lancaster rows and keeps six Advance rows.
* [Virginia](discovery-va-dependencies.md) is the only reviewed state whose CMS import uses a regulator ZIP list to divide multi-county ZIPs. Preserve its separate source dependencies.

## Centre County, Pennsylvania

The [Highmark review](discovery-highmark.md) checks the plan and county cells on [filing page 142](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/highmark-rate-change-decision-indv-mkt.pdf#page=142). The exact ZIP values in that review come from the Plan Finder extract. The two sources cannot count as independent ZIP confirmations. Each affected area has just one partial county, 42027. The CMS list is uniquely assignable without a state split. Fourteen PAN004/PAS002 Zone AD plans have ten ZIPs, and 14 PAN003/PAS003 Zone F plans have 27. The lists are disjoint. The output preserves all 28 IDs and both lists.

The retained federal URR CSV headers were also checked for a separate Virginia CareFirst route. Worksheet 1 has a SERFF reference, worksheet 2 has exchange status and a geographic calibration factor, and worksheet 3 has rating-area identifiers and factors. None provides a plan-level county or ZIP field. Existing approval and exchange filing checks already use those references.
