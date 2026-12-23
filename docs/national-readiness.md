# Offline nationwide readiness review

Run the comparison on private audit exports. The command reads existing evidence, writes CSV to stdout and exits with an error on invalid inputs. It never starts a download, ingestion, scheduled job or release.

```sh
python3 scripts/national_readiness.py build/parity20 --year 2027 \
  --medicaid build/expansion/medicaid-states.csv > build/expansion/state-scorecard.csv
```

Use the audit directory for the review date and keep the results in an ignored build directory. The optional Medicaid file overrides the audit directory’s own medicaid-states.csv. Regenerate the inputs when source data changes. The script does not verify the freshness of an audit or open the underlying rate files.

## Inputs and denominators

* filings-YEAR.csv contains one row per HIOS standard component in the review population. Use the [CMS rate review files](https://www.cms.gov/marketplace/resources/data/rate-review-data), worksheet 2, and retain individual on-exchange submissions marked complete with renewing or new plans. The fields are state, year, hios_id, pricing, projected_member_months and base_calculator_id. Review contradicting names or withdrawals against the exchange. A filing alone cannot establish retail availability.
* reconciled.csv contains state, year, calculator_id, hios_id, pricing, price_file_count, premiums, benefits, counties and the pharmacy, clinician, facility_index and drug_list county counts with the suffix _counties. Use the audited price results for the same plan and year. An unpaired filing remains in the denominator. A prior plan ID, issuer product or provider directory cannot establish a current price.
* geography.csv lists every state and DC with registry_records, clinician_records, hospitals, surgery_centers, health_centers, zip_county_pairs, catalog_areas and a blank unmatched_areas field when all areas match. These checks establish source presence only.
* wa-check.json is a private export of the Apple Health validator. Generate it with `python3 scripts/apple_health.py --raw build/apple-health/raw --out build/parity20/wa-check.json` using the reviewed local source text.
* medicaid-states.csv contains the 50 other jurisdictions, plan_count, county_filter, towns, optional statewide, min_related_topics, max_related_topics and unresolved document references. Count related topics using the Apple Health mapping in the Medicaid review. A program-only entry calls for a review of the delivery model. It may have no competing comprehensive managed care plans.

## Reading the scorecard

Washington is the reference for catalog representation, premium and benefit presence, some pricing evidence, and the fraction passing all listed price files. The comparison uses unrounded fractions. A partial file set contributes to price_evidence only. The report ranks gaps by the sum of projected member months in filings without price evidence. Divide by 12 for an estimated average number of members. No utilization data is implied.

The national calculator has separate county indexes from Washington. The county columns count only plans with a match in every listed county and remain blank for Washington. These are conservative review flags. A local directory hit cannot establish that a particular service is covered. A premium table can still need age, household and county verification.

Medicaid guidance covers related topics with differing eligibility and scope. Missing rules do not imply a denial. Before authorizing a release, review the underlying sources, effective dates, local network, age schedules and benefit variants. No scorecard status authorizes publication.
