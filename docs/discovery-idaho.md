# Idaho individual exchange evidence

This is an offline audit of 27 synthetic IDs, separate from any release or
national ingestion. Run the following in the private checkout after checking
the storage mount. The first program needs the private state pages, CMS
archive, shared filtered rates, and saved state filings. The second reads
selected existing local indexes and aggregate tables only.

```sh
python -B -m scripts.discovery_idaho
python -B -m scripts.discovery_idaho_routes
python -B -m unittest tests.test_discovery_idaho
```

## Identity

`build/discovery-idaho/audit.json` maps each local ID in `plans` to one HIOS
ID. The county keys are five-digit FIPS. The crosswalk checks every county
and age-40 quote against all 44 [Idaho DOI rate tables](https://apps.doi.idaho.gov/main/publicforms/RateReview?Indiv=Yes&Year=2027).
It excludes off-exchange labels. It rejects duplicate identities, missing
counties and collisions with current IDs. No listing count is additive.

* [Preliminary CMS Q1](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
  supports 11 Regence IDs with 276 county pairs, eight Moda IDs with 264,
  and Blue Cross 61589ID2360188 with 21. All have individual coverage in
  both markets, annual 2027 dates, a positive publication flag, and full
  counties. Blue Cross has system validation, the others published status.
  For Blue Cross, CMS and DOI name Hometown Southwest Gold 2000 while the
  URR name adds Connect. The first two sources agree on name and all 21
  age-40 quotes. For Moda a thousands separator differs in one filing name.
  Nine plans have the more specific CMS designation Expanded Bronze.
* The [DOI Marketplace filing](https://doi.idaho.gov/wp-content/uploads/Consumer/Molina-91278_ID_RateIncreaseJustification_06_24_2026-1.pdf)
  identifies all seven Molina plans, matching the URR filing on HIOS, full
  name, metal and March 2026 enrollment. The carrier's
  [leadership table](https://www.molinahealthcare.com/en/about/officers-directors)
  confirms the Utah entity operates under the Idaho name. The 49 DOI county
  listings match the [2026 SBE file](https://www.cms.gov/files/zip/idahosbepuf2026.zip).
  Keep their ZIP restrictions and 2027 network unconfirmed. CMS preliminary
  rows for this issuer are from 2026. The corporate price portal returned
  an HTML error. The other state-linked PDFs document carrier identity only.

The CMS comparison covers 103 plan-area schedules and 28,611 county-age
cells across the 561 CMS-backed pairs. All age-40 anchors agree. For
other ages, the current calculator scales the age-40 quote. There are
8,807 differences from preliminary non-tobacco rates, from −2 to +4 cents.
`age-deltas.csv` records 1,640 plan-area-age differences and multiplicity.
No rate replacement is made.

## Historical price evidence

`routes.json` contains counts only. Each entry in `routes` distinguishes
exact ID matches from same-network peers and names each retained source.
The compressed source hashes for large files are inherited from validated
manifests. These are leads for checking current contracts. The normalized
and compact tables overlap and must never be summed. Neither confirms
contract expiration or a professional versus institutional billing class.

* Regence IPPO and IDCN use issuer-hosted medical sources dated November 11,
  matched to the November 27 index. The IDCN source supports five prior
  IDs over 28 counties. IPPO supports four over nine, for 176 overlapping
  plan-county pairs with a single network and negotiated service evidence.
  Two new IDs are network peers only. Dental and unrelated BlueCard files
  are excluded.
* The [December Moda Select index](https://mrf.modahealth.com/mrf/Moda/2026-12-01_moda_ModaSelect_index.json)
  is archived under an Alaska identifier. Its Idaho individual YHI entries
  point to 0292 for all eight target HIOS IDs. Older product names and
  deductibles differ. Conditional 0299 has an identical compact table,
  counted once. Aetna rental access is excluded. The compact review finds
  4,433 organization, county and code combinations for 51 codes across
  23 eligible counties. Of these 1,977 have a one-NPI roster spanning
  22 counties. There is no proven 2027 service price.
* The new Blue Cross Hometown Southwest ID has five continuing medical
  peers. Their release evidence lacks provider scope. No direct match.
* Molina's November 19 index uses issuer number 91278 for 13 aliases.
  Among 25 files with prior positive checks, 16 have only ID NETWORK in
  the first 16 KiB, four have only KY NETWORK and five show mixed networks.
  Even the 16 samples are partial. Compact findings cover three counties
  with 14 singleton combinations and cannot be attributed to a plan.

The compact diagnostic restricts negotiated medians to unmodified basket
codes, non-suppliers, at least one individual, a roster size at most ten,
and one amount for each organization, county and code. Ten is an
exploratory filter. Singleton counts show sensitivity. A roster is an
aggregate historical record and does not establish participation, billing
entity, or a rendering provider. No NPIs or negotiated values are emitted.

## Rural Blue Cross site screen

December 25, 2026. A separate review used the retained [Blue Cross of
Idaho index](https://bci.sapphiremrfhub.com/tocs/202612/2026-12-01_blue-cross-of-idaho_index.json)
and the eight QHP panel sources. The seven gaps below represent 104
existing unpriced plan-county pairs in the selected networks. Other
networks can have evidence in the same county. Only Custer had compact
office candidates among those seven counties. They were fee schedules
in other networks, with none in the missing MVN East panel.

Exact facility NPI matches use the retained CMS and NPPES
`hospital-counties-vsna9bvi/matches.parquet` with absent or agreeing
prior county against the small November provider tables in
`normalized/national-20261220/<source SHA>/providers.parquet`.
The table gives archive SHA prefixes and file-local provider group IDs.
These are site leads only. Each matched CCN and network has one observed
nine-digit tax value and one normalized business name across its peers.
Tax type and exact legal equivalence to the facility are unverified.
All tax values span other providers and provider groups.

| County | Empty pairs | CCN | Panel, SHA prefix and provider groups |
| --- | ---: | --- | --- |
| Caribou | 15 | — | No matching site |
| Cassia | 22 | 131326 | Hometown East 968dbcf9 (10365), CarePoint SLHP 530337c2 (2864), Hometown Southwest 1f00a827 (13046) |
| Clearwater | 8 | 131320 | CPN North Central ff7064cc (5395, 1345) |
| Custer | 7 | — | No matching site |
| Gem | 22 | 131318 | IDID Southwest e1430e74 (6385), CarePoint SLHP 530337c2 (2842), Hometown Southwest 1f00a827 (13006) |
| Jerome | 15 | 131310 | CarePoint SLHP 530337c2 (2835), Hometown Southwest 1f00a827 (4814, 9509) |
| Power | 15 | 131304 | Hometown East 968dbcf9 (10332) only |

Cassia has one matched NPI. The other four matched counties have two
each. Verify hospital role and service-specific billing before treating
any as a price. No professional participation follows from these records.

Footer-only inspection of the five `rate_providers.parquet` files found
1,994 row groups. Every candidate group ID overlaps the full set of
row-group ranges in its panel. There are no provider bloom filters.
Provider-first filtering would leave 3.52 GB of compressed columns.
Rate-group ranges are monotone, so a future review could start with
exact rate groups and then limit the join to overlapping ranges. The
legacy rates omit setting and expiration. Obtain complete terms before
considering any promotion. No pricing or reference table data was read
for this screen.
