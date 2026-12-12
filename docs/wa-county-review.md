# Washington county review for 2027

The [Washington Health Benefit Exchange certification](https://www.wahbexchange.org/blog_091026/)
covers 81 individual health plans from 12 carriers. Dental plans and products
sold exclusively outside the exchange are excluded from this comparison.

The December 12, 2026 review found no mismatches across Washington's 39 counties,
1,194 county and plan combinations and 60,894 monthly premiums by age band.
The [county report](../site/wa/data/review.json) records one result per county,
a hash of the exact statewide snapshot and hashes of the 13 PDFs checked.
For example, King has 52 exchange plans, Pierce has 59 and Douglas has 8.
A shopper's eligibility may narrow the list further.

## What the audit checks

1. Compare each county's carrier list with page 1 of the
   [OIC exchange matrix](https://www.insurance.wa.gov/sites/default/files/2026-09/2027-exchange-plans-by-county.pdf#page=1).
   Use the 2027 service areas. The matrix also lists 2026 service areas and a
   separate off-exchange market. Its metal totals are statewide. A carrier
   may sell only some of its plans in a county.
2. Rebuild the expected plan IDs from each individual
   [OIC rate schedule](https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums).
   Read the counties listed on each eligible plan's own availability rows.
   Count each distinct plan once per issuer and metal statewide and reconcile
   those totals with the matrix. Keep Kaiser Northwest separate from Kaiser
   Washington and Regence Oregon separate from Regence BlueShield.
3. Use pdfplumber's grid cells for the non-smoker columns in rating areas 1–9.
   This checks the main importer's text-based interpretation of blank columns.
   Compare the raw age rates, name, carrier, metal, standardized designation
   and source for every county and plan. Flag missing, extra and duplicate IDs.

Both parsers use the same official rate schedules. Agreement cannot detect a
mistake in a source filing. This review does not establish provider availability,
plan benefits, formulary coverage, cost sharing, subsidies or prices for care.

## Repeat the review

From the project root, after the statewide filings build, run

```sh
uv run --frozen python scripts/audit_wa_counties.py
uv run --frozen --with pytest python -m pytest tests/test_county_audit.py
```

Pass the same fresh `--cache DIR` to the importer and the auditor to review
the identical downloaded documents. Reusing an older directory will not check
for updates. The audit stops on an unfamiliar document layout, issuer change,
or inconsistent statewide totals. County differences are written to the report
and return a failing status. Inspect the affected plan's HIOS ID, geographic
rows and age columns in the original PDF before publishing. Changes in OIC
document URLs require a corresponding review of the source list in the script.
