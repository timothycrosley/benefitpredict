# Nationwide application tracker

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
modules needing the Medicaid branch's storage helpers. Preserve the normal storage
checks and scheduling policy when resolving this.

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
3. **In progress.** All 51 markets enter through `site/app/entry.js`. The shared
   workspace owns the mode switcher, person editor and keyboard routing. Service
   books and marketplace catalogs register their source-specific panels with it.
   Common rating, federal credit, deductible, copay, coinsurance and annual total
   functions live in `site/app/engine.js`. Check installation and every market.
4. **Pending.** Check regressions, accessibility, size, privacy and branch hygiene,
   then write a local release summary and pull request draft. Publication requires
   a separate decision.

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
2026.12.21.2. Its plan counts below are catalog counts, not equivalent price joins.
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

| Market | Counties | Catalog years | Price evidence | Exact 2027 | Inferred only | Pairs | 2026 priced | Program guide |
| --- | ---: | --- | --- | ---: | ---: | --- | ---: | --- |
| AK | 30 | 2027 | Partial | 3 | 8 | 238/292 | 0 | 2026-12-19 |
| AL | 67 | 2027 | Partial | 14 | 28 | 1310/2903 | 0 | 2026-12-19 |
| AR | 75 | 2027 | Partial | 0 | 38 | 1563/2850 | 0 | 2026-12-19 |
| AZ | 15 | 2027 | Partial | 0 | 76 | 344/626 | 0 | 2026-12-19 |
| CA | 58 | 2026, 2027 | Partial | 0 | 121 | 511/1228 | 18 | 2026-12-19 |
| CO | 64 | 2026, 2027 | Partial | 70 | 14 | 1298/2617 | 0 | 2026-12-19 |
| CT | 8 | 2026 | Historical | 0 | 0 | Fallback | 11 | 2026-12-19 |
| DC | 1 | 2026, 2027 | Historical | 0 | 0 | 0/24 | 11 | 2026-12-19 |
| DE | 3 | 2027 | Partial | 0 | 20 | 60/87 | 0 | 2026-12-19 |
| FL | 67 | 2027 | Partial | 108 | 200 | 6151/7830 | 0 | 2026-12-19 |
| GA | 159 | 2026, 2027 | Partial | 66 | 76 | 3690/14738 | 0 | 2026-12-19 |
| HI | 5 | 2027 | Partial | 16 | 0 | 64/80 | 0 | 2026-12-19 |
| IA | 99 | 2027 | Partial | 0 | 46 | 1529/3205 | 0 | 2026-12-19 |
| ID | 44 | 2026, 2027 | Partial | 0 | 33 | 244/1974 | 68 | 2026-12-19 |
| IL | 102 | 2026 | Historical | 0 | 0 | Fallback | 270 | 2026-12-19 |
| IN | 92 | 2027 | Partial | 13 | 18 | 1898/3364 | 0 | 2026-12-19 |
| KS | 105 | 2027 | Partial | 17 | 40 | 2371/4266 | 0 | 2026-12-19 |
| KY | 120 | 2026 | Historical | 0 | 0 | Fallback | 69 | 2026-12-19 |
| LA | 64 | 2027 | Partial | 44 | 53 | 1796/2586 | 0 | 2026-12-19 |
| MA | 14 | 2026 | Historical | 0 | 0 | Fallback | 25 | 2026-12-19 |
| MD | 24 | 2026, 2027 | Historical | 0 | 0 | 0/902 | 20 | 2026-12-19 |
| ME | 16 | 2026 | Historical | 0 | 0 | Fallback | 41 | 2026-12-19 |
| MI | 83 | 2027 | Partial | 31 | 112 | 2972/3760 | 0 | 2026-12-19 |
| MN | 87 | 2026 | Historical | 0 | 0 | Fallback | 137 | 2026-12-19 |
| MO | 115 | 2027 | Partial | 26 | 49 | 2951/5516 | 0 | 2026-12-19 |
| MS | 82 | 2027 | Partial | 0 | 43 | 1281/2890 | 0 | 2026-12-19 |
| MT | 56 | 2027 | Partial | 12 | 61 | 725/1008 | 0 | 2026-12-19 |
| NC | 100 | 2027 | Partial | 72 | 83 | 2478/4669 | 0 | 2026-12-19 |
| ND | 53 | 2027 | Partial | 0 | 4 | 22/1410 | 0 | 2026-12-19 |
| NE | 93 | 2027 | Partial | 0 | 102 | 1930/5117 | 0 | 2026-12-19 |
| NH | 10 | 2027 | Complete | 12 | 16 | 245/245 | 0 | 2026-12-19 |
| NJ | 21 | 2026, 2027 | Partial | 0 | 8 | 8/792 | 0 | 2026-12-19 |
| NM | 33 | 2026 | Historical | 0 | 0 | Fallback | 17 | 2026-12-19 |
| NV | 17 | 2026, 2027 | Partial | 0 | 10 | 20/1016 | 28 | 2026-12-19 |
| NY | 62 | 2026, 2027 | Partial | 56 | 2 | 397/4473 | 0 | 2026-12-19 |
| OH | 88 | 2027 | Partial | 24 | 78 | 3213/7161 | 0 | 2026-12-19 |
| OK | 77 | 2027 | Partial | 0 | 108 | 1644/3125 | 0 | 2026-12-19 |
| OR | 36 | 2026, 2027 | Partial | 6 | 13 | 446/694 | 0 | 2026-12-19 |
| PA | 67 | 2026, 2027 | Partial | 0 | 16 | 200/3842 | 62 | 2026-12-19 |
| RI | 5 | 2026, 2027 | Partial | 0 | 5 | 25/90 | 0 | 2026-12-19 |
| SC | 46 | 2027 | Partial | 49 | 51 | 1119/2048 | 0 | 2026-12-19 |
| SD | 66 | 2027 | Partial | 0 | 34 | 273/1610 | 0 | 2026-12-19 |
| TN | 95 | 2027 | Partial | 8 | 168 | 3322/5943 | 0 | 2026-12-19 |
| TX | 254 | 2027 | Partial | 21 | 747 | 6196/13828 | 0 | 2026-12-19 |
| UT | 29 | 2027 | Partial | 9 | 22 | 424/663 | 0 | 2026-12-19 |
| VA | 133 | 2026 | Historical | 0 | 0 | Fallback | 59 | 2026-12-19 |
| VT | 14 | 2026, 2027 | Historical | 0 | 0 | 0/364 | 13 | 2026-12-19 |
| WA | 39 | 2026, 2027 | Separate code evidence | — | — | 1194 listed | — | Apple Health |
| WI | 72 | 2027 | Partial | 94 | 45 | 751/2165 | 0 | 2026-12-19 |
| WV | 55 | 2027 | Partial | 0 | 17 | 731/1070 | 0 | 2026-12-19 |
| WY | 23 | 2027 | Partial | 0 | 14 | 280/622 | 0 | 2026-12-19 |
