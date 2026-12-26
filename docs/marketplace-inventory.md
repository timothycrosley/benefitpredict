# Local marketplace coverage audit

## Screened candidate, December 25

The older comparison tables below record earlier builds. Use the private review
scorecard for the current count. A billing organization may appear in several
rate groups. Inspect competing amounts across groups before filtering on the
expected cents. Keep the disclosure, product, billing ID, practitioner, service,
modifier, date, setting and applicable place of service together. A conflicting
amount can appear alongside unrelated services in a group. A display threshold
must never hide an otherwise applicable competing amount.

The screening pass retained 724,714 of 1,865,785 Ambetter links across 28
reviews. Separate Oscar and Texas Blue Cross checks removed 95,013 links.
Wellpoint rechecks withheld 903 Texas and 377 Florida direct fee links while
preserving the full set of direct service keys. The original frozen aggregates
lack the attribution needed to subtract a single provider. For affected networks,
the new count therefore uses only the remaining screened evidence. Unscreened
services on those networks remain uncredited. A withheld service can still
exist in the market.

The isolated checkpoint covers 5,969 plans and 139,309 listings. The broad count
of 56,791 with a price includes inferred and historical matches. Of the 56,036
with basket prices, 12 have a direct negotiated match and 1,267 have only direct
fee evidence among direct matches. Counts of newly credited services relative
to the screened baseline include revalidated old links. Use the difference
between completed checkpoints to measure actual net change.

The risk of double counting is particularly high when a product route survives
a rate exclusion. The scorecard records unfiltered keys, rejected admission
routes, rate holds, reviewed replacements and remaining keys separately.
`rate_overlap_hold` preserves prior counts and `fee_overlap_hold` preserves
previous fee link counts for affected keys.

The Georgia Oscar audit identified 552 conflicting service keys. The old
network summaries cannot isolate those keys or demonstrate participation.
Withholding the two summaries removed 74,730 service keys across 1,098
listings. This is a change in evidence quality, not a loss of offered plans.
Texas Blue Cross evidence supports at least three distinct billing IDs on
117,977 service keys. Common ownership is unknown.

Each validated dashboard has a private manifest. After browser and library
checks pass, run `python -m scripts.marketplace_review_receipt DIRECTORY` with
the comparison directory to append a reference under the private shared
`integration/checkpoints/` directory. Compare the checkpoint timestamp,
file digests and listing credit before combining team reports. Do not sum
successive snapshots. The service gap CSV identifies missing role and place
rules separately from missing local evidence. The denominator includes all
256 codes before clinical applicability checks.

Eight additional Oscar networks lost 34,035 disputed links. Of the prior
product matches, 4,290 service keys had no remaining evidence. The broader
recount replaced 200,710 historical service keys with 57,714 screened keys.
This reduced basket coverage by 941 listings. Six additional listings lost
their last price outside the basket. The 17 Missouri emergency leads and
two urgent care sites appear separately in the scorecard with no credit.

### Offline service review

Use the worktree Python package and the directory containing the private
comparison dashboard. The following lookups use only local files.

```python
from pathlib import Path
from benefitpredict import Dataset

market = Dataset(Path(comparison_directory) / "NH")
evidence = list(market.service_evidence(
    county="33011", plan_id="96751NH0150015", code="31231"
))
gaps = list(market.service_gaps(area="metro", code="99283"))
```

An absent service row means the review has no matching evidence. A missing
provider and setting rule means the matching process cannot measure that
code yet. Neither establishes that a service is unavailable.

The five-state ZIP pilot supports 90,456 existing service keys in Indiana,
North Dakota, New Hampshire, Texas and Florida. Each distance uses Census ZIP area reference
points. Within one area, mileage is unknown. The evidence does not establish
a specific service address, driving distance or geographic eligibility.
The Illinois lookup links 18 UnitedHealthcare parent plans to 3,849 RxNorm
entries each. The 2027 file lacks a retrieval date and variant identifiers.
Quantity limits conflict for 1191307. The issuer assigns 2717203 to the
medical benefit. Both are withheld from the pharmacy tier results.

```python
tx = Dataset(Path(comparison_directory) / "TX")
areas = list(tx.service_zip_distances(
    county="48039", plan_id="47501TX0030001", code="99213", origin_zip="77486"
))
il = Dataset(Path(comparison_directory) / "IL")
drugs = list(il.formulary(plan_id="42529IL0070012"))
```

The December 1 AvMed index identifies the only matched file for 64 Florida
plans as group coverage. The review retains the source and all 335 listings.
It excludes 48,501 historical service records across 307 listings in the
absence of a separate individual-market route. Check the market and variant
before reusing any schedule.

The pharmacy design review covers 742 standard variants across 7,026 listings.
The seven ACNext issuer member pages support 59 of these designs. Four HTML
captures stop after the relevant links. The 683 HCSC designs use the matching
issuer and federal summary links and existing retail extracts. Tier counts
do not identify covered drugs. Colorado prescription charges come from
separate plan summaries. Check the deductible exemptions and supply terms
before comparing tiers.

Use the reviewed pharmacy directory independently from the county shopping
area. The 42 CareSource and 773 OptumRx sites are a sample. Only CareSource
explicitly labels the reviewed pharmacies preferred. The 15,310 plan-site
links include locations already displayed in earlier releases.

```python
oh = Dataset(Path(comparison_directory) / "OH")
tiers = oh.pharmacy_design(variant="10337OH0010013-01", county="39017")
ga = Dataset(Path(comparison_directory) / "GA")
sites = list(ga.retail_pharmacies(plan_id="60224GA0010002", postal="30012"))
co = Dataset(Path(comparison_directory) / "CO")
terms = list(co.plan_benefits(plan_id="97879CO0380019", county="08029"))
```

### Local replay

Use an existing completed review as the parent. Verify the dedicated SSD
before any large job. The fork command uses the storage reservation and the
SQLite backup API. It refuses to reuse an existing database. Keep the printed
review name for future commands in the same worktree.

```bash
export PYTHONPATH=src
export BP_REVIEW=review-msq52kkq
.venv/bin/python -B -m scripts.marketplace_fork
```

Set `BP_REVIEW` to the newly printed review name before running
`scripts.marketplace_resume`. The following command prints its reconstruction.
Add `--run` only to process the new review. Keep all inputs local.

```bash
.venv/bin/python -B -m scripts.marketplace_resume \
  /mnt/benefitpredict/reports/inventory-gjy74n6p \
  /home/timothycrosley/Projects/benefitpredict/build \
  /mnt/benefitpredict/reports/national-discovery/billing-scahqaxh/ranges.parquet
```

Each review owns its inventory, pending and completed progress, CSV backlog,
and integration scorecard. Team discovery receipts stay in their shared read-only
source. The evidence browser must reference the same participation manifest as
the checkpoint. The screened December package is `participation-zwptuwcg`, paired
with `verified-web-6er9iid1` under the dedicated staging directory. Never point
a comparison build at a prior price browser.

## Frozen comparison and earlier integration

The December 23 release is the frozen comparison point. Count a 2027 listing once when
at least one price joins on county and network. Count each state and plan ID once
across its counties. Both measures include inferred routes. Neither measures the
share of people enrolled or the likelihood of finding a participating clinician.

| Measure | December release | Integrated private candidate | Target |
| --- | ---: | ---: | ---: |
| Plans with a local price | 3,474 / 5,384 | 3,655 / 5,384 | 95% |
| County offerings with a local price | 58,569 / 124,887 | 64,401 / 124,887 | 90% |

Of the original unpriced offerings, 35,948 have no route, 317 link to a network
with no prices in that state and 30,053 lack prices in the offering's county.
Of the priced offerings, 13,025 have exact plan links, 43,520 use network names,
862 use inferred county schedules and 1,162 come from Washington's separate catalog.
An exact plan link alone cannot establish provider participation.

## Integrated results

The eight integrated candidate markets add 5,677 previously unpriced offerings
across 181 plans. Five product supplements account for 2,175,805 additional
practice price rows. Four continuing-ID markets reuse unchanged prices.

| Market | Added offerings | Counties | Codes on the new product route | Held provider records |
| --- | ---: | ---: | ---: | ---: |
| Georgia | 2,268 | 84 | 3,505 | 373 |
| Texas | 960 | 66 | 9,614 | 101 |
| Florida | 321 | 21 | 13,078 | 54 |
| New York, Fidelis | 676 | 52 | 83 | 0 |
| New York, Excellus | 399 | 20 | 11,119 | 2 |

Private organization keys are reconstructed separately from both builds and
checked against every provider label and city. Keep existing IDs for an exact
county, organization, name and city match. Assign new IDs above the county
maximum for new organizations. Hold conflicting names or cities for review.
The first 528 held records reduced the standalone gain by 169 offerings.
Two more Excellus conflicts removed 7,184 rows and one county from that supplement. Some may
represent aliases or office moves. Do not attribute their prices to the old
practice without additional evidence. Never include the private keys in
distribution tables.

## Earlier standalone supplement results

| State | Plans | Counties with prices | Common-service offerings | Expanded offerings | Codes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Georgia | 27 | 84 | 2,214 | 2,268 | 3,520 |
| Texas | 15 | 73 | 900 | 1,065 | 9,615 |
| Florida | 16 | 25 | 385 | 385 | 13,085 |
| New York | 13 | 52 | 650 | 676 | 83 |

All gains are inferred product links with unverified provider scope. Each expanded
supplement preserves the original supplement's plans, practice IDs and price rows.
The scorecard excludes listings already priced in the December release. It does
not verify that the insurer covers any particular service.

The UnitedHealthcare [Texas index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json)
and [Florida index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Florida-Inc_index.json) list distinct file groups for medical,
ancillary, virtual and other benefits. Only the state medical provider group is used.
The catalog and CMS network IDs must match TXN011 or FLN011 in their own issuer.
Exclude Kelsey-Seybold and Sanitas anchor networks. The [separate Texas index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-Benefits-of-TX-Inc_index.json)
lists no file in the Texas provider group for 70754TX002 and 70754TX003.

The [Fidelis index](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_fidelis_index.json) supplies one file for the reviewed New York
products. The county availability in that catalog remains provisional. Its blank
catalog network field stays blank. The inferred link is recorded separately.

## Georgia review

The [Centene index](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json)
lists products 70893GA001 and 70893GA003 against the same December 2 file.
The [Georgia plan file](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/PLAN-PUF_20261106095934_2027.csv)
is the source for the retained Premier network mapping. The index identifies
products rather than full plan IDs. Three SELECT products share the file.
Keep all 27 Premier links inferred and all provider scope unverified.

The first pass uses the retained common-service extract. It contains 36,871
negotiated rows and two fee schedule rows across 82 counties. The expanded screen adds two counties. Do not combine provider IDs across
bundles. A full release candidate will need organization reconciliation and
a separate web build. No published data has changed.

## Reproduction

On the verified host, use the retained December inputs described in
[national processing](national-processing.md). Run the following from the worktree
with its own ignored build input links and project interpreter.

```sh
PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_inventory
PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_product GA TX FL NY
PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_breadth
PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_scorecard "$inventory" "${expanded[@]}" --originals "${originals[@]}"
PYTHONPATH=src .venv/bin/python -B -m unittest discover -s tests -p test_marketplace_product.py
```

The first command writes listings and route counts under reports on the data SSD.
Use its listings.parquet path for `inventory`. The second expects each original index cached under cache/national-coverage as
its SHA-256 digest plus .json. It writes a private standalone supplement under
staging/national-coverage. Its manifest pins the index and disclosure.
Set the Bash arrays `originals` and `expanded` to the directories printed by the
second and third commands respectively. Each run uses a new candidate directory.
The Rust reader reuses completed source screens when the input job, binary,
registry and rule fingerprints agree. The scorecard checks all original rows
against the new tables, then counts gains from county and network joins.

## Next source reviews by missing offerings

1. Texas UnitedHealthcare (2,229 remaining). Check local organization and
   specialty gaps on TXN011. Seek distinct anchor-network documentation.
2. Georgia CareSource (2,166). Inspect provider geography and rejected provider
   records on the linked network before acquiring additional files.
3. Ohio Antidote (1,428). Investigate the issuer index for a current product
   and network match.

## Continuing plan IDs and the service benchmark

The second candidate adds a separate crosswalk to existing local prices.
It preserves the 2027 plan catalog, premiums, benefits and ZIP restrictions.
A current individual-market disclosure must list the complete HIOS identifier,
with a reviewed 01 variant exception for Mountain Health CO-OP. Both catalog
years must contain the same ID and county. The prior plan must have an exact
route. Every price source used on that route in that county must be supported
by the disclosure index. The California check separates the northern and
southern files and excludes split Tulare County. The network connection is
inferred even though the disclosure ID matches. No provider participation is
confirmed by this method.

| Additional market | Plans | Newly priced offerings | At least 205 services |
| --- | ---: | ---: | ---: |
| California | 7 | 224 | 133 |
| DC | 11 | 11 | 11 |
| Idaho | 51 | 498 | 85 |
| Maryland | 20 | 320 | 30 |

Before provider reconciliation, the private candidate had 3,634 of 5,384 plans and 64,016 of 124,887
offerings with any price. The four product supplements and the four
continuing-ID markets initially contributed 5,447 new offerings. The release is unchanged.

### What a local comparison measures

The preliminary benchmark uses 256 unique billing units from the project's
patient vocabulary, omitting equipment, Medicare wellness visits and gene
therapy. The basket includes primary, urgent and specialist visits, labs,
imaging, mental health, therapy, maternity, surgery and inpatient care. It is a
fixed comparison set. Its distribution has not been validated against claims
frequency. It does not determine which services a plan covers.

Count a code once per plan and county. For comparison, require three distinct
local billing organization IDs on the same code, price basis, role and
modifier. Multiple offices, amounts or dates for one ID cannot create extra
choices. IDs are a proxy for organizations and do not establish independent
ownership. Keep explicitly negotiated prices separate from other bases.
Scope refers to file attribution. A single-network file alone cannot establish
that a provider participates in the specific plan.

The setting audit re-read 42 disclosures. All rows in 38 files were institutional
inpatient units. Their procedure codes cannot support estimates for outpatient
visits. Both columns below exclude those components. The broad price counts
above still include them. Only explicit MS-DRG units can count toward admissions.

| Mean share per offering | Release | Combined candidate |
| --- | ---: | ---: |
| Any local price | 14.89% | 16.17% |
| Three comparable organizations, any one basis | 8.16% | 8.97% |
| Three comparable organizations, negotiated | 6.40% | 6.94% |
| Metro, any price | 21.67% | 23.79% |
| Nonmetro, any price | 9.09% | 9.67% |

The [USDA 2023 county codes](https://www.ers.usda.gov/data-products/rural-urban-continuum-codes)
use metro codes 1–3 and nonmetro codes 4–9. This geography cannot distinguish
rural neighborhoods within metro counties. Washington county names match the
USDA name minus the County suffix. Other states use county FIPS codes.

The number of offerings reaching 80% of the basket rose from 5,424 to 5,727.
To approximate enrollment, distribute each state's 2026 CMS selections across
its listed 2027 counties by 2025 Census population, then equally across each
county's offerings. Include all 51 markets in the national denominator.
Markets without 2027 listings receive no coverage credit. This proxy rises
from 16.345% to 18.196%. Actual plan take-up and ZIP restrictions can change
the distribution. No estimate of verified participation, travel distance or
patient liability follows from these counts.

### Reproduce the combined audit

Use the same inventory and expanded bundle arguments as above. Cache the
original USDA CSV and the reviewed issuer JSON indexes by SHA-256 in the
private SSD cache under national-coverage. The pinned URLs and checksums
are in scripts/marketplace_basket.py and scripts/marketplace_continuity.py.
Use the decompressed JSON for Wellpoint.

```sh
export PYTHONPATH=src
.venv/bin/python -B -m scripts.marketplace_identity "${expanded[@]}"
# Set identity to the printed private mapping directory.
.venv/bin/python -B -m scripts.marketplace_combine "$identity" "$inventory" "${expanded[@]}"
# Set combined to the printed eight-market directory.
.venv/bin/python -B -m scripts.marketplace_basket "$inventory" "${expanded[@]}" --combined "$combined"
.venv/bin/python -B -m scripts.marketplace_web "$combined"
.venv/bin/python -B -m scripts.marketplace_parity "$combined"
PYTHONPATH=src .venv/bin/python -B -m unittest discover -s tests -p 'test_marketplace_*.py'
```

The report directory contains a basket, network-service counts, the private
crosswalk and baseline/candidate measures in Parquet. Join measures to services
by state, county and network and to the basket by code. To inspect the provider,
amount and source records, use the integrated state tables for all eight changed
markets and the original release for the others. IDs in standalone supplements
are local to each supplement and cannot be used with the integrated tables. Dates are insurer snapshots, with missing dates counted
separately. The priority CSV ranks networks under the threshold by the proxy
weight times the missing share. It does not account for acquisition cost yet.


### Using the private candidate

Open a local state with `benefitpredict.Dataset(Path(combined) / "TX")` from
the worktree Python source. The website builder creates a separate preview
directory next to the state datasets. It reuses unchanged price blocks after
checking their hashes, exports changed blocks from the integrated Parquet and
compares their contents to all the source rows. The parity script checks
selected negotiated and fee schedule examples through the offline Python and
JavaScript readers. Published release pins are unchanged. Browser regression
tests use the existing website fixtures. They do not enable the candidate.

### UnitedHealthcare directory corroboration

Run `PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_directory "$combined" "$identity"`
on the verified SSD host to compare the new Texas and Florida product routes
with the retained UnitedHealthcare exchange directories. The private report
pins the two directory files and source disclosures. It requires an individual
NPI from the same billing organization's roster, a registry county, a matching
directory state and ZIP, and an explicit 2027 HIOS plan ID. Keep directory
dates, tiers and grouping counts. This test cannot identify which clinician
performs a service, establish appointment availability or determine whether
the insurer would pay a claim. A missing match does not establish exclusion.

| State | Priced groups | With clinician evidence | Offerings with a match | Matched group with an inpatient component sharing a basket code |
| --- | ---: | ---: | ---: | ---: |
| Texas | 586 | 24 | 275 | 219 |
| Florida | 390 | 26 | 225 | 209 |

The overlapping codes do not qualify as outpatient service evidence.
All matching directory entries reported a non-preferred tier. Keep this pilot
separate from the plan-to-file evidence and from estimates of verified network
participation. These checks do not change the evidence label used by either reader.

## Illinois individual marketplace filings

Run `uv run --with python-calamine==0.10.0 python -m scripts.marketplace_illinois`
with Poppler installed, the retained `build/parity20/filings-2027.csv` and
[CMS 2027 URR file](https://www.cms.gov/files/zip/urr-puf-2027.zip) at
`/mnt/benefitpredict/raw/parity20/urr2027.zip`. The guarded job retrieves missing
[Illinois filings and decisions](https://idoi.illinois.gov/consumers/consumerinsurance/health/affordable-care-act--aca----illinois-rate-filings.html)
by digest. Each run writes a fresh private directory under
`staging/national-coverage` on the SSD. Check audit.json before using its siblings.

All 263 Illinois exchange filing candidates matched by ID, submission and metal
to CMS worksheet 2. The initial schedules cover 517 plan and rating area pairs
with 51 age bands each. Separate tobacco amounts are absent for plans marked
“No Preference”. The combined United table agrees with its split tables.
Molina was off exchange. Existing Ambetter benefit documents link to 25 IDs.

For a non-smoking 21-year-old, compare only the listed issuer, rating area and
metal in the [state analysis](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/2027-analysis-of-illinois-on-exchange.pdf).
Of 306 county minima on pages 14, 16 and 20, 297 match one filed amount exactly.
All nine exceptions list Oscar. Its approved average change differs from its request.
This includes 20 Silver minima withheld from the site because they exceed the
corresponding benchmark. Keep the site's existing reference set unchanged.

None of the 102 page 18 benchmarks equals a gross filed amount under those
same filters. [CMS explains the role of essential health benefits](https://www.cms.gov/cciio/resources/fact-sheets-and-faqs/downloads/second-lowest-cost-silver-plan-technical-faqs12162016.pdf#page=4).
As a diagnostic, subtract the excess of the CMS non-EHB adjustment factor over
one as a share of gross premium. Round once to cents. This reproduces the
reported amount for one candidate in 100 counties. For example, McHenry's
$545.04 times 0.9988 rounds to $544.39. Kendall and Will remain unmatched.
The formula is an empirical check. It cannot establish the exchange's actual
allocation, second-place ranking, eligibility or a household credit.

Obtain Oscar's revised schedule, final exchange tables, plan-level EHB shares
and county and ZIP eligibility before promoting these rates. An area can have
different offers across counties. No national coverage numerator changes here.

## New York filing and price update

The scorecard uses the eight-market build with the newer New York state
directory substituted. The earlier build remains intact. The 2027 adult
denominator remains fixed for comparison. Track the separate child-only
filings outside these totals until plan availability can be validated.

### Plan and benchmark checks

The [DFS final exhibits](https://myportal.dfs.ny.gov/en/web/prior-approval/ind-and-sg-medical/2027-final-exhibits)
and CMS inventory align on 297 exchange IDs with positive regional rates.
All 236 adult plans match the site's approved household templates.
Exhibit 23 differs from the approved single-person rate for 12 MetroPlus
and 33 UnitedHealthcare plan-region combinations. Keep the approved templates.

The remaining 61 IDs have the child-only flag in Exhibit 23. Retain their
191 regional amounts as exhibit evidence only. Nine child-only IDs come from
the two issuers with adult conflicts. Seven additional CMS IDs have no positive
2027 regional schedule in the reviewed exhibits. Obtain the exchange's
child-only rates and service areas before enabling a household comparison.

Restricting Silver cards to the 26-year dependent limit brings 61 of 62
gross second prices closer to the independent benchmark, with 43 within $1.
No exact matches result. Clinton's second price remains unchanged. The largest
remaining differences are in Broome and Tioga. Verify CDPHP availability and
obtain exchange EHB shares. The sensitivity test leaves both the calculator
and every dependent option intact.

### Directory evidence and Excellus

Every record in the [state provider archive](https://health.data.ny.gov/d/skw4-cisw)
says Quarter 2 2026, as do the filenames. The catalog description mentions
2025. Preserve the row date and treat all matches as historical. The reader
checked 16,753,689 provider and 904,858 ancillary rows. Join the PNDS ID
and specific medical indicator from Exhibit 23. This finds historical
network records for 224 adult and 57 child-only IDs. Exclude the generic
commercial indicator on the other 16. A directory site does not prove plan
availability in its county.

The [Excellus individual disclosure index](https://news.excellusbcbs.com/developer-info/transparency-coverage-mrf)
supplies two schedules. Match product, design and continuing county IDs to
the approved catalog and require PNDS 0038, medical indicator 1 and NYN005.
Of 493 distinct files, 44 contain an explicit Excellus Exchange Network
reference. Keep only those groups within each archive. Require every local
registry member for that source and billing key to be an organization with
the same legal name and city and a historical ancillary NPI, ZIP and county
match. Omit unresolved names and conflicts. Keep product applicability
inferred and provider scope unverified. No new current participation claims
follow from these checks.

The private increment adds 356,672 practice price rows dated November 17,
2026. Of those, 355,052 are fee schedules and 1,620 are negotiated.
Of the 399 additional offerings, 60 have a negotiated amount in any code.
Only 220 gained a basket service, including 140 metro and 80 nonmetro.
Twenty gained a negotiated basket service. None reached 80% of the basket.
Next investigate the unnamed clinician and mixed rosters using evidence
linking individual NPIs to billing organizations. Keep Univera and Bassett
separate.

### Reproduce the NY increment

Use the verified SSD host, Poppler, 7z, the project ingest binary on PATH
and the existing NY DFS and December Excellus caches. Run from the worktree.
The filing reader uses python-calamine 0.10.0. Each build prints its output
directory. Use the earlier combined directory and its identity map as inputs.

```sh
export PYTHONPATH=src
.venv/bin/python -B -m scripts.marketplace_pnds
uv run --with python-calamine==0.10.0 python -B -m scripts.marketplace_ny "$dfs_cache"
# Set ny to the printed plan directory.
PYTHONPATH=src:scripts .venv/bin/python -B -m scripts.marketplace_excellus "$excellus_cache" "$ny"
# Set screened to the printed compact directory.
.venv/bin/python -B -m scripts.marketplace_ny_prices "$screened" "$combined" "$identity"
# Set increment to the printed ny-exchange directory.
.venv/bin/python -B -m scripts.marketplace_web "$increment"
.venv/bin/python -B -m scripts.marketplace_parity "$increment"
.venv/bin/python -B -m scripts.marketplace_basket "$inventory" "${expanded[@]}" --combined "$combined" --ny-exchange "$increment"
```

The NY subdirectory is a standalone local candidate. Keep the adjacent
private identity maps and all network rosters off public storage.

## Persistent discovery

Run the following from the dedicated checkout with the verified SSD mounted.
The arguments point to the basket report directory, the listing inventory
directory and the retained build directory containing parity20, pricecheck19,
repair19, expansion, resolve19, find19 and rates-us. The admission workers
also use the output of scripts.marketplace_setting and scripts.marketplace_admissions.

```bash
export PYTHONPATH=src
.venv/bin/python -B -m scripts.marketplace_discovery "$report" "$inventory" "$build" --limit 5000
.venv/bin/python -B -m scripts.marketplace_discovery "$report" "$inventory" "$build" --resume --public-pages --limit 5000
.venv/bin/python -B -m scripts.marketplace_hospital "$report" "$combined"
.venv/bin/python -B -m scripts.marketplace_facilities "$build" "$report" "$admission_links"
```

The first run reads the existing archive and materializes the individual
structures matching catalog IDs or product prefixes. Keep the original archive
as the reference for other markets. Read the inventory under
`/mnt/benefitpredict/reports/national-discovery`. Use read-only SQLite queries.
The database retains historical catalog entries, current county offerings,
filings, insurer indexes, index structures, source aliases, attempts, reviews,
jobs and run history. Join evidence to source by SHA-256. Query strings are
removed from display URLs, which are leads only. Never use a stripped URL as a
unique content identifier. Legacy CSVs without observation dates keep null dates.
The resume flag reuses the imported archive and source tables. Omit it after
changing source inventories. Work restarts interrupted tasks under the exclusive
ingestion reservation and skips completed digest checks. The local scorecard
is replaced atomically during processing and on exit.

The priority is a heuristic for triage. For exact routes, subtract the minimum
possible overlap of negotiated and scoped service counts from the basket.
Other routes retain the full verification gap. Weight by county selection
proxy and multiply by evidence weights of 1 for exact, 0.8 for index ID,
0.4 for network name and 0.15 otherwise. Add a 10% reuse bonus per additional
state. Divide by estimated read time plus one second. Reuse cached normalization
before considering raw bytes. Measured throughput updates the estimate between
batches. These weights are not probabilities. Related files can address the same
gap. Never sum the opportunity scores across files.

The optional public worker checks reviewed issuer landing pages once, in
parallel across hosts. It checks robots instructions and holds redirects,
policy failures and restricted responses. It stores source hashes and outgoing
links for review. It does not follow arbitrary page links, schedule itself or
provision cloud infrastructure. A same-host index is a lead only. A local
checksum or matching Parquet row count does not prove network applicability.
The counts in impact deduplicate plan IDs within each failure class and may
overlap across classes. Zero linked offerings means no attributable exposure
in the current inventory. Transport errors retain their original details when
neither an HTTP failure nor a DNS, TLS or timeout diagnosis is supported.

### December 25 run

The inventory contains 6,252 filing IDs across 51 markets. Eight markets
have filings but no 2027 county listings in the frozen inventory. The 5,384
listed plan IDs are a separate denominator. The registry recorded 127,507
public endpoint observations at 80,928 distinct redacted URLs. The archive
scan matched 387,158 disclosure entries across 3,400 individual reporting
structures. The first two work batches performed 38,723 tasks across 15,911
keys. These include metadata checks for 11,392 normalized files and content
hashes for 4,461 other retained files. No cloud resources were created.

The private hospital supplement covers 7,211 facility prices in 225 counties
across 24 states. Four additional disclosures yielded no eligible rows.
An existing single-source route in the same state and county linked 1,899
offerings across 205 plans in 13 states. This adds 3,642 service and offering
pairs. For 1,778 offerings this is the first qualifying basket service,
leaving 65,239 with none before the billing update. No route was upgraded. Neither the hospital roster
nor the facility address establishes a patient's entitlement to these rates.

The independent directory check covered 19 state files. It required facility
type, exact NPI, registry city and ZIP, current directory date, explicit HIOS
plan ID, year 2027 and an applicable county. Of 1,566 offerings with a
matched facility, 1,323 also have the same price route and 1,250 have a
routed basket unit. The 243 without matching routes remain directory evidence
only. All matched entries are non-preferred. Do not infer patient cost sharing
or payment from the listing.

Pass the admission and facility output directories back to discovery to
reconcile both layers and write progress.json and backlog.csv.

```bash
.venv/bin/python -B -m scripts.marketplace_discovery "$report" "$inventory" "$build" \
  --resume --links "$admission_links" --facilities "$facility_directory"
```

The network backlog is separate from the per-file worker queue. It ranks
verification gaps using weights of 1 for exact routes, 0.6 for corroborated
facilities on inferred routes, 0.4 for other routed offerings and 0.15 for
missing routes. Relative effort is 1 for reviewed normalized inputs, 3 for
retained files and 10 for new acquisition. These planning assumptions require
calibration as evidence accumulates. The basket table in progress.json is
the comparison before the admission overlay. Remaining counts in the backlog
include the overlay. The completed run has no active scheduler.

## December 25 billing organization review

The four-state private candidate adds 391,730 professional fee schedule
rows across 4,560 county practice IDs, including historical routes.
The inventory counts only 2027 offerings. It keeps the original network
confidence. The Maryland route uses inferred continuity. No negotiated
service count changes. Any local price rose from 64,246 to 64,401 offerings.
Ten Maryland offerings already had a price outside the basket.

| State | Added rows | Offerings improved | First basket service | Additional offering and service pairs |
| --- | ---: | ---: | ---: | ---: |
| FL | 193,524 | 416 | 0 | 34,685 |
| GA | 808 | 136 | 8 | 1,512 |
| MD | 42,280 | 210 | 10 | 17,000 |
| TX | 155,118 | 756 | 147 | 59,976 |

Including the separate admissions review leaves 65,074 offerings without
a basket service. The updated table above excludes the admissions overlay.
Use the full raw identifier type, a registered organization NPI, a rendering
clinician in the same group and county and at least one clinician in the
billing ZIP. Require a single approved network in the source, a professional
fee schedule, outpatient applicability and valid expiration. A missing Texas
provider group excludes all 360 affected blocks. Never infer identifier type
from digits. Preserve the previous rows and IDs and reject name collisions.

The independent December 17 Elevance directories support 89,036 distinct
2027 plan, county and basket code combinations across 34 Texas and Florida
plans. These include previously priced combinations. They overlap the
increment above. Require a participating listing, matching city and ZIP,
the individual NPI in the billing group, applicable specialty and the actual
disclosed amount. Of these combinations 45,677 have at least three practice
IDs for comparable terms. Ownership independence and patient cost remain
unverified. General price results retain their provider scope label.
The SQLite clinician_unit table and private directory files hold the narrower
evidence. Georgia and Maryland receive no directory credit in this check.

Use the SSD reservation for the Rust build with target directory
cache/national-coverage/billing-reader. The discovery inventory must already
contain the retained Anthem index links. Run the following modules with the
project environment and PYTHONPATH=src. Each build prints its output path.

1. Run scripts.marketplace_billing to cache the approved raw inputs by digest
   and reader version. Run scripts.marketplace_billing_bundle with the
   earlier combined directory to produce the four-state candidate.
2. Run scripts.marketplace_billing_directory and scripts.marketplace_web
   separately against the candidate. Run scripts.marketplace_parity with
   the candidate and TX FL MD GA. The offline comparison covered 60 queries.
3. Repeat the combined basket audit with the NY exchange option and add
   `--billing "$billing" --directory "$directory"`. Pass the resulting
   report to discovery with the same admissions and facility options.
4. Run scripts.marketplace_billing_leads once to scan the pinned normalized
   inputs. Supply the resulting ranges.parquet with `--billing-ranges`
   on subsequent discovery runs. The billing_probe table caches bounded
   header samples by digest. The billing-review.csv queue divides each
   plan's remaining weighted service gap among its candidate files and
   discounts uncertain network scope. Cost units approximate a startup,
   each 100 MB and each million provider rows. Off-exchange leads stay
   separate. The values are planning estimates and cannot be counted as
   coverage. A sample never substitutes for the full network and terms check.

### Multipart review

Run scripts.marketplace_multipart after the scorecard is imported. The
December New Hampshire check required both Anthem parts in the same index
structure for each of 12 exact plan IDs. Keep source-specific group IDs and
practice IDs separate. Compare legal names, cities and amounts before
deduplicating services. Three directory parts corroborated 1,824 existing
plan, county and code combinations across 26 clinicians. None added a
service. These private results remain separate from the four-state bundle.
Rerunning discovery with the ranges file excludes reviewed parts from the
acquisition priorities for that scorecard only.

### Private national candidate and joint review

The integration coordinator owns the candidate and the files under
`reports/national-coordination/integration` on the verified data volume.
Consult both teams' backlog.json files before starting work. Submit a
versioned directory under discovery with source URLs, retrieval times, SHA-256
digests, plan and county keys, rejected rows and a reproducible check.
Use the SSD reservation for writes. Coordinate large transfers separately.
Review new submissions independently before crediting them.

Run scripts.marketplace_discovery with the original basket, inventory and
build directories and --resume. Retain the admission, facility and billing
options from the original run. For a new import, --handoff takes the area
and rate packages, --controls the Illinois audit, retained Virginia documents
and federal benefit supplement, and --additional the Kentucky review and
continuity routes. Supply the reviewed supplement directories via --perry,
--aspirus, --ky-documents and --ct-benchmark. The imported table records
the selected versions. The --participation argument points to a single
cumulative private package. Rebuild from a known prior package and never
overwrite it. Reconcile progress.json with integration/scorecard.json after
each completed run. Use the last completed report while a refresh is active.

* One listing is a plan ID and county in 2027. State filings, issuer contracts
  and corroborated service areas have different evidence. Consult listing_proof
  and preliminary_area for geography and ZIP limitations. An issuer map does
  not establish a final exchange sale. A filing may describe a withdrawn plan.
* The frozen cohort has 124,887 listings and 5,384 plan IDs in 43 markets.
  Use expanded for the current denominator and current_basket for service counts.
  Direct fee schedules, negotiated amounts, inferred products and inpatient
  evidence are separate. Count a plan, county and code once across components.
  A directory entry alone cannot confirm a negotiated amount or patient cost.
* The combined scorecard assigns each metric and unit to its first accepted
  contributor. Evidence contributions can overlap. Preliminary schedules,
  variant documents and prices have different units and cannot be summed.
  official_age_schedule and official_benefit_link cover supplements only.
* The [Kentucky exchange maps](https://khbe.ky.gov/Plans/Pages/New_Plan_Year_Health_Insurance_Companies.aspx)
  corroborate issuer areas alongside the [preliminary CMS extract](https://downloads.cms.gov/files/2026-10-20-synthesis.zip).
  Keep Transition products and conditional cost-sharing designs separate.
  The [Oscar Virginia forms](https://www.hioscar.com/forms/2027/va)
  support contract geography. Maine issuer documents remain distinct from
  verified county sales. No preliminary premium is treated as final.
* scripts.marketplace_perry validates the state exhibits against three other
  area 9 schedules. scripts.marketplace_medical_gzip checks the retained
  bytes, entity, date, group membership and complete reader output even when
  an HTTP media type was misleading. The resulting cache is private. Join
  network labels by provider group before interpreting a rate.
* Generate the offline price browser with scripts.marketplace_evidence_web
  and check the resulting index.html with scripts/marketplace_evidence_test.cjs
  using the same participation directory as its second argument. Keep the
  output local. No site release, upload or scheduled refresh is involved.

The queue doubles the estimated yield of a file when all affected
listings lack a basket service. It scales that bonus linearly with the
empty share. Network review uses equal weights for service and verification
gaps with a further service-gap bonus proportional to the empty share.
Costs and confidence remain planning estimates. A match for a previously
priced service increases the evidence count only. first_services counts
listings gaining their first basket service across the overlay. No listing
is counted twice for multiple providers, billing classes or sources.

Use canonical_offering for the NJ and NV plan IDs. original retains the
county-specific alias. No prices or benefit links are inherited from
superseded identifiers. A plan whose ID is corrected in only some counties
can increase the plan count without adding a single listing. CDPHP service
area exclusions are recorded in cdphp_review. Preserve the denominator
for the national enrollment proxy and leave removed weights unassigned.

The coverage_history table stores the completed report timestamp, headline
counts and versioned inputs. The scorecard milestone compares the latest two
completed checkpoints, including decreases. The first checkpoint has no
delta. Successful replays do not themselves imply new coverage.

scripts.marketplace_pa_individual accepts the PA audit folder, retained
Highmark filing directory (pa.pdf and hbg.pdf) and a verified Perry supplement.
It checks all 298 pairs of age schedules against both filings. The private
browser covers two issuers and displays Centre County ZIP restrictions.
Use the PA state argument for the mobile comparison test.


### Private premium and admission updates

Run `scripts.marketplace_nj_individual` with the approved NJ identity folder.
The 40 plans use the state's 51 age factors and base premiums. Keep the
original calculator ID in `original_id`. The price crosswalk conveys no
benefits, provider tier or network participation. Run `scripts.marketplace_pa_combined`
with disjoint verified PA package directories. Check both tobacco settings
with `scripts/marketplace_individual_test.cjs` and its PA argument.

After verifying a package, register its reviewed manifest digest, state
and expected count in `marketplace_premium_libraries.REVIEWS`. Run
`python -B -m scripts.marketplace_premium_libraries FOLDER` on the SSD host
after a completed discovery checkpoint. A combined package can replace
a subset only when all original listing keys and source digests remain.
Use `--premium-libraries` for an explicit full set on the discovery command.
Never sum the library measure with supplemental schedules or preliminary leads.

Use `--il-areas` and `--il-routes` together for corroborated county scope
and historical HCSC inference. Use `--ne-admissions` and `--al-admissions`
with independent review folders. These match December product disclosures,
issuer directories, exact sites and unconditional admission terms. They
do not establish current plan-specific amounts. Keep `--nj-hospitals`
evidence outside counted prices. The separate discovery receipt ledger
records team leads without awarding coverage for self-reported results.

## Household, restricted and hospital cash packages

Use the full discovery command with `--supplements` for the reviewed Vermont
and New York household packages and the Houston discounted cash package.
A subsequent full refresh reuses the recorded paths when omitted. New York
includes the state HMO service area and requires the original approval,
exhibits and Plan Finder checksums. Newly listed counties start with no
inherited prices, provider links or population credit. Keep the federal
area and exhibit conflicts visible in the household reader. Vermont uses
a separate HIOS crosswalk to the original local identifiers.

Use `--limited-libraries` for restricted and preliminary age schedules.
Alaska requires ZIP3, California and partial Maryland require ZIP5, and
DC and Nevada lack separate tobacco quotes. Preliminary Colorado, Oregon
and Minnesota rates stay out of verified coverage. A federal standard
design is counted once per reviewed listing and each document reference
once per standard variant. Link counts do not verify live participation.

`python -B -m scripts.marketplace_cash` replays the pinned Memorial City
file. Keep charge code, modifier, revenue code, facility setting and
disclosure date together. Conflicting amounts for a billing key are
excluded. Cash charges never contribute to insured prices or provider
participation. The local browser and CSV remain private.

## Private checkpoint replay and admission review

Use `python -B -m scripts.marketplace_resume INVENTORY BUILD BILLING_RANGES`
with the same three input directories as the completed run. Inspect the
printed command or append `--run` for a guarded local replay. The reader
compares the inventory input versions and progress timestamp with the last
completed checkpoint. It refuses an interrupted checkpoint. In that case,
reuse the original explicit replay command with the original inputs.
Scheduled refreshes remain paused.

The old UHC admission overlay joined hospital identifiers without proving
that the billing entity on each rate belonged to that hospital. The
inventory retains those units in `admission_hold`, clears the inferred
directory routes and excludes them from basket counts. Alabama product evidence is replayed separately. Nebraska maternity
rates stay on hold pending service-specific location evidence. Do not restore the original overlay based on NPI or EIN alone.

Run `python -B -m scripts.marketplace_admission_screen LINKS` with the
admission-links directory to reconcile the held units to source-specific
provider groups and prices. The optional `--raw` checks the selected
Louisiana, Tennessee and Texas terms against retained disclosures.
A normalized legal-name match is a screening result. Directory, site,
participation, product and billing evidence must still be reviewed.
Neither this diagnostic nor a matching charge admits an insured price.

Virginia whole-county listings require the same complete service footprint
in state records and preliminary CMS data, plus issuer corroboration.
Listings do not inherit premiums, benefits, provider participation,
prices or enrollment weight. Keep partial areas and tier conflicts separate.

## Offline county review

The directory containing a completed comparison dashboard includes a
checksum manifest and one coverage Parquet file per represented market.
The Python reader and browser use the same listing IDs and evidence counts.
Washington uses county FIPS in the Python export. County presence does
not guarantee availability at every address. A blank plan title means
the comparison import has no separately verified marketing name.

```python
from pathlib import Path
from benefitpredict import Dataset

market = Dataset(Path("comparison-directory") / "KY")
for listing in market.service_coverage(county="21001"):
    print(listing["plan_id"], listing["priced_services"], listing["basket_size"])
```

Direct negotiated counts are a subset of direct services. All priced
services include historical and inferred evidence. Three billing IDs
do not guarantee independent ownership. Patient-cost calculations need
service-specific benefit rules and local evidence beyond these counts.

The Kentucky and Virginia Anthem reviews use on-exchange contracts
and preserve relevant exceptions such as shared visit limits and
separate preferred hospital terms. Virginia rating-area examples
cannot establish county-specific tax credits.

Use `python -B -m scripts.marketplace_cash --louisiana` for the separate
St. Helena schedule. The hospital lists one cash charge across repeated
payer rows. Reject conflicting prices, settings and missing amounts.
Preserve the revenue code and mark the unspecified billing class.
The hospital charge schedule and the swing-bed provider identifier
have different scopes and must not be combined.
