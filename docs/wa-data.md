# Washington county data

The 2027 comparison uses [county-specific filings](../scripts/state_filings.md), [benefit designs](../scripts/state_benefits.md) and a [separate verification pass](wa-county-review.md). The [county report](wa-coverage.md) summarizes the latest results. It counts the whole exchange menu before age and other filters.

## Refreshing the statewide files

Run from the repository root with Poppler, Rust, Node, Playwright and Chromium installed. The King build populates the rate warehouse before the statewide extraction. Use a machine with room for the raw insurer files, registry and Parquet tables. Use a fresh cache for each review. The monthly workflow uses the same steps and opens a draft pull request for review.

```sh
cache=$(mktemp -d)
export BENEFITPREDICT_CACHE_DIR="$cache/warehouse"
cargo build --locked --release --manifest-path ingest/Cargo.toml
uv run --frozen benefitpredict build-site --area-leads
uv run --frozen python scripts/rx_identity.py
uv run --frozen python -m benefitpredict.regions.wa.state_filings --cache "$cache"
uv run --frozen python scripts/audit_wa_counties.py --cache "$cache"
uv run --frozen python -m benefitpredict.regions.wa.state_benefits
uv run --frozen python scripts/wa_drugs.py
uv run --frozen python -m benefitpredict.regions.wa.county_plans
uv run --frozen python scripts/wa_kaiser_nw.py
uv run --frozen python scripts/wa_regence_or.py
uv run --frozen python -m benefitpredict.regions.wa.county_rates
uv run --frozen python scripts/wa_places.py --cache "$cache/community"
uv run --frozen python scripts/wa_bundles.py
uv run --frozen python scripts/marketplace.py --counties
uv run --frozen python scripts/marketplace.py --counties --check
uv run --frozen python scripts/wa_community.py --cache "$cache/community"
uv run --frozen python scripts/wa_hospital_prices.py
uv run --frozen python scripts/wa_pharmacies.py
python3 scripts/wa_report.py > docs/wa-coverage.md
uv run --frozen --with pytest python -m pytest -q
node --test tests/*.test.mjs
```

Run `uv run --frozen python scripts/wa_pages.py` after changing the shared HTML template or county routes. The root still opens King County and preserves comparison links. The county selector links to the directory at `/wa/`. The other 38 pages reuse the same comparison code. These pages never read saved King household inputs.

## Rates from the code-price release

The estimator (Estimate care costs and Find care) uses the same insurer files as the code-price release. `scripts/wa_estimator_inputs.py LATEST OUT` writes the estimator's input tables from the release's verified catalog files and the latest network files (Kaiser Northwest limited to KPNW NETWORK, Molina, UHC, Ambetter, CHPW), limited to the estimator's billing codes. BlueCard and the provider registry stay as before. Regence Oregon plans still combine the Oregon file with Regence's Washington file. With `BENEFITPREDICT_CACHE_DIR=OUT`, rebuild King with `benefitpredict.regions.wa.king.build.build` and the other counties with `county_rates`, each into a copy of the site. Then `scripts/wa_estimator_splice.py COPY_SITE_WA --king KING_DATA` replaces only the rate-derived files. Drug lists, list dates, community data and pharmacies stay as published, and practice hints drop doctors no longer shown.

## Rates and page size

The [county rate build](../src/benefitpredict/regions/wa/county_rates.py) shares the existing statewide insurer files. The [Northwest index](https://healthy.kaiserpermanente.org/pricing/innetwork/2026-12_List.txt) and [Oregon networks](wa-county-plans.md) have separate importers. The provider registry includes Washington practice addresses. Each insurer group is split by county before specialty checks and rate aggregation. A billing group may still represent multiple sites within a county. [Census ZIP and city matches](../scripts/wa_maps.md) are approximate near boundaries. Providers with no usable local ZIP are excluded. King keeps its existing provider rules.

We remove extreme prices across the statewide sample before grouping by county. Clinic rows require a complete price for every code in the service and an appropriate provider specialty. We publish prices only for the county’s networks. A local median with one or two observations carries a warning. If the network has no rate for the service, the calculator uses the median of available local network medians. If there are none, it uses the median of statewide network medians. Unconfirmed BlueCard prices do not set these benchmarks. No estimated amount creates a clinic or provider match. Facility charges use pooled institutional rates and drugs use national prices.

The statewide build reads the registry once for all additional counties and saves intermediates under the cache outside the public site. Keep them private. Use `--publish-only` only to republish the same local extraction. Run `scripts/wa_bundles.py` after publishing to refresh local drug lists, network guides, sources and manual quote files. The [monthly job](../.github/workflows/monthly.yml) runs the heavy steps on a configured RATE_RUNNER. Without that runner it keeps existing negotiated rates and flags the missed refresh. ZIP geography and [maps](../scripts/wa_maps.md) refresh separately.

Each page uses the same JS and CSS. Only local JSON is fetched. Map archives, clinician directories, detailed price tables and manual quotes load separately. Browser checks cover all routes and enforce a cold comparison budget of 1.8 MB of uncompressed JSON per county. The [coverage report](wa-coverage.md) lists actual sizes. No cross-county login, storage or prefetch is required.

See the [pharmacy build](../scripts/wa_pharmacies.md), [clinical and community sources](../scripts/wa_community.md), [plan review](wa-county-plans.md) and [hospital file coverage](../scripts/hospital_prices.md) for details.

## What the estimates mean

- The county determines which products are available. The rating area determines prices. Filter choices never change the county benchmark used for the estimated premium tax credit.
- Benefit models use the exact plan ID, or a standard Cascade design where documented. A review of the rate files cannot detect a benefit change in a revised insurer booklet. Recheck the benefit sources when the plan year or issuer documents change.
- The optional quotes page applies each design to prices the user enters, with all visits assigned to one member over a full year. These scenarios use the same in-network price under every insurer. They do not represent actual local contracts. Verify network status and procedure codes. Use freestanding prices for scans and labs. Separate charges must be entered separately.
- Each estimate shows the most likely bill first, then the common alternatives and questions to ask. In-office procedures (earwax, stitches, skin procedures, joint injections) assume an office visit plus the procedure, priced with the clinic's own visit rate where it has one. The alternatives are the procedure alone and the other usual setting. Imaging, labs and skin biopsies add a hospital outpatient case with a facility fee (pooled institutional rates); surgery center procedures show the facility fee range. A named clinic that isn't a hospital system leaves the hospital case to a question. These are billing patterns, not a clinic's actual policy.
- Both years use the same most recent negotiated rates. Each county uses the premiums and benefits for the selected year. LifeWise publishes rates shared across networks. Confirm the provider against the exact plan.
- The other counties use [CMS Hospital General Information](https://data.cms.gov/provider-data/dataset/xubh-q36u) and [HRSA health centers](https://findahealthcenter.hrsa.gov/). Facility records are grouped by the source county. Missing records are possible. A location is not evidence of network membership.
- Drug coverage uses exact formulary keys for each plan year. The full rates job refreshes those base lists. The statewide job separately refreshes the [LifeWise M4 list](https://www.lifewisewa.com/documents/052167_2027.pdf), which excludes zero-cost-sharing tribal variants. The 2027 Cascade Select Complete Gold SBC links to an older list. The 2027 M4 document states its scope on page one.
- All ten Clark County Regence summaries point to the [Clark four-tier list](https://regence.com/go/2027/CC/4tier), effective January 2027. The [Legacy](https://apis.regence.com/v1/publicdocuments/sales/individual/productId/WMO23065/docType/SM/pdf/CascadeVitalGoldLegacyNetworkLegacyEx-SBC?brand=blu#page=2) and [Individual Connect](https://apis.regence.com/v1/publicdocuments/sales/individual/productId/WMO23047/docType/SM/pdf/CascadeCompleteGoldIndividualConnectNetworkIndividualConnectEx-SBC?brand=blu#page=2) summaries identify the same list. Recheck the prescription section of [all ten summaries](https://www.regence.com/member/resources/forms-documents/2027-sbc-and-policy-documents) before changing the digest or plan IDs. Legacy uses WMO23030, 23062, 23065, 23068 and 23074. Individual Connect uses WMO23047, 23050, 23053, 23059 and 23077.
- The [Kaiser Northwest reference](https://www.kp.org/waformulary) shows a January 21 effective date. Those eight plans keep the manual link because earlier fills remain unverified.
