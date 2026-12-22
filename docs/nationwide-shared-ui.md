# Nationwide application tracker

For the latest review, see the [rendered feature matrix and exception register](nationwide-rendered-parity.md).
It covers default and matched use in every market. This file records the
migration and the underlying rate and public-program inventory.

## Baseline at 2b5c81a3d, December 22, 2026

Local Chromium at 1366 × 900 and 390 × 844 captured King, Spokane, Harris, Los Angeles,
Miami-Dade and Cook in `build/shared-ui/before/`. See metrics.jsonl there for the
navigation and resource samples. King loaded 62 resources and 2,676,553 transferred
bytes on both viewports. Desktop load was 114 ms and phone load 76 ms. These are
single local samples, including cache and host effects. They do not measure time to
an interactive estimate. No horizontal overflow on these twelve views.

Pages used 981,507,305 of 1,068,000,000 bytes. All 455 Node tests passed on the host.
Washington, nationwide, state workflows and offline browser suites passed in 59,
81, 27 and 13 seconds respectively. Python collection failed in five national test
modules needing the Medicaid branch's storage helpers. Integrating the helper
restored collection. Storage checks remain in force and scheduling stays paused.

## Migration checklist

| Area | Reference features and existing extensions to carry forward | Verification |
| --- | --- | --- |
| Entry and location | State and county directories, landmarks, ZIP and split regions, location history, reloads, saved links, dates and deadlines | Deep links, back, unavailable region, rapid changes |
| Household | Income, tax family vs people seeking coverage, months, pregnancy, names, ages, dependents, work coverage, guided setup, example household, reset | Mixed family, save opt-out, keyboard and phone |
| Plan shopping | Premium curves, family limits, tax credits, benchmark, CSR, state aid, design/metal filters, eligibility, compare, sort, quality, complaints, rewards, appeals, documents, official enrollment links | Compare the same input before and after, retain source rules |
| Annual costs | Visit basket, individual and family accumulators, examples, in-network assumptions, deductible, coinsurance, copays, maximum, bills, credits, scenarios and charts | Boundary cases, unknown amounts and historical years |
| Care | Vocabulary, billing codes, insurer rates, hospital and clinic prices, cash and uninsured options, directory, saved doctors, pharmacies, distance, travel, telehealth, community, prevention and maps | Scoped evidence, inference warnings, accessible text results |
| Medicines | Drug identity, formulary search, tiers, restrictions, retail price, pharmacy finders and links | Unsupported drugs and geographies |
| Public coverage | Medicare, Medicaid, CHIP, Apple Health plan comparison, eligibility guides, local service areas, benefits, prior authorization and provider directories | Vary by source, household member and county, unknown remains unknown |
| Privacy and continuity | Local remembering, opt-out, explicit sharing, saved comparisons, import/export, encrypted transfer, QR, standalone install, offline data, update and recovery | Inspect requests, storage, URL, offline reload and installation tests |
| Other surfaces | Terms, sources, methodology, access to llms.txt, MCP and public library links | Preserve published URLs and compatibility |

1. **Audited.** Keep existing URL stubs. Use the reference household, navigation and
   care workspace for all markets. Normalize releases behind shared loaders and
   calculation inputs. Keep source-specific rules and supplemental panels separate
   from navigation. Reuse published data, never fetch private staging in the client.
2. **Pilots exercised.** King and Spokane desktop and mobile captures matched the
   baselines byte for byte after the editor migration. The pilot included Texas,
   California, Florida and Illinois. Local immutable files passed digest checks for
   3,676 catalog selections and a sampled plan and provider price join in every
   market outside Washington. Browser tests covered exact and inferred matches,
   corrupt responses, legacy bookmarks and the historical gate. See the local
   `build/shared-ui/pilot/release-audit.log` and `build/shared-ui/prices/shared.log`.
3. **Rolled out.** All 51 markets enter through `site/app/entry.js`. The shared
   workspace owns navigation, the people editor, actions and keyboard handling.
   Service books and marketplace catalogs register panels with it. Common rating,
   federal credit, deductible, copay, coinsurance and annual total functions live
   in `site/app/engine.js`. The shared consent, transfer and offline modules
   handle opt-out, county scoping and replacement of saved copies.
4. **Verified locally.** See the [release summary and PR draft](nationwide-shared-ui-release-summary.md)
   for the verification record, visual comparisons, limits and rollback procedure.
   Publication requires a separate decision.

## Evidence inventory

The December 20 marketplace bundle pins a catalog index and market price indexes.
The catalog maps five-digit county FIPS to name, rating area and catalog key.
A plan ID by itself is insufficient. Join by state, county, year, plan and network
and respect ZIP service areas. The price index binds compressed plan, provider and
code tables by count and digest. Prices are integer cents per billing unit.
Provider IDs are scoped to a release. Exact identifiers still do not guarantee
participation or coverage. Historical years stay explicitly separate. A gap in the
county join must not become a statewide price.

Washington site release 2026.12.21.1 uses county slugs, yearly books of plans and
designs, carrier keys and separate services, ZIP, provider and program tables.
Its negotiated and cash lookups use the Washington code releases 2026.12.16.2 and
2026.12.21.2. The local code audit required a positive amount on the linked network with a provider
in the county file. For 2027, 1,078 county-plan pairs have a verified network
link, 84 have shared-file evidence with unverified provider scope and 32 have
no matching code evidence. In 2026 the counts were 1,095, 80 and 32 of 1,207.
These link labels describe the data source. They cannot establish network
participation for a particular patient. The release uses different identifiers
from the national exact and inferred counts, so those columns stay blank.
The other markets use the reviewed Medicaid index from codex/national-medicaid.
Local review dates do not imply current enrollment, applicability or working links.

## Market matrix

The December 20 coverage report and catalog index supply the following counts.
Exact and inferred-only columns count distinct plans with at least one price join.
Pairs measure priced county-plan combinations over listed 2027 combinations.
Complete means every listed pair has some price evidence, never all services.
Partial leaves other pairs unavailable. Historical means only older negotiated
evidence is present. Fallback keeps the local catalog and source guides usable.
Program references are guides only. Missing rows, providers, prices, benefits and
eligibility are unknown. The matrix describes data independently of UI readiness.

The unavailable column counts listed 2027 county-plan pairs with no matching
price in these releases. A dash means the current denominator is unavailable.
Historical rows with a fallback may have separate current estimates or reference
materials. They cannot supply verified current prices. The 2026 priced column
counts distinct plans outside Washington. Zero may reflect a missing catalog.

The final column counts reviewed Medicaid plan entries on December 19. County
and town indicate a local plan filter. Utah has a separate fee-for-service
choice by county. A roster without a filter still requires checking the service
area. Guide only means the local roster is unavailable. See the [program review](medicaid.md)
for the limits on benefits, directories, authorization and historical sources.

| Market | Counties | Catalog years | Price evidence | Exact 2027 | Inferred only | Pairs | Unavailable | 2026 priced | Medicaid |
| --- | ---: | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| AK | 30 | 2027 | Partial | 3 | 8 | 238/292 | 54 | 0 | Guide only |
| AL | 67 | 2027 | Partial | 14 | 28 | 1310/2903 | 1593 | 0 | Guide only |
| AR | 75 | 2027 | Partial | 0 | 38 | 1563/2850 | 1287 | 0 | 4 roster |
| AZ | 15 | 2027 | Partial | 0 | 76 | 344/626 | 282 | 0 | 6 county |
| CA | 58 | 2026, 2027 | Partial | 0 | 121 | 511/1228 | 717 | 18 | 23 county |
| CO | 64 | 2026, 2027 | Partial | 70 | 14 | 1298/2617 | 1319 | 0 | 2 county |
| CT | 8 | 2026 | Historical | 0 | 0 | Fallback | — | 11 | Guide only |
| DC | 1 | 2026, 2027 | Historical | 0 | 0 | 0/24 | 24 | 11 | 3 roster |
| DE | 3 | 2027 | Partial | 0 | 20 | 60/87 | 27 | 0 | 3 roster |
| FL | 67 | 2027 | Partial | 108 | 200 | 6151/7830 | 1679 | 0 | 9 county |
| GA | 159 | 2026, 2027 | Partial | 66 | 76 | 3690/14738 | 11048 | 0 | 3 roster |
| HI | 5 | 2027 | Partial | 16 | 0 | 64/80 | 16 | 0 | 5 county |
| IA | 99 | 2027 | Partial | 0 | 46 | 1529/3205 | 1676 | 0 | 3 roster |
| ID | 44 | 2026, 2027 | Partial | 0 | 33 | 244/1974 | 1730 | 68 | Guide only |
| IL | 102 | 2026 | Historical | 0 | 0 | Fallback | — | 270 | 6 county |
| IN | 92 | 2027 | Partial | 13 | 18 | 1898/3364 | 1466 | 0 | 3 roster |
| KS | 105 | 2027 | Partial | 17 | 40 | 2371/4266 | 1895 | 0 | 3 roster |
| KY | 120 | 2026 | Historical | 0 | 0 | Fallback | — | 69 | 5 roster |
| LA | 64 | 2027 | Partial | 44 | 53 | 1796/2586 | 790 | 0 | 5 roster |
| MA | 14 | 2026 | Historical | 0 | 0 | Fallback | — | 25 | 19 town |
| MD | 24 | 2026, 2027 | Historical | 0 | 0 | 0/902 | 902 | 20 | 8 county |
| ME | 16 | 2026 | Historical | 0 | 0 | Fallback | — | 41 | Guide only |
| MI | 83 | 2027 | Partial | 31 | 112 | 2972/3760 | 788 | 0 | 9 county |
| MN | 87 | 2026 | Historical | 0 | 0 | Fallback | — | 137 | 7 county |
| MO | 115 | 2027 | Partial | 26 | 49 | 2951/5516 | 2565 | 0 | 3 roster |
| MS | 82 | 2027 | Partial | 0 | 43 | 1281/2890 | 1609 | 0 | 3 roster |
| MT | 56 | 2027 | Partial | 12 | 61 | 725/1008 | 283 | 0 | Guide only |
| NC | 100 | 2027 | Partial | 72 | 83 | 2478/4669 | 2191 | 0 | 4 roster |
| ND | 53 | 2027 | Partial | 0 | 4 | 22/1410 | 1388 | 0 | 1 roster |
| NE | 93 | 2027 | Partial | 0 | 102 | 1930/5117 | 3187 | 0 | 3 roster |
| NH | 10 | 2027 | Complete | 12 | 16 | 245/245 | 0 | 0 | 3 roster |
| NJ | 21 | 2026, 2027 | Partial | 0 | 8 | 8/792 | 784 | 0 | 5 county |
| NM | 33 | 2026 | Historical | 0 | 0 | Fallback | — | 17 | 4 roster |
| NV | 17 | 2026, 2027 | Partial | 0 | 10 | 20/1016 | 996 | 28 | 5 county |
| NY | 62 | 2026, 2027 | Partial | 56 | 2 | 397/4473 | 4076 | 0 | 12 county |
| OH | 88 | 2027 | Partial | 24 | 78 | 3213/7161 | 3948 | 0 | 7 roster |
| OK | 77 | 2027 | Partial | 0 | 108 | 1644/3125 | 1481 | 0 | 3 roster |
| OR | 36 | 2026, 2027 | Partial | 6 | 13 | 446/694 | 248 | 0 | 15 county |
| PA | 67 | 2026, 2027 | Partial | 0 | 16 | 200/3842 | 3642 | 62 | 7 county |
| RI | 5 | 2026, 2027 | Partial | 0 | 5 | 25/90 | 65 | 0 | 3 roster |
| SC | 46 | 2027 | Partial | 49 | 51 | 1119/2048 | 929 | 0 | 5 roster |
| SD | 66 | 2027 | Partial | 0 | 34 | 273/1610 | 1337 | 0 | Guide only |
| TN | 95 | 2027 | Partial | 8 | 168 | 3322/5943 | 2621 | 0 | 4 roster |
| TX | 254 | 2027 | Partial | 21 | 747 | 6196/13828 | 7632 | 0 | 14 county |
| UT | 29 | 2027 | Partial | 9 | 22 | 424/663 | 239 | 0 | 4 county FFS |
| VA | 133 | 2026 | Historical | 0 | 0 | Fallback | — | 59 | 5 roster |
| VT | 14 | 2026, 2027 | Historical | 0 | 0 | 0/364 | 364 | 13 | Guide only |
| WA | 39 | 2026, 2027 | Partial, WA links | — | — | 1162/1194 | 32 | — | Apple Health |
| WI | 72 | 2027 | Partial | 94 | 45 | 751/2165 | 1414 | 0 | 13 county |
| WV | 55 | 2027 | Partial | 0 | 17 | 731/1070 | 339 | 0 | 4 roster |
| WY | 23 | 2027 | Partial | 0 | 14 | 280/622 | 342 | 0 | Guide only |
