# United States comparison preview

Open `/us/` or link to a county such as `/us/#TX/48201`. The landing page loads a state directory. Choosing a state fetches its county index, then one file for the selected county. Identical listings share a content hash. Age and ZIP never enter the URL. Washington routes still use the independent full calculator.

## Snapshot from December 12, 2026

| Source | Coverage | Year | County areas | Plan listings |
| --- | --- | ---: | ---: | ---: |
| CMS federal marketplace | 29 states | 2027 | 2,019 | 90,939 |
| CMS state marketplaces and Oregon's federal file | 20 states and DC | 2026 | 1,085 | 51,233 |
| Washington filings | Washington | 2027 | 39 | [Separate audit](wa-coverage.md) |

The historical markets are CA, CO, CT, DC, GA, ID, IL, KY, MA, MD, ME, MN, NJ, NM, NV, NY, OR, PA, RI, VA and VT. Their 2026 prices must stay separate from 2027 shopping. Oregon switched platforms for 2027. See [HealthCare.gov's state directory](https://www.healthcare.gov/marketplace-in-your-state/).

## Rebuild

Run from the repository root using a new cache directory for each refresh. Existing downloads are reused. The script requires only the Python standard library.

```sh
python scripts/national.py /tmp/benefitpredict-national-20261212 --download
uv run --with pytest pytest -q tests/test_national.py
node --test tests/national.test.mjs
# With the local server and Playwright dependencies described in README
node tests/national-browser.cjs
```

Omit `--download` for an offline replay. Use `--out /tmp/new-catalog` for a staged build. The default output is site/us/data. The generator removes outdated content-hashed files in that output after validating geography. Run a fresh build when CMS revises its files. Check source URLs and plan years before rolling to a new year. Washington's automated refresh does not update the national preview.

## Matching and limitations

- Use the [CMS Exchange files](https://www.cms.gov/marketplace/resources/data/public-use-files) and [state-based files](https://www.cms.gov/marketplace/resources/data/state-based-public-use-files). Match standard on-exchange individual medical variants ending in -01. Exclude child-only plans, including eight NY products marked child-only in their names despite their offering field. Join [rate review issuer names](https://www.cms.gov/marketplace/resources/data/rate-review-data) by state and issuer when absent. Company names can be legal entities.
- Match service areas by issuer and service area ID. Expand statewide records using the [Census county gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html). Connecticut retains the eight historical insurance counties. Partial counties use the exact listed ZIP. The CMS geographic rating area pages linked in the preview map counties to rates, with ZIP prefixes in Alaska, Massachusetts and Los Angeles County. The user supplies the matching county and ZIP. No address verification is performed.
- Premiums are integer cents for one adult aged 18 through 64+, with a flat rate where explicitly filed. Compare base prices before assistance and tobacco adjustments. Forty listings for California issuer 93689 lack a corresponding county rate. Never copy a price from another region. Missing deductibles and all-zero examples require confirmation.
- The annual estimate adds one standardized benefit summary example to 12 months of premiums. It does not model a personalized course of treatment, subsidies, household enrollment or negotiated provider rates. Tier-one benefit text is a summary. First-visit rules and exclusions require checking the plan documents. Detailed visit costs and document links come from the federal files. State files often omit them.
- [CMS quality ratings](https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads) require an exact year, state, issuer and plan type match. These are reporting group ratings. A missing rating is left blank.
- County catalogs have automated completeness checks. They have not been reviewed against every insurer's documents. Further work includes current state exchange adapters, assistance and cost-sharing variants, provider and pharmacy networks, formularies, negotiated prices and maps. Do not reuse Washington rules or prices as national defaults.
