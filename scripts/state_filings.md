# Washington exchange premiums

Run these commands from the repository root with Poppler installed. The
first command downloads the [OIC individual plan rate schedules](https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums)
and writes `site/wa/data/filings.json`. The second independently checks
county coverage and the premium cells against the PDF grids.

```sh
uv run --frozen python -m benefitpredict.regions.wa.state_filings
uv run --frozen python scripts/audit_wa_counties.py
uv run --frozen --with pytest python -m pytest tests/test_state_filings.py
```

For a reproducible review, pass the same `--cache DIR` to the first two
commands. Use a new, empty directory each month. Existing files are reused.
The import date reflects the oldest input's file modification date in
Washington. To stage the rate file elsewhere, use `--out PATH`.

## Reading the data

Each key under `counties` is the county name without “County”. Each plan
retains its HIOS ID, filed name, issuer key, metal, standardized plan flag,
monthly premiums and direct schedule URL. The first rate applies to ages
0–14, followed by one rate per age through 63. The final rate covers ages
64 and older. These are individual premiums before subsidies. Both sets of
tobacco columns match in this release.

A rating area determines the premium, but the county names listed for
each plan determine where it is sold. Counties sharing a rating area may
have different plan menus. The importer excludes outside-only filings.
Kaiser Northwest and Regence Oregon remain distinct issuers from their
Washington counterparts. Availability in a county says nothing about a
particular provider or pharmacy.

The 2027 snapshot has 12 exchange issuers, 81 distinct plans and 1,194
county-plan combinations across 39 counties. Tests compare every King County
plan and age rate against the separately maintained King snapshot. If OIC
releases corrections, review changed totals, issuer IDs, rates and geographic
rows before updating the test expectations and any dependent snapshots.
