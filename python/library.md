# BenefitPredict for Python

Query [BenefitPredict's public dataset](https://huggingface.co/datasets/benefitpredict/rates)
for all 50 states and DC with Python 3.10+. Find plans, inspect benefit terms, compare
practice prices for a billing code and look up Medicaid documents. No API key required.

```sh
pip install benefitpredict
```

See the [source installation guide](https://github.com/timothycrosley/benefitpredict/tree/main/python) to build a wheel locally.

## First lookup

Download one market explicitly. DC is small and has historical prices for 2026.
You can run the rest of the example offline in a new Python session.

```python
import benefitpredict as bp

bp.download("DC")
dc = bp.load("DC")
print(dc.counties())  # {'11001': 'District of Columbia'}
print(dc.codes("11001")[:10])
row = next(dc.prices("99213", county="11001", year=2026, evidence="exact"))
print(row["plan_id"], row["provider"], row["usd"], row["basis"])
```

Use strings for billing codes and FIPS keys to keep leading zeros. You can also
pass a unique county name. Use the keys in `counties()` to resolve ambiguity.
For service discovery, try `bp.search_procedures("knee")` or
`bp.get_procedure("99213")`. The curated vocabulary covers a subset of priced
codes. Use `codes()` for the codes in the main price table.

## How many local prices can I compare?

For one offering, use the same code, plan and county as your price lookup.

```python
availability = dc.price_availability(
    "99213", county="11001", plan_id=row["plan_id"], year=2026
)
print(availability["comparable_organizations"], availability["latest"])
```

The result counts local billing organizations with any price and the largest
group with explicitly negotiated prices for the same role and modifier.
It includes the earliest and latest known disclosure dates and a count of
undated rows. Zero means no matching evidence. Pass `zip_code` to check
ZIP restrictions. An unavailable offering raises `ValueError`. A plan or
product match cannot confirm that a particular provider participates.

## From plans to providers

```python
plan = next(dc.plans("11001", year=2026, plan_id=row["plan_id"]))
print(plan["name"], plan["benefits"], plan["premiums"], plan["zips"])
for price in dc.prices("99213", county="11001", plan_id=plan["plan_id"], year=2026):
    print(price["provider"], price["city"], price["evidence"], price["usd"])
    break
```

Every plan, provider and price has `state`, `county` (five-digit FIPS string)
and `county_name`. For example, `wa.plans("King")` and `wa.plans("53033")`
select the same county. Fields unavailable in a market are `None`.

- `plans(county=None, *, year=None, plan_id=None, carrier=None, zip_code=None)`
  includes plans without price evidence. Use `benefits` for the source’s
  benefit terms and `details` for additional attributes. Benefit labels and
  rule formats vary by issuer and market.
- `premiums` is a tuple of monthly Decimal dollars before subsidies. Missing
  amounts stay `None`. A 51-entry band covers ages 0–14, then 15 through 63,
  then 64+. Eight entries represent household tiers. The tuple is `None`
  when there is no published band or a ZIP is needed to select one.
- Pass a county and a five-digit `zip_code` string to apply published `zips`
  restrictions and resolve the rating area. Check `rating_area` and
  `premiums_by_area` for the catalog’s area keys and dollar bands. Washington
  supplies county bands directly. ZIP filtering does not verify residence.
- `providers(county=None, *, city=None)` returns practice labels and local IDs.
  Always pair provider IDs with county, market and release.
- `prices(code, *, county=None, plan_id=None, year=None, network=None, basis=None,
  provider_id=None, evidence=None)` returns practice rows. Setting year or plan ID
  joins to matching plan offerings. Filtering by evidence alone also joins
  plans outside Washington. In Washington it filters network prices directly,
  so a price shared by several plans appears once. Multiple plans can share a
  network and repeat a price. Keep the year and plan ID together. Outside
  Washington, check `evidence` for inferred links. Unfiltered practice rows
  include all networks and rate types.
- These methods yield dictionaries. Empty results mean no match. Prices preserve
  every amount in `cents` and provide `usd` as a tuple of Decimal dollars.
  Keep the basis, role, modifier, disclosure date and scope with the amounts.
  They describe individual billing units. Confirm participation and patient
  costs with the insurer. Missing evidence is unknown.
- Washington prices use the network’s latest disclosure. Year selects plan
  networks. The `evidence` field and filter use the source’s network `link`
  in Washington and the plan match elsewhere. A Washington `verified` link
  and an `exact` plan match have different meanings. Check `referral` for
  Washington referral warnings.

## Supplemental listings, details and historical prices

Some revisions include extra state tables. An explicit `bp.download` fetches
the files declared in that state's `additions.json` and checks their SHA-256
digests. The three methods below also verify the requested file offline.
An older revision or a state without that table yields no rows. A declared
file that is missing or has a different digest raises an error. The original
`plans()`, `prices()`, `codes()` and cost estimates keep their existing inputs.

For a local candidate, pass its state directory to `bp.Dataset`. For a published
revision, pass the result of `bp.load` or `bp.download` to the same function.

```python
from pathlib import Path
import benefitpredict as bp

def inspect_county(market, county, year):
    for offer in market.additional_listings(county, year=year):
        details = offer["details"]
        print(offer["plan_id"], offer["name"], details.get("zip_status"))
    for item in market.additional_details(county, year=year, kind="age_schedule"):
        print(item["plan_id"], item["record"])
    for price in market.historical_prices("99213", county=county, year=year):
        print(price["plan_id"], price["provider"], price["usd"],
              price["basis"], price["evidence"], price["snapshot"])

# With a candidate library directory in the current working directory
inspect_county(bp.Dataset(Path("library") / "NM"), "35001", 2027)
```

Each method accepts an optional `plan_id`. Prefer a five-digit county FIPS
string, especially for new areas. Listing `details` retains the original
availability restrictions, benefit terms, references and premium information
when provided. Check residence and ZIP requirements before using a county
listing. Detail records can include `plan_references`, `pharmacy_tiers`,
`age_schedule`, `household_schedule` and `standard_benefits`. Keep each
record's original rating rules and units. Missing values mean unknown.

Historical prices use scalar integer `cents` and decimal `usd`. Omit the code
to browse observations across services. The year selects a plan year.
Check `snapshot`, `directory_date`, `expiration_date`, `billing_class`,
`setting`, `service_codes`, `modifier` and `source_sha` for the observation.
A direct plan disclosure names the plan. An inferred product link uses a
shared product. Neither confirms participation, service delivery or patient
cost. A shared price can recur under several plans. Keep fee schedules
separate from negotiated amounts.

## Medicaid and custom analysis

```python
medicaid = bp.download("medicaid")
for entry in medicaid.directory("TX"):
    print(len(entry["plans"]), len(entry["documents"]))

with dc.connect() as db:
    print(db.execute("""
        SELECT basis, count(*) FROM prices WHERE code = ? GROUP BY basis
    """, ["99213"]).fetchall())
```

The Medicaid directory covers markets outside Washington. Omit the state to
iterate all entries. Some references are unresolved. Use `connect()` for your
own local DuckDB queries, DataFrames (with pandas installed) or exports. Views
mirror the original Parquet files, including JSON strings, Washington county
names and original premium units (dollars in Washington, cents elsewhere). Markets have
`plans`, `providers`, `prices` and, outside WA, `catalog`. Medicaid has
`directory`. Use `metadata()` for accompanying JSON files and `path` for
direct file access.

## Reproducibility and storage

`bp.STATES` lists all markets. `bp.cached_states()` lists completed local
markets. `download()` reuses an existing copy. `load()` and queries never
fetch missing data. The default revision is pinned in `bp.REVISION`.
Pass the same full dataset commit ID as `revision=` to download, load and
list a different compatible release. Each revision has its own directory.
New downloads are verified before being made available.

Set `BENEFITPREDICT_CACHE` or pass `cache_dir=` to override
`~/.cache/benefitpredict`. Check available space before downloading large
markets. The wheel contains code only. This library covers the published state
tables and Medicaid directory. Separate website tools, raw disclosures and
private staging files are outside its scope.

See the [dataset guide](https://huggingface.co/datasets/benefitpredict/rates)
for coverage, sources and attribution. BenefitPredict labels and data structure
are CC BY 4.0. Underlying materials retain their source terms. CPT is a
registered trademark of the American Medical Association.

## Experimental local estimates in 0.2.0

Estimates require the matching native extension. For the 0.2.0 release use
`pip install 'benefitpredict[native]==0.2.0'` on supported CPython platforms.
For an unreleased checkout follow the [local build instructions](https://github.com/timothycrosley/benefitpredict/tree/main/python).
Data-only installs can query the dataset without Rust or the extension.
Install dependencies and fetch the public market separately from calculations.
Use `load` for offline work. The example uses synthetic allowed amounts per
occurrence in dollars, with the order and member indices supplied by the caller.

```python
import benefitpredict as bp

wa = bp.load("WA")
household = bp.Household(county="King", income=85000, ages=[34, 36, 5])
care = bp.Care(events=[
    bp.Claim("pcp", allowed=150, count=4),
    bp.Claim("specialist", allowed=240, member=1, count=2),
])
plans = wa.rank_plans(household, care, year=2027)
for plan in plans[:5]:
    print(plan.name, plan.status, plan.monthly_premium, plan.annual_cost, plan.subsidy)
estimate = wa.estimate(plans[0].id, household, care, year=2027)
print(estimate.explain())
print(estimate.assistance, estimate.breakdown)
results = wa.simulate([household], care, year=2027)
results.to_parquet("results.parquet")
```

### Inputs and results

- `Household(county, ages, income=None, months=12, size=None, zip_code=None,
  no_federal=False, employer=False, medicare_clear=False, pregnancies=(), prior=())`
  takes a county name or FIPS, covered ages, optional annual income,
  coverage months and optional tax household size. Omit income for gross
  premiums. Zero is an explicit income. Supply a five-digit ZIP string where
  required. Use `Pregnancy(age, ended=False)` for pregnancy screening.
  Supply one `PriorSpending(paid=0, deductible=0, rx_deductible=0, rx_paid=0)`
  per member when modeling prior spending. Split medical and pharmacy
  payments without double counting. Leave prior empty to start at zero.
- `Claim(service, allowed=None, member=0, count=1, days=1, code=None,
  provider_id=None, basis=None, role=None, modifier=None, insulin=False)` uses zero-based
  member indices. Pass dollar amounts as integers, Decimal values or floats
  with exact cent precision. Prefer `Decimal("15.30")` for computed inputs.
  Services include `pcp`, `specialist`, `imaging`, `lab` and `rx_generic`.
  The service determines which rule to look up. Model each known billing
  component once in order. Claims require evidence for the applicable benefit.
- Set `insulin=True` only for a confirmed covered Washington diabetes insulin
  fill. Use the verified tier (`rx1`, `rx2`, etc. or `rx_generic`) and the
  allowed amount per 30-day supply. Leave `days=1` and set `count` to the
  number of fills. A drug name alone never activates this rule.
- For a local practice, supply a code string and county-scoped provider ID in
  place of `allowed`. Select basis, role and modifier from a `prices()` row.
  Only one matching row and one amount per network qualify. Use one selection
  per code. Check the source date, scope, referral flag and link in the
  charge's provenance and the plan's evidence separately. See
  `python/examples/compare.py` for an example. A single billing unit may
  capture only part of a visit.
- `Care(primary_care=4, specialist=2, prescriptions=["metformin"],
  procedures=["73721"])` represents unresolved care. Counts apply to member
  zero, then drug labels and codes precede explicit `events`. Bare labels and
  counts lack verified prices. The engine can stop at the first unresolved
  claim. A partial breakdown is never a complete care total.
- `rank_plans` returns eligible `Estimate` objects with complete totals first.
  `estimate` selects a single ID after assistance considers local offerings.
  Inspect `status`, `issues`, `assistance`, `breakdown` and `explain()`.
  Monetary attributes are nullable Decimal dollars. `subsidy` is monthly.
  `premiums`, `care` and `annual_cost` cover the modeled period, even for
  partial years. `worst_case` depends on known spending limits. Check
  `estimated_limits` before relying on family limits. Nested fields ending
  in `_cents` keep integer cents. Each quote carries dataset revision,
  policy version and engine version.
- Assistance is a screening estimate with limited year and market coverage.
  Washington Parquet tables omit alternate reduced Silver schedules.
  Unsupported policies, missing premiums, unresolved prices and unsupported
  rules can leave totals unknown (`None`). Verify coverage, participation,
  eligibility and actual costs with the insurer or exchange.
- `simulate(households, care, year=..., batch_size=32)` lazily yields
  `Comparison(index, plans)` in input order. Each batch groups households by
  county and ZIP. Each iteration caches the eight most recently used markets.
  For many locations, grouping inputs by county and ZIP improves reuse. Use one county for practice claims.
  Iterating again recalculates results and requires reusable inputs.
  `records()` yields one flat dictionary per ranked offering.
  `to_pandas()`, `to_polars()` and `to_arrow()` materialize all rows and
  require the respective optional libraries (pandas, polars, pyarrow).
  `to_parquet(path)` uses DuckDB and temporary files in the local destination
  directory. It preserves nulls and exact dollar columns and refuses to
  overwrite a file. Empty results produce a typed, zero-row file.
  On filesystems without hard links, exclusive copying can expose a partial
  file to readers until the method returns. Treat outputs as sensitive.
- `bp.request(dataset, household, care, year=..., plan_id=None)` prepares
  a private contract v1 dictionary offline. `bp.execute(request)` calls the
  local engine and returns the unwrapped wire result. Never log, share or
  upload these requests. Native calculations release the GIL. Invalid local
  selections or amounts raise `ValueError`. Inspect `bp.EngineError.code`
  for problems including `missing_native`, `invalid_input`, `missing_zip`,
  `no_plans`, `unsupported_version`, `native_failure` or `invalid_response`.

### Optional simulation threads

`wa.simulate(households, care, year=2027, batch_size=32, workers=2)` runs native batches concurrently. The default is one worker. Supply an integer from 1 through 32. Input iteration, county lookups and result ordering stay on the calling thread. At most one pending batch per worker is retained. More workers increase peak memory and can slow small jobs where constructing Python result objects dominates. Measure on your own workload before enabling threads. Input generators are single-use and can be read ahead up to the pending batch limit.

### Facility and uncovered charges

For a Washington hospital scenario, `bp.Claim("imaging", allowed=120, facility=940)` uses the filed hospital override or bills the base and facility amounts in sequence. For the emergency row the amounts combine before cost sharing. Do not repeat the same fee as a separate event. To model a known exclusion use `bp.Claim("rx1", allowed=200, uncovered=True, cash=32)`. Here the lower $32 alternative leaves both ledgers unchanged. These are synthetic amounts. See the [event ordering rules](https://github.com/timothycrosley/benefitpredict/blob/main/engine/spec/wire.md).


### Washington website comparisons

If you already have a local mirror of the Washington website release
`wa-site-2026.12.21.1`, you can compare its plans directly. Supply the directory
containing the pinned manifest and county folders. For example, from a hydrated checkout

```python
import benefitpredict as bp

market = bp.WashingtonCatalog("build/wa-site-r2/WA")
person = bp.Household(county="King", ages=[34], income=32000)
for plan in market.rank_plans(person, bp.Care(primary_care=1), year=2027):
    print(plan.id, plan.annual_cost, plan.issues)
```

This offline source checks the manifest and both county files against SHA-256
digests. It provides alternate Silver schedules where available and observed
network midpoints for eligible pcp, specialist, urgent, pt, chiro and acupuncture
visits. Inspect each charge's provenance. These are network estimates. For a
specific practice, use the Parquet reader separately. Neither source fills
missing values from the other. The same estimate and simulation methods work
on both. Reduce batch size if households × offerings × (1 + expanded claims)
exceeds 100,000 in one request.

The price reader labels units from disclosures audited as exclusively inpatient
with `setting="inpatient"` and `billing_class="institutional"`. Unreviewed sources
leave both fields unset or null. Mixed sources containing inpatient evidence
are flagged separately. The estimator keeps both groups eligible under the same
provider, network and unique amount rules as other practice prices. For a
selected price, check the billing setting in the breakdown provenance and
review the estimate warnings. An inpatient amount may differ for outpatient
care and may cover only part of a stay.

### Private offline candidate queries

Use a local state folder under a reviewed participation or individual
premium package. Each query verifies the state file against the parent
manifest. These supplements require separate local data and do not download
anything. For example, with both paths provided by the caller, use

```python
from pathlib import Path
import benefitpredict as bp

def inspect_candidate(participation: Path, individual: Path):
    tx = bp.Dataset(participation / "TX")
    for row in tx.corroborated_prices(
        "31231", county="48201", plan_id="33602TX0461119", year=2027
    ):
        print(row["usd"], row["basis"], row["disclosure_level"], row["snapshot"])

    nm = bp.Dataset(individual / "NM")
    for plan in nm.individual_premiums(
        county="35001", age=40, year=2027, tobacco=False
    ):
        print(plan["plan_id"], plan["gross_usd"])
```

A product-level price is inferred for the listed plan. Check the provider,
billing class, setting, service codes, modifier, expiration and directory
date before interpreting an amount. Separate charges may apply. An empty
result means the local package has no matching evidence. Monthly premiums
are gross amounts for one individual. Confirm ZIP eligibility, household
rating, subsidies and benefit variant separately.


Private Pennsylvania packages contain separate tobacco and non-tobacco
columns. Check `zip_restrictions` and `source_pages` before applying
county prices. New Jersey uses the published base premium and age factor
for both settings. Its `original_id` retains the calculator identity
alongside the federal plan ID. No benefit association is implied.
The combined Pennsylvania package covers only the filings named in its
manifest. Each package can be queried offline with `individual_premiums`.


Use a three-digit string for `zip3` with Alaska and a five-digit string
for `zip5` with California and ZIP-specific Maryland packages. Passed ZIP
values restrict the lookup. Missing required inputs raise a ValueError.
No quote is returned for a missing tobacco amount. Review `preliminary`
and `schedule_limitations` on each returned row. Preliminary comparisons
are excluded from verified rate coverage.
