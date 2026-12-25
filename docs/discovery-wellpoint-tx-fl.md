# Wellpoint individual network selectors, Texas and Florida

Indexed 2027 issuer summaries compared with exact library_design SBC URLs
and variants in the immutable review-bzrm25or snapshot. No direct retrieval.
The EOC links below were printed on the summaries. The 2027 contracts
themselves were not independently verified.

## Texas

| Exchange variant | Summary | EOC link printed on page 1 |
| --- | --- | --- |
| 47501TX0030005-01 | [Gold POS 1000, 0AYL](https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialGoldPOS10000SelectDrugsIncentives/0AYL/English/DG166712801930.pdf#page=1) | [0AYL](https://eoc.wellpoint.com/eocdps/0AYLIND01012027) |
| 47501TX0040007-01 | [Gold 1500 HMO, 0GFC](https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialGold15000SelectDrugsIncentives/0GFC/English/DG166712801882.pdf#page=1) | [0GFC](https://eoc.wellpoint.com/eocdps/0GFCIND01012027) |

Both TX/IND designs point to [Find Care 3730](https://www.wellpoint.com/find-care/?alphaprefix=3730)
and indicate that the site and billing arrangement affect benefits or costs.
The inventory calls both networks Wellpoint Texas Essential and RX Choice
Tiered Network. Both appear without services in Floyd (48153), Garza
(48169), Hays (48209), Karnes (48255), Kendall (48259), Lamb (48279),
San Jacinto (48407) and Waller (48473). The common selector cannot
establish that POS and HMO rules, provider participation or payment terms
are identical. No county-specific 2027 EOC restriction was established.

## Florida

[Bronze 6000 HSA, 02E3](https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialBronze6000HSA0SelectDrugsIncentives/02E3/English/DG166712801906.pdf#page=1)
corresponds exactly to 44228FL0040005-01. Its FL/IND 2027 summary points to
[Find Care 3322](https://www.wellpoint.com/find-care/?alphaprefix=3322)
and [02E3 EOC](https://eoc.wellpoint.com/eocdps/02E3IND01012027).
Page 1 identifies some vision coverage before deductible. This does not
establish adult routine benefits, a named administrator or negotiated
medical eye-service rates.

Among 44228FL004 endings 0001 (021H), 0004 (0AMZ), 0005 (02E3),
0007 (0B3C) and 0008 (0AC1), only the [0007 summary URL](https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialBronze5500HSAAdultDentalVision0SelectDrugsIncentives/0B3C/English/DG166712801895.pdf)
names adult dental and vision. A filename alone cannot resolve a rider,
EyeMed Access participation or billing scope. No direct EyeMed association
was established by the indexed plan-specific materials.

The frozen inventory's official_benefit table returns no record for these
five Florida base IDs or their -01 variants. The library_design table
stores separate terms hashes and URLs under the same manifest
`9cdb3faa08715c6080976984d9360424d8898de4dd0490aadc0484d91e914f6b`.
A digest alone does not expose the terms. These metadata results cannot
establish that a benefit is absent or support a vision-to-medical price link.
