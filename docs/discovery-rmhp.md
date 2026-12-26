# Rocky Mountain Health Plans, Colorado 2027

Reviewed December 25. The [UHC navigator guide](https://www.uhc.com/individuals-families/aca-marketplace/aca-plan-navigators-assisters)
lists county sets for four networks. The public search index supplied
the table. A direct request to the guide returned 403, so the importer
uses manually checked county names. Each set matches the retained catalog.
Verified 38 local SBCs by their existing hashes, coverage year and first-page
provider finder. The five Monument Health documents specify a designated
network tier. The URLs below are the advertised directory aliases. No
access or directory roster is assumed.

| Network | Product | Plans | Counties | Finder |
| --- | --- | ---: | ---: | --- |
| Monument Health | 97879CO035 | 5 | 4 | [MH](https://uhc.com/xcodocfindmh2027) |
| Monument One | 97879CO038 | 9 | 4 | [MO](https://uhc.com/xcodocfindmo2027) |
| Colorado Doctors Plan | 97879CO042 | 12 | 18 | [CDP](https://uhc.com/xcodocfindcdp2027) |
| Rocky Mountain Valley | 97879CO044 | 12 | 28 | [RMV](https://uhc.com/xcodocfindrmv2027) |

The [December 1 TiC index](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_Rocky-Mountain-Health-Maintenance-Organization-Incorporated_index.json)
links all 38 HIOS IDs directly to National Ancillary and Amwell. This adds
two explicit file roles per plan for 26 plans and 392 county listings
that had only an issuer lead. The team already tracked the other 12.
Only the 12 Colorado Doctors Plan IDs link the state network file.
Seven other plan IDs have a state-network row with an empty file array
and 19 lack that row. Keep all roles distinct. No dental rows were used.

National Ancillary has 66,356 inpatient institutional rows. Amwell has
three inpatient institutional rows, all per diem. The state file has
1,971,286 inpatient institutional rows. **No outpatient prices confirmed.**
Do not treat the Amwell name as evidence of a telehealth rate.

```sh
python -B -m scripts.discovery_rmhp /mnt/benefitpredict \
    $BP_REFERENCE_BUILD/co27 > build/discovery-co/review.json
python -B -m unittest tests.test_discovery_rmhp
```

The report keys member documents, network and role by HIOS ID. Each
role links to a separate official file URL and hash. The state file is
checked against its retained setting-aware parquet and audit instead of
decompressing it again.
