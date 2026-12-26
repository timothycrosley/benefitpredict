# North Dakota Preferred Blue PPO product reconciliation

Reviewed December 25, 2026. The [December HMHS index](https://mrfdata.hmhs.com/files/320/nd/inbound/local/2026-12-01_BlueCrossBlueShieldND_index.json), structure 13 counting from zero, explicitly lists ten individual HIOS rows for 37160ND241. Each title ends in `320000005202`. The same structure contains 712 employer rows. Keep those out of individual metrics. All ten local parts are independently pinned, dated November 25 by filename. All 6,643 provider groups have the single network label Preferred Blue PPO. Ignore participating schedule 000005200, both DakotaBlue tiered networks, reciprocal BlueCard files and dental. This route already appears in `scripts/national_hmhs.py`. Reconcile the candidate's missing routes before adding anything.

## Eligibility

The [issuer enrollment form, page 6](https://www.bcbsnd.com/content/dam/bcbsnd/documents/forms/Application-for-Individual-Plan-Health-Insurance-2027.pdf#page=6) and [CMS plan attributes](https://download.cms.gov/marketplace-puf/2027/plan-attributes-puf.zip), [network](https://download.cms.gov/marketplace-puf/2027/network-puf.zip) and [service area](https://download.cms.gov/marketplace-puf/2027/service-area-puf.zip) agree with all 486 existing plan and county pairs. All ten standard exchange variants use network NDN001, Preferred Blue PPO-National. BlueCare Silver and Gold use 31 complete counties in NDS004. Eight others use NDS001 statewide. Ordinary catastrophic plan eligibility restrictions still apply. The [provider directory vendor's roster](https://www.pfpdata.com/cms-data/37160-nd/37160-plans.json) calls 37160ND2410030 BlueCard PPO. The CMS 2027 row and [issuer SBC, page 1](https://www.bcbsnd.com/go/2027/SBC/ND/BlueCareBronzeHSAEligible$50PCPCopayPreferredBluePPOEx.pdf#page=1) resolve its product as BlueCare Bronze. Do not infer clinician participation from this vendor label.

## Evidence and limits

The private audit streams a single provider reference or targeted term at a time, checks the compressed hash and limits billing to typed EIN with a linked individual NPI and a matching North Dakota registry county and clinical role. Require professional fee-for-service negotiation, outpatient setting, place 11 explicitly included, exact integer cents, no extra information, and no modifier except AF for specialist codes 99204 and 99214. Record AF separately. Source dates are November 16–17, 2026. The observed qualifying terms have the publisher's open-ended expiry of 9999-12-31. They establish dated product-level opportunities. They cannot guarantee an appointment, current directory status, a particular practice location or a future billed price.

The 112,740 candidate rows lost 110,598 to conflicting cents for the same billing EIN, county, code and modifier. A further 737 conflicted by rendering NPI using the same geographic and code scope. The remaining 1,405 rows cover 364 NPIs and 268 distinct billing entities. Expansion to eligible plans produces 13,190 rows. Unmodified observations reach 184 listings across 20 counties and 1,238 listing and code combinations. Of these, 130 listings have at least two billing entities for the same code and role. AF contributes 36 more combinations within those counties. These opportunities overlap prior work and have no integration credit here.

## Reproduction

All small inputs and private outputs are under `build/discovery-nd`. The eligibility report includes the ten part URLs, content hashes, products, county lists and SBC links. The registry and monthly HMHS index are existing retained sources on the data volume.

```sh
python -B -m scripts.discovery_nd /mnt/benefitpredict build/discovery-nd
python -B -m scripts.discovery_nd_leads build/discovery-nd
python -B -m unittest tests.test_discovery_nd
```

Use `review.json`, `terms.json`, `leads.json`, `proof.json` and the private `verified.csv.gz` for validation. Join on HIOS base plan and county, then code, modifier, role, provider group scoped to the one-based part number, NPI and cents. The `billing_key` is a run-local alias. No raw EIN is retained in the subset. The file `evidence.csv.gz` includes conflicts and must stay separate. To rebuild after coordination, use a clean private output directory containing the same three small issuer inputs and the new `review.json`. Run `scripts.discovery_nd_terms` with the data mount and output directory, then write `scripts.discovery_nd_leads` output to `leads.json` and run `scripts.discovery_nd_evidence` with the same two arguments as the stream. The coordinated scan read 210,089,560 compressed bytes and decoded 4,216,304,554 bytes.
