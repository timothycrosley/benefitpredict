# Direct rate bindings reviewed December 25, 2026

Private evidence only. The indexed `routes`, `disclosure`, `evidence` and
`current_basket` lookups in `reports/national-discovery/inventory.sqlite`
support no new current direct prices. A product ID, network label and a
specific variant identify different scopes.

## CareSource

The retained [issuer index](https://www.caresource.com/rest/cs/data/1.0/tic/)
has SHA-256 `19f3ed9afee147b6cbb89cf3289a699303d6766f7ca5c9d485b1d2e8b8d597d7`.
Its individual IDs are products 35107NV001/002 and 87416WI003/005/006.
Only WI003/006 are represented in the 18 current Wisconsin lookups.
Use the SHA prefixes below in `archive/blobs/<first two>/<sha>.zip`.

| Retained URL | SHA prefix | Header finding |
| --- | --- | --- |
| [NV specific](https://www.caresource.com/vendor/tic/data/caresource_HIXNV_specific_in-network-rates.zip) | 6d58e2c210b42b0c | 35107NV001001503, Sep 22 |
| [NV nonspecific](https://www.caresource.com/vendor/tic/data/caresource_HIXNV_nonspecific_in-network-rates.zip) | 84d6b217ac35e0eb | 77552OH001022202, Dec 2 |
| [WI specific](https://www.caresource.com/vendor/tic/data/caresource_HIXWI_specific_in-network-rates.zip) | b206abae9accb680 | 87416WI003004303, Sep 22 |
| [WI nonspecific](https://www.caresource.com/vendor/tic/data/caresource_HIXWI_nonspecific_in-network-rates.zip) | 8aef78c6221b4398 | 77552OH001022202, Dec 1 |

All dates are 2026. Ten specific part headers agree with each internal
index. Wisconsin specific review used only the ZIP directory, first 1 KiB
per part, internal index and small retained projections. Both sets of five
nested nonspecific headers identify Ohio. Hold these files pending issuer
clarification. Do not reassign them to Ohio. The two specific variant 03
headers cannot bind every 2027 plan or variant 01.

- Nevada has 272 empty pairs. The 196,854-byte specific archive contains
  13,994 institutional negotiated FFS items, blank setting, 753 distinct
  codes. Every code type repeats the three-digit code itself. Require a
  declared code system. Only the prior 35107NV0010003 network label
  appears in the route table. The current 0010015 base has a separate
  [2027 SBC reference](../scripts/national_caresource.json).
- Wisconsin has 162 empty pairs. All 36 represented pairs have both date
  bounds Sep 22, none undated. Each of 18 plans has 13 services in 55009
  and ten in 55133. Only the specific SHA has a retained
  `compact/broad-20261223/prices/<sha>/` projection, with 28 negotiated
  rows and 24 fee schedule rows respectively before basket filtering.
  The nonspecific `compact/national-practices-20261220-both/WI/<sha>.parquet`
  has zero rows. This supports source attribution by date and geography,
  without individual price lineage. Verify provider participation, setting,
  expiration and arrangement before any expansion. The normalized rates
  omit the latter three fields.

## Missouri and South Carolina

- Missouri Oscar 69512MO001 uses product-level network 029 for 14 plans.
  Medica 53461MO007/008 remains [derived only](discovery-medmo.md).
  Blue KC JPCBC0002 explicitly lists 34762MO059 endings 0009, 0010,
  0013 and 0020. Hold 0028. The same 13 Anthem IDs occur on all six
  local URLs. Require network-specific evidence and hold 32753MO098
  endings 0049–0052 and 0056–0058.
- South Carolina 73107SC001 has seven IDs across all 50 First Choice
  files in `build/discovery-acnext-v2/manifest.json`. Hold 0015 as new,
  and 0006 and 0009 for Premier to Enhanced changes. Review the remaining
  five IDs for facility-specific terms. [Blue 26065](discovery-sc-tn.md)
  has 49 direct IDs, including 14 on both IE and IE_CB. Hold 070–074
  endings 0015 and 0016 as peers. [Oscar 59798](discovery-sc.md)
  lacks the network 075 schedule.

## Texas

The 2027 federal network, service-area and plan attribute PUFs assign
40220TX0080032–0034 and 40220TX0090006, 0007 and 0009 to
[TXN012 Kelsey-Seybold Anchor](https://www.uhc.com/xtxdocfindks2027).
TXS012 covers five whole counties, 48039, 48157, 48167, 48201 and
48339. Both products also carry [TXN011](https://www.uhc.com/xtxdocfindg2027)
plans. Preserve that distinction.

The [Texas index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json)
has a December URL and a January 1, 2027 update field. Its product-level
Texas Provider Network source supplies no Anchor identification.
Amwell, National Ancillary, dental and vision cannot supply that evidence.
Doctor On Demand and Optum Everycare lack network files. The separate
Benefits of TX index for issuer 70754 has no Texas Provider Network file
and no 40220 listing. The retained Dec 15 facility projection
`facility-directory-jqhgoes4/TX.parquet` has only nonpreferred records
for these six plans, all in Harris County. Do not extend the TXN011
review across the 30 unresolved pairs. Require an explicit Anchor
schedule and a matching participating site.

The two retained BCBSTX outpatient extracts have no institutional POS
values. All 901 BAV and 250 BFT institutional rows for 99282–99285
lack POS. All 1,184 and 740 professional rows respectively carry the
same list of 18 places including 23. None is specific to 23. The
existing hospital projection covers 13 emergency-capable CMS sites
but excludes those codes. Its hospital role screen uses 22 eligibility.
Do not transfer facility participation to a professional biller.

## Medica medical and vendor routes

The retained March 1, 2026 metadata in `build/discovery-medica/latest.json`
has SHA-256 `2db2788020d0d6b2f49763dec8b17158fb8a8663d18fea68e38c7044c6dccb52`.
The eight selected product IDs account for 60 plans and 1,237
plan-county pairs without current service evidence.

| Product IDs | Plans | Pairs |
| --- | ---: | ---: |
| 20305NE003, 20305NE004 | 10 | 390 |
| 53461MO007, 53461MO008 | 16 | 328 |
| 57845WI005, 57845WI006 | 18 | 135 |
| 73751ND013, 73751ND014 | 16 | 384 |

The retained [Medica Insurance Company index](https://mrf.healthsparq.com/medica-egress.nophi.kyruushsq.com/prd/mrf/MEDICA_I/MEDICA/2026-03-01/tableOfContents/2026-03-01_Medica-Insurance-Company_index.json.gz)
and related metadata supply no later medical route for these plans.
Joining disclosure URLs to retained source digests and reading
`normalized/national-20261220/<sha>/meta.json` gives November 20,
2025 for the eight product files. The shared OBH 3002 source reports
November 16, 2025. PHCS is present except on WI006 and ND014 and
reports February 7, 2022 despite the October 2025 filename.

The separate [December Dean index](https://mrf.healthsparq.com/medicahealthplans-egress.nophi.kyruushsq.com/prd/mrf/MEDICAHEALTHPLANS_I/DEAN/2026-12-01/tableOfContents/2026-12-01_DEAN-HEALTH-PLAN_index.json.gz)
has individual products 38345WI001 and 38345WI008. The MMSI entries
in the earlier manifest are group market only. Neither supports a
substitution. The prior restricted Medica endpoint was left untouched.
This is a retained metadata review and cannot establish whether a newer
vendor publication exists elsewhere.
