# HMO Louisiana 19636 market labels and 2027 exceptions

Reviewed December 25, 2026. Inputs were the retained discovery worktree report `build/market-screen.json`, the 88,501-byte local [December 1, 2026 HMO Louisiana index](https://bcbsla.sapphiremrfhub.com/tocs/202612/2026-12-01_hmola_index.json) and indexed issuer excerpts. No new file transfer, rate payload, portal session or outside inventory query. The index is stored under `/mnt/benefitpredict/archive/blobs/05/` as `05cb0817f3fa4c66c72bf9b16821ee9ee539f2f46d6d50a7354cfa1740db1a49.json.zst`. The decompressed SHA-256 matches its filename. Network-specific medical files have November 3, 2026 in their names. Neither that date nor the December reporting date establishes 2027 payment terms.

The index contains 624 Individual and 505 Group occurrences across all structures. Only 624 occurrences match the 40 current plan keys in the screen, of which 564 are Individual and 60 are Group. The equal totals of 624 come from different subsets. Group 40 full IDs across all structures after restricting to HIOS, using each row's actual market field and retaining all names. Four match only Group, four have both labels and 32 match only Individual. A base plan appearing in multiple structures is one plan. Zero-based structure numbers below are local to this index.

## Group only in the rate index

All four corresponding designs appear in the [2027 individual brochure](https://www.lablue.com/individual-solutions-brochure2027#page=11), printed page 9, under Bronze with 90/70, $9,900, two virtual PCP visits at zero cost and HSA eligibility. The single asterisk for Blue POS flags a geographic limitation. A double asterisk denotes off-exchange-only designs elsewhere. No direct HIOS market correction follows from a title. Every matching row for the four IDs, including the CSR-02 and CSR-03 names, carries Group in the retained disclosure.

| Full plan ID | Network and medical structure | Group prefixes | Parishes | Empty in report |
| --- | --- | --- | ---: | ---: |
| 19636LA0220020 | Blue POS H008, 4 | XUQ, XUY | 50 | 5 |
| 19636LA0230012 | Community Blue H009, 8 | XUT, XUJ | 4 | 0 |
| 19636LA0590008 | Signature Blue H017, 3 | QBE, QBB | 5 | 0 |
| 19636LA0610017 | Precision Blue Monroe H027, 1 | FQT, FQW | 5 | 1 |

The screen already uses network-name matches for these 64 listings. Their parish keys partition the 64 keys of 19636LA0220017 exactly, with no overlap. No new listing follows. The [Blue POS exception](https://www.lablue.com/shop-plans/2027/blue-pos) excludes precisely the other three designs' 14 parishes.

* [Community Blue](https://www.lablue.com/shop-plans/2027/community-blue) covers Ascension, East Baton Rouge, Livingston and West Baton Rouge. The four codes are 22005, 22033, 22063 and 22121.
* [Signature Blue and Precision Blue](https://www.lablue.com/shop-plans/2027/select-networks) have distinct areas. Signature covers Jefferson, Orleans, St. Bernard, St. Tammany and Tangipahoa (22051, 22071, 22087, 22103, 22105). The $9,900 Precision design has the Monroe marker only and covers Caldwell, Morehouse, Ouachita, Richland and Union (22021, 22067, 22073, 22083, 22111). Exclude the Precision Baton Rouge area for this design. A network provider in another parish cannot extend the sales area.

The six empty listings are 22013, 22065, 22081, 22117 and 22125 under Blue POS and 22021 under Precision Monroe. Historical [Precision](https://www.lablue.com/web/applications/sbcportal/sbcs/2026/19636LA0610017-01.pdf#page=1) and [Signature](https://www.lablue.com/web/applications/sbcportal/sbcs/2026/19636LA0590008-01.pdf#page=5) summaries corroborate 2026 titles only.

## Mixed labels in the medical structures

| Plan ID | Parishes / empty | Group row | Individual rows |
| --- | --- | --- | --- |
| 19636LA0220017 | 64 / 5 | XUQ CSR-03 | XUQ and XUY base, CSR-02 |
| 19636LA0220019 | 64 / 5 | XUQ base | XUY base, CSR-02 and CSR-03 |
| 19636LA0610013 | 5 / 0 | FQT Baton Rouge base | FQW base, CSR-02 through CSR-06 |
| 19636LA0610014 | 5 / 1 | FQT Monroe base | FQW base, CSR-02 through CSR-06 |

All 138 mixed listings are labelled exact in the screen. Preserve a review flag for the conflicting named row and do not infer a prefix's exchange status from the alternate prefix. The issuer brochure still shows the $7,500 Blue POS standardized Bronze design. The index's standardized $2,000 Blue POS and $6,000 Precision labels differ from the corresponding $2,500 Gold and $6,400 Silver designs advertised for 2027. An unchanged base key cannot establish unchanged benefits.

## Other routes and limits

H008, H009, H017 and H027 also carry respectively four, four, four and six other matched IDs with exclusively Individual labels. They support investigation of the shared network schedules. They do not authorize moving rates between product IDs. H032 is a different set even when Blue POS wording recurs. Structure 2 combines vision and dental references. Structures 0 and 6 have hundreds of links across multiple sets. No unique substitute medical schedule can be selected from those structures by HIOS alone.

Reproduce by decoding the pinned index, grouping reporting_plans by full HIOS ID, structure ordinal, plan_market_type and plan_name, and intersecting IDs with the report's matched keys for 19636LA. Validate each report input row against reporting_structure[structure].reporting_plans[position] for ID and market. Count distinct parish keys per full ID, separating zero service counts. Preserve the difference between eligibility by design name, the disclosed market, and year-specific billing evidence. No pricing or market upgrade.
