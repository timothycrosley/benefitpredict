# MVP New York individual and group disclosures

December 25, 2026. The retained [MVP index](https://mrf.healthsparq.com/mvp-egress.nophi.kyruushsq.com/prd/mrf/MVP_I/MVP/2026-12-01/tableOfContents/2026-12-01_MVP_index.json.gz)
is 9,693 bytes, SHA-256
`9bca38cd9e9770eb06b6c270a070d7170659fc327bba101c72dc17b3bbab4eae`.
The source path says December 1, 2026. Version 1.3.1 has no
`last_updated_on`. No rate files were opened.

Of 140 structures for 56184NY, 54 pair the same HIOS ID across
individual and group markets, 26 are individual only and 60 group
only. All 21 current basket IDs are paired. Both entries in each
structure give the same plan name, MVP Premier / Premier Plus /
Secure, and HIOS type. Only the market value differs. The individual
entry is first eight times and second thirteen times. Preserve both
markets. Using the first entry alone would lose thirteen explicit
individual links.

| Prefix | Suffixes in source order | Zero-based reporting structure |
| --- | --- | --- |
| 56184NY014 | 0012–0017, 0030, 0031 | 280–285, 295, 296 |
| 56184NY015 | 0008, 0010, 0015, 0018, 0108, 0109 | 299–302, 319, 320 |
| 56184NY020 | 0004–0009 | 387–392 |
| 56184NY022 | 0002 | 413 |

Each pair references exactly one shared in-network URL whose file
name contains the full HIOS ID. Across IDs all 21 URLs and inventory
digests are distinct. The description is generic. No explicit network,
tier or pricing distinction between markets appears in the index.
Seven structures also carry a separate allowed-amount field. The
546 structures in the complete index name 554 distinct in-network
URLs with no URL reused across structures.

## Inventory cross-check

Use `staging/national-coverage/review-szr868bk/inventory.sqlite`
read-only. Filter `current_basket.plan glob '56184NY*'`. For each
ID match the complete set of distinct `routes.url` to the structure
and compare `source.sha` by URL with `evidence.sha` by ID.
Each current ID matches one URL and one digest. No
`rate_overlap_hold` row was present for this issuer.

All 21 plans have 45 counties, totaling 945. The prior
`review-89ij5u66` snapshot had only 905. The change is 40 additional
NYN001 rows for 56184NY0220002 alongside five older NYSOH Medical
Network Indicator 1 rows. No services appear for that plan.
The other 20 plans each have scoped services in 36015 and 36065
only, ten and 106 services respectively. No negotiated or direct
credit appears. Do not infer a new network from the common name.

Exact inventory evidence also covers 56184NY019 suffixes 0006, 0007,
0008 and 0013 at positions 378, 379, 380 and 385. Each has only the
individual market flag. None appears in the 2027 basket. A 2026
individual medical file cannot establish 2027 marketplace eligibility.

## Child-only NY019 evidence

Indexed issuer and regulator materials distinguish all four IDs from
ordinary individual plans. The [2026 New York DFS application, page 26](https://myportal.dfs.ny.gov/documents/538523/45010862/MVP_HP_IND_BOTHX_MVPH-134515640_Application#page=26)
lists these HIOS IDs and state form codes. MVP's
[2027 creditable coverage table, page 7](https://www.mvphealthcare.com/-/media/project/mvp/healthcare/documents/employer/medicare-credible-coverage-determinations/2027-medicare-creditable-coverage-determinations.pdf#page=7)
and [page 8](https://www.mvphealthcare.com/-/media/project/mvp/healthcare/documents/employer/medicare-credible-coverage-determinations/2027-medicare-creditable-coverage-determinations.pdf#page=8)
retain the form stems under individual on/off exchange and describe
the child-only designs. The year suffix changes. This form
crosswalk leaves the 2027 HIOS assignments unverified.

| Earlier exact child-only evidence | Form stem | 2027 Premier design |
| --- | --- | --- |
| [56184NY0190006](https://myportal.dfs.ny.gov/documents/538523/30694419/MVP%20HP_IND_BOTHX_MVPH-133645852_Application.pdf#page=55) | NY-HMO-DS-001-S-CO | Silver 1 |
| [56184NY0190007](https://myportal.dfs.ny.gov/documents/538523/30694419/MVP%20HP_IND_BOTHX_MVPH-133645852_Application.pdf#page=58) | NY-HMO-DG-001-S-CO | Gold 1 |
| [56184NY0190008](https://myportal.dfs.ny.gov/documents/538523/26751980/MVP%20HP_IND_BOTHX_MVPH-133225809_Application.pdf#page=181) | NY-HMO-DP-001-S-CO | Platinum 1 |
| [56184NY0190013](https://myportal.dfs.ny.gov/documents/538523/30694419/MVP%20HP_IND_BOTHX_MVPH-133645852_Application.pdf#page=53) | NY-HMO-DB-002-S-CO | Bronze 2 |

The [2027 Silver 1 child-only summary](https://www.mvphealthcare.com/plans/plan-documents/-/media/project/mvp/healthcare/documents/2027/ny/sbc/individual/mvp-premier-silver-1-child-only.pdf#page=1)
also identifies the restricted product. The [2027 DFS filing roster](https://myportal.dfs.ny.gov/en/web/prior-approval/ind-and-sg-medical/additional-information-2027)
lists MVP individual HMO under MVPH-134941994. No indexed 2027
plan-level filing linked the four identifiers to exchange counties.
Keep them separate as child-only leads. Neither off-exchange-only
classification nor a new exchange listing follows from this evidence.
