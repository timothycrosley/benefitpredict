# Florida Health Care Plans, 2027 provider evidence

On December 25, 2026, [FHCP's compliance page](https://www.fhcp.com/for-providers/compliance/)
as indexed publicly retained the same
[in-network XML](https://www.fhcp.com/documents/files/compliance/json/FHCP_INNETWORKRATEFILE.xml)
as the primary team's blocked lead. The page returned 403 to direct
retrieval. The prior XML request had also returned 403. **Hold pricing
for all 25 plans and 125 county pairs.**

The [issuer index](https://www.fhcp.com/xml/cms-data-index.json) lists
[plans](https://fm.formularynavigator.com/jsonFiles/publish/126/71/plans.json)
and [providers](https://www.fhcp.com/xml/Providers.json). Retained copies
match all 25 on-exchange HIOS IDs, 13 under 56503FL348 and 12 under
56503FL349. Every one of 2,814 provider records includes all 25 individual
base IDs for 2027 with tier PREFERRED. CMS [plan attributes](https://download.cms.gov/marketplace-puf/2027/plan-attributes-puf.zip),
[networks](https://download.cms.gov/marketplace-puf/2027/network-puf.zip)
and [service areas](https://download.cms.gov/marketplace-puf/2027/service-area-puf.zip)
link them to the FHCP HMO Individual Network FLN001 and FLS001. Use
the federal variant 01 SBC URLs, since many third-party plan-summary
links in the earlier checks returned 404.

The private report matches a directory update within the prior year
to active registry NPI, individual or facility type, city and ZIP5.
Only registry counties in FLS001 are counted. Primary care follows
the existing taxonomy filter. Accepting status comes from the issuer.
Results screen network evidence and cannot establish an appointment.

| County FIPS | Clinicians | Facilities | Primary taxonomy | Accepting primary |
| --- | ---: | ---: | ---: | ---: |
| 12009 | 154 | 25 | 40 | 38 |
| 12035 | 44 | 8 | 7 | 5 |
| 12109 | 3 | 0 | 1 | 1 |
| 12117 | 112 | 14 | 21 | 20 |
| 12127 | 205 | 40 | 43 | 35 |

Seven other individual IDs absent from the variant 01 roster and 51
small-group IDs have the same directory support. Nine other small-group
IDs lack directory support. All are separate leads outside the marketplace
counts. No premium or county assignment was inferred for them.

```sh
python -B -m scripts.discovery_fhcp /mnt/benefitpredict \
    $HOME/.cache/benefitpredict/national-20261212/providers/c61535d0e8e4df7e5f37.json \
    > build/discovery-fhcp/review.json
python -B -m unittest tests.test_discovery_fhcp
```

## Alternate disclosures checked December 25

The retained [Florida Blue medical index](https://d1hgtx7rrdl2cn.cloudfront.net/mrf/toc/FloridaBlue_Health-Insurance-Issuer_index.json)
excludes 56503 from both observed versions. Checking the raw JSON before
any issuer, plan market or network filters gives the following results.

| Version | Reporting plan entries | HIOS issuer prefixes | SHA-256 of JSON |
| --- | ---: | --- | --- |
| 2026-11-21 | 9,469 | 16842, 30252 | ba384d8c4f5b7b5334061bf42e6237bf555e014628eb19ace4ef06094d5af2dd |
| 2026-12-21 | 9,425 | 16842, 30252 | ffb2b5286d4a8330288688bd251f6831996e31af921cb027c4efc8cc5cdc1735 |

Use the November archived JSON under `archive/blobs/ba` and the December
index in `raw/national-coverage/floridablue-ugkn8ygi`. Sum the lengths of
`reporting_structure[].reporting_plans`, and inspect the first five characters
of each HIOS plan ID. Both JSON files also have zero case-insensitive matches
for `56503FL|FHCP|Florida Health ?Care Plan`. Parent-company association gives
no basis for reusing Florida Blue rates.

Indexed public searches found no independent medical file for FHCP. The
[Halifax Health pricing page](https://halifaxhealth.org/patients-visitors/price-transparency)
identifies a separate Deltona file. Its other hospital file combines Daytona
Beach, Port Orange and the freestanding Port Orange emergency department.
These are potential facility sources only. Product, site, network, billing,
service, usage and dated pricing evidence remain outstanding. No direct
requests were made in this review.

### Directory and clinical limits

Retained SHA-256 values from the original review follow.

| Record | SHA-256 |
| --- | --- |
| Issuer index | 2245e17828834a536346d63a30fab03b73554b22ab50b364756903dac374977b |
| Plan file | fd2173d3c22bd93877243a617846d129b22b00090f983d326aca9695a12ca8e5 |
| Provider file | fcf98b5397ba6f2776c55398df716e6d5cc98b0a97fb7fdad02d7cb70c58ecb2 |
| Private build/discovery-fhcp/review.json | c9d85fc524bc31ece37e0411602c8d0b7afa32b85f0f435ac7f65b9c326206d6 |

No publisher signatures were verified. Directory specialty and accepting status
provide no evidence of service delivery, billing identity or negotiated amount.
The indexed hospital pages were not downloaded or hashed.
