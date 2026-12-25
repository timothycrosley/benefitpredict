# UHC behavioral disclosure routes

Run `python -m scripts.discovery_uhc_behavioral` for the 18 retained
affiliate indexes. Each URL is the prefix plus the pinned filename.
The script checks decompressed SHA-256 while streaming and emits
only index names and aggregates. The URL date is December 1, 2026.
All update fields read January 1, 2027. No rate downloads were made.

The 512 reporting structures contain the following routes. Counts
refer to entries, which can repeat across structures.

| Route | Structures | Group EIN | Group HIOS | Individual HIOS |
| --- | ---: | ---: | ---: | ---: |
| Optum Health Behavioral Services OHBS 5 | 94 | 4,478 | 0 | 0 |
| Behavior Health P3 | 32 | 36 | 236 | 0 |
| Other Optum files | 1 | 224 | 0 | 0 |
| Optum Everycare with no in-network file | 14 | 0 | 0 | 34 |

[UnitedHealthcare of Texas](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json)
has five OHBS structures covering 105 group EIN entries. The Benefits of
TX affiliate has none. [UnitedHealthcare Insurance Company](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-Insurance-Company_index.json)
accounts for 47 OHBS and 29 P3 structures. Prior P3 retrieval recorded
an interrupted transfer. No individual exchange association justifies
another retrieval from this evidence.

Independent insurer leads remain separate. The [Oscar index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
associates 147 OBH archives with all 23 individual products. The retained
review flags group labeling throughout, with 145 missing arrays and two
price-bearing reviews, archive identifiers 2014 and 2015. Mass General
Brigham's Optum references carry a nine-digit identifier. AC Next
Delaware, Florida and First Choice South Carolina have named Optum files
without an explicit behavioral classification in the index link.
None establishes a UHC individual exchange route.
