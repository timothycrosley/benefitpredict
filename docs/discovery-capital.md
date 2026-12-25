# Pennsylvania Capital Advantage Assurance Company, 2027

Reviewed on December 25, 2026. The [approved filing CABC-134923249, page 50](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/caac-rate-change-decision-indv-mkt.pdf#page=50)
and [issuer's 2027 comparison data](https://www.capbluecross.com/wps/wcm/connect/prod_nws.capblue.com29556/cap-technical/cap-script-applications/ia%20compare%20tool?SRV=cmpnt&__SPNS__=ns_Z7_MAI21141LGVF00Q73I65DO24O0_&cmpntname=json%2F2027%2FplansDetails.json&source=content) agree on seven exclusions from the initial 207 exchange offerings. County premium tables alone overstate service areas in Lancaster (42071). Remove that county only from 45127PA0020008, 45127PA0020013, 45127PA0020020, 45127PA0020026, 45127PA0020028, 45127PA0020031 and 45127PA0020046. The remaining 25 base plans have 200 supported listings.

| Product | Directory code | Plans | Eligible counties |
|---|---|---:|---|
| PPO | PPO or BCDPPOI for Gold Simple | 7 | 20, excluding Lancaster |
| Advance PPO | IPPA | 6 | Lancaster |
| Capital Advantage PPO | IPCA | 6 | Cumberland, Dauphin, Perry |
| Convenience PPO | IPPC | 6 | Adams, Franklin, Lebanon, Lehigh, Northampton, York |

The [issuer plan library](https://www.capbluecross.com/wps/portal/cap/home/shop/individual/plan-documents) and comparison data link summaries, benefit contracts, highlights and MyCare Finder searches for all 48 rows. The 12 cost-sharing reductions and 11 off-exchange plans are kept separate. The [provider manual](https://www.capbluecross.com/wps/portal/cap/provider/provider-hub/provider-manual/provider-manual) explains the two benefit levels for the last three products. Choice 1 covers selected providers. Other participating providers and applicable BlueCard care are Choice 2. The care footprint cannot be used as an eligibility map.

## Private disclosure comparison

Pennsylvania's [2027 transparency report, page 17](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/posted-reports/transparency-reports/2026-transparency-coverage-report-py2027.pdf#page=17) links to [HealthSparq](https://capitalbluecross.healthsparq.com/healthsparq/public/#/one/insurerCode=CAPBC_I&brandCode=CAPBC&productCode=MRF/machine-readable-transparency-in-coverage).
The [December 1 index](https://mrf.healthsparq.com/capbc-egress.nophi.kyruushsq.com/prd/mrf/CAPBC_I/CAPBC/2026-12-01/tableOfContents/2026-12-01_Capital-Blue_index.json.gz) names one individual EIN in both structures 0 and 5. They also carry employer coverage. All 556 and 543 provider groups respectively list the same five generic networks. Neither schedule identifies the 2027 HIOS product or provider tier.

The strict outpatient professional filter had no usable office prices. A separate sensitivity check retained only setting `both` with the single explicit place of service 11. It compared unmodified professional fee-for-service prices with a matching county, role, billing identifier and type, NPI, code, price basis, expiration, place and network labels. Each group reference must resolve inside its own file. Different amounts within the same billing, county, role, code and basis exclude that key.

Of 35,858 shared keys, 21,216 agree on cents and 14,642 conflict. Of 103 EIN-linked keys just two agree, codes 99203 and 99213 in York. The other 21,214 agreements have a billing NPI identical to the rendering NPI. Keep these separate from verified EIN relationships. No plan rates are claimed.

## Reproduction

Use the discovery checkout with the retained filing, site county files and three issuer resources in `build/discovery-capital`. Input URLs and SHA-256 pins are in the scripts and JSON reports.

```sh
python -B -m scripts.discovery_capital /home/timothycrosley/Projects/benefitpredict/build/pagoal/caac.pdf build/discovery-capital > build/discovery-capital/review.json
python -B -m unittest tests.test_discovery_capital
```

The coordinated read-only comparison used `python -B -m scripts.discovery_capital_rates --office /mnt/benefitpredict build/discovery-capital`. Its two compressed files are 46.6 MB combined and expand to roughly 804 MB. Reuse the aggregate `office.json` to avoid further bulk reads. Omitting `--office` selects the strict outpatient check. No billing identifiers appear in either aggregate.
