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
