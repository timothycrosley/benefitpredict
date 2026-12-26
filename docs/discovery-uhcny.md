# New York Compass hospital evidence

Checked December 25, 2026. The [NY DFS final exhibit](https://myportal.dfs.ny.gov/documents/538523/47770089/UHC_IND_BOTHX_UHLC-134947070_FinalExhibits) pairs plan network NYN001/UHC Compass with PNDS 0149 and individual marketplace indicator 1. The [issuer guide](https://ams-gateway.uhcprovider.com/content/dam/provider/docs/public/health-plans/exchanges/guides/NY-Exchange-2027-QRG.pdf#page=1) confirms Compass for 2027. The [December TOC](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-New-York-Inc_index.json) is labelled January 1, 2027. Its local role for product 54235NY001 names the December 1 inpatient disclosure. The amounts remain product-level inferences.

The [historical NY data](https://health.data.ny.gov/download/skw4-cisw/application%2Fzip) are the team's retained Quarter 2 2026 PNDS ancillary records. They corroborate the billing NPI, county and ZIP. The [public NY lookup](https://pndslookup.health.ny.gov/) displays no NPI or plan year. Its December 17 refresh shows December 7 hospital inpatient participation in the UnitedHealthcare of New York Inc. individual marketplace QHP at the exact CMS addresses. These are separate observations.

| Hospital | County | Group | December prices | Identity |
| --- | --- | ---: | ---: | --- |
| St. Joseph Hospital | Nassau | 6 | 16 | NPPES alternate name plus exact public facility |
| St. Francis Hospital & Heart Center | Nassau | 260 | 16 | NPPES legal name |
| Huntington Hospital | Suffolk | 821 | 167 | NPPES legal name |

For replay, choose facility search, enter the county and hospital name, and expand the matching location. Check the Services link on the individual marketplace QHP under the specific issuer. The same site may be indexed multiple ways. Two Huntington results showed identical issuer, location, product and submission date. The checker keeps one. The reproducible UI capture runs as `node scripts/discovery_uhcny.cjs build/discovery-uhcny` after creating the ignored directory and installing the project's Playwright dependency. It skips existing captures. Store the index and issuer guide there as `index.json` and `qrg.pdf`. New capture hashes require review.

Run `python -B -m scripts.discovery_uhcny --out build/discovery-uhcny/another-review`. Input hashes in the manifest cover the raw file, directory, local geography, normalized rows, source review, exhibits and UI observations. Review records by plan, county, NPI and code. All 199 accepted direct observations are institutional FFS admissions, negotiated, unmodified and unconditional, with one unambiguous billing group. The audit omits 16 per diems, one value above $250,000 and five child-only plans. Groups 6 and 260 have exactly the same schedule across 16 codes at three price points. Their separate location records represent a single price schedule for comparison.

Eleven adult plan identifiers yield 22 plan and county opportunities. The 2,189 site-specific records reduce to 2,013 distinct plan, county and code combinations, 44 in the service basket. No approved 2027 prices or additional plans are assigned.
