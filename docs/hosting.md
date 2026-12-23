# Publishing during the data freeze

The launch snapshot is close to the GitHub Pages size limit. Keep new datasets, rate refreshes and generated import caches out of the repository and the published site. UI and documentation changes can ship independently. The national import is paused. The Washington review workflow is manual and produces downloadable artifacts only.

Run `python3 scripts/check_pages.py` with Python 3.11 or newer from the repository root. The same check runs on pull requests and after the source index rebuild before Pages upload.

- A checksum covers the names and contents of the published JSON and PMTiles files. The searchable source index is generated from documentation and excluded from the checksum. It still counts toward the size budget.
- The project budget is 1,068,000,000 bytes of files, just above the last successful snapshot. It is a stopgap. GitHub documents a 1 GB site limit and a soft monthly bandwidth limit of 100 GB. The local check cannot guarantee that GitHub will accept an artifact.
- If the check fails, review the affected files before publishing. Keep candidate snapshots as temporary artifacts until the storage migration is tested.

## Before changing hosting

A Cloudflare proxy could reduce origin traffic. HTML and JSON require explicit cache rules. Keep short lifetimes for entry pages and changing JSON. Test HTTPS, custom-domain validation, cache invalidation and byte-range requests for Washington map tiles. A proxy does not reduce the size of the published site.

For a durable fix, publish immutable, versioned snapshots in object storage such as R2. Keep a small release manifest in Git. Validate checksums and the county, ZIP, mapping and offline workflows against a staging domain before switching the manifest. Retain the prior snapshot for rollback. Keep household details out of requests. Enable scheduled imports only after the new storage and release path are verified.

See [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) and [Cloudflare cache defaults](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/).

## Care explorer range files

The local candidate uses the R2 prefix `releases/care-2026.12.23.2/US/`.
Build it with the project Python environment, Node 22 and DuckDB. Verify the
data volume first and use a fresh staging directory there. Supply the released
WA 2026.12.16.2 directory containing the three Parquet files. Keep the
corresponding website code shards available for WA single-service searches.

```sh
python3 scripts/care_ranges.py "$WA_PARQUET" "$STAGE"
ln -s "$STAGE" build/care-ranges-types
python3 scripts/wa_site_r2.py serve --codes "$WA_CODE_WEBSITE"
```

Only `$STAGE/US/` contains candidate JSON. The intermediate provider rows
and DuckDB scratch files must stay private. The build does not publish.
Keep generated data outside Pages and Git. Use a new version for a new
snapshot and validate it before changing the homepage or local proxy paths.

- `all.json` and each `<code>.json` group records by price type, then by
  US or state. Each group contains a count, minimum,
  median, maximum, histogram and provider examples. Amounts are cents.
  Histogram keys are the floor of eight times the base-10 logarithm of
  cents. The example rows include a witness for each endpoint.
- `<WA county FIPS>/all.json` groups Washington by network and maps
  year and plan ID to that network. Single-code requests use WA code shards.
  Other counties use their existing public provider group files locally.
- WA uses amounts marked negotiated. Other states use provider group records
  classified by `site/care-groups.js` for both the builder and the browser.
  Each range uses one type. Automatic selection prefers `negotiated`, then
  `fee`, `facility` and `derived` independently for each scope. Explicit
  filters never fall back. Only verified inpatient or outpatient sources
  qualify for facility prices. Benchmark-only sources remain excluded.
  Covered codes vary by state and billing units vary by service.

### Care search and labels

After the range build, run the following once in the same candidate. Use the
WA code website index from the same release as the Parquet and the private
scanner dictionary for that release. The CMS input is the pinned
[October 2026 ASP crosswalk](https://www.cms.gov/files/zip/october-2026-ndc-hcpcs-crosswalk-final.zip).

```sh
python3 -m scripts.care_labels "$WA_PARQUET" "$WA_CODE_WEBSITE/index.json.gz" "$CROSSWALK_ZIP" "$DENY_JSON" "$STAGE/US"
```

`LABELS.json` maps supplemental codes to WA service groups and the 256
`WA-XX.json` price files. Each price file contains complete summaries for
its codes and sampled provider records. These additional codes have only
Washington evidence. The national catalog retains its own price files.
The CMS import reads only product names and numeric billing units for
unambiguous Level II mappings. It skips ambiguous products, unrecognized
units and restricted wording. Keep original clinical explanations and
source links in `src/benefitpredict/procedure_vocab.py`, then regenerate
the shared vocabulary with `scripts/build_procedure_vocab.py --require-scanner`.
