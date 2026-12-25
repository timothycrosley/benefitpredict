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
