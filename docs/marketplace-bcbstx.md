# Texas Blue Cross issuer and negotiated-price review

The 2027 issuer directory supplies explicit plan IDs and a named tier.
The November 20 medical disclosure index supplies ten-character product
IDs. Keep all results at **product disclosure with corroborated 2027 plan
tier and provider** confidence. None establishes a direct fourteen-character
plan-to-price link or a patient's cost. Keep all artifacts private.

## December 25 findings

The [issuer index](https://www.bcbstx.com/aca-json/tx/index_tx.json)
links the [plan file](https://www.bcbstx.com/aca-json/tx/plan_tx-1.json)
and 119 medical directory shards. Each shard's checksum was verified.
Every medical listing included every catalog plan for that tier with an
explicit 2027 year. The December 2 plan feed agrees on tier for all 551
plans and on unique marketing names for 549 after removing the service mark.
Hold 33602TX0461116 and 33602TX0461120 because their summary rows include
both Balance and Champion names. The medical files dated November 16
passed single-network checks for Blue Advantage HMO and MyBlue Health HMO.
The source filename date for Blue Advantage differs from its content date
by one day. Exclude capitation, vision, incomplete rate blocks, percentage
payments, modifiers and amounts expiring before January 1, 2027. The
reader found 50 missing Blue Advantage groups affecting 1,149 rate blocks
and 28 missing MyBlue groups affecting 587 blocks.

| Professional evidence | Blue Advantage | MyBlue Health | Total |
| --- | ---: | ---: | ---: |
| Plans | 463 | 86 | 549 |
| Plan and county pairs | 2,426 | 121 | 2,547 |
| Distinct plan, county and service combinations | 152,370 | 14,756 | 167,126 |
| Combinations with at least three same-role billing IDs | 109,131 | 10,286 | 119,417 |
| Plan and county pairs with code 99213 | 2,138 | 114 | 2,252 |
| Existing provider price rows independently checked | 247,405 | 88,578 | 335,983 |

All professional results already have local prices. Each uses the existing
screened single-network amount and private county billing identity, an
exact negotiated amount, an explicit allowed place of service, matching
billing group and clinician, Washington specialty rules, a local registry
entry and an individual listing with matching city and ZIP on December 7.
One witness per price is retained. These witnesses include 19,601 distinct
individual NPIs across 143 counties and 197 service codes. Separate billing
IDs do not establish ownership independence. The checks do not establish
appointment availability or an exact street-level service location.

The separate institutional review identifies 13 CMS hospital sites across
10 counties. Of 2,711 distinct plan, county and service combinations, 650
would add a local price across 148 offerings relative to the private
scorecard before this review. Four sites had ambiguous registry ZIPs.
The hospital address crosswalk supports 504 of the additional combinations
at those sites. None is the first basket service for its offering. A total
of 1,061 combinations overlap the professional review. Preserve both
components independently. The institutional file has explicit outpatient
setting and blank place-of-service values. Restrict the screen to services
that allow hospital outpatient care. Never assert an explicit POS 22 from
the source.

Hospital candidates require matching CMS and registry site evidence, a
current facility listing with matching NPI, ZIP, city and street, an acute
hospital taxonomy, an exact legal billing name after punctuation and case
normalization and a typed EIN. Conflicting amounts or billing IDs within a
site, role, network and code are held. Apply the one-fifth through three
times median filter with at least three distinct billing organizations.
These research rows remain outside the state bundle and coverage totals.
In particular, merging requires preserving all existing price IDs,
checking practice presence across networks and packaging validation.

## Reproduce privately

Use Python 3.14 with the project environment and PYTHONPATH=src.
The commands require the retained parity20 manifest, the national registry,
the private Texas identity map, a compiled typed reader at the billing
reader cache path and the SSD checks in scripts.wa_storage. Each stage prints
its output directory. Pass it to the following stage. The rate cache reuses
reader and disclosure digests. All commands operate offline.

```bash
.venv/bin/python -B -m scripts.marketplace_bcbstx "$parity_manifest"
.venv/bin/python -B -m scripts.marketplace_bcbstx_rates
.venv/bin/python -B -m scripts.marketplace_bcbstx_verify "$directory" "$identity/TX-base.parquet"
.venv/bin/python -B -m scripts.marketplace_bcbstx_check "$verified" "$identity/TX-base.parquet" "$candidate" "$score"
.venv/bin/python -B -m scripts.marketplace_bcbstx_hospitals "$verified" "$hospital_counties" "$score"
```

For the professional review use the two units Parquet files under the
verification directory. Group by plan_id, county and code and take the
maximum practices over comparable roles. The supported files include
private witnesses and use panel-local rate and group IDs. Join each file
only to its own panel catalog by county. Never combine the two catalogs
before this step. In the hospital file deduplicate by plan_id, county and
code before counting. Keep the private witness files, provider identifiers,
billing identifiers and source inputs off the website and out of Git.
