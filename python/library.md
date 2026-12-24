# BenefitPredict for Python

Query [BenefitPredict's public dataset](https://huggingface.co/datasets/benefitpredict/rates)
for all 50 states and DC with Python 3.10+. Find plans, inspect benefit terms, compare
practice prices for a billing code and look up Medicaid documents. No API key required.

```sh
pip install benefitpredict
```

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
codes. Use `codes()` for the complete list in a market.

## From plans to providers

```python
plan = next(dc.plans("11001", year=2026, plan_id=row["plan_id"]))
print(plan["name"], plan["plan"]["benefits"], plan["plan"].get("zips"))
for price in dc.prices("99213", county="11001", plan_id=plan["plan_id"], year=2026):
    print(price["provider"], price["city"], price["evidence"], price["usd"])
    break
```

- `plans(county=None, *, year=None, plan_id=None, carrier=None)` includes plans
  without price evidence. Outside Washington, `plan` contains the decoded catalog
  record. Check ZIP restrictions. Monthly premiums are in cents and benefit
  amounts are in dollars.
- `providers(county=None, *, city=None)` returns practice labels and local IDs.
  Always pair provider IDs with county, market and release.
- `prices(code, *, county=None, plan_id=None, year=None, network=None, basis=None,
  provider_id=None, evidence=None)` returns practice rows. Setting year, plan ID
  or evidence joins to matching plan offerings. Multiple plans can share a
  network and repeat a price. Keep the year and plan ID together. Outside
  Washington, check `evidence` for inferred links. Unfiltered practice rows
  include all networks and rate types.
- These methods yield dictionaries. Empty results mean no match. Prices preserve
  every amount in `cents` and provide `usd` as a tuple of Decimal dollars.
  Keep the basis, role, modifier, disclosure date and scope with the amounts.
  They describe individual billing units. Confirm participation and patient
  costs with the insurer. Missing evidence is unknown.
- Washington uses county names and a distinct schema. For example,
  `wa = bp.download("WA")` and `next(wa.plans("King", year=2027))` expose
  `benefits`, `details` and monthly `premiums` in dollars. Year selects plan
  networks. Prices reflect each network's latest disclosure. Inspect `link`
  and `referral` on price rows. The evidence filter is unavailable here.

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
mirror the original Parquet files, including JSON strings. Markets have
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
