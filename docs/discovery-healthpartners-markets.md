# HealthPartners Wisconsin and Minnesota disclosure scope

December 25, 2026. The [Merative index](https://mrfproddestinationdata.blob.core.windows.net/mrf-output/2026-12-01_HealthPartners-INN_index.json)
dated December 1, 2026 has version 2.0.0. Verified its retained
191,304 decoded bytes against SHA-256
`7cba07189fb6319672830a10d3979b3ba353db6a15e58a1ef05314e5ae6c98f2`.
The [market review](discovery-market-screen.md) explains the archive
and inventory inputs. No rate file or provider directory was downloaded
or scanned.

## Direct individual links

Use full HIOS IDs, issuer plan names and zero-based reporting positions
in the index. Compare only to current 2027 plan IDs in
`review-szr868bk/inventory.sqlite` using `current_basket`. All 46
matches have one individual entry and no group entry for the same ID.
Their 686 plan-county listings retain prior date and continuity gates.
Each linked rate file also serves group plans with different IDs.

| Product and network | HIOS suffixes | Positions | Listings | File SHA-256 prefix |
| --- | --- | --- | ---: | --- |
| 20173WI013 Oak | 0001 0011 | 80–81 | 20 | ca73806e3 |
| 20173WI013 Atlas | 0020 0021 0023 0026 0027 0040–0042 | 82–86, 93–95 | 40 | f06b36269 |
| 20173WI013 NE WI Select | 0035 0036 0038 | 89, 90, 92 | 30 | fb1e74e61 |
| 79888MN030 Peak | 0001–0007 0038 0040 0042 | 259–265, 280, 282, 284 | 100 | 92029ce25 |
| 79888MN030 Select | 0010–0014 | 266–270 | 30 | 2d5a502ea |
| 79888MN030 Cornerstone | 0024–0028 0037 0039 0041 | 271–275, 279, 281, 283 | 56 | 2ef5409f5 |
| 85654MN029 Alpine | 0001–0004 0006–0011 | 288–291, 293–298 | 410 | f06b36269 |

File hashes are inventory metadata from `source` by exact URL. The
shared Open Access + Simplica file links both Atlas and Alpine.
Across the index that URL serves 205 group and 29 individual entries.
The other files also mix markets. The index directly links Oak to
NE WI Focused + Oak, Peak to Achieve Small Employer + Peak and MN
Select to HP Select. Use the plan IDs to distinguish those routes.

20173WI0130043 through 0045 are absent. The inventory assigns them
the Oak file by network name only, covering 30 additional listings.
The retained `plan-3dd63f74ffabe8e6` directory leads cover 2026 only.
Do not transfer the December IDs for 20173WI014 or the other NE WI
Select designs. Keep the Minnesota 2027 continuity inference separate
from the December exact matches.

## Participation and vendor exclusions

The [issuer's 2027 directory guide](https://www.healthpartners.com/insurance/individual-family/find-care-in-network/)
links separate directories for the seven networks, calling MN Select
Select ACO. Both Oak and NE WI Select include Menominee County.
All eight empty listings are in 55078, three NE WI Select and five
Oak. County inclusion does not establish a local practice or billing
relationship.

The [issuer's machine-readable network table](https://www.healthpartners.com/insurance/how-health-insurance-works/managing-health-care-costs/health-care-cost-estimator/)
excludes national wrap access for individual Select, Peak, Cornerstone,
Oak and NE WI Select. Its general Open Access entry cannot by itself
extend national access to Atlas or Alpine.

- The [2026 manual, pages 21–22](https://www.healthpartners.com/ucm/groups/public/%40hp/%40public/documents/documents/entry_142419.pdf#page=21)
  distinguishes Oak from NE WI Focused by additional community providers
  and exclusion of national partners. [Page 24](https://www.healthpartners.com/ucm/groups/public/%40hp/%40public/documents/documents/entry_142419.pdf#page=24)
  also excludes the national network for Atlas. Do not add Cigna,
  MultiPlan Optometry or Midlands Choice based on the shared file.
- The [Alpine launch bulletin, page 3](https://www.healthpartners.com/ucm/groups/public/%40hp/%40public/documents/documents/entry_286391.pdf#page=3)
  describes Alpine in 2026 without wrap access. It distinguishes
  participating providers with a location in the footprint from other
  contracted providers. Check the 2027 directory at the intended site.

No alternate vendor or new medical service is supported by these checks.
