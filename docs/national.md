# United States comparison preview

Open `/us/` or link to a county such as `/us/#TX/48201`. The landing page loads a state directory. Choosing a state fetches its county index, then one file for the selected county. Identical listings share a content hash. The estimator loads local price examples where available. Directory, map and drug data load on demand. The URL holds the state and county. Age, income, ZIP and search terms stay in the browser. Washington routes still use the independent full calculator.

See the [state-by-state coverage report](us-coverage.md) for product counts, rate availability and directory matches.

## Snapshot from December 12, 2026

| Source | Coverage | Year | County areas | Plan listings |
| --- | --- | ---: | ---: | ---: |
| CMS federal marketplace | 29 states | 2027 | 2,019 | 90,939 |
| CMS state marketplaces and Oregon's federal file | 20 states and DC | 2026 | 1,085 | 51,233 |
| Washington filings | Washington | 2027 | 39 | [Separate audit](wa-coverage.md) |

The historical markets are CA, CO, CT, DC, GA, ID, IL, KY, MA, MD, ME, MN, NJ, NM, NV, NY, OR, PA, RI, VA and VT. Their 2026 prices must stay separate from 2027 shopping. Oregon switched platforms for 2027. See [HealthCare.gov's state directory](https://www.healthcare.gov/marketplace-in-your-state/).

## Matching and limitations

- Use the [CMS Exchange files](https://www.cms.gov/marketplace/resources/data/public-use-files) and [state-based files](https://www.cms.gov/marketplace/resources/data/state-based-public-use-files). Match standard on-exchange individual medical variants ending in -01. Exclude child-only plans, including eight NY products marked child-only in their names despite their offering field. Join [rate review issuer names](https://www.cms.gov/marketplace/resources/data/rate-review-data) by state and issuer when absent. Company names can be legal entities.
- Match service areas by issuer and service area ID. Expand statewide records using the [Census county gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html). Connecticut retains the eight historical insurance counties. Partial counties use the exact listed ZIP. The CMS geographic rating area pages linked in the preview map counties to rates, with ZIP prefixes in Alaska, Massachusetts and Los Angeles County. The user supplies the matching county and ZIP. No address verification is performed.
- Compare base premiums in integer cents before tobacco adjustments. Forty California listings for issuer 93689 have no matching county rate. Never copy a price from another region. Historical markets show one adult. The federal 2027 comparison rates each enrollee, counting up to three children under 21. It assumes all covered people under 21 are dependents.
- Optional 2027 federal savings assume everyone enrolling qualifies. Compute the local second-lowest Silver benchmark before filtering, apply essential benefit shares, the [IRS contribution table](https://www.irs.gov/irb/2026-31_irb) and [poverty guidelines](https://aspe.hhs.gov/poverty-guidelines/), and substitute Silver variants 04, 05 or 06 where applicable. This does not check Medicaid, CHIP, immigration or employer eligibility, split households or state assistance.
- Annual estimates combine premiums with one standardized coverage example or a sequence of services for one person. The latter uses the same allowed prices across plans to isolate cost sharing. Unsupported combinations stay unpriced. Check first-visit rules, facility fees, limits and exclusions in the plan documents. Historical markets often require manual entry of benefits.
- [CMS quality ratings](https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads) require an exact year, state, issuer and plan type match. Historical claims and appeal counts come from the CMS transparency file and describe an insurer. Neither predicts the outcome of a particular claim.

## Local evidence

- [CMS machine-readable directory index](https://download.cms.gov/marketplace-puf/2027/machine-readable-url-puf.zip) and issuer files supply plan IDs and years. Review the three national URL lists in scripts before each refresh. Drug searches keep strength, formulation, tier, preapproval, step therapy and quantity flags separate. Pinned medicine rules do not affect cost estimates.
- [NPPES](https://download.cms.gov/nppes/NPI_Files.html) supplies retail pharmacy registrations. A plan match requires the NPI, state, ZIP and street address or phone. [CMS provider data](https://data.cms.gov/provider-data/) supplies clinicians and hospitals. Match clinicians by NPI, ZIP and normalized street. Check both directories against the county plan list. Many networks are missing. A listing alone provides no evidence of coverage or availability.
- [HRSA](https://data.hrsa.gov/) supplies health centers. Maps use Census county outlines and approximate ZIP locations. ZIPs spanning multiple counties are assigned to the largest overlap. The map can omit nearby sites and place multiple sites at one point.
- [Centene files](https://www.centene.com/price-transparency-files.html) provide Ambetter commercial benchmarks by billing code. The pipeline matches the product prefix, groups rates by billing organization and reports a county median and middle half. These figures are examples even for a matching product. They cannot confirm a specific clinic price. The coverage report includes available benchmark files in historical markets even when a plan lacks the benefit data to use them.

## Rebuild

Run from the repository root with uv, Python 3.12+, curl, Rust and Node. Use a review branch and a fresh disk directory with at least 35 GiB available. The national pipeline writes into site/us and leaves the Washington pipeline independent.

```sh
bash scripts/national_refresh.sh "$HOME/.cache/benefitpredict/national-$(date +%Y%m%d)"
uv run --with pytest pytest -q
node --test tests/*.test.mjs
# With the local server and Playwright dependencies described in README
node tests/national-browser.cjs
```

The script downloads plan and geographic files, extracts pharmacies, joins issuer lists, builds county maps and clinician files, processes pricing with the Rust ingester, and regenerates the report. Reuse a directory only to resume that snapshot. Missing issuer endpoints can reduce coverage without stopping the run. Review the log and compare the report against the previous snapshot before publishing. Check source years, ratings, subsidies, and the build date in site/us/national.js. Washington’s scheduled job does not refresh the national preview.

County catalogs have automated consistency checks. Individual insurer documents still need review. Remaining gaps include current state exchange adapters, plan-specific provider prices, additional formularies and networks, state assistance, travel benefits and rewards.
