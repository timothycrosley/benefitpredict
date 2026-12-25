# Louisiana rural medical file leads

Local inventory review on December 25, 2026. Restrict `current_basket` to
issuers 97176 and 19636 and the five parishes below. Join `routes` by plan
and restrict URLs to the BCBSLA December 2026 FFS medical files dated
November 3. Count distinct plan and parish keys across route bases.
The same HIOS can have both exact and index ID rows. Keep the additional
network-name-only match separate. Exclude dental and portal links.

| Parish FIPS | Empty exact routes | Additional name only | CMS hospital CCNs with counts of linked NPIs |
|---|---|---|---|
| 22013 | 14 | 1 | 191320 Bienville (3) |
| 22021 | 18 | 1 | 190190 Caldwell Memorial (2), 190184 Citizens (0) |
| 22065 | 14 | 1 | 191314 Madison (4) |
| 22081 | 14 | 1 | 191312 CHRISTUS Coushatta (3) |
| 22117 | 6 | 1 | 190312 Our Lady of the Angels (9), 191313 Riverside (0) |

H008 provides six exact HMO routes for each parish and one additional
name-only match outside Caldwell. Caldwell adds four exact Precision Blue
H027 and one name-only match. P001 and P019 provide two and six PPO
routes respectively. In Washington Parish those eight PPO plans already
show nine services each. The other four parishes have no current PPO
services. Overall 66 exact and five additional pairs are research leads.

Use [CMS hospital information](https://data.cms.gov/provider-data/dataset/xubh-q36u)
and the hospital county match table pinned by `scripts.discovery_centene_geography`
as CMS and HOSP. All listed hospitals except Caldwell Memorial indicate
emergency service. No linked NPI is unique by CCN. Require enrollment,
entity and service-site checks for each role, especially critical access and
swing beds. The emergency flag gives no code-specific or price evidence.
Only metadata was used. Medical file contents were not reopened.

## Billing identity screen

Four retained `normalized/national-20261220/<sha>/providers.parquet`
projections totaled 1,990,913 bytes. The SHA prefixes below identify
the raw route in the inventory.

| File | Raw SHA-256 prefix | Projection bytes |
| --- | --- | ---: |
| P001 | 76494309848d | 495353 |
| P019 | 7c8dfa054dfc | 495353 |
| H008 | 1edbdde3a379 | 504552 |
| H027 | e46f9cdecbd4 | 495655 |

Intersect hospital county matches on NPI separately for each projection.
Count distinct NPIs by provider group and independently by stored TIN over
the entire projection before filtering. The same six of 21 hospital street
matches occur in each panel. Five have one NPI per provider group. The
other Madison match shares a provider group with thousands of NPIs. No
Bienville match survives. The six stored TIN values per panel, counting
one per NPI, each associate with 8 to 134 NPIs. None is a plain nine-digit
value. No explicit TIN type column exists in this projection. This review
does not establish the source tax type, individual billing identity, service
delivery or any link to a particular rate. Rate and reference files were
excluded from this pass.
