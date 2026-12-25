# Vermont individual EPO hospital review

December 25, 2026. The [Blue Cross VT index](https://www.bluecrossvt.org/documents/toc-json) dated November 1 routes four individual HIOS products to the [local 0020 file](https://mrfhosting.bcbsvt.nasco.com/2026-11-01_BCBSVT_0020_PPO_QHP_EPO_in-network-rates.json.gz). The retained index and rate file were acquired December 16 UTC. The file header is dated December 1 and names VT Managed Network - Exchange EPO on the groups reviewed. The retained renewals report links 13 exchange designs by issuer 13627, product, prior HIOS -01 identity, EPO network VTN001 and statewide VTS001 area across 14 counties. The file does not identify each 2027 plan. Exclude all 285 host routes from this test.

## Billing and scope

The review reads only the retained local disclosure. Each selected group has one named business EIN and one organization NPI. Across every group sharing the EIN or NPI, reject codes with multiple institutional rows, including competing ratios, settings or modifiers. Retain unmodified negotiated institutional fee-for-service CPT or HCPCS outpatient POS 22 with no additional conditions and an amount from $1 through $250,000 in whole cents. The 9999-12-31 expiry is a sentinel. No clinician component, direct price or complete episode follows from this evidence.

| Hospital and CMS ID | Group | NPI | County | Unique codes | Basket |
| --- | --- | --- | --- | ---: | ---: |
| Copley Hospital 471305 | 41519543 | 1568414365 | 50015 | 455 | 144 |
| Northwestern Medical Center 470024 | 41552058 | 1386689875 | 50011 | 5 | 3 |

Both hospitals have codes 45378, 45380 and 45385. There are 457 distinct codes, including 144 basket codes, across these two hospitals. The two local counties represent at most 26 plan-county opportunities. Current verified additions are zero. The file also preserves 618 ACTD rows under 41549714 for separate research. ACTD has clinic taxonomy, lacks a CMS hospital address match and requires POS review. Exclude ACTD from hospital counts. Central Vermont 41533523 has 1,090 competing EIN matches in 41532841 and Brattleboro 41556183 has one conflicting NPI match in 41545528. Hold both. Derived admissions, percentages, per diems and multi-NPI groups cannot supply this evidence.

## Independent evidence

* The [Copley declaration](https://www.copleyvt.org/cms-hpt.txt) names a file with the same EIN. Its June 5 header identifies the NPI among four at 528 Washington Highway, Morrisville VT 05661. No matching managed EPO label appears. The [hospital billing page](https://www.copleyvt.org/for-patients-and-visitors/billing-and-insurance/) confirms general Blue Cross participation and cautions that specific plans vary.
* The [Vermont Green Mountain Care Board copy of Northwestern's 2022 Form 990](https://gmcboard.vermont.gov/sites/gmcb/files/documents/PUBLIC_Northwestern_Medical_Center_2022_Form_990.pdf) identifies the hospital, address and EIN in boxes C and D. It matches 133 Fairfield St, St Albans VT 05478 and the rate group EIN. This is a manual web check with a digest fixture. A local PDF request returned HTTP 403.
* The [issuer prefix listing](https://www.bluecrossvt.org/documents/prefix-listing) distinguishes individual EPO ZII and small-group ZIG. The [issuer explains public lookup](https://www.bluecrossvt.org/health-community/blog/listing/explore-our-enhanced-find-doctor-tool). Its public Sapphire directory returned HTTP 403 before any search. The indexed local sources did not yield a direct 2027 directory. No individual-specific participation claim can be made independently of the network disclosure.

## Private replay

Verify the required data volume first. Use a new output directory and the retained pinned inputs. Keep generated data private. The public input directory requires only copley.bin, copley.txt, copley.html and prefixes.pdf. Do not copy HTTP headers or cookies.

```sh
export OPENBLAS_NUM_THREADS=1
python -B -m scripts.discovery_vt_0020 build/discovery-vt-fresh
python -B -m scripts.discovery_vt_sites build/discovery-vt-sites build/discovery-vt-fresh
python -B -m unittest tests.test_discovery_vt_0020
```

The terms key is (group_id, npi, kind, code). Preserve leading zeros. Item, rate and price indices are zero-based within in_network, negotiated_rates and negotiated_prices. Manifest SHA-256 is fb5c99924b1603dffa32485c9c4e7d86ead3f22d4b44b70e0d74ffb13ed337ad. Terms SHA-256 is 800dc2ec3cc69bbb12b4d7b74bbf393b73e9fdaea386bd603c5979ca2e4c92f7.
