# Blue Cross NC individual products, issuer 11512

Reviewed December 25, 2026 against the
[2027 CMS plan attributes](https://download.cms.gov/marketplace-puf/2027/plan-attributes-puf.zip),
[networks](https://download.cms.gov/marketplace-puf/2027/network-puf.zip) and
[service areas](https://download.cms.gov/marketplace-puf/2027/service-area-puf.zip),
all with November 10 import dates. Filter to individual medical, variant
01. All 1,018 plan and county keys in scope match the retained catalog.
Every county here is covered in full. **No additional prices verified.**

| Network | Plan count | County listings | November disclosure status |
| --- | ---: | ---: | --- |
| NCN016 Blue Care | 41 new | 612 | HIOS ID absent |
| NCN016 Blue Care | 9 continuing | 288 | ID present with empty in-network file list |
| NCN015 Blue Local Atrium | 2 new | 4 | HIOS ID absent |
| NCN015 Blue Local Atrium | 36 continuing | 114 | File linked but empty |

The first three rows are the 52-plan backlog. Keep the fourth separate.
The [published page](https://www.bcbsnc.com/policies-best-practices/machine-readable-files)
still points to the [November 24 non-ASO index](https://mrfmftprod.bcbsnc.com/prod/etl/outbound/table-of-contents/non-aso/2026-11-24_blue-cross-and-blue-shield-of-north-carolina_index.json).
It has 16 Blue Care HIOS IDs with empty file arrays, only nine of which
occur in the current marketplace catalog. A December 24 dated URL probe
returned 403. The [Atrium gzip](https://mrfmftprod.bcbsnc.com/prod/etl/outbound/in-network-rates/2026-11-17_Blue-Local-Atrium-Group_B00000000012_in-network-rates.json.gz)
returned HTTP 200 with 98 compressed bytes, zero decompressed bytes,
matching the previous result. No rates can be inferred from those responses.

[Blue Care](https://www.bcbsnc.com/shop-plans/health/blue-care-plan) is an
HMO with HealthNav selector 6 in CMS. [Blue Local Atrium](https://www.bcbsnc.com/shop-plans/health/blue-local-atrium-plan)
uses selector 9 and the EPO network. All 17 Atrium counties match the
issuer's current county list. The two missing HIOS IDs are 11512NC0410101
for Wilkes and 11512NC0410130 for Cleveland, Gaston and Lincoln.
Blue Care spans 90 counties in five service areas. A broad geographic
footprint cannot establish the same negotiated rates as Blue Advantage.

The Blue Care directory returned 403 and the linked brochure returned
406. The retained machine-readable directory and several SBC URLs
returned HTML instead of the expected documents. Treat CMS directory
and SBC links as metadata only. No access workarounds were used.

## Offline verification

```sh
python -B -m scripts.discovery_nc /mnt/benefitpredict build/discovery-nc \
    > build/discovery-nc/review.json
python -B -m unittest tests.test_discovery_nc
```

The report is keyed by HIOS ID, with service area, county FIPS, directory
URL, network, SBC and hold status. The optional `--new-index PATH` flag
checks a future local monthly index by individual HIOS ID and returns
changed candidate links only. Validate the actual file even if its URL
is unchanged. A repaired Atrium file could retain its original location.
