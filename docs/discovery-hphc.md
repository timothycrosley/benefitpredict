# Maine marketplace document links for 2027

Checked December 25, 2026. The [Harvard Pilgrim broker page](https://www.harvardpilgrim.org/broker/individual-market-resources)
links both the [on-marketplace grid](https://www.harvardpilgrim.org/public/docs/2027-product-grid-me-ind-on)
and [off-marketplace grid](https://www.harvardpilgrim.org/public/docs/2027-product-grid-me-ind-off).
The on-marketplace grid places a complete HIOS variant ID beside each medical
and pharmacy identifier pair. Match **both** identifiers to a row in the
[issuer's SBC catalog](https://www.harvardpilgrim.org/enroll/2027-me-individual-sob-sbc)
under the applicable on-exchange heading. Then check the exact document URL,
title and variant in `site/us/standards/ME2027.json`, and confirm each base ID
against the existing Maine filing review.

This upgrades 12 base plans from title-only associations and binds 15 silver
cost-sharing variants to the same five silver plans. No documents are added to
the tracked standards. The new records supply the exact HIOS associations.
Use the base ID for counting and the 17-character variant ID for cost sharing.
Use the medical and pharmacy IDs solely as document keys.

Hold 96667ME0310178 and 96667ME0310179. The two 7200 designs appear by title
only in the off-exchange section with dental. The 2027 on-exchange grid omits
those IDs. The [renewal grid](https://www.harvardpilgrim.org/documents/broker/2027-ind-mapping-grid-me)
also uses MD0000201926 for a different deductible on page 1. It cannot resolve
these cases. Keep them separate pending confirmation.

The [CMS preliminary Plan Finder archive](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
contains 2026 records for issuer 96667. Do not transfer their statewide
service area to 2027. The [issuer filing notice](https://www.harvardpilgrim.org/public/news/maine-individual-market-rate-filing)
only gives a proposed change. The latest [exchange notice](https://www.coverme.gov/cho)
also supersedes pre-withdrawal price comparisons. No current county, ZIP or
premium evidence is included. The twelve designs could cover at most 192
county listings if every plan were offered statewide.

The script verifies the three issuer documents and the two retained local
inputs by hash. Run offline from this checkout with the pinned documents
named `on.pdf`, `off.pdf` and `catalog.html` in the ignored input directory.
Use a fresh output path.

```sh
python3 -B -m scripts.discovery_hphc build/discovery-hphc \
  /mnt/benefitpredict/staging/national-coverage/me-review-oh68u2ed/filings.json \
  build/discovery-hphc/crosswalk-review.json
python3 -B -m unittest discover -s tests -p test_discovery_hphc.py
```
