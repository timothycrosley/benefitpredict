# Ambetter independent office billing review

Reviewed December 25, 2026. This is private discovery evidence for IN, KS, MO, MS and TN. No confirmed service price or county coverage follows from this review.

## Source and identity checks

The [December index](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json) uniquely routes an individual HIOS product and exact issuer-prefixed title to one state file. Kansas uses the literal Exchange KA state label. The other labels use the corresponding postal abbreviation. Preserve all labels on each group. Missouri has a December 3 filename and December 7 internal date. The other four files agree on the date. Product-to-plan rate assignment remains inferred. A matching title cannot prove that a 2027 plan uses a December schedule.

Use the [individual directory](https://api.centene.com/ambetter/reference/cms-data-index.json) December 11 records tagged 2027 and PREFERRED, with explicit local plan IDs. The input restricts the review to clinicians whose directory street matched a hospital location in previously unpriced counties. That street match neither locates an office nor establishes a billing relationship. No hospital NPI, county or CCN is carried to the output. An independent person record must match in registry city, state and ZIP5 and have unresolved registry county.

The [CMS Doctors and Clinicians extract](https://data.cms.gov/provider-data/dataset/mj5m-pzi6) must agree on NPI, state, ZIP5, city, street and suite, including the STE and SUITE alias. Exclude suppressed suites and multiple address, PAC, specialty or practice identities. Require the normalized organization name on the EIN record to match the CMS name. CMS organization PAC is independent name and site corroboration only. It cannot verify the EIN itself. One registry taxonomy must support both the CMS specialty and the project role. Broad role membership alone cannot establish clinical suitability, age or site of care.

Use the previously normalized state schedules with pinned inputs and typed output digests. Require numeric CPT, professional outpatient negotiated FFS terms, exact POS 11 or 22 allowed by the role, no modifier, one price per rate group, positive cent precision at least $0.20 and literal 12/31/9999 sentinel. No start date or 2027 effective date is established. The typed fields cannot rule out omitted raw qualifications. Hold overlapping multi-POS or unspecified POS schedules and multiple billing or rate groups for the same clinician and code. Audit again across **all** NPIs attached to the same EIN within the state label for that code and POS. No POS 22 candidates survived the first step. Verify remaining raw terms before further use.

## Results

Only use `states[state].links` in `centene_audit.json`. An initial 72 candidates were reduced by eight conflicts in the state-wide billing review. Preserve `held_biller_conflict` as exclusions.

| State | Links | NPIs | File-local billers | Accepting | Narrow primary | Narrow accepting |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| IN | 3 | 2 | 2 | 3 | 0 | 0 |
| KS | 21 | 12 | 6 | 13 | 6 | 3 |
| MO | 1 | 1 | 1 | 1 | 1 | 1 |
| MS | 7 | 2 | 2 | 7 | 1 | 1 |
| TN | 32 | 12 | 1 | 25 | 10 | 8 |

`narrow_primary` limits review to primary-role codes 99202, 99395, 99396 and 99397. Preserve the literal directory acceptance value. All Tennessee links are in 38401, the only shared ZIP with the Oscar primary pilot. Eight accepting 99202 entries there share one billing identity. This does not establish comparable independent practices. The broader review includes age-sensitive and specialty-sensitive codes deserving additional checks.

## Reproduction

Coordinate local replay first. Run from the private discovery worktree with Python 3.14, one DuckDB thread and spill disabled. The scripts use exclusive output creation. Keep previously reviewed files intact. Inputs under ignored `build/discovery-census` include `street.json` from `scripts.discovery_centene_geography`, `centene_dac.json` from `scripts.discovery_dac_subset` and the sibling Oscar pilot file `build/discovery-oscar/dac.json`.

1. `python -m scripts.discovery_centene_office --project-registry` produces the targeted `centene_tax.json` from the retained registry.
2. `python -m scripts.discovery_centene_office` produces preliminary `centene_office.json`.
3. `python -m scripts.discovery_centene_office --audit` produces the final private `centene_audit.json`, SHA-256 `518ad678a50b0f6dba177325ccbcea2195121a1e12f1bf4f45c3b6c3d4cf24f1`.
4. `python -m unittest tests.test_discovery_centene_office` checks synthetic cases.

For independent verification use the state source digest, provider group ID, rate group ID, code, POS, NPI, site plan set, directory shard and DAC row. `street_index` is zero-based in the source clinician array. Billing ordinals are private and meaningful only within this exact state projection. No cross-state comparison or public release is authorized.
