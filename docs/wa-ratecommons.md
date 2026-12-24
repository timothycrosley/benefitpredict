# Washington workplace pilot

The original pilot lives in `scripts/preview/wa/workplace/` outside the Pages
site. Only the loopback preview serves it at `/wa/workplace/`. Keep it out of Marketplace plan
routing and the existing live employer search. The Cigna network files do
not establish employer enrollment. See [the card](wa-ratecommons-card.md)
for methods and limitations.

Run the host SSD checks first. From the checkout create an ignored build/rc
symlink to /mnt/benefitpredict/staging/wa-ratecommons-pilot. With the project
Python environment, run `python -m scripts.wa_ratecommons --download` for a
fresh build, or omit --download for verified retained inputs. The candidate
directory must be new. Preserve earlier candidates. Delete only run-owned
input spools after validation. The source revision is pinned. Both provider
partitions are WA-only. The shared Cigna rate shards contain all codes and
are filtered against WA groups before aggregation.

Run `python -m scripts.wa_ratecommons_preview` and visit
http://127.0.0.1:8137/wa/workplace/ for the standalone lookup.
Test with `python -m unittest tests.test_wa_ratecommons`.

## Local build on December 22, 2026

7,298,429,327 input bytes. 63,926 rows across 14,531 codes. National OAP,
National PPO and LocalPlus each have 13,870 fee schedules and 6,725
negotiated rows. Washington GPPO Direct has 2,141 fee schedules only.
The networks share many prices. Of 20,595 rows in common with National
OAP, just 72 National PPO and 75 LocalPlus medians differ. Treat these
as source network benchmarks. No specialty screen establishes that the
groups actually perform the service. Check network applicability and
the publication standard before release.

No upload or deploy. Keep hf/ separate from the Marketplace dataset in
a dedicated private workplace staging repository if later approved.
The two Zstandard Parquet files and card total 242,132 bytes.
The R2 tree is 324,560 bytes across 166 gzip objects. Serve its paths
unchanged with Content-Type application/json, Content-Encoding gzip and
site CORS. The index supplies network labels and available prefixes.
Each two-character bucket maps a code to arrays of network ID, basis
(0 negotiated, 1 fee schedule), group count and three quartiles in cents.
The largest object is 7,345 bytes. These totals exclude service metadata,
version history and HTTP headers. Do not put data files on Pages.

## Five-insurer provider pilot

Open /wa/workplace/providers.html on the same loopback preview server.
The [provider dataset card](wa-rc-providers-card.md) describes the joins.
All data lives outside Pages under build/rc/provider on the verified SSD.
The older Cigna distribution above remains separate.

For a fresh, empty provider staging tree use the project environment with
PYTHONPATH=src and the same local registry and WA ZIP correction files
as the current Marketplace builder. Run the following commands in order.

```sh
python -B -m scripts.rc_sources
python -B -m scripts.rc_batch
python -B -m scripts.rc_verify
python -B -m unittest tests.test_rc_providers tests.test_wa_ratecommons
```

The batch waits for required source files, skips completed payer reports
and resumes intermediate files within an unchanged input snapshot.
Use a fresh location for a new snapshot or changed filtering rules.
After successful verification remove only this run's downloaded source
Parquet and scratch work directories. Keep manifests, reports, logs and
candidate. Run the preview with python -B -m scripts.wa_ratecommons_preview
and test with node tests/rc-providers.cjs using Playwright.

The December 22 local run read 88,485,015,212 source bytes across 288
files. It produced 31,455,832 stored rows across 16,517 codes and all
39 counties. The Parquet tree including its card is 51,566,451 bytes.
The separate R2 tree is 153,606,326 bytes across 73,238 objects. Serve
the latter with gzip content encoding, JSON content type and site CORS.
Each code object stores a local table of hexadecimal network masks followed
by rows of mask index, provider ID, basis, specialty, modifier and cents.
The preview caches the provider directory, network list and code list
per payer. Verify from the candidate directory with sha256sum -c SHA256SUMS.

The provider match uses Marketplace practice naming, county corrections,
specialty and place rules, modifier and billing class ranks, weighted
medians and King versus rest-of-state outlier screens. Roster naming and
eligibility use each payer's WA partition. No cross-payer roster comparison
or employer-specific benefit mapping was made. Exact source network sets
control which prices apply. Overlapping file networks are not unique plans.
Review network eligibility, source labels and the descriptor deny list
before any release. The pilot is local only.

## Employer lookup on December 23, 2026

The local provider page loads build/rc/employers/plans.json.gz on the
first employer search. The browser matches text locally. Only the user
chooses a plan. The resulting provider filter intersects its exact source
IDs with the payer's priced networks, then with each requested code and
county. When a disclosure links several files, choose one explicitly or
compare them side by side in the results. No fallback to another plan,
insurer-wide price, or nearest county is allowed in employer mode.

The builder checks all 15,416 network identifiers against the pinned
serving and release tables, source file membership, local Parquet price
routes and website network IDs. Employer evidence links 5,746 of these
to 71,372 group plan records across 48,757 distinct sponsor IDs. There
are 29,510 multi-file records. Counts describe disclosure records, not
unique benefit designs, Washington employers or individual enrollments.

* Aetna uses the [October manifest](https://huggingface.co/datasets/ratecommons/raw-manifests/blob/bbbba01f1b7dac5ec2b150936a947bec5709fed1/entries/2026-10-21/aetna.jsonl.gz).
  Require a single table of contents by brand, employer ID and complete
  plan name. Its filename supplies the sponsor label. Check the network
  file URL and the exact full plan name against the serving table.
* Cigna uses the [October insurer index](https://huggingface.co/datasets/ratecommons/raw-manifests/blob/bbbba01f1b7dac5ec2b150936a947bec5709fed1/manifests/2026-10-21/cigna/2026-10-01_cigna-health-life-insurance-company_index.json.gz).
  Match reporting groups to exact file locations. Ignore only the
  signing parameters on Cigna's known CloudFront host. Drop ambiguous URLs.
* Other insurers require explicit group sponsor and plan metadata in a
  single-file network header. This found four Anthem and nine BCBS records.
  UnitedHealthcare has no qualifying records here. Its October Microsoft
  indexes returned BlobArchived. December files cannot validate October rates.

The browser shows the final four digits of the sponsor ID as a hint.
Sponsor IDs are not unique plan identifiers. Exact source links are
evidence of disclosed rates only. A disclosure may list other plans or
networks, and the WA filter describes provider locations, not enrollment.
Check plan documents and provider participation independently.

Run PYTHONPATH=src python -B -m scripts.rc_employers --download with the
existing provider snapshot and retained checksum manifests. This fetches
only the pinned metadata. Run the local preview as above, then run
node tests/rc-employers.cjs and node tests/rc-providers.cjs. The audit
is build/rc/employers/audit.json. The index adds 1,205,102 compressed
bytes outside the original candidate. Do not upload it with the pilot.

## December 2026 employer supplement

The local preview overlays a new catalog and isolated December objects under
build/rc/sync/candidate. The October packages remain unchanged. Each source
key hashes its filename and SHA-256. Prices are screened, NPI-weighted
billing organization medians. A linked file can cover several benefit
designs. Only the plan document and insurer can establish which applies.

* Premera Blue Cross uses 567 sponsor tables and seven selected WA and
  Microsoft fee schedules. All 2,823 group links matched both the table
  and the file catalog by full EIN and exact plan name. Individual and
  non-EIN entries are excluded.
* UnitedHealthcare uses a targeted search of the December 2 RateCommons
  manifest for Washington place and employer names. The names select
  candidate tables only. Each link requires the exact rate URL in the
  group reporting structure and the manifest. All 37 December 1 tables
  have January 1, 2027 headers. Confirm dates before relying on those links.
* Anthem's December 1 table connects group products to Washington BlueCard
  access files dated November 10 and 15. These employers may be based
  anywhere. Require the exact WA filename and description, all four parts
  for the split file and matching size and strong object tag on each host.
  The scanner restricts labels to selected medical products. Coverage of
  the overall BCBS system is partial.

Use the approved SSD and the existing WA registry and October employer
snapshot. From this checkout with PYTHONPATH=src, run these modules in
order with python -B -m. The URLs are historical and some may expire.
Retain the cached metadata and audits. Do not reuse a completed directory
for another month.

```
scripts.rc_december indexes
scripts.rc_december prepare
scripts.rc_december rates
scripts.rc_bluecard
scripts.rc_december normalize
scripts.rc_direct_prices
scripts.rc_dec_pack bcbs
scripts.rc_dec_pack anthem
scripts.rc_dec_pack uhc
scripts.rc_dec_pack catalog
scripts.wa_ratecommons_preview
```

The preview binds only to loopback on port 8137 by default. RC_PORT
overrides the port for both preview and browser tests. RC_INGEST can
point to the compiled binary to run the NPI scope test. No deployment
commands are part of the supplement.

### Local WA measurements

The December files yielded 94,000,150 network-specific prices stored as
25,990,953 rows after combining identical amounts. They take 37,656,088
bytes of Parquet and 109,274,855 bytes of browser data. The merged index
is 3,751,431 bytes, replacing the prior 1,205,102-byte index in the preview.
The supplement has 40 UnitedHealthcare records, 1,340 Premera records
(two whitespace duplicates removed) and 157,955 Anthem access records.
One of 16 UnitedHealthcare files had drug codes only and another yielded
no qualifying prices. No rate is inferred for either file.

## U.S. workplace network pilot

The local root now opens /us/workplace/ when the national report exists.
The preview server also serves the WA employer pilot at /wa/workplace/providers.html. No employer
selection is needed for the network lookup.

Use the three retained UnitedHealthcare December files and the NPPES
registry in staging/national-providers-20261220. From this checkout,
run the following after building the December WA supplement.

```
PYTHONPATH=src python -B -m scripts.rc_us normalize
PYTHONPATH=src python -B -m scripts.rc_us build
PYTHONPATH=src python -B -m scripts.wa_ratecommons_preview
```

With the preview running, use node tests/rc-us.cjs. The small fixture in
tests/test_rc_us.py exercises separate source scopes, exact dollar amounts,
place, specialty and modifier restrictions without needing real disclosures.

* Read each original file again with a national NPI list and require the
  provider reference to name Choice-Plus, Select-Plus or Core explicitly.
  Check the source digest against its WA audit. Keep provider groups local
  to that file. Use the registry location, billing group name and relevant
  taxonomy prefixes. Registry addresses may differ from service sites.
* The first pass selects 61 CPT numbers. Include only unmodified professional
  fee-for-service dollar rates labeled negotiated. Retain the matched place
  of service or the payer's custom CSTM-00 indicator. These are single-unit
  prices. Multiple reported rates can coexist. No fallback across networks,
  averaged prices, CPT descriptors, individual identifiers or tax IDs are
  included in the browser data.
* Write per-state providers and prices, plus a network file with source
  hashes. Share identical price rows via a three-bit mask. Expand every
  mask for an exact comparison against the screened rows and check gzip
  objects on readback. The report is build/rc/us-workplace/candidate/report.json.
* The UI flags prices below one fifth or above five times the median within
  network, state, code and setting when at least 20 rows exist. This heuristic
  flags 46,442 rows. Opt in to inspect them. No cost estimate is calculated
  on flagged rows. An unusually high or low rate is not proof of an error.
* Optional estimates use a flat copay with the deductible waived, or the
  remaining deductible followed by coinsurance on the balance. The entered
  remaining out-of-pocket limit caps the estimate. State, network and
  benefit fields use the existing household privacy controls. Search terms
  and benefit amounts stay in the browser.

The first run yielded 7,885,383 network-specific amounts from 2,945,142
stored rows and 201,718 billing group/location records across 2,173 county
codes. Each of the 51 jurisdictions has 59 to 61 codes per network. Parquet
uses 12,705,461 bytes and web files use 13,669,736 bytes. These counts
describe observed prices in the pilot, not the carrier's complete directory.

## October national network expansion

The local /us/workplace/ preview offers four additional October 2026
RateCommons releases. Select the carrier, network, state and billing code.
Use the file selector to restrict a shared network label to a single filing.
National products include employer-specific contracts and access networks.
A file label does not establish enrollment or provider participation.

| Carrier | Codes | Marketplace overlap | Compressed Parquet bytes |
| --- | ---: | ---: | ---: |
| Cigna | 17,012 | 16,974 | 382,314,719 |
| Aetna | 15,010 | 15,004 | 1,138,190,637 |
| BCBS | 17,932 | 17,591 | 1,074,637,943 |
| UnitedHealthcare | 14,770 | 14,765 | 1,170,126,162 |

Each carrier yielded at least one billing location for 99213 in every
state and DC. The national union has 18,422 distinct codes. The comparison
uses the local December 23 Marketplace indexes plus the published WA
price codes. Of 20,742 Marketplace codes, 18,060 also have workplace
rates. Another 1,731 were absent from these carriers' CPT, HCPCS and
MS-DRG fee-for-service catalogs. The remaining 951 had no qualifying
linked price. The private summary.json lists the missing and extra codes.

### Reproduce locally

The input manifests and source headers are the pinned October files
from the WA pilot under build/rc/provider. The national registry and
Marketplace comparison paths are defined in rc_us.py and rc_national.py.
Keep build/rc pointed at the validated SSD. Use a fresh national-workplace
directory when changing sources or rules. Run from the isolated checkout.

```
export PYTHONPATH=src
python -B -m scripts.rc_national download
python -B -m scripts.rc_national build
python -B -m scripts.rc_national compact
python -B -m scripts.rc_national coverage
python -B -m scripts.rc_national summary
```

The 664 RateCommons inputs total 114,160,575,145 bytes. The compact
Parquet package including indexes and audit reports totals 3,767,361,587
bytes. Use the following step to generate the browser files.

### Static nationwide workplace release

The local website reads only gzip JSON for rates. The separate workplace
object tree is under build/rc/static-workplace/r2/us/workplace/data.
It includes the December pilot and an expanded directory for October.
Keep the whole tree outside Pages and Git. The R2 objects use Content-Type application/json and
Content-Encoding gzip. The preview uses same-origin paths on loopback.

| Component | Compressed bytes |
| --- | ---: |
| Aetna | 5,704,470,737 |
| UnitedHealthcare | 3,743,055,279 |
| Cigna | 2,917,908,638 |
| BCBS | 1,176,478,697 |
| December UnitedHealthcare pilot | 13,669,736 |
| Total across 41,374 objects | 13,555,583,087 |

The 37,807 October price blocks have a median size of 291,623 bytes.
The 95th percentile is 814,933 bytes and the largest is 12,775,769
bytes. Individual lookups also use the insurer catalog, state index
and state provider directory. Some high-volume codes can take more time
and memory to load on a phone.

The packer uses the Marketplace pattern of roughly 40,000 rows or 512
codes per gzip block and keeps each code together. Each carrier catalog
lists codes, labels, disclosure metadata and rate formats. A state index
maps codes to part numbers. Each code stores lists of delta-coded office
IDs, disclosure bitsets encoded as shift.hex and flat tuples of list ID,
bitset ID, format ID and cents. The browser selects exact disclosure bits
and unions matches for identical office, format and amount. No household
values are used in file requests.

Start with the existing national compact package and December web pilot,
a fresh static-workplace directory on the validated SSD, DuckDB, Node 22,
a C++20 compiler and zlib. Allow about 34 GB extra for temporary numeric
exports. Run from the isolated checkout with the project environment active.

```bash
set -e
export PYTHONPATH=src
python -B -m scripts.rc_static pilot
g++ -O3 -std=c++20 -pthread scripts/rc_pack.cpp -lz -o build/rc/static-workplace/pack
for payer in cigna uhc bcbs aetna; do
    python -B -m scripts.rc_static export "$payer"
    python -B -m scripts.rc_static pack "$payer"
    python -B -m scripts.rc_static verify "$payer"
done
python -B -m scripts.rc_static report
(cd build/rc/static-workplace && sha256sum -c --quiet SHA256SUMS)
python -B -m scripts.rc_static reference
python -B -m scripts.wa_ratecommons_preview
```

Run node tests/rc-national.cjs with the server running. Verification checks
every block, index, provider ID, rate format and source mask. It compares
99213 location counts against the compact build across 204 carrier and
jurisdiction combinations. The browser test uses independent DuckDB
reference results for 16 selections including empty matches. The report,
checksums, compiler output and reference results stay outside r2.

### Shared homepage explorer

The default explorer combines both kinds of coverage. The 2026 workplace
release adds 18,422 codes to the search catalog, of which 514 are new to
the explorer. The union covers 20,319 codes and 2,542 county areas.
The default negotiated view includes 245,823,577 Marketplace rates and
1,213,833,814 workplace rates. Fee schedules, facility prices, per diem
amounts and derived estimates have their own filters. Counts describe
published amounts. Multiple amounts may correspond to one location.

The homepage supplement contains 20,997 objects totaling 622,287,943
compressed bytes. National, state and all-service county summaries combine
integer-cent frequencies from both releases to calculate medians. Provider
examples do not determine the distribution. Selecting a county and billing
code loads full provider prices. Selecting a workplace network needs a state
and code. Selecting a Marketplace network needs a county. Matching workplace
files contribute once per carrier, code, location, rate format and amount.
A listed network can span contracts. A matching rate does not establish an
individual benefit or provider participation.

Build against the pinned Marketplace scratch database and verified
workplace objects. Use a fresh price-pool directory on the validated
data volume, leaving existing builds intact. The final command reports
the release pin for scripts/workplace_release.json. Check its digest,
county union and source versions before updating the client paths.

```bash
python -B -m scripts.rc_pool
pool=build/rc/price-pool
web=build/rc/static-workplace/r2/us/workplace/data
g++ -O3 -std=c++20 -fopenmp -pthread scripts/rc_pool.cpp -lz -o "$pool/render"
xargs -P6 -n1 "$pool/render" "$pool/scratch" "$web" "$pool/public" <"$pool/scratch/states"
"$pool/render" "$pool/scratch" "$web" "$pool/public" render
python -B -m scripts.rc_pool_release
```

Use `python -B -m scripts.rc_publish` for the provider inventory and
add `--homepage` for the supplement. Both default to local checks.
Only use `--upload` for an authorized publication. The publisher writes
new objects under `releases/workplace-<digest>/US/` and
`releases/workplace-home-<digest>/US/`, checks every byte and its response
metadata, and writes the manifest last. Use `--check` for remote readback.

Pages runs `python3 -m scripts.rc_publish --published` without credentials
or local build files. It hashes both public manifests and indexes, checks
the site release URLs and sends one HEAD request per remaining object
to verify availability, compressed size and serving headers. This adds
about 62,000 requests per deployment for the current release. Use the
private `--check` mode to verify shard contents byte for byte.

After editing workplace modules, run
`python3 scripts/wa_site_r2.py refresh-assets` and commit the updated
version queries with the source changes.

No employer index, household inputs or private intermediate files belong
in either public prefix. Serve the integrated preview with
`python scripts/wa_site_r2.py serve --port 8123 --codes build/codes`.
Run `node tests/rc-integrated.cjs` and `node tests/care-home.cjs` against it.

### Local network ranking

After building the two pinned mirrors above, run `python -B -m scripts.rc_local`
from the checkout with the validated data volume mounted. The command reads
the compressed blocks and the price-pool county and format tables. It writes
search metadata to `site/us/workplace/network-areas.js`. The release prefix
must match the catalog because each network uses its position in that
catalog. Refresh the metadata whenever the workplace release changes.

Each billing location counts once per network when it has a negotiated
professional or institutional amount for at least one code. The scanner
checks all filing memberships, including secondary matches. It excludes
fee schedules and per diem amounts. No prices or provider names are copied
into the search index. Identical county counts share a row in each state.

County matches come first, followed by other networks with rates in the
state and then remaining search matches. Within a tier the insurance
picker favors exact name matches and broader location coverage. The
homepage retains its Marketplace and insurer-wide choices. Search falls
back to the catalog when local metadata is unavailable. Location counts
describe the billing registry and cannot establish eligibility, provider
participation or availability for a specific service.

### Price and network checks

* Use actual file-level networks. For Aetna, pack the 440,198,587 network
  membership rows as bitsets and reconcile every input link. The least
  significant bit identifies file 1. Preserve distinct amounts and source
  memberships for each billing group, city, ZIP, setting and rate basis.
* Join prices through provider sets and lists. Resolve only the selected
  state's billing locations and require a matching specialty bit. The
  package has 427,408,132 price rows before expansion to provider locations
  and network files. Compare row counts and hash aggregates when grouping
  repeated provider IDs and list IDs.
* Use the Marketplace specialty and place rules and accepted modifiers.
  Include negotiated dollar rates, fee schedules and per diem values.
  Exclude percentages, derived rates, dental codes and non-FFS entries.
  Round to cents. Omit known individual-only disclosures, IND labels,
  selected ancillary files and headers without a 2026 date. Some contracts
  use ambiguous labels. Check the issuer, source file and header date.
* The network labels and source headers are from RateCommons or the
  underlying insurer. The pilot combines these with registry geography
  and local screening rules. A release month can differ from its source
  dates. A fee schedule, daily amount or professional charge alone cannot
  establish the cost of a complete visit or admission.
