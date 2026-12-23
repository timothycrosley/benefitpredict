# Publishing during the data freeze

The frozen checkout includes the old launch snapshot. The Pages workflow packages a smaller site after checking the public R2 release. Keep new datasets, rate refreshes and generated import caches out of the repository and the published site. UI and documentation changes can ship independently. The national import is paused. The Washington review workflow is manual and produces downloadable artifacts only.

Run `python3 scripts/check_pages.py` with Python 3.11 or newer from the repository root. The same check runs on pull requests and after the source index rebuild before Pages upload.

- A checksum covers the names and contents of the published JSON and PMTiles files. The searchable source index is generated from documentation and excluded from the checksum. It still counts toward the size budget.
- The project budget is 1,068,000,000 bytes of files, just above the last successful snapshot. It is a stopgap. GitHub documents a 1 GB site limit and a soft monthly bandwidth limit of 100 GB. The local check cannot guarantee that GitHub will accept an artifact.
- If the check fails, review the affected files before publishing. Keep candidate snapshots as temporary artifacts until the storage migration is tested.

## National static release

Build the source directory before packing. Its scanner reads the national
JSON and links to GitHub source files. The full checkout also supplies
the audit scripts, test_launch.py map completeness checks, test_national.py
county and formulary checks, state drug tests, national.test.mjs and
national-browser.cjs. This keeps existing tests and the source directory
independent of new R2 downloads. The Git checkout remains large.

| Data under site/us | JSON files on R2 | Bytes | Browser readers |
| --- | ---: | ---: | --- |
| basemaps | 3,104 | 142,487,684 | county-map.mjs draws Census layers for both map views |
| places | 17,890 | 229,715,243 | places.js loads directories, distance.mjs and zip-picker.mjs load county ZIP centers |
| rx | 375 | 76,204,276 | rx.js reads formularies, fill-price.mjs reads products, national.js reads retail references |
| data | 1,735 | 352,064,338 | national.js loads the older catalog if the primary marketplace release cannot be verified |
| prices | 13,902 | 156,790,019 | national.js, rates.js, standards.js and catalog-offline.js load examples, schedules and reference prices |

Keep data/states.json, places/groups.mjs, places/facilities.mjs and
rx/tiers.mjs on Pages. Washington PMTiles and range requests are unaffected.
National county downloads include local price examples. They do not promise
offline map, directory or formulary access. New and earlier catalogs share
the R2 origin. The earlier catalog can cover a missing or invalid primary
release but cannot protect an online visitor from a full R2 outage.
A saved county copy remains available offline. Keep legacy schedules until
replacement evidence covers the same estimates and offline workflows.

### Build and verify

Run from the repository root with the WA test cache and Playwright available.
Use a fresh name for each build. These commands work without R2 credentials.

```sh
python3 scripts/us_static_r2.py pack review
node tests/us-static-browser.cjs review
python3 scripts/wa_site_r2.py serve --port 8123 --national review
```

Run the browser suites from .github/workflows/browser.yml against that server.
The packer first enforces the frozen checkout checksum. Under
`build/us-static/review/`, only `pages/` is for Pages.
The sibling `r2/releases/us-static-<digest>/` contains the public JSON
and a manifest. The digest is SHA-256 over the manifest bytes. Each entry
records a byte count and SHA-256. Verification checks both inventories and
every file against the source, including the calculator release pin.

The calculator template carries the pin and county entry pages reuse its body.
The browser requests immutable HTTPS URLs without credentials, referrer or
redirects. The static files are verified at release time. The browser still
verifies the primary marketplace catalog and code prices on each uncached
load. Localhost uses the test server's release mirror. The smoke test
intercepts both production origins and simulates failure of the primary catalog.

### Publication and rollback

After owner authorization, run the publisher with the shared R2 configuration.
It conditions writes on absent keys, reads each object back, checks its
contents and metadata, and writes the manifest last. Rerunning the command
resumes an interrupted upload. Omit `--upload` for read-only bucket verification.

```sh
uv run --with boto3 python -m scripts.us_static_publish review --upload
python3 scripts/us_static_r2.py verify review --published
```

The deploy job requires the public manifest to match the locally generated
one and checks CORS, MIME type and immutable caching. It needs no R2 keys.
Keep prior objects for cached clients. For a site rollback, redeploy the
previous verified Pages artifact or revert the migration on a reviewed branch
and run the full pre-merge checks. The last bundled deployment was
[run 51168722159](https://github.com/timothycrosley/benefitpredict/actions/runs/51168722159)
from commit `d701a7bf0`. Do not remove the static release during rollback.

## Care explorer range files

The care explorer reads `releases/<version>/US/` using the version recorded
in `scripts/care_release.json` and rendered into the homepage.
Use DuckDB, verify the data volume and choose a fresh staging path on it.
Use the WA 2026.12.16.2 Parquet and website code release. For the other
49 states and DC, use the [expanded release](pricing-breadth.md). Check the
three Parquet files per market against the public Hugging Face revision
`a80bac81c8772bd772cc36fe568fc6b5007e7f9e`. Each market has a two-letter
subdirectory under `$RELEASE`. The matching R2 mirror under `$PUBLIC` has
one directory per market with index, provider and procedure block files.
Use the bundle index pinned in `site/app/releases.js` for `$BUNDLE`.

```sh
python3 scripts/care_ranges.py --wa "$WA_PARQUET" --release "$RELEASE" --stage "$STAGE"
python3 -m scripts.care_labels "$PUBLIC" "$WA_CODE_WEBSITE/index.json.gz" "$CROSSWALK_ZIP" "$DENY_JSON" "$STAGE/US"
ln -s "$STAGE" build/care-scoped
ln -s "$PUBLIC" build/broad-public
mkdir -p build/broad-bundle
cp "$BUNDLE" build/broad-bundle/index.json
python3 scripts/wa_site_r2.py serve --codes "$WA_CODE_WEBSITE"
```

Only `$STAGE/US/` contains candidate JSON. Keep the DuckDB database and
scratch files private. Keep generated data outside Pages and Git. The
build does not publish. Use a new version for a new snapshot.

- `all.json` and each `<code>.json` group records by price type, then by
  US or state. Each group contains the count, minimum, median, maximum,
  histogram and provider examples. Amounts are cents. Histogram keys are
  the floor of eight times the base-10 logarithm of cents. The example
  rows include a witness for each endpoint. Fee schedules and prices with
  unverified provider scope keep their amounts and county. The explorer
  labels these as network examples and omits provider names and city pins.
- `<county FIPS>/all.json` groups rates by network and maps year and plan
  ID to a network and match evidence. County searches for one code read
  WA code shards or verified marketplace procedure blocks. The browser
  filters by county, network and price type. A plan's presence in the
  catalog does not guarantee a network match or a local price.
- WA uses amounts marked negotiated. Other markets separate negotiated
  facility rows, fee schedules and derived estimates. Automatic selection
  prefers negotiated, fee, facility and derived in order for each scope.
  Explicit filters never fall back. The candidate includes all 19,791
  codes outside WA and 14 additional WA codes. The other 937 WA-only
  codes lack negotiated amounts.

### Care search and labels

Use the WA code website index from the same release as the Parquet and
the private scanner dictionary for that release. The CMS input is the pinned
[October 2026 ASP crosswalk](https://www.cms.gov/files/zip/october-2026-ndc-hcpcs-crosswalk-final.zip).

`LABELS.json` indexes only codes with a generated range and uses broad
service categories from the WA and national public indexes. Every code
uses the same national lookup path, including codes formerly limited to WA.
The CMS import reads only product names and numeric billing units for
unambiguous Level II mappings. It skips ambiguous products, unrecognized
units and restricted wording. Keep original clinical explanations and
source links in `src/benefitpredict/procedure_vocab.py`, then regenerate
the shared vocabulary with `scripts/build_procedure_vocab.py --require-scanner`.

### Automatic homepage refresh during pricing publication

A full, approved `python -m scripts.broad_publish --upload` now publishes
the matching care data before the final marketplace bundle. Run from the
release checkout with DuckDB, boto3 and the project installed. The normal
`broad_verify` audits must be complete. Partial state uploads only stage
objects. Finish with a full upload to assemble a consistent national release.
A dry run does not generate or upload care data.

Keep the following inputs available on the release machine. During approved
uploads, missing public WA index and CMS crosswalk files are fetched and
checked against their pinned hashes. Existing mismatched files stop the
release. The private inputs must already be present.

- The verified marketplace Parquet and web directories used by `broad_verify`.
- The current Washington Parquet under `WORK/published-WA` and its matching
  code website index at `build/codes/index.json.gz`. These must match the
  hashes in `scripts/care_release.json`.
- The pinned CMS crosswalk at `build/cms.zip` and the private wording
  dictionary at `build/hf-wa/deny.json`. Never commit either file.

For a Washington change, run `scripts.wa_hf` on the checked WA release
first. Its local `verify.json` links the Parquet hashes to the archive.
For an approved full upload use
`python -m scripts.r2_publish release "$WA_RELEASE/website" "$WA_VERSION" --wa-export "$WA_EXPORT" --upload`.
Use a fresh WA version. This path requires the verified marketplace inputs
and the last full R2 bundle receipt in `build/broad23/r2/bundle.json`.
For subsequent national releases, retain the newly approved WA tables and
index as the Washington inputs above.

Both publishers reserve packaging space on the verified project volume.
When pricing changes, they rebuild statistics, county and network ranges,
service summaries and screened labels. The manifest binds their hashes to
the marketplace bundle, WA version, index, Parquet tables and coverage
totals. Its SHA-256 names a new immutable R2 prefix. The publisher reads
back every object before writing the manifest, then verifies public samples.
Identical sources reuse the existing verified release. A failure stops the
release. Correct the failed input and rerun the same full publisher.
Existing prices stay available. The two captioned tutorials remain pinned
independently to their original release.

The publisher updates `scripts/care_release.json` and `site/index.html`
locally. Include both alongside the corresponding calculator pin changes in
the normal reviewed website release. The publisher does not push Git or
deploy Pages. The Hugging Face publisher verifies the matching homepage
before updating the public dataset. PR checks reject stale homepage pins
and counters. Pages also runs `python3 -m scripts.care_publish --published`
to verify public files. For a local browser check without care mirrors, use
`BP_PUBLIC_CARE=1 node tests/care-home.cjs` against the split server.

Scheduled ingestion stays paused. Independent edits to R2 or Hugging Face
outside these publishers do not trigger a refresh.
