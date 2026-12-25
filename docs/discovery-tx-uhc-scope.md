# Texas UnitedHealthcare 40220 hospital directory scope

Run `python -B -m scripts.discovery_tx_uhc_scope` against the verified private mount.
It verifies seven pinned local inputs and emits the shortlist to stdout. Keep the
output private. The script reads saved projections only.

## Denominator

The coverage team's `marketplace_workers.hospital` selects known-county organization
hospital NPIs with institutional inpatient MS-DRG rates and screens terms, amount
uniqueness and geography. Its admission projection contains 40 Texas NPIs in
34 counties. Nonhospital providers and outpatient-only facilities fall outside that
selection. The coverage team's `marketplace_facilities.match` starts with the
selected NPIs, checks facility type, city, state and ZIP, plan year 2027, and
update date in the year through 2026-12-25. Directory street identity and plan
participation at each particular address remain unverified.

The [Texas directory](https://providermrf.uhc.com/api/stream/ui/ifp/providers/JSON_Providers_TXIEX.json)
is recorded as 548,945,117 bytes with SHA-256
`45e969055f2f58eddca6eadba5e2cd313cbda6f7008d070b8fb1796a3e1b3632`
in retained provenance. The replay uses the saved TX projection.
Its 40220 subset has 19 NPIs in 16 counties, all NON-PREFERRED, with 219
distinct routed plan-county pairs for 14 standard designs. Harris contributes
nine routed pairs. Keep six additional Harris Kelsey-Seybold designs separate
(0080032/33/34 and 0090006/07/09), all with missing route. Statewide retail,
urgent care and independent outpatient participation remain unknown.

## Independent service evidence

The retained [CMS hospital listing](https://data.cms.gov/provider-data/dataset/xubh-q36u)
links 15 of 19 via the hospital county recovery table using NPI, county and
ZIP and then CCN. Fourteen report emergency services. TOPS Surgical Specialty
Hospital reports no. Four lack a CCN in this join. This flag establishes only
general capability. No matching CMS outpatient hospital utilization by provider
and service was identified locally. A payment schedule alone cannot establish
actual delivery or individual-market prices.

The three December 2026 UHC rate projections routed to 40220 show institutional
inpatient terms only in the settings audit. The prior four hospital indexes
listed 92 links, with limited prefix sampling. The separate Memorial City
review distinguishes UnitedHealthcare Exchange from United KelseySeybold
Exchange. Its April 2026 NPI differs from the CMS-linked NPI and its UHC
outpatient APC rows specify an algorithm. Hold both products.

## Priorities for independent hospital disclosure review

| Hospital | CCN | ZIP | Routed designs |
|---|---|---|---|
| St Luke's Hospital at The Vintage | 670075 | 77070 | 9 |
| CHRISTUS Mother Frances Jacksonville | 451319 | 75766 | 14 |
| CHRISTUS Mother Frances Winnsboro | 451381 | 75494 | 14 |
| Hospitals of Providence East Campus | 670047 | 79938 | 14 |
| Resolute Health Hospital | 670098 | 78130 | 14 |

Each needs independent site, product, tier, billing entity, setting, dated
amount, service terms and utilization checks. No prices or coverage additions
are supported by this shortlist.

### Checksum record

The private `build/discovery-census/tx-uhc-scope.json` SHA-256 is
`1898e4cd21233febd00537830c78bd369466c781d6ab54eb6f2263062bcec081`.
Its `pins` object identifies all seven input paths and SHA-256 values.
The [CMS listing](https://data.cms.gov/provider-data/dataset/xubh-q36u) digest is
`ff2a82a7149975fb86348e7f901aa3bcd9f3701e8b0ecd0ab34702df193ff559`.
The directory projection digest is
`2e0d5cef5e7648edecdcbdd096e6c3685336cc784fba6cfcebcfa11967c1e40a`.
These digests check file identity. There is no publisher signature verification.
