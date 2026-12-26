# Highmark Benefits Group 79962, northeastern Pennsylvania

On December 25, 2026, extended the [original PA audit](discovery-highmark.md)
only for zone U, PAN007, PAS008. The [2027 catalog](https://www.highmark.com/content/dam/digital-marketing/en/highmark/highmarkdotcom/plans/individuals-and-families/2027-pdfs/nepa-2027-aca-product-brochure.pdf)
shows both Enhanced and Standard in-network benefit levels on page 23
and the 13 counties on page 24. The printed directory link failed TLS
hostname verification. The [027](https://shop.highmark.com/content/sbcs/2027/NEPA/Individual/I_79962PA0270005-00_20270101_SBC.pdf),
[028](https://shop.highmark.com/content/sbcs/2027/NEPA/Individual/I_79962PA0280001-00_20270101_SBC.pdf) and [032](https://shop.highmark.com/content/sbcs/2027/NEPA/Individual/I_79962PA0320001-00_20270101_SBC.pdf)
summaries independently name both levels for representative base IDs.
These are variant 00 and do not prove variant 01 cost sharing.

The December Highmark index links both 637 FPLIC PPO and 8016 ACA Select
to the same four HIOS products. This check uses one copy of each published
part, the local 363 archive. The 637 file has 17,664 professional terms.
The 8016 files have 46,936 professional terms plus 33,363 institutional
terms, excluded here. All amounts are derived with January 1, 2027 expiry.
Keep only single-price professional outpatient FFS entries with no modifier,
only POS 11, a typed EIN, amount agreement by organization and code, and a
clinician NPI whose registry taxonomy supports the role and county.
Do not join provider group IDs across files.

For 15 target codes the 637 file yielded 18 county, code and role leads
in eight counties. Only code 99395 in Lackawanna had three billing IDs.
The 8016 files yielded three such leads across three counties in the
region. Both have providers elsewhere. This regional association does
not distinguish the benefit tiers, prove the filed FPLIC Custom PPO
network or establish a current 2027 rate. All 208 offerings remain held.

Keep the catalog and three SBCs in the isolated folder as `nepa.pdf`,
`027.pdf`, `028.pdf` and `032.pdf`. Use the pinned original report.

```bash
python -m scripts.discovery_nepa /mnt/benefitpredict build/discovery-nepa build/discovery-highmark/audit.json > build/discovery-nepa/review.json
```
