# Washington workplace pilot

Branch-only preview at /wa/workplace/. Keep this out of Marketplace plan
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
