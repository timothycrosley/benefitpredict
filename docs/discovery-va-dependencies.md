# Virginia 2027 geography evidence

Replay offline with `python -B -m scripts.discovery_va_dependencies` after the Virginia audit. The ignored `build/discovery-va-consumer/dependencies.json` contains input hashes, scope counts and 84 issuer-only CareFirst leads keyed by plan and county. Its SHA-256 is `1fb36e7a60b0e9b47e74c43a68a82b3f99eb199f03855fecdd2592b285f24f46`. The replay uses already reviewed extracts. No files were transferred.

## Which findings share a source?

[Plan Finder](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) supplies 73 plan IDs, their network and service-area keys, individual issuer-area county flags and rating areas. An issuer may file statewide, in which case the importer expands the area against local FIPS. The [September 14 SCC list](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/carrier-and-area-list-2027.pdf) supplies issuer intent. Both `site/us/premiums/VA2027.json` and the integration team's `footprints.parquet` derive their issuer restrictions from that list. The [approval summary](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/ratedataandmap2027.pdf) adds issuer filing and rating area evidence only.

| Issuer | Network and area | Whole | ZIP-limited |
|---|---|---:|---:|
| Sentara 20507 | VAN001 VAS001 | 1,596 | 0 |
| Optimum 24251 | VAN011 VAS011 | 880 | 0 |
| Oscar 25922 | VAN001 VAS001 | 481 | 0 |
| HealthKeepers 88380 | VAN001 VAS003 | 1,664 | 13 |
| HealthKeepers 88380 | VAN002 VAS004 | 90 | 2 |
| Kaiser 95185 | VAN001 VAS002 | 169 | 91 |

All 4,880 whole rows fit SCC issuer intent. Plan Finder drives county selection independently of the state ZIP split. The Oscar contract separately lists all 37 counties. Sentara's area factors and Anthem's benefit summaries alone cannot assign plans to counties. Do not transfer a service area across issuers sharing a local code, or project VAN001 to VAN002.

For the remaining 106 rows, `scripts/discovery_ky.partial_zips` uses the state list to allocate the CMS ZIP multiset to counties. The normalized ZIPs and state footprints therefore share a source. HealthKeepers has just one partial county in each of its two areas, so the 37 Fairfax County ZIPs are also recoverable uniquely from the CMS list. Preserve address restrictions for Vienna and Route 123, and distinguish Fairfax City. Kaiser has seven partial counties. CMS verifies the combined multiset and cannot resolve their split. See [Kaiser review](discovery-va-kp.md) for independent Fauquier support and address exceptions.

## CareFirst

The [URR filing](https://www.cms.gov/files/zip/urr-puf-2027.zip) review previously selected nonterminated exchange plans. The [issuer plan directory](https://individual.carefirst.com/carefirst-resources/machine-readable/Plans.json) lists 8 BlueChoice and 4 BluePreferred designs, all absent from the Virginia Plan Finder extract. CFAP-134912220 and CFAP-134912313 both list rating area 10. No plan-specific county assignment follows. All 84 rows remain held, including seven new research leads for 10207VA0380021 absent from the prior-year candidate join.

* The [consumer page](https://individual.carefirst.com/individuals-families/plans-coverage/medical/individual-family-medical-plans-va.page) and state list both name Arlington County, Alexandria City and Fairfax City, giving 36 issuer-level overlaps.
* The page describes boundaries for Fairfax and Prince William counties, including Vienna and the east-of-Route-123 condition. For these 24 rows require address checks. SCC lists 62 Fairfax ZIPs for BlueChoice and 60 for BluePreferred. Only BlueChoice adds 20041 and 20598 here. Both list four Prince William ZIPs.
* The page omits Loudoun County and Falls Church City, leaving 24 rows supported by state intent alone. Both issuers list 20041 and 20598 for Loudoun in the state filing. Never assign either ZIP to one county without a county check.

The [rate narrative](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/2027-rate-request-summaries.pdf) on page 8 mentions an additional nonstandard Gold plan on and off exchange. The [consumer guide](https://individual.carefirst.com/carefirst-resources/pdf/consumer-health-insurance-plans-2027-va-amv.pdf) page 5 calls BlueChoice Gold 0 new for 2027. The directory associates 10207VA0380021 with both years. Page 29 includes a $150 drug deductible in the plan label, while the [comparison chart](https://individual.carefirst.com/carefirst-resources/pdf/benefits-comparison-chart-va-2027-cds1219.pdf) page 2 states no separate drug deductible. Preserve this discrepancy and the existing 40308VA0240007 out-of-pocket conflict. No new verified listings, premiums or prices.
