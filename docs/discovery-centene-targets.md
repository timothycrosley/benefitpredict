# Targeted Georgia and Kentucky Ambetter office review

Checked December 25, 2026. The discovery evidence is private. It identifies potential professional rates at preferred office addresses. It does not establish payment, county or a new integrated service.

## Product scope

Match the [December 3 disclosure index](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json) to the exact ten-character product, issuer title and unique individual-market route. Match the issuer's [plan roster](https://api.centene.com/ambetter/reference/plans.json) and December 11 [directory](https://api.centene.com/ambetter/reference/cms-data-index.json) to explicit 2027 individual PREFERRED plan IDs at each address. Keep membership separate from the medical network labels below. Each GA plan set must include every selected ID for that network. The directory alone cannot distinguish schedules.

| Panel | Medical label | 2027 network and area | Prior IDs | New IDs | Target counties |
| --- | --- | --- | ---: | ---: | --- |
| Premier | Exchange GA | GAN001 GAS001 | 22 | 4 | 13217, 13247, 13095, 13115, 13047 |
| Plus SELECT | Exchange Select Plus | GAN003 GAS003 | 2 | 1 | 13217, 13247 |
| Kentucky Premier | Exchange KY | KYN001 KYS001 | 16 | 6 | 21019, 21235, 21021, 21035, 21073 |

The [Georgia Access plans](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/PLAN-PUF_20261106095934_2027.csv) and [service areas](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/SA-PUF_20261001161627_2027.csv) confirm variant 01, Both, HMO, calendar year 2027, a single network tier and full target counties. Preserve the [Georgia title reconciliation](discovery-ga.md). Exclude conflicting 70893GA0030076. Plus has a partial Fulton area outside this review. Preserve new Premier IDs 70893GA0010044, 70893GA0010045, 70893GA0030042 and 70893GA0030044 and new Plus ID 70893GA0070017 separately.

The [Kentucky exchange](https://khbe.ky.gov/Plans/Pages/New_Plan_Year_Health_Insurance_Companies.aspx) corroborates the [issuer footprint](https://www.ambetterhealth.com/en/ky/2027-brochures/). Individual assignments come from the [preliminary 2027 snapshot](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) and retain that limitation. All 22 IDs are Both, HMO and full calendar 2027. Each [base summary](https://api.centene.com/SBC/2027/72001KY0020002-01.pdf) uses one in-network provider column alongside an out-of-network column in the reviewed opening chart. Exact URLs, variant IDs and digests for all 22 are in sbc.json. Kentucky lacks a structured current tier flag in this evidence. The six new IDs have suffixes 0014 through 0016 in each of 72001KY002 and 72001KY003.

Require exact 2026 variant 01, product, network, plan type, area, county and ZIP scope from the retained state CMS archives for each prior anchor. All 40 continuing IDs were Both and single-tier in 2026. The medical files are dated December 2, 2026. Product-level evidence remains inferred for all 51 plans. Prior continuity is a separate signal.

## Billing and geography

The [Georgia](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-02_centene-management-company-llc_ambetter-ga_in-network.json) and [Kentucky](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-02_centene-management-company-llc_ambetter-ky_in-network.json) sources use the pinned typed extracts. Preserve GA group label lists and Kentucky's loader restriction to Exchange KY. Require a named EIN, one provider group and one rate group per code and clinician and per code and biller across that label. Block even identical prices on different schedules and overlapping multi-POS or unspecified POS terms. Require a single rate in the group, professional outpatient negotiated FFS, unmodified CPT, exact POS 11, cent precision, at least $0.20 and a literal 12/31/9999 expiration sentinel. No service start date is inferred. Check raw conditional fields and clinical circumstances before use.

The independent CMS projection must match on individual NPI, state, city, ZIP, conservative street alias, suite and normalized billing name, with no suppressed suite, conflicting PAC or address identity. A single taxonomy code must match the service role and CMS specialty. CMS corroborates names and locations only. Keep acceptance restrictions and overlapping panels separate.

| Panel | Registry city and ZIP links | Accepting | Secondary links | Accepting secondary |
| --- | ---: | ---: | ---: | ---: |
| Premier | 183 | 183 | 53 | 51 |
| Plus SELECT | 71 | 71 | 8 | 8 |
| Kentucky Premier | 81 | 57 | 28 | 16 |

ZIP intersections are search hints. Every candidate retains the complete ZCTA county set. Prioritize Conyers 30013 and 30012, Corbin 40701 and Rome 30165 for independent street-range checks. Neither city nor ZIP establishes a county. Maintain separate review for clinical age, specialty and facility applicability.

## Offline replay

Coordinate all larger reads first. Keep source files unchanged and use exclusive outputs in ignored build/discovery-centene-ga-ky. Run each module with Python 3.14 from the discovery checkout. Coordinate one shared CMS projection for the target CSV. No duplicate national read is required.

1. `scripts.discovery_centene_targets --project` records panel scopes, directory and registry matches in addresses.json.gz.
2. `scripts.discovery_centene_targets` builds terms.json.gz and 1,401 deduplicated NPI, state and ZIP triples in targets.csv.
3. `scripts.discovery_centene_targets_dac` reads the pinned shared build/discovery-census/ga-ky.json.gz subset. It writes dac.json.gz with primary and secondary arrays. Primary refers to registry city and ZIP agreement. The role field identifies primary care separately.
4. `scripts.discovery_centene_targets_scope --summaries` verifies the opening three pages of each retained Kentucky summary. `scripts.discovery_centene_targets_scope` writes scope.json with prior anchors, county statuses and exclusions.
5. `python -m unittest tests.test_discovery_centene_targets tests.test_discovery_centene_office` exercises synthetic cases.

Use panel, site_index, term_index, source digest, provider and rate group IDs and the DAC source row for independent review. Billing keys are private projection ordinals. Never carry them to another file. Keep raw, derived, clinician and billing data out of Git.
