# United States comparison preview

Open `/us/` or link to a county such as `/us/#TX/48201`. The landing page loads a state directory. Choosing a state fetches its county index, then one file for the selected county. Identical listings share a content hash. The estimator loads local price examples where available. Directory, map and drug data load on demand. The URL holds the state and county. Age, income, ZIP and search terms stay in the browser. Washington routes still use the independent full calculator.

See the [state-by-state coverage report](us-coverage.md) for product counts, rate availability and directory matches.

## Snapshot from December 12, 2026

| Source | Coverage | Year | County areas | Plan listings |
| --- | --- | ---: | ---: | ---: |
| CMS federal marketplace | 29 states | 2027 | 2,019 | 90,939 |
| CMS state marketplaces and Oregon's federal file | 20 states and DC | 2026 | 1,085 | 51,233 |
| Covered California | California | 2027 | 58 | 1,228 |
| Georgia Access | Georgia | 2027 | 159 | 14,738 |
| Oregon comparison workbook | Oregon | 2027 | 36 | 694 |
| Washington filings | Washington | 2027 | 39 | [Separate audit](wa-coverage.md) |

Historical catalogs are available for CA, CO, CT, DC, GA, ID, IL, KY, MA, MD, ME, MN, NJ, NM, NV, NY, OR, PA, RI, VA and VT. Their 2026 prices must stay separate from 2027 shopping. Oregon switched platforms for 2027. See [HealthCare.gov's state directory](https://www.healthcare.gov/marketplace-in-your-state/).

## State supplements

- California defaults to [Covered California’s 2027 rates and ZIP workbook](https://hbex.coveredca.com/data-research/). Join by county, five-digit ZIP, issuer network and rating area. Western lists 10 plans across two areas. Use only the five IDs rated in the selected area. The 213 products have 564 plan-area rate schedules. Historical 2026 files remain separate.
- The [standard benefit designs](https://hbex.coveredca.com/financial-reports/PY%202027%20Standard%20Benefit%20Plan%20Designs%20-%20Final%20Approved%201.pdf) supply individual cost sharing, including three Silver variants. The calculator assumes the first three eligible visits are still available for Bronze and Catastrophic plans, even if earlier spending was entered. Confirm network-specific exceptions. Select a known drug tier manually until 2027 formulary matches are available.
- The [California subsidy design](https://hbex.coveredca.com/data-research/Final-2027-California-Premium-Subsidy-Program-Design.pdf) supplements federal assistance. Estimate the difference between the benchmark less the state contribution and the federal credit. Assume the full premium qualifies because the rate sheet lacks an essential benefit percentage. This may overstate savings.
- [Georgia Access](https://georgiaaccess.gov/public-use-files/) provides 2027 plans, cost sharing, rates, service areas and networks. Match the 216 standard products to [CMS county rating areas](https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/ga-gra), then restrict 407 partial-county listings to their ZIPs. Check CMS ratings against Georgia's plan-level quality file. The 80 Silver products have 240 reduced cost-sharing variants. Twelve plans report all zeros for the diabetes example, which remains unpriced.
- Georgia's directory joins keep the current and historical plan IDs separate even when an ID persists between years. Verify the exact office before booking.
- Oregon defaults to [2027 plans from the state regulator](https://dfr.oregon.gov/healthrates/pages/plan-comparison-tool.aspx). Multiply the published age-40 examples by the [age factor](https://dfr.oregon.gov/healthrates/Documents/rate-filings/bridespan-rate-tables-individual-2027.pdf#page=2) divided by 1.278. Premiums are approximate. The workbook excludes reduced cost-sharing variants. No subsidy or standardized annual care example is inferred. The 2026 view stays available at the same county URL with /2026 appended to the fragment. The year-specific drug list directory and @27 clinician IDs prevent cross-year matches.
- The [New Jersey premium sheet](https://www.nj.gov/dobi/division_insurance/ihcseh/ihcrates2027.pdf) includes conflicting marketplace marks on some plans named off exchange. Exclude those names. Of 40 remaining marketplace rows, show 15 with footnote 8 separately because the source does not specify participating counties. These age-based premiums for one person stay separate from the historical estimates.
- Each state links directly to its [official exchange](https://www.cms.gov/cciio/resources/fact-sheets-and-faqs/state-marketplaces). The state help panel links to program rules for California, Colorado, Connecticut, Oregon and New Jersey. Its income guidelines use household size and the applicable 2026 poverty guidelines. The visitor must confirm eligibility. Only the 2027 California comparison deducts estimated state aid.
- The covered benefit filter uses positive coverage flags for selected benefits in the CMS filings, with variant overrides. The cards highlight benefits listed by fewer than half of local plans. Coverage can come with copays, visit caps, exclusions and other conditions.

## Matching and limitations

- Use the [CMS Exchange files](https://www.cms.gov/marketplace/resources/data/public-use-files) and [state-based files](https://www.cms.gov/marketplace/resources/data/state-based-public-use-files). Match standard on-exchange individual medical variants ending in -01. Exclude child-only plans, including eight NY products marked child-only in their names despite their offering field. Join [rate review issuer names](https://www.cms.gov/marketplace/resources/data/rate-review-data) by state and issuer when absent. Company names can be legal entities.
- Match service areas by issuer and service area ID. Expand statewide records using the [Census county gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html). Connecticut retains the eight historical insurance counties. Partial counties use the exact listed ZIP. The CMS geographic rating area pages linked in the preview map counties to rates, with ZIP prefixes in Alaska, Massachusetts and Los Angeles County. The user supplies the matching county and ZIP. No address verification is performed.
- Compare base premiums in integer cents before tobacco adjustments. Forty historical 2026 California listings for issuer 93689 have no matching county rate. Never copy a price from another region. New York and Vermont use eight published household tiers. The other catalogs rate each enrollee, counting up to three children under 21. It assumes all covered people under 21 are dependents.
- Optional 2027 federal savings assume everyone enrolling qualifies. Compute the local second-lowest Silver benchmark before filtering, apply essential benefit shares, the [IRS contribution table](https://www.irs.gov/irb/2026-31_irb) and [poverty guidelines](https://aspe.hhs.gov/poverty-guidelines/), and substitute Silver variants 04, 05 or 06 where applicable. This does not check Medicaid, CHIP, immigration or employer eligibility, split households or other state programs.
- Annual estimates combine premiums with one standardized coverage example or a sequence of services for one person. The latter uses the same allowed prices across plans to isolate cost sharing. Unsupported combinations stay unpriced. Check first-visit rules, facility fees, limits and exclusions in the plan documents. Historical markets often require manual entry of benefits.
- [CMS quality ratings](https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads) require an exact year, state, issuer and plan type match. Historical claims and appeal counts come from the CMS transparency file and describe an insurer. Neither predicts the outcome of a particular claim.

## Local evidence

- [CMS machine-readable directory index](https://download.cms.gov/marketplace-puf/2027/machine-readable-url-puf.zip) and issuer files supply plan IDs and years. Review the national and supplemental URL lists in scripts before each refresh. Drug searches keep strength, formulation, tier, preapproval, step therapy and quantity flags separate. Pinning a medicine displays rules. Choosing **Include in expected care** adds one or more fills and switches the comparison to the custom care basket.
- [RxNorm Current Prescribable Content](https://www.nlm.nih.gov/research/umls/rxnorm/docs/prescribe.html) connects each insurer’s product ID to active 11-digit package codes. Use the latest complete [CMS NADAC snapshot](https://data.medicaid.gov/dataset/fbb83258-11c7-47f5-8b18-5f8e79f7e704), community pharmacy prices and units sold by the each. Exclude ambiguous package mappings. Publish the median per-unit price by RxNorm product for oral tablets and capsules. Multiply by units per fill and add an assumed $10 fee, as in the Washington calculator. A pharmacy quote overrides that estimate.
- The calculator treats named preferred generics as generic when the plan publishes only a generic rule. Numbered tiers, conflicting entries, missing formularies, absent benefits and ambiguous combined costs stay unpriced. Estimates assume that restrictions are satisfied. The Rx audit runs the production engine for each standard plan and each matching named tier. It excludes alternative Silver variants. Product prices and local drug lists load on opening the prescription tab. Search terms and individual drug selections never appear in requests.
- [NPPES](https://download.cms.gov/nppes/NPI_Files.html) supplies retail pharmacy registrations. A plan match requires the NPI, state, ZIP and street address or phone. [CMS provider data](https://data.cms.gov/provider-data/) supplies clinicians and hospitals. Match clinicians by NPI, ZIP and normalized street. Check both directories against the county plan list. Many networks are missing. A listing alone provides no evidence of coverage or availability.
- Clinician files include practice names, streets and office numbers where available. A clinician can have multiple listings at different practices and addresses. **Find care & map** filters pharmacies and clinicians by local plan and year. The clinician search loads the selected county’s complete directory on first use. Search terms, specialties and plan selections stay in the browser. A missing directory match does not establish that care is out of network. The map uses ZIP centers for clinician listings.
- [HRSA](https://data.hrsa.gov/) supplies health centers. Maps use Census county outlines and approximate ZIP locations. ZIPs spanning multiple counties are assigned to the largest overlap. The map can omit nearby sites and place multiple sites at one point.
- [Centene files](https://www.centene.com/price-transparency-files.html) provide Ambetter commercial benchmarks by billing code. The pipeline matches the product prefix, groups rates by billing organization and reports a county median and middle half. When the product prefix matches, a visitor can load that county’s billing-group schedules and select a specific price. The ZIP comes from the registry. These figures are examples even for a matching product. They cannot confirm a specific clinic price. The coverage report includes available benchmark files in historical markets even when a plan lacks the benefit data to use them.

## Rebuild

Run from the repository root with uv, Python 3.12+, curl, Rust, Node and Poppler (pdftotext). Use a review branch and a fresh disk directory with at least 50 GiB available. The national pipeline writes into site/us and leaves the Washington pipeline independent.

```sh
bash scripts/national_refresh.sh "$HOME/.cache/benefitpredict/national-$(date +%Y%m%d)"
uv run --with pytest python -m pytest -q
node --test tests/*.test.mjs
# With the local server and Playwright dependencies described in README
node tests/national-browser.cjs
```

For a clinician-only refresh after the registry and plan extraction steps, set `cache` to the snapshot directory and run `uv run scripts/national_places.py "$cache" "$cache" --raw "$cache" --only-doctors`. Add `--state GA` to limit the build to Georgia.

The script downloads plan and geographic files, extracts pharmacies, joins issuer lists, builds county maps and clinician files, processes pricing with the Rust ingester, and regenerates the report. Reuse a directory only to resume that snapshot. Missing issuer endpoints can reduce coverage without stopping the run. Review the log and compare the report against the previous snapshot before publishing. Check source years, ratings, subsidies, and the build date in site/us/national.js. Washington’s scheduled job does not refresh the national preview.

County catalogs have automated consistency checks. Individual insurer documents still need review. Remaining gaps include current state exchange adapters, plan-specific provider prices, additional formularies and networks, state assistance, travel benefits and rewards.
