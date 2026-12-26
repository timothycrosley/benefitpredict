# New York hospital evidence, December 25, 2026

This private research review adds zero directly priceable plans. It preserves dated hospital terms and network evidence separately for independent review.

## Brookdale Hospital Medical Center

The [One Brooklyn Health declaration](https://onebrooklynhealth.org/cms-hpt.txt) points to the December 4 Brookdale CSV. The header identifies one address and eight NPIs. Of those, only organization NPI 1346380870 matches general acute hospital taxonomy, Brooklyn ZIP 11212 and the retained CMS hospital match for CCN 330233 at 1 Brookdale Plaza, Kings County 36047. This supports the site. No row assigns a claim billing NPI or class, effective period or expiration. Do not infer clinician rates, total patient cost, 2027 terms or individual-specific pricing.

The [New York facility lookup](https://pndslookup.health.ny.gov/) refreshed December 17. A visible hospital search for Brookdale Hospital in Kings returned two names at the exact address. The full name listed individual QHP Millennium and Select Care submitted December 2 and MetroPlus submitted October 27. The abbreviated record yielded no matching labels. The lookup lacks a year and NPI. The retained Q2 ancillary directory independently links the NPI, ZIP and county to these panel identifiers.

| Hospital label scope | PNDS and indicator | DFS network | Adult designs in retained 2027 Kings catalog | Limitation |
| --- | --- | --- | ---: | --- |
| EmblemHealth Millennium commercial | 0050 / 3 | NYN005 | 8 | Product inferred |
| EmblemHealth Select Care commercial | 0050 / 1 | NYN004 | 0 | Nine designs outside Kings |
| MetroPlus Exchange QHP/SHOP | 0066 / 0 | NYN001 | 12 | Mixed markets, historical commercial indicator and issuer template conflict |

The three partial ranges each contain a contiguous 60,507-row label block bounded by other records. Coverage elsewhere in the source is untested. Each block yields 533 inpatient MS-DRG case rates and 2,463 CPT fee schedules marked both settings, including 150 combined basket codes. The review excludes modifiers, notes, conditional fields, amounts outside bounds, conflicting amounts or charge codes, and codes with rejected rows. Repeated identical records count once. These are hospital observations. Multiplying them by plan counts would overstate coverage.

## Queens

The [Episcopal Health Services declaration](https://www.ehs.org/cms-hpt.txt) identifies the St John's source. The April 7 prefix includes 29 Metroplus Exchange outpatient dollar fields conditional on Medicare reimbursement. All are held. NPI 1346274537 matches CCN 330395 at 327 Beach 19th St in Queens 36081, ZIP 11691. Historical panel 0066 indicators 0 and 1 do not resolve the amount condition. The prefix cannot establish full-file absence.

## Offline replay

Use the discovery worktree after the required data-volume checks. Retain the original private inputs in build/discovery-nychpt and the existing nychpt-brookdale-20261225 directory under raw/national-discovery on the data volume. The optional discovery_brookdale.cjs script records a fresh public UI observation with Playwright. It is unnecessary for replay and cannot overwrite the pinned observation.

```sh
OPENBLAS_NUM_THREADS=1 python -B -m scripts.discovery_brookdale build/discovery-nychpt/fresh
python -B -m unittest tests.test_discovery_brookdale
```

Use a new output directory. The manifest pins sources, ETag and byte ranges. The reference SHA-256 is d4b15d4a1d2d81d564e8d2f3e63ae0117b615519786d3881d470f8caa8de29fa. In hospital.csv the key is (panel, code), range_line is one-based including the opening fragment, and cents retains the dollar amount in integer cents. In plans.csv the key is (panel, plan_id). The kings field checks presence in the December 23 catalog only. Preserve identifiers as strings. Keep generated files private.
