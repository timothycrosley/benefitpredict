# Medical Mutual of Ohio

Checked 2026-12-25. The [issuer's certificate index](https://www.medmutual.com/Individuals-and-Families/Certificate-Books)
places all ten [CMS marketplace](https://www.cms.gov/marketplace/resources/data/public-use-files)
2027 base designs under MedMutual Individual HMO Network (MDM). The review
matches full plan names to the on-exchange links. Treat these as title
matches. The HIOS ID, issuer 80627, OHN001 and OHS001 come from the plan,
network and statewide service-area files. Exclude eight additional records
in the [plan directory](https://providersearch.medmutual.com/plans.json)
whose exchange labels lack CMS support.

The [December index](https://mrf.healthsparq.com/mmo-egress.nophi.kyruushsq.com/prd/mrf/MMO_I/MMO/latest_metadata.json)
identifies 13 **prior** individual plans in 99969OH008 with the
[December 1 file](https://mrf.healthsparq.com/mmo-egress.nophi.kyruushsq.com/prd/mrf/MMO_I/MMO/2026-12-01/inNetworkRates/2026-12-01_BB_Medical-Mutual-Of-Ohio.json.gz).
Only that earlier group has exact disclosure IDs. All 2,326 provider references
name one network. The [2027 enrollment crosswalk](https://download.cms.gov/marketplace-puf/2027/plan-id-crosswalk-puf.zip)
links 12 of those IDs to six current IDs across 88 counties. Reason 2 records
a change in enrollment under the [CMS data dictionary](https://www.cms.gov/files/document/plan-id-crosswalk-datadictionary-py27.pdf).
Keep these 528 possible associations separate from 352 other listings on the
same network. Neither group establishes a 2027 contract.

The retained [provider directory](https://providersearch.medmutual.com/providers.json)
lists 47,412 of the 55,006 disclosure NPIs on a single provider record with
all 13 prior IDs for 2026 and all 10 current IDs for 2027 under PREFERRED.
47,185 have Ohio addresses, including 638 marked facility. The file uses
the same NPI in each singleton billing field and provider list. Multiple
clinicians can share an unobserved billing organization.

For six CPT numbers the diagnostic requires fee-for-service negotiated
professional outpatient prices, POS 11, no modifiers, positive whole cents
and expiration on or after the snapshot. It holds competing amounts per
clinician and excludes locations with ambiguous [Census ZIP areas](https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt)
or conflicting counties on complete records. These are screening counts.
Validate billing organizations, specialty, conflicting site addresses and
network attribution independently before counting comparable providers.
There are no confirmed incremental service prices in the report.

## Reproduce

Use the project Python environment with ijson. Supply the retained raw root
on the verified project disk and an ignored folder containing plans.json,
cert.html and crosswalk.zip from the source links above. Review inputs
against the pinned URLs and hashes in the module. Preserve December copies
of the changing public files. The report uses a fresh output filename.
The check took under ten seconds and 270 MiB in this checkout.

```sh
python -B -m scripts.discovery_mmo /mnt/benefitpredict/raw build/discovery-oh build/discovery-oh/check.json
python -B -m unittest discover -s tests -p test_discovery_mmo.py
```
