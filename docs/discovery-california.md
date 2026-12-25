# California individual plan review, December 25, 2026

The private report preserves [Covered California](https://hbex.coveredca.com/data-research/)
ZIP footprints by current retained plan ID. It checks the
[2026 CMS exchange file](https://www.cms.gov/files/zip/californiasbpuf2026.zip)
and the [preliminary CMS Plan Finder](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
against the local 2027 listings. No amounts are certified or published.

## Blue Shield Trio 70285

Product 775, Bronze, has no direct rate file in the retained December review.
CMS shows the same 2027 CAN011 HMO network and service area as three continuing
products. For 17 of 18 Bronze IDs the retained county and ZIP sets match all
three peers, 804 Gold, 805 Platinum and 806 Silver. Hold Nevada County 06057.
The state-derived listing says 70285CA7750021 and CMS says 70285CA7750001.
These are competing identifiers for one opportunity.

Compare each historical panel's unmodified CPT and HCPCS basket entries with
one positive amount and a single matching source digest. Require the same
county, provider ID, role, basis, code and cents on all three panels. Each
panel had 501,534 rows screened. The 28 Bronze plan-county pairs in 27
counties have 1,828 listing ZIP mentions and 6,061 peer matches by
plan, county and code. Of those 5,549 include a negotiated match and 4,222
have at least three provider IDs in one negotiated service role. The two
Los Angeles footprints are separate listing scopes. The retained providers
have county and city only, so this comparison cannot assign local ZIPs
to clinicians. These peer observations need direct Bronze schedule evidence.
The [Trio overview](https://www.blueshieldca.com/en/home/shop-plans/trio-hmo-network)
is supplementary. It does not certify identical prices.

## Sharp 92499

The [developer page](https://www.sharphealthplan.com/api-access-for-developers)
links a [December index](https://www.sharphealthplan.com/docs/default-source/price-transparency/2026-12-tableofcontents.zip)
and a separate [fee-for-service archive](https://docs.sharphealthplan.com/shp-documents/doc/2026-12-IN_NETWORK_FFS.zip).
The December 6 index contains 27 links with product 92499CA002, all under
capitation. We obtained the FFS central directory directly, using the public
server's supported range of bytes 56909999 through 57037998 of 57037999,
and inspected the first two individual Platinum Premier parts via bytes
85 through 242927. The two samples met ZIP size and CRC checks and include
27,580 prices, all expiring December 6, 2026.

The directory has 17 groups of 25 parts. Eleven individual plan families
share identical ordered CRC and length signatures, excluding the default
group. This is an opportunity for inexpensive future screening. A signature
does not establish exact byte equality or validate plan eligibility.
The unsampled 423 parts are unverified. The preliminary CMS entries for this
issuer cover off-exchange designs. Retain Covered California for marketplace
scope. Keep Performance and Premier separate.

## Western Health Advantage 93689 and IEHP 51396

The [WHA page](https://www.westernhealth.com/mywha/price-transparency/) still
links the November index. The product-level labels match nine of ten
base designs. Silver 70 under product 016 has only variant evidence.
All 7,507 items in the original disclosure use capitation, including 96,290
institutional and 53,929 professional records called negotiated in the
price field. Exclude all 150,219 from service-price inference.

The [IEHP index](https://b2.iehp.org/cost-estimate-mrf/in-network/Index.json)
was byte-identical to the previous copy. The 32 reporting plans use group
EINs and link a November 7, 2024 schedule. The CMS reference for IEHP has
2026 dates. The [carrier disclosure page](https://www.iehp.org/en/legal-and-privacy/transparency-in-coverage)
provided no replacement medical file in the inspected HTML.

## Offline verification

Use Python 3.14, ijson and DuckDB. The ignored build/discovery-ca directory
holds the HTML and small public resources under their source keys,
central.bin and first-two.bin. The script validates the December 23
baseline manifest and individual price source digests from the December 19
inventory. It reuses existing large-file checksum attestations. Reading
the projected state prices requires prior resource coordination.

```sh
python -B -m unittest tests.test_discovery_california
python -B -m scripts.discovery_california > build/discovery-ca/audit.json
```

Use `plans[plan_id].counties[county]` for ZIPs and
`trio.held` keyed on (plan_id, county). The `trio.same_code` table contains
county-only summaries before restriction to eligible Bronze footprints.
The `sharp.parts` map has the archive offsets by family and part number.
Public retrievals were December 25. All three panels' source links and
hashes are in `trio.peers`. All results remain outside the release.
