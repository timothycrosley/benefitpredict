# Kentucky 2027 behavioral office review

Reviewed December 25, 2026 for issuer 72001, KYN001, KYS001 and Whitley County 21235. This is a private offer-level review of 22 base variant 01 summaries. It excludes other variants, pharmacy pricing, clinician identifiers and individualized benefit estimates. Dates, direct issuer URLs, checksums, 16 continuing IDs and six new IDs are in the private scope and Corbin reports.

## Benefit structure

The following suffixes apply to both 72001KY002 and 72001KY003, except where a complete plan ID appears. Each summary is a 2027 individual HMO. Dollar amounts are fixed per office visit. Percentages apply to the separate other outpatient category.

| Base plan suffix or ID | Office | Other outpatient |
| --- | --- | --- |
| 0002 | No charge after deductible | No charge after deductible |
| 0003, 0012 | $40 | 50% after deductible |
| 0005, 0016 | $30 | 40% after deductible |
| 72001KY0020006, 72001KY0030013 | $50 | No charge before deductible |
| 0007 | $40 | No charge before deductible |
| 0009 | $15 | No charge before deductible |
| 0010 | $35 | 35% after deductible |
| 0014 | $30 | 25% after deductible |
| 0015 | $20 | 30% after deductible |

The office deductible is explicitly waived for all 20 fixed-copay plans. For 0002 the standard deductible rule applies. Compare the [0002 base summary](https://api.centene.com/SBC/2027/72001KY0020002-01.pdf) and [0006 base summary](https://api.centene.com/SBC/2027/72001KY0020006-01.pdf). The summary chart can span two pages. All 22 list no outpatient visit cap in the behavioral row and mark ordinary non-network outpatient care uncovered. Preserve the general prior authorization warning and its specific exception for office visits with primary care or other qualifying practitioners.

## Practitioner and service limitations

Read the definitions, behavioral chapter and exclusions in the [002 contract](https://api.centene.com/EOC/2027/72001KY002.pdf) on pages 25, 27, 72–74 and 89, and [003 contract](https://api.centene.com/EOC/2027/72001KY003.pdf) on pages 25, 27, 74–75 and 91. The general medical practitioner definition excludes some provider types including social workers. The distinct definition of other practitioner for behavioral benefits requires relevant state licensure or certification and care within scope. The behavioral network allows initiation without a primary care referral. Verify actual participation, practitioner eligibility, medical necessity and the billed primary diagnosis. The contract distinguishes office therapy and routine evaluation from other outpatient care such as testing and intensive treatment. Do not apply the office cost share automatically to 90791, 90832 or 90839. Specific exclusions include premarital counseling, some school or employment assessments and certain court-directed services.

The two accepting directory matches use one biller, one office and the same professional POS 11 terms. They do not supply independent competing prices. A December 2026 disclosure cannot establish payment in 2027. No patient liability, effective service authorization or current integrated service is asserted.

## Verification limits

The [CMS NPI Registry](https://npiregistry.cms.hhs.gov/api-page) returned two active individual records with the expected primary taxonomies and office location. One listed Kentucky licensure information. The other omitted it. NPI status cannot establish licensure. The [Kentucky professional licensing search](https://oop.ky.gov/lic_search.aspx) found an active clinical counselor entry and an expired associate entry on the same first and last name. No independently matched license identifier or full middle-name confirmation was available. The [social work board search](https://secure.kentucky.gov/formservices/BSW/LicenseVerification/search) requires an interactive challenge. Neither clinician satisfies a verified current state-license gate. Do not archive identifying search results.

## Offline replay

Run `python -m scripts.discovery_centene_corbin` with the retained source archive and the [targeted review](discovery-centene-targets.md) files in a fresh private output location. The module verifies pinned base documents, uses the original table columns to distinguish benefit categories and writes build/discovery-centene-ga-ky/corbin.json. Its SHA-256 is `338f60f1f59bee288e6baff275cc9e1c2eeccf8161bb4719f93b51fdee3b5b53`. No public license lookup runs during replay. Test the parser with `python -m unittest tests.test_discovery_centene_corbin`.
