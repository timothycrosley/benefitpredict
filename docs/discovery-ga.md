# Georgia Ambetter product and clinical price leads

Private research checked 2026-12-25. Scope is plan year 2027, issuer
70893, 36 plans and 4,065 county listings already present in the
Georgia candidate. **Zero new prices credited.** The additional evidence
is a crosswalk and a screen for a typed billing and network review.

## Product and provider evidence

[Centene plan records](https://api.centene.com/ambetter/reference/plans.json)
and [2027 issuer grid](https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2027-AMB-Grid-Brochure-V3.csv)
give the same 36 HIOS base IDs after filtering to 2027 and variant 01.
The [2027 brochure page](https://www.ambetterhealth.com/en/ga/2027-brochures/)
binds five evidence-of-coverage documents by product. The
[Georgia provider manual](https://www.ambetterhealth.com/content/dam/centene/peachstate/ambetter/PDFs/2027-ga-provider-manual.pdf#page=16)
identifies Premier as the broad network, Plus SELECT as Piedmont and
the other two SELECT products by their health systems. Page 17 of the
PDF shows one Georgia on/off-exchange Premier and three SELECT networks.
Premier is inferred by exclusion for the two non-SELECT products.
The directory tier PREFERRED alone cannot distinguish the networks.

| Product | Plans | Directory NPIs | Also in candidate network reference | Candidate TiC label |
| --- | ---: | ---: | ---: | --- |
| [70893GA001](https://api.centene.com/EOC/2027/70893GA001.pdf), [70893GA003](https://api.centene.com/EOC/2027/70893GA003.pdf) | 27 | 25,177 | 23,138 | Exchange GA |
| [70893GA006](https://api.centene.com/EOC/2027/70893GA006.pdf) | 3 | 3,388 | 2,975 | Exchange Select Wellstar |
| [70893GA007](https://api.centene.com/EOC/2027/70893GA007.pdf) | 3 | 7,714 | 7,274 | Exchange Select Plus |
| [70893GA009](https://api.centene.com/EOC/2027/70893GA009.pdf) | 3 | 2,677 | 2,243 | Exchange Select St Joseph Chandler |

Chandler is the spelling in the December disclosure for the Candler
candidate. Shared references and providers overlap across networks.
Exclude Exchange Solutions and Exchange Select Gwinnett Clinic from
these four products. The [December index](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json)
points all five products and two 45495 products to the [same file](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-02_centene-management-company-llc_ambetter-ga_in-network.json).
Its 4,652 provider references were screened by group and network label.
Product-level identity is stronger than a simple file match.

The shared [issuer directory](https://api.centene.com/ambetter/reference/cms-data-index.json)
extract spans 64 individual shards. Matching GA addresses dated 2026-12-11
gave 42,887 rows, 42,884 distinct NPI and address keys, 27,032 NPIs and all
15 nonempty combinations of network membership. Within each plan set,
each network matched either all or none of its 2027 plans. Counts across
networks overlap. Keep addresses and NPIs private.

## Title and price screening

The index uses a ten-character product identifier. Within each product,
14 issuer directory names and 22 grid names match distinct index rows
after adding the literal issuer prefix `Ambetter GA `. One
directory name conflicts with the filing and [SBC for 70893GA0030076](https://api.centene.com/SBC/2027/70893GA0030076-01.pdf).
The directory lists $0 and $0 where the SBC and catalog show $9,500
and $50. Both titles occur in the index. Hold this plan for review.

The follow-up screens 15 CPT numbers at POS 11 in professional outpatient
FFS terms. Require a single unmodified negotiated rate, positive finite
cent precision, a reported expiration field of at least 2027-01-01, agreement on billing ID and amount per county and
code, and a matching local practice in the compact source. Match the
same provider reference and target network to a clinician with a relevant
taxonomy, issuer directory address and registry NPI in the same Georgia
city and ZIP5. Check the registry county against the product catalog.
No individual location match is established beyond ZIP5 and city.

| Code | Premier counties | Wellstar | Plus | Candler |
| --- | ---: | ---: | ---: | ---: |
| 99213 | 45 | 3 | 6 | 1 |
| 99203 | 50 | 3 | 5 | 1 |
| 93000 | 38 | 3 | 6 | 1 |

The separate typed check matches every one of 24,684 qualifying
(provider group, billing identifier, clinician NPI) triples to an explicit
`tin.type=ein` in the raw file. Its bounded prefix is verified against
the provider report digest. The 596 aggregate rows contain no provider IDs.
To count the opportunity, join `county_links` by network and county to
`plans` by network and membership in the plan's `fips` list. Exclude the
held plan. Deduplicate by HIOS ID, county and code across roles.

| Eligible leads | Plans | Plan and county pairs | Plan, county and code triples |
| --- | ---: | ---: | ---: |
| At least one billing identifier | 35 | 1,752 | 12,962 |
| At least three billing identifiers | 35 | 1,200 | 6,675 |
| 99213 alone | 35 | 1,200 | 1,200 |
| 99213 with at least three billing identifiers | 35 | 726 | 726 |

The counts are upper bounds before overlap with existing screenings.
The expiration sentinel 12/31/9999 cannot establish the future contract
term. The primary reviewer still needs to confirm network applicability
and price selection before counting incremental coverage.

## Reproducing the private check

The first command reads the shared directory and a bounded prefix of the
retained December archive. Run only when coordinated. The second reads
the provider prefix again for typed EIN proof along with existing
setting, practice and registry snapshots. No new downloads,
candidate writes or provider lists are needed.

```sh
directory=/mnt/benefitpredict/reports/national-discovery/ambetter-directory-dcj47l_y
python -B -m scripts.discovery_ga build/discovery-ga build/discovery-ambetter \
    /mnt/benefitpredict "$directory" > build/discovery-ga/review.json
python -B -m scripts.discovery_ga_leads /mnt/benefitpredict build/discovery-ambetter \
    build/discovery-ga/review.json "$directory" > build/discovery-ga/typed.json
python -B -m unittest tests.test_discovery_ga
```

The first report carries each HIOS roster, current primary candidate key,
label and per-file reference IDs. The second report carries exact title
evidence by HIOS ID, checksums, and county counts by network, code and role.
Only use group IDs within the named file. All results are discovery-only.
