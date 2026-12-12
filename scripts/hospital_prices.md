# Hospital prices and Washington provider networks

## Hospital price transparency pilot

Run `uv run --frozen python scripts/hospital_prices.py` to rebuild [the hospital snapshot](../site/wa/king/data/hospital-prices.json). For a review without changing the site, append `--out /tmp/proposed-hospitals.json`. To reuse files you already have, pass `--local PATH` with indexes named `swedish.txt` and `overlake.txt` and their raw JSON files named `swedish` and `overlake` in that folder. Local replay dates the processing run. Each hospital’s own update date is stored separately.

The script follows the official [Swedish](https://www.swedish.org/cms-hpt.txt) and [Overlake](https://www.overlakehospital.org/cms-hpt.txt) indexes. The April 1, 2026 files total 305,135,476 bytes. Downloads stop at 280 MB for Swedish and 100 MB for Overlake. The script checks the starting host, license, Washington location, schema, file dates, MRI results and declines in code coverage. Review changes against the [CMS specification](https://github.com/CMSgov/hospital-price-transparency). Only a compact snapshot is published. Source URLs and SHA-256 digests support file verification.

Each hospital had 32 matching single-code services in the initial review. The Swedish file covers First Hill, Ballard, Mill Creek and Redmond together. The Overlake file covers its Bellevue facility. These records do not support a claim that each Swedish campus has the same price.

- Match a single HCPCS or CPT code from the application’s imaging, lab or procedure groups. Exclude bundles, modifiers, professional charges and inpatient-only entries. Keep outpatient-only rows separate from rows applying to both settings.
- Preserve every distinct positive discounted cash amount, plus negotiated fee schedule dollar amounts for labels containing “Exchange”. Keep payer names, plan labels and notes verbatim. Ignore gross charges, percentages, formulas, historical payment percentiles and payer ranges.
- For example, code 73721 has two distinct Swedish cash prices, $498.24 for the outpatient row and $1,015.68 for the combined setting. Overlake’s cash entries carry right-side or bilateral modifiers, so its unmodified cash price is missing.
- A label containing “Exchange” does not identify a specific marketplace plan. No verified plan-year, network, location, units and billing-class crosswalk was available. The site keeps the hospital disclosure separate from personal estimates, clinic rankings and facility fees. A blank cash row means the pilot could not establish a match.

## Additional Washington counties

After generating county service catalogs, run `uv run --frozen python scripts/wa_hospital_prices.py`. This command skips King. It publishes one small `data/hospital-prices.json` per county and uses an empty hospital collection where there is no reviewed source. For a single run, `--cache DIRECTORY` retains the raw inputs. Start with an empty directory for a new refresh. Allow at least 3 GB of scratch space. The initial release processed 2,242,816,282 downloaded bytes.

The [reviewed source registry](wa_charge_files.csv) pins each [Providence](https://www.providence.org/cms-hpt.txt) or [PeaceHealth](https://www.peacehealth.org/cms-hpt.txt) index location to its expected file host, Washington license and full set of disclosed addresses. Check those attributes and the file's geographic scope before adding a facility. The index location supplies the display name because multiple Providence hospitals report the same legal entity. Kadlec and Everett each cover two locations. Disclosed file licenses are independent of the charity care tier crosswalk. Do not join them by number.

- The April 2026 Providence JSON files cover Benton, Lewis, Snohomish, Spokane, Stevens, Thurston and Walla Walla. They use the same parser as King. The two Stevens hospitals have only qualifying cash entries in this snapshot.
- The March 2026 PeaceHealth CSV files cover Clark, Cowlitz, San Juan, Skagit and Whatcom. Keep only unmodified, single-code facility cash amounts for outpatient or combined settings. These files can be plain CSV or a one-member ZIP. No insurance rates are inferred from their commercial labels.
- Review changes to release dates, source addresses, licenses, columns, code counts and knee MRI entries. The normal command validates all sources before writing. Files are capped at 280 MB each, with a 650 MB expanded limit for a compressed CSV. Prices are disclosure examples, separate from a visitor’s plan-specific estimates. Unlisted hospitals may publish prices in other formats.

## Network reports and reuse

The [Washington network reporting rule](https://app.leg.wa.gov/WAC/default.aspx?cite=284-170-280), [OIC FAQ](https://www.insurance.wa.gov/sites/default/files/2024-09/network-access-reports-faq.pdf#page=2) and [June 2026 technical specification](https://www.insurance.wa.gov/sites/default/files/2025-03/network-access-provider-network-form-a-file-definition.pdf) describe the monthly report and its limits. The [additional FAQ](https://www.insurance.wa.gov/sites/default/files/2024-09/provider-network-form-a-project-faqs.pdf) explains that network names and individual and organization pairings matter.

On December 11, 2026, [Consumer Tools](https://fortress.wa.gov/oic/consumertoolkit/Search.aspx) exposed a Company Search. Searching for Regence, choosing Regence BlueShield and then Network Access Reports opened a year selector. The 2026 tab listed monthly Form A links through November, received December 3. The 2027 tab showed special-purpose filings. A partial filing cannot establish general membership. The portal displays a non-commercial-use restriction. No roster was copied into this repository or used to modify plan membership. Public bulk reuse, pharmacy inclusion and a reliable mapping to marketplace plans remain unverified.

For a permitted local TSV, run the following offline audit. Supply the report's exact issuer and network identifiers and a date in its reporting month.

```sh
uv run --frozen python scripts/form_a.py /path/to/report.tsv --issuer 710 --network 'INDIVIDUAL CONNECT' --date 2026-11-15
```

The audit uses record types 1 and 2 for individual and organization identifiers, type 3 for the exact network, and types 4 and 5 for contract dates, terminations and organizational links. It compares distinct practitioner identifiers to local doctors and emits only totals. Tests use synthetic records. An overlap does not establish new-patient availability, site-level coverage, referral rules or drug benefits. Keep the raw file outside the repository and the public site.

Before a public import, request releasable monthly files, the mapping from issuer and network to plan IDs by year, corrections and termination handling, pharmacy scope, and written clarification on redistribution and derivative works from OIC. A pharmacy network may require a separate source.
