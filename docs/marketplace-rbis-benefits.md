# RBIS benefit and issuer link diagnostics

Use the project environment, the mounted verified SSD and the retained
[CMS Plan Finder synthesis](https://downloads.cms.gov/files/2026-10-20-synthesis.zip).
These commands are offline and create new private folders under
`staging/national-coverage`. Supply the first command's output as `$rbis`,
the Illinois BCBS design directory as `$il` and the combined New Mexico OSI
directory as `$nm`.

```sh
python -m scripts.marketplace_rbis_benefits
python -m scripts.marketplace_rbis_benefits_compare "$rbis" "$il" "$nm"
python -m scripts.marketplace_rbis_resources "$rbis" "$il" "$nm"
```

## Interpreting the archive

Among 6,786 distinct individual medical plan IDs with an exchange designation,
6,772 have a base exchange variant. Of those, 1,776 are dated 2026. Use the
dates and lifecycle flags before any comparison. The `candidate_2027` column
keeps 4,985 plans with the full calendar-year period, a positive publication
indicator and Published, System Validated or Issuer Validated status.
This is preliminary filing evidence. It cannot establish availability,
benefit applicability, or official plan certification by itself.

- `base.parquet` keeps one row per base variant. Combined annual deductible
  and out-of-pocket limits are in USD cents for the in-network first tier.
  Separate medical and drug deductibles have their own columns. An empty
  amount means unresolved. Family amounts are the per-group limit.
- `variants.parquet`, `limits.parquet`, `coverage.parquet` and
  `services.parquet` preserve source line numbers, raw cost sharing and
  selected eligibility attributes for 15 common services. The coverage
  table describes the plan, while service shares are variant and tier
  specific. Pair them before checking usage conditions. The synthesis
  has no CSR-specific variant schedules for this extraction.
- The issuer comparison covers four limits plus primary and specialist
  charges. Of 249 eligible 2027 candidates with local comparisons, 208 agree
  on all six fields and 41 are partial. Separate deductibles or composite
  visit charges remain unresolved. Illinois BCBS links are design-name
  checks. The two Ambetter states and BCBSNM use exact base SBC IDs.
  No matched RBIS SBC URL equaled the reviewed issuer URL.
- Seven additional New Mexico Presbyterian matches have 2026 dates.
  Six disagree with 2027 summaries, and one agrees on the compared fields.
  A further current ID is missing. The eight Presbyterian IDs in RBIS all
  reproduce both individual limits in the
  [2026 state exchange archive](https://www.cms.gov/files/zip/newmexicosbepuf2026.zip).
  Keep the [2027 regulator workbook](https://www.osi.state.nm.us/wp-content/uploads/2026/09/FY27-individual-market-premium-rate-sheets_broker-sheet.xlsx)
  and current issuer summaries authoritative.

## Issuer links

RBIS supplies network and formulary identifiers. The resource script reads
the URLs from reviewed issuer SBC annotations. Its 514 rows retain 257 pairs
of formulary and directory links, each with evidence type and retrieval
status. A current RBIS identifier is absent for Presbyterian. The audit
keeps that field empty even when a 2027 SBC supplies a link.

There are 55 exact ID matches with independently dated formulary PDFs, plus
194 Illinois BCBS filings matched by plan title to a dated drug list.
Eight Presbyterian formulary pages lack an independent year. Directory
checks yielded 56 access-restricted records, 149 unverified links, 47 links
without sufficient matching evidence and five issuer landing pages.
No directory result confirms provider participation. No formulary link
alone verifies a covered drug, tier, authorization condition or pharmacy.
