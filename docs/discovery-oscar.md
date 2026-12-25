# Oscar office evidence in Ohio and Tennessee

Reviewed December 25, 2026. Match the [December medical index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json) to the 2027 CMS network URLs by numeric tag. OHN001 uses [020](https://www.hioscar.com/search/?networkId=020&year=2027) and product 29341OH010. Its disclosure says Columbus while CMS calls the network Buckeye. TNN001 uses [033](https://www.hioscar.com/search/?networkId=033&year=2027) and 23552TN002. Both medical files list only product-level IDs. The [Ohio forms](https://www.hioscar.com/forms/2027/oh) and [Tennessee forms](https://www.hioscar.com/forms/2027/tn) include all 39 CMS variant 01 summary links. All 20 Ohio and 19 Tennessee base plans match exact IDs and titles on the [issuer roster](https://d3ul0st9g52g6o.cloudfront.net/ffm/plans.json). Their base service areas contain 64 and 62 whole counties respectively. Only the three Classic Standard plans in each state have a single tier. Keep all other products held even if the directory uses PREFERRED.

The [Ohio](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/negotiated_rates/20261201/oscar/20261201-oscar-020-in-network.json) and [Tennessee](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/negotiated_rates/20261201/oscar/20261201-oscar-033-in-network.json) schedules contain numeric HCPCS professional FFS terms including POS 11 among multiple places. The selected records have setting both. Exclude bundled, modified, conditional, custom-only and January 1, 2027 or earlier expirations. Require a named EIN and exactly one eligible amount, terms and biller per NPI and code, plus agreement per biller and code. Billing keys are file-local opaque ordinals. Never combine IDs across files. Preserve all POS entries. Expiration in year 9999 is a sentinel. No 2027 service date is established.

The [issuer directory index](https://d3ul0st9g52g6o.cloudfront.net/ffm/cms-data-index.json) points to [OH file 21](https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_21.json) and [TN file 28](https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_28.json). Search only previously unpriced counties. Where the registry has no county, Census ZIP intersections identify possible locations. No county is assigned from an intersection. Among 320 Ohio and 735 Tennessee preliminary NPIs, 239 and 538 have explicit individual preferred roster entries in the same state and ZIP for every local plan on December 19. Preserve acceptance restrictions at every step.

Joining the resulting 918 directory address records to the targeted CMS Doctors and Clinicians subset by NPI, city, ZIP, street alias and suite, rejecting suppressed suites, and checking the disclosed billing name yields 219 candidate links. Of those, 178 match a conservative primary care role and both directory specialties across eight Ohio and 59 Tennessee NPIs. This includes 22 Ohio and 150 Tennessee links marked accepting. The remaining six Tennessee links have restrictions. These are dated review leads with no new integrated price or eligibility claim.

## Offline replay

Use private sources only. Coordinate the two large directory reads before replay. The discovery scripts require the frozen parity inputs, provider registry and inventory, the retained gridded source materials in build/discovery-oscar, and the separate targeted CMS address projection in build/discovery-census/oscar_dac.json. A changed inventory can invalidate the target hashes. Preserve originals and verify the new snapshot before a fresh run. Run the following modules in sequence with Python 3.14 and one CPU.

1. `scripts.discovery_oscar` creates terms.json, the restricted target rosters and the evidence CSVs.
2. `scripts.discovery_oscar_roster` streams the pinned files serially into preferred.json.
3. `scripts.discovery_oscar_dac` writes dac.json with candidate links. Match site and term by NPI and ZIP, resolve county independently, and filter primary_confirmed, accepting, and single_tier_plans. Neither a directory listing nor a prior schedule proves a current reimbursable service.

Only the Python modules, documentation and synthetic tests belong in Git.

## Union County follow-up

The retained 2025 Census street and face review with
`scripts.discovery_tiger.run({"43344"})` resolved the additional location
to 39159. Delaware and Marion were checked alongside Union. The unique
street range and parity agree with a land face in both county vintages.
Both address sources have blank, consistent suites. This does not prove
an individual office unit, independent billing or patient age scope.

Run `python -m scripts.discovery_oscar_peers` against the retained typed
OH020 and OH007 subsets. For the two accepting targets in the additional
Union location, the Columbus extract has only one EIN across all 28
target provider groups. The alternate Cleveland product has neither
target nor its EIN. Within the Columbus extract, compare every same-EIN
peer for these codes before selecting the POS. Each code has two different
prices under a single rate group, with disjoint POS lists. Only one row
per person covers 11. The peer counts excluding the two targets are 137
for each of 99203 and 99213 and 108 for 99395. All six original office
terms reproduce with no competing amount. The first two codes expire
January 1, 2028 and 99395 uses the year 9999 sentinel. Preserve patient
status and the age restriction on 99395.

No new rate or listing was integrated. This check covers the retained
typed evidence only. The 020 product association is still inferred.
No widening to tiered plans or other networks is supported.

## Tennessee peer check

Run `python -m scripts.discovery_oscar_tn_peers` against the retained
TN033 tables and private Oscar address and street projections. The sole
Oscar medical route for 23552TN002 is Individual Tennessee. The retained
three single-tier IDs end in 0050, 0052 and 0053. Of the two counties
reviewed, all 66 accepting primary links match the office terms exactly.
Each person maps to one EIN in the typed extract and each biller has
one name. The other price for each code has a disjoint POS list.
There is no 2027 contract verification.

- Wilson has 33 links across two locations of a single billing entity.
  The peer checks found 171 additional clinicians under that entity for
  each of 99203 and 99213, and 116 for 99395. A second biller with
  18 links has a different price on each code. Its [operating identity
  remains unresolved](discovery-centene-oh-tn.md). Count neither the two
  sites nor the peer population as independent billers.
- Maury has six links requiring further confirmation of the practice
  setting and clinical scope under the billing organization. Nine more
  belong to the rural health exclusion. Neither group is ready for pricing.

The scope and expiration caveats from Ohio apply. The file contains no
individual identifiers or prices in its output.
