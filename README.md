# BenefitPredict

**Estimate marketplace and care costs across all 50 states and DC.** The [national directory](site/index.html) links to local data and the separate [Washington calculator](site/wa/index.html).

**National preview** — [Choose a state and county](site/us/index.html) to compare premiums, estimate care costs, find local care on a map and check prescriptions. Filter clinician and pharmacy listings by plan and look for clinicians with a history of telehealth visits. Compare local billing group prices and estimated out-of-pocket costs where Ambetter or Kaiser schedules are available. Compare household premiums across markets. The 2027 federal markets and Georgia include optional federal savings. California includes 2027 ZIP-specific rates and estimated state savings. Rhode Island includes estimated 2027 premiums and state savings. Maryland includes 2027 premiums in all 24 jurisdictions, state savings and some care estimates for 34 of 47 plan IDs. DC covers 24 plans with CareFirst premiums, optional proposed rates for eight Kaiser plans and manual quotes for all Kaiser plans. Idaho includes all 44 counties, with 2027 premiums for 143 plans and some care estimates for 128. New York has 2027 household premiums for 236 plans across 62 counties, with some care estimates for 234 plans. Vermont includes 26 plans across all 14 counties, with household rates, state assistance and enhanced Silver benefits for 2027. Pennsylvania has 2027 premiums in all 67 counties, with at least one service estimate for 215 of 326 plans. Nevada, Oregon and New Jersey also have county-level 2027 comparisons. Nevada includes all 17 counties, with visit estimates for 45 of 110 plans. New Jersey includes benefit details for 25 of 40 plans and household premiums for all 40. Other state exchanges may only have historical plans. See [coverage by state](docs/us-coverage.md) and [sources and rebuild instructions](docs/national.md).

All 39 Washington counties have local estimates, network searches and maps. Local prices can be sparse. The calculator flags estimates that use another insurer or a statewide benchmark. See [coverage by county](docs/wa-coverage.md) and the [independent review](docs/wa-county-review.md) for source checks and gaps.

### County tools

- **I have a plan (2026 or 2027):** pick a service, medicine, or piece of equipment. Get a predicted explanation of benefits and a list of the clinics that charge least on your plan.
- **I'm choosing a plan (2027):** enter ages, income, and the care you expect. Every plan is ranked by what the whole year would cost.
- **Find care** compares estimated costs by clinic area and maps local pharmacies, hospitals and community clinics. See the [map build and data notes](scripts/basemap.md).

It's a static site. Calculations run locally. The bill calculator downloads one combined clinic price file. The host can log file requests and IP addresses. Comparison links omit personal inputs by default. Review the optional fields before sharing.

## Where the numbers come from

| What | Source |
|---|---|
| Clinic prices | Insurers’ published negotiated-rate files (Transparency in Coverage) |
| Clinic names, specialties, locations | Federal provider registry (NPPES) |
| Plans and premiums | Rate schedules approved by the WA Insurance Commissioner: all 52 King County exchange plans for 2027 and 63 for 2026 |
| Deductibles, copays, limits | Each plan's Summary of Benefits, linked in the app |
| Tax credits | IRS Rev. Proc. 2026-26, plus Cascade Care Savings amounts |
| Drug prices | CMS pharmacy cost survey (NADAC) plus $10 dispensing; cash prices from Cost Plus Drugs |
| Plan quality, member experience and standard examples | [CMS ratings, surveys and Washington exchange files](scripts/marketplace.md) |
| Hospital quality, facility fee history, financial assistance, clinician specialties and community clinics | [CMS, Washington DOH and HRSA](scripts/community.md) |
| Hospital cash and exchange disclosures | [Hospital price disclosures](scripts/hospital_prices.md) |
| Drug verification and editable visit examples | [FDA, RxNorm and AHRQ MEPS](scripts/rx_and_meps.md) |

See the [public data review](scripts/data-sources.md) for the use and limits of each source. The [monthly review](.github/workflows/monthly.yml) refreshes the supporting files and tests a candidate before publication. Prescription identity checks require the full rate job with `RATE_RUNNER` configured. Without it, the workflow retains the last reviewed drug and price snapshots.

### Known limits

- **Premera Preferred Gold and Bronze** use the [2027 on-exchange booklets](https://www.premera.com/visitor/summary-benefits-coverage/individual). Primary care estimates assume a designated PCP.
- **2026 and 2027 share one set of prices:** the latest files insurers have published. Contracts can change in January.
- **Nonstandard Silver plans** use published 2026 limits where available with estimated base copays and coinsurance. UHC Silver Copay Focus 2027 uses base cost sharing when reduced terms are unavailable.
- **Thin local data:** when an insurer lists fewer than 3 clinics for a service, its typical price is borrowed from the other insurers and marked as such. This is most common for UnitedHealthcare and CHPW.
- **Networks:** rate files can list providers outside a plan's network. `networks.py` removes hospital systems missing from an insurer's published list (LifeWise leaves out UW Medicine and six others). Kaiser's file lists outside groups it pays on referral, so those don't count as keeping your doctor. Regence's BlueCard-only entries are hidden by default, except local equipment suppliers its directory confirms (`BLUECARD_CONFIRMED`).
- **Missing prices:** some insurers list a group in network without its prices: PacMed, Swedish, and Providence at Regence, and most groups at UnitedHealthcare. The site tags these Estimated. For Regence it uses the group's BlueCard price. Other insurers use the middle of what other insurers pay the group.
- **Ambetter** has two networks in one file. Cascade Select plans use the smaller one, which leaves out PacMed.
- **Video visits** are on by default and count only what an insurer documents (`virtual_care` in `benefits.py`). Molina, Premera, LifeWise, and BridgeSpan have nothing cheaper on file.
- **Hospital facility fees** on scans and procedures use typical prices from Regence and CHPW files plus the plan's outpatient facility share. Whole hospital systems are marked, so some freestanding sites are marked too.
- **Cascade Care Savings** follow the final 2027 policy: Cascade Silver and Gold, plus Cascade Bronze for people who can't get federal credits. Insurers must also sell Cascade Bronze, so Wellpoint is excluded.
- **Apple Health:** adults who are pregnant, or were in the past 12 months, are left out of plan prices up to 215% of the poverty line, counting an unborn baby. After-Pregnancy Coverage ends 12 months after the month the pregnancy ended, but the whole year is left out. Adults under 138% see "likely" if they have a child under 14 and "may" otherwise, because of the 2027 work rules.
- **Children under 19** are left out of plan prices at or below 317% of the poverty line, where Apple Health for Kids applies.
- **Hospital fees** (ER, births, scopes) are typical county amounts from Regence and CHPW files, not one hospital's price.
- **Pharmacies can't be ranked.** Insurers don't publish usable pharmacy prices, so prices are national averages.
- **Drug lists** are read from each insurer's PDF (`druglists.py`). Where the PDF is unclear, the site says so instead of guessing. Check Molina’s January 2027 edition when refreshing. Its server can return an HTML challenge in place of a PDF.
- **Rows an SBC doesn't spell out** (often chiropractic, acupuncture, allergy) use the closest match. See `assumed` in `benefits.py`.

## Regions and URLs

Serve the entire `site` directory. The root lists state coverage from the [national report](docs/us-coverage.md). Run `python3 scripts/national_home.py` after regenerating that report. Encoded King County comparison links still open in Washington.

The statewide pages live at `/wa/<county>/` with hyphens in multiword names. Rebuild the routes with `uv run python scripts/wa_pages.py`. Each page loads only its county’s data and shares the calculator code. Saved households are isolated by county. Doctor directories, detailed clinic prices and map tiles load on demand. See [statewide data instructions](docs/wa-data.md).

Run `uv run benefitpredict regions` to see supported local rate builds. The regional build, filing import, pharmacy and location commands default to `--region wa/king`. The website commands write to `site/<state>/<county>/data`. Pass `--out` to point at another regional folder. Keep the region path in any future shared links. Downloaded files live in `~/.cache/benefitpredict` unless you set `BENEFITPREDICT_CACHE_DIR`.

To add a market, register a lowercase state/county slug in `src/benefitpredict/regions/__init__.py` and implement its modules under that path (use underscores for hyphens in Python). Supply local filings, benefits, rate matching, directory sources and tests. Set up its corresponding static folder with a canonical URL and a distinct storage key. Review state programs, pricing rules and the regional copy before enabling that market. The pharmacy finder scripts and complaint sources currently cover Washington. Washington has a dedicated statewide batch build that uses the same rate warehouse as King County.

## How it's built

```
src/benefitpredict/regions/wa/king/
  services.py   what people buy: plain-English services as bundles of billing codes
  benefits.py   cost sharing for every plan, transcribed from its SBC
  filings.py    premiums parsed from state PDFs
  registry.py   who and where (NPPES)
  prices.py     insurer files + registry -> price per clinic
  medicines.py  common medicines, generic and brand
  druglists.py  each insurer's drug list: tiers, prior authorization, step therapy
  drugs.py      prescription prices
  fetch.py      downloads; build.py writes site/wa/king/data
site/wa/king/engine.js  the benefits math (pure functions)
site/wa/king/app.js     the interface
ingest/         Rust converter for multi-GB rate files
```

Insurers publish rates for services a clinic doesn't offer, such as an MRI price for a dermatologist. `prices.py` keeps a clinic only if its registered specialties fit the service and it has a real King County presence.

## Run it

```bash
python3 -m http.server 8000 --directory site      # view the site

cargo build --release --manifest-path ingest/Cargo.toml
uv run benefitpredict build-site                  # refresh data (about 8 GB of downloads, cached)
uv run benefitpredict refresh-areas --region wa/king    # check filings and medical directories
uv run benefitpredict refresh-area-leads         # use local NPPES and ingested provider files
uv run python scripts/complaints.py              # Washington complaints and preapprovals
uv run benefitpredict refresh-pharmacies         # refresh only directories (about 7 GB, requires Poppler)
uv run benefitpredict build-site --pharmacies     # include directories in the full build
uv run benefitpredict build-site --skip-rates     # rebuild without re-ingesting rate files
uv run benefitpredict import-filings ./pdfs --year 2027  # re-read premiums from the state's PDFs

node --test tests/*.test.mjs
uv run --with pytest pytest
```

The rest of the `benefitpredict` CLI queries one provider or billing code directly.

Estimates only, provided as is with no warranty. Not insurance, medical, or legal advice, and not affiliated with any insurer or the state. See the [terms of use](site/wa/king/terms.html).

## Contributing

We welcome corrections, clearer explanations, accessibility improvements and support for new counties. You can also [fork BenefitPredict](https://github.com/timothycrosley/benefitpredict/fork) to build your own version.

- [Report an issue](https://github.com/timothycrosley/benefitpredict/issues/new/choose) with the plan year and a public source when relevant. Keep personal information, bills and comparison links out of public reports.
- For a code or documentation change, create a branch in your fork and [run the site locally](#run-it). The checked-in data is enough for interface changes.
- If you're adding a county, start with [Regions and URLs](#regions-and-urls). For data changes, include the source and explain how to reproduce the update.
- Run the relevant tests and open a pull request against `main`. Describe what changed and how you checked it. Use fictional details in screenshots.

## License

[MIT](LICENSE)

## Support

Made by [Timothy Crosley](https://timothycrosley.com). Want to support projects like this? Buy one of my educational games for kids at [pnw.kids](https://pnw.kids).

## Coverage guides

The drug list in `site/wa/king/data/services.json` drives preapproval warnings. A missing flag does not establish unrestricted coverage. The bill estimator scopes manual tier changes to the plan, year and medicine. Annual comparisons use published tiers and check the priced medicine after any substitution.

`site/wa/king/coverage.js` links to insurer pharmacy tools and preventive benefit booklets. Check the year, plan ID and service setting before adding a note. The diagnostic mammogram estimate assumes a covered in-network exam evaluating an abnormality under [Washington’s breast examination rules](https://app6.leg.wa.gov/rcw/default.aspx?cite=48.43.076). For HSA plans without verified no-charge language it uses ordinary imaging rules and displays a warning.

### Annual rewards

Comparison estimates exclude rewards by default. Opting in subtracts the estimated face value from each annual scenario before ranking, with a $0 floor. It leaves premiums, medical bills and subsidies unchanged. Review the insurer links and age rules in `site/wa/king/rewards.js` when updating plan years. Some program pages are ongoing and may change during the year.

Only covered members count. The model assumes the two oldest Regence adults are the policyholder and partner, counts adults for Ambetter, and assumes eligibility for all age-appropriate CHPW screenings. Actual eligibility and redemption restrictions vary. A documented program without a clear amount gets a $100 estimate per eligible member. An unknown program contributes $0.

### Pharmacy directories

The comparison matches individual stores, independently of medical provider networks. Pharmacy filters are opt-in because an unverified store may participate. Always check drug-specific, specialty and supply rules.

**CHPW Cascade Select** publishes a pharmacy list. Both the [2026 directory](https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/2026/CHPW_CS_RX011_Pharmacy_Directory.pdf) and [2027 directory](https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/2027/CHPW_CS_RX011_Pharmacy_Directory.pdf) were updated November 2, 2026. They have the same 226 distinct King County listings after removing duplicate name/address rows. The star in each directory indicates 90-day supply availability. Confirm the exact prescription with the pharmacy.

**Ambetter** provides [machine-readable facility data](https://www.ambetterhealth.com/en/wa/json-file-directory/). The importer streams all facility files, keeps Washington pharmacies in the site's King County ZIP list, and matches each record's HIOS plan IDs and years to the local catalog. These listings include specialty, hospital, and mail-order pharmacies. They do not establish walk-in access or prices. Multiple NPIs can refer to one store. Directory rows are joined on ZIP with matching name and address, or matching phone and street. Review ambiguous suites and aliases manually.

**Kaiser** facility links in `src/benefitpredict/regions/wa/king/pharmacies.py` identify locations to check. They don't count toward plan matches. Other insurers have lookup links in the guide.

### Monthly refresh

Run `uv run benefitpredict refresh-pharmacies` from the project root with Poppler's `pdftotext` available. Use `--out` for another site folder with existing plan and ZIP data. The command downloads both CHPW PDFs and the Ambetter facility files into temporary storage. It reads publication dates from the sources and replaces `site/wa/king/data/pharmacies.json` only after validation.

The [monthly review](.github/workflows/monthly.yml) runs on the eighth at 14:17 UTC. It refreshes pharmacies, matches finders to the new directory, checks medical networks and enrollment areas, and imports complaint and preapproval statistics. Run it on demand from Actions or trigger individual collectors to get just their artifacts. Only the final job on main can push a data branch and open a draft pull request. Enable **Allow GitHub Actions to create and approve pull requests** in repository settings. If disabled, download `reviewed-candidate` from the run and review manually. No automatic merge occurs.

For rates, doctors, registry city leads, ZIPs, drug prices and formularies, set repository variable `RATE_RUNNER` to the label of a dedicated, ephemeral Linux runner with Cargo, Poppler and ample disk for the raw files and Parquet output (allow 100 GB). The main branch job uses an empty cache for each run. With no runner configured, the workflow skips these sources and flags them in the review. The area job checks every published plan’s premiums by age, metal tier, carrier and standard status against state filings. Changes block the draft for review. Benefit rules, Kaiser facility links and insurer-specific guidance require separate manual review.

The job compares source dates and counts using `python3 scripts/snapshot_qa.py PREVIOUS_DATA PROPOSED_DATA`. Missing or older dates, missing inventory or counts down over 10% block a draft. Investigate the run summary and individual collector artifacts before accepting source changes. The advisory monitor in `scripts/check_sources.py` reports inaccessible member resource links and changes to the reviewed CHPW authorization PDF. Check flagged pages manually, as some sources block automated requests. Review the proposed dates and coverage by insurer, then merge the checked draft to deploy.

If CHPW listings diverge across years, split the shared lookup before importing. Investigate older dates, missing files or plans, and location count drops over 10% before updating the baseline. Review the 90-day supply legend and aliases when directory layouts change.

The Washington calculator shows the cost dataset build date from `meta.json`. Cached sources may be older. A pharmacy-only refresh changes only the pharmacy dates in the guide and the source notes.

### Supplemental pharmacy finders

The monthly workflow also produces a separate `pharmacy-finders` artifact. It uses public searches in [Regence](https://www.shop.regence.com/individual/pharmacy), [BridgeSpan’s Prime locator](https://www.bridgespanhealth.com/member/members/drug-list) and [UnitedHealthcare’s Marketplace locator](https://www.uhc.com/member-resources/pharmacy-benefits/aca-marketplace-plans), plus [Wellpoint's Washington Base West directory](https://www.wellpoint.com/pharmacy/rx-networks). Review changes before updating `site/wa/king/data/pharmacy-finders.json`. The collection and matching commands are in `.github/workflows/refresh-pharmacies.yml`. Use an empty scratch directory. The collector's `--sample` option checks just Seattle for development.

These searches sample nearby stores. The app matches them to existing locations by NPI, ZIP and building number or by unambiguous street address and ZIP. A change to the saved store key drops the old match. Check the finder’s selected network and year when refreshing. On December 11, 2026, the Regence shopping finder used a 2026 Oregon code even after a Seattle ZIP and 2027 quote. Regence describes results as in network. For an exact NPI, normalized street and ZIP match, we retain the finder name and public search ZIP and show the date checked. The plan booklet links describe the broader Washington network. Neither the chain name nor this finder result establishes plan-year participation, preferred pricing or 90-day eligibility. The optional comparison filter includes them separately from plan-year listings. Premera, LifeWise and Molina have lookup links only.


## Care locations and complaints

The [monthly location workflow](.github/workflows/refresh-areas.yml) uses Poppler and downloads several GB of directory files. It matches state enrollment schedules by plan ID and year, checks same-year CMS network metadata when published and reads insurer network documents. The guide separates enrollment counties from care locations and distinguishes visiting programs, primary care, hospitals and individual facility listings. Ambetter addresses outside Washington need confirmation and stay outside the count.

The optional travel filter requires documented non-emergency care in every selected destination. It uses the same plan year as the comparison. It excludes unverified leads and does not change local price estimates. A missing match can mean the source is incomplete. [Emergency care rules](https://www.healthcare.gov/using-marketplace-coverage/getting-emergency-care/) apply independently of this filter.

For insurers without a verified medical directory, use `build-site --area-leads` after a rate update, or run `refresh-area-leads` with local source files. Cities with at least three primary care clinicians in both the rate files and federal provider registry are leads only. These files are too large for the monthly directory job.

The [complaints workflow](.github/workflows/refresh-complaints.yml) runs monthly too. See [sources and limitations](scripts/complaints.md) for how complaints differ from preapproval decisions and claim denials. The combined workflow runs the Node and Python tests against the proposed snapshots before opening a draft.

## Offline care estimates

See the [national price import and refresh instructions](docs/national.md#national-billing-group-prices-and-offline-snapshots) and [coverage by issuer](docs/us-coverage.md#local-billing-group-coverage-by-issuer).

Open **Estimate care costs**, choose a plan, and expand **Use this plan offline**. Saving on this device installs a service worker scoped to `/offline/` with a static shell and separate, opt-in plan snapshots in Cache Storage. HTTPS or localhost is needed. Open the saved estimator and use the browser’s Add to Home Screen option. A standalone browser app may have its own storage. The downloadable HTML file works independently in a browser that allows local JavaScript and can be imported into the app. The importer reads only the JSON payload. Only open executable HTML files from a trusted source.

Exports include the area, plan, year and benefit variant. They omit ages, income, spending, search history and custom prices. Washington includes clinic rates and drug rules. National exports include searchable billing group rates for matched plans and products, service examples and allowed-price entry where benefit rules are available. Vermont hospital prices and New York CDPHP office fees appear separately as reference prices. They do not establish plan participation or a patient’s share of the bill. Directories, maps, plan comparisons and appeals remain online. Re-export after a refresh. When updating the shell or shared pricing modules, update the asset list and increment the cache version in `site/offline/sw.js`. Run the offline browser test after changing module imports.

## Comparison and release checks

Run the site from the repository root with `python3 -m http.server 8123 --bind 127.0.0.1 --directory site`. In another terminal run the following checks.

```sh
node --test tests/*.test.mjs
uv run --with pytest pytest -q
export TEST_DEPS="$(mktemp -d)"
npm install --prefix "$TEST_DEPS" --ignore-scripts playwright@1.56.1 axe-core@4.10.3
export NODE_PATH="$TEST_DEPS/node_modules"
"$TEST_DEPS/node_modules/.bin/playwright" install chromium
node tests/browser.cjs
node tests/offline-browser.cjs
```

Use Node 22. Set `CHROME_BIN` for an existing Chrome installation. The browser suite covers desktop, mobile, keyboard operation, opt-in saves, link redaction, comparison tools, bill reconciliation, request privacy, recovery from missing data and automated accessibility checks. To rebuild the social card using the original local artwork, run `node scripts/preview.cjs` with the same dependencies.

The cost calculator keeps current household subsidies fixed when testing additional care. The previous-year tool uses matched ages and months and compares full premiums unless the visitor enters their actual net payment. Its replacement suggestions respect current filters and prioritize matches, then proximity to the old deductible and limit. These are estimates. HSA illustrations use the [2027 IRS limits](https://www.irs.gov/irb/2026-25_irb) and stay separate from rankings.

See the [draft community post and release checklist](docs/reddit.md).


## Data transparency

[The source directory](site/sources/index.html) includes a short guide and a searchable link index. Run `python3 scripts/source_directory.py` from the repository root with Node 22 installed after changing published data, source URLs or documentation. The national refresh and Pages deployment run this automatically. The build uses local inputs only.

Edit `scripts/source_guide.txt` for the scope, topic, name, URL and use of each featured source. The index also collects the published JSON links, reviewed issuer lists, calculator references, public import addresses and documentation. Computed Washington benefit links and national pharmacy finder links use the calculator modules in `scripts/source_links.mjs`. A URL can be associated with multiple plans and states. The reference points to one example. Temporary downloads and dynamic feeds may only be traceable through the linked scripts. Inclusion does not establish that a publisher URL is still reachable.
