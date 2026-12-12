# Washington plan catalogs outside King County

Use the repository root. Run these steps after updating the statewide filings and before publishing clinic rates. Each county page reads its own plan and marketplace files. The historical source snapshot lives in the Python package and stays off the website.

```sh
uv run --frozen python -m benefitpredict.regions.wa.county_plans
uv run --frozen python scripts/wa_regence_or.py
python scripts/marketplace.py --counties
python scripts/marketplace.py --counties --check
uv run --with pytest pytest -q tests/test_county_plans.py tests/test_marketplace.py tests/test_state_filings.py tests/test_wa_regence_or.py
```

The first command works offline. To reparse the historical year, add `--refresh-2026` with an optional `--cache DIR` containing the OIC page saved as `oic.html` and rate PDFs under their URL filenames. Use a fresh directory to download a new snapshot. The default current-year generator remains `python -m benefitpredict.regions.wa.state_filings`.

## Filing and benefit checks

The [OIC rate schedules](https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums) list each product's exchange status, counties and rating area. The parser checks both premium columns for every age band and rejects duplicate products in a county. Both years must match King's original filings. The 2026 snapshot covers 86 products and 1,207 county listings. The [2027 review](wa-county-review.md) covers 81 products and 1,194 listings.

The builder reuses reviewed King benefit designs for the same year and plan ID and the corresponding Cascade design for standardized products. The additional documents include the [Clark County Regence brochure for 2026](https://beonbrand.getbynder.com/m/5f22af59915ca12c/original/Consumer-Plan-Brochure-Regence-Individual-2026-CC.pdf#page=9), [2027 brochure](https://beonbrand.getbynder.com/asset/fa4f6f26-58f5-4e14-8088-bc3466417dc5/Consumer-Plan-Brochure-Regence-Individual-2027-CC.pdf#page=8), [LifeWise policies](https://www.lifewise.com/summary-of-benefits/) and Kaiser Northwest SBCs. The Kaiser Northwest 2026 Silver 1000 variants use the [-04](https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/nw/individual-family/2026/23371WA1760002-04-en-2026.pdf), [-05](https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/nw/individual-family/2026/23371WA1760002-05-en-2026.pdf) and [-06](https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/nw/individual-family/2026/23371WA1760002-06-en-2026.pdf) schedules. Full LifeWise 2027 Essential policies give acupuncture, adjustments and allergy rules on pages 22, 32 and 23.

Unverified benefit rows carry an `assumed` flag. The estimator uses primary care for general virtual visits, physical therapy for chiropractic and acupuncture, and specialist visits for allergy testing where a cost share is unavailable. Southwest issuers have separate drug list identifiers. A missing formulary match requires confirmation.

## Clark County negotiated prices

The [Regence reporting index](https://www.regence.com/transparency-in-coverage/) for Oregon lists Washington products under issuer 71281. The importer requires matching individual HIOS IDs, plan names identifying the network and matching medical file descriptions. It stages ORCN and WRCN for Individual Connect and OLHP for Legacy in separate Parquet directories. Each source retains its own provider group IDs. The shared WRCN download comes from the same monthly pathname used in the Washington index. The importer excludes pharmacy files, other states' files and supplemental networks. It requires the release Rust ingest binary and reuses monthly files in the local cache.

The December 2026 index matches all ten 2026 Clark exchange products. 2027 estimates use the most recent files for the same named network, including the new Individual Connect Bronze Essential 9000. A rate record cannot verify a particular provider's availability or the coming year's contracts. Use `--index PATH` to replay a cached Oregon non-ASO index while its files remain accessible.

## CMS cross-checks

The [marketplace importer](../scripts/marketplace.md) reads the CMS archives once and checks each county's subset. Use `--archives DIRECTORY` to replay local sources. The default invocation still refreshes only King. The county command leaves King's snapshot alone. The county refresh also cross-checks the 2026 OIC filings against CMS service areas and age-band rates. All 1,207 listings and 61,557 monthly premium entries agreed on December 12, 2026. The 319 Washington plan variants have 957 published 2026 examples. Their deductible, out-of-pocket, drug and visit limits are checked against the local designs. Four previously documented examples exceed their filed spending limit and retain the warning.

In 2027, 42 products match a CMS reporting unit by documented type and issuer, 32 have only a single issuer-level reporting group, and seven lack a match. In 2026, 79 of 86 match by type and issuer, of which 75 have a published overall rating. Reporting groups can span multiple products and counties.
