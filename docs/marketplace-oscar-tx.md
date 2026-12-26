# Oscar exchange participation and professional prices

The [December 1, 2026 issuer index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
lists ten-character HIOS products. The [issuer plan feed](https://d3ul0st9g52g6o.cloudfront.net/ffm/plans.json)
and issuer directories list specific plans. Retain product-level confidence
and private storage throughout. This review verifies additional evidence for
existing prices. It does not add direct plan-to-price links or establish
member cost, appointment availability or a service at a specific address.

| State | Plans with evidence | Matched / screened plan-counties | Distinct plan–county–codes | 3+ practices in one role | Offerings with 99213 |
|---|---:|---:|---:|---:|---:|
| AZ | 21 | 84 / 84 | 3,738 | 2,331 | 63 |
| FL | 34 | 608 / 608 | 28,992 | 15,874 | 594 |
| IA | 19 | 348 / 877 | 2,565 | 212 | 98 |
| MO | 14 | 168 / 350 | 2,604 | 994 | 56 |
| NC | 28 | 296 / 369 | 8,094 | 1,926 | 285 |
| NE | 6 | 126 / 558 | 2,112 | 414 | 114 |
| OH | 40 | 600 / 1,560 | 11,200 | 3,760 | 380 |
| TN | 19 | 608 / 1,178 | 14,858 | 6,403 | 551 |
| TX | 126 | 504 / 882 | 24,864 | 14,406 | 420 |
| Total | 307 | 3,342 / 6,466 | 99,027 | 46,320 | 2,561 |

The 13 retained schedules yielded 1,867,646 basket terms in 39.95 seconds
of reader time. The professional audit replayed 828,661 witnesses,
including 224,309 with universal CSTM-00. Require a single negotiated
fee-for-service price for universal terms. For paired schedules with
disjoint POS lists, require both rows valid and exactly one applicable
to the clinical role. Require unmodified professional charges, setting
both, expiration no earlier than January 1, 2027, the same amount and
network in the candidate, matching billing EIN, clinician NPI, registry
role, city, ZIP and county, and individual preferred participation under
the exact 2027 plan ID. Require exact marketing names. All 65,469
institutional outpatient terms expire on December 31, 2026. Hold all of
them separately. These counts reflect only the screened basket.

## Holds and interpretation

* The additional 3,124 screened offerings lacked a qualifying local
  witness. This does not establish nonparticipation. Seven states outside
  Texas and Florida used the original provider subset only. The identity
  reconstruction verifies every baseline provider against the earlier
  release and its continued presence under the same county, provider ID,
  name and city in the broader candidate.
* For Florida and Ohio retain the candidate's different network labels
  only where the product has a single medical route. Require the matching
  named schedule for products with multiple routes. Hold Florida Standard
  under 21525FL001 and Nebraska Narrow under 57424NE001. Their 13,545
  and 840 combinations are segregated. Separately exclude 21525FL0010045
  because it appeared in the Broad directory shard despite its Standard
  catalog label. Exclude 13877AZ0070086 due to marketing name variation.
* Georgia's mixed product, unavailable issuer plan names and unverified
  provider scope preclude promotion. Pennsylvania also lacks verified
  scope. Preserve original candidate and production datasets unchanged.

## Local reproduction

Use the project prebuilt typed reader and verified data mount. Point
TX_ID and FL_ID to the reconstructed baseline maps, and TX_STAGE and
FL_STAGE to the respective private billing candidate state folders.
Use each resulting top-level folder separately in the checker, passing
the corresponding identity path for Texas or Florida. Never include
the hold subfolder in aggregate reports.

```sh
export PYTHONPATH=src
python -m scripts.marketplace_oscar_tx_rates
python -m scripts.marketplace_oscar_tx "$TX_ID" "$TX_STAGE"
python -m scripts.marketplace_oscar_tx_expand FL "$FL_ID" "$FL_STAGE"
for state in TN IA OH MO NC AZ NE
do
    python -m scripts.marketplace_oscar_tx_expand "$state"
done
python -m scripts.marketplace_oscar_tx_check "$TX_REPORT" "$TX_ID"
python -m scripts.marketplace_oscar_tx_check "$TN_REPORT"
python -m scripts.marketplace_oscar_tx_hospitals "$CROSSWALK" "$SCORE" "$TX_REPORT" "$TN_REPORT"
```

The hospital command accepts multiple top-level Oscar reports after
the crosswalk and score paths. Include all nine for the reported total.
Use the evidence hashes for independent verification. Deduplicate
units by plan ID, county and code when combining clinical roles.

## Virginia preliminary product review

The [December Oscar index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
contains one medical schedule for 25922VA001. The [issuer directory](https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_33.json)
provides exact preferred 2027 plan IDs. The [October CMS synthesis](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
supports the preliminary service area. Keep the VAN001 assignment
inferred. The medical disclosure alone establishes no individual plan
title, address-level service or future guaranteed payment.

Across 481 full-county offerings, 182 have corroborated product evidence
for 1,729 distinct plan–county–codes and 3,809 screened practice price
links. The 100 matching NPIs support 48 continuing offerings, eight in
added counties and 126 for new designs. Of the 299 remaining, 260 lack
a corresponding county in the retained compact practice prices. For
the other 39, the issuer directory and registry had no matching ZIP5
for an otherwise eligible NPI. No county interpolation was used.

Run `python -m scripts.marketplace_oscar_tx_virginia` in the same local
environment. Append its private evidence folder with
`python -m scripts.marketplace_regional_product --append "$PRIOR" "$INVENTORY" "$VA"`.
The base includes the 26 regional Ambetter groups. Retain setting
both, POS, negotiated basis, expiration and scope for each witness.
The VA reader pins the route review, archived disclosure and roster.

### Additional first-service holds

The New Jersey schedule has matching local clinicians only in Bergen
County, already priced. The Oklahoma disclosure covers product 001
while the retained roster requires 002. No South Carolina schedule was
in the December index. Two Georgia medical files do not establish
a separate Premier Access price. A singular product identifier is
insufficient to assign multiple schedules across networks.

## Illinois product review

Retain the Illinois area and issuer grid checks used for county
admission. The [medical index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
routes 11574IL001 Choice only to 056 and 11574IL002 Select only to
042. Both schedules are dated December 1, 2026. Check exact plan
membership across the issuer's [first](https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_10.json)
and [second](https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_11.json)
Illinois shards. December 19 individual preferred records produced
2,422 Choice witnesses and 920 Select witnesses. Retain these as
preliminary product links, with both settings and original POS and
expiration. All 42 Choice offerings have support for a total of 581
distinct services. The eight Select offerings have 152.

```sh
python -m scripts.marketplace_oscar_tx_illinois
python -m scripts.marketplace_regional_product --append "$AFTER_SITES" "$INVENTORY" "$IL_CELTIC" "$IL_CHOICE" "$IL_SELECT"
```
