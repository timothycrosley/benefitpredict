# CommunityCare Oklahoma fee schedule review

The [individual HMO file](https://www.ccok.com/Price-Transparency/Machine-Readable/)
uses an employer identification number for the plan and a generic
CommunityCare Network label for all 1,378 groups. The December 2026
disclosure has a professional outpatient fee schedule with blank
place-of-service codes for the 15 audited services. Preserve that
distinction. A plan-level price, office visit or facility payment
cannot be inferred from these terms.

The [issuer provider feed](https://secure.ccok.com/json/providers.json)
and [plan feed](https://secure.ccok.com/json/plans.json) use the literal
tier PREFFERED. The review keeps it intact. An exact directory plan
membership supplies separate evidence from the price file. Match the
individual NPI, city and ZIP5 to an active registry clinician and use
the registry county, taxonomy and role. Require one billing group with
the same NPI and typed EIN, unique cents for its code, plus matching
practice, county, city, code, role and amount in the retained extract.
No street-level service assertion is made.

The independent replay confirmed 7,337 rows covering 176 of 371
plan–county pairs. All remain unassigned. The primary holds below are
mutually exclusive. The missing network crosswalk affects every row.

| Primary hold | Offering count | Service count |
| --- | ---: | ---: |
| Direct primary care terms unverified | 36 | 234 |
| Gold plan spelling discrepancy | 2 | 16 |
| Conflicting or nonunique issuer feed titles | 113 | 908 |
| No title conflict, generic network only | 25 | 188 |

The original full-member audit compared all 31,106 group, code and
amount observations for the selected services against the normalized
source. The private replay verifies the compressed digest, reads only
the provider header and reuses the pinned terms receipt and extracts.
No prices, identifiers or service descriptions are published.

```sh
PYTHONPATH=src python -m scripts.marketplace_communitycare_ok "$REVIEW_FOLDER" "$PROVIDER_JSON"
```
