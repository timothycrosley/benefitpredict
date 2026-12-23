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

## National static data candidate

The first migration separates the Pages artifact from the full checkout.
The deploy workflow still publishes the original site. No new CI downloads
are needed. Run these commands from the repository root with the existing
Washington test cache and Playwright available. Use a fresh name for each build.

```sh
python3 scripts/us_static_r2.py pack review
python3 scripts/us_static_r2.py verify review
node tests/us-static-browser.cjs review
```

The packer runs the original Pages freeze check, then writes only under
`build/us-static/review/`. The `pages/` directory is the candidate site.
The sibling `r2/releases/us-static-<digest>/` directory contains a manifest
and public JSON files with their original paths. The digest is SHA-256 over
the manifest bytes. Each entry records the byte count and SHA-256 of one file.
Verification reconstructs the expected split from the frozen source, checks
both inventories and compares every file, including the calculator release pin.

| Data under site/us | JSON files | Bytes | Browser readers |
| --- | ---: | ---: | --- |
| basemaps | 3,104 | 142,487,684 | county-map.mjs draws Census layers for both map views |
| places | 17,890 | 229,715,243 | places.js loads directories, distance.mjs and zip-picker.mjs load county ZIP centers |
| rx | 375 | 76,204,276 | rx.js reads formularies, fill-price.mjs reads products, national.js reads retail references |

These basemaps are JSON. Washington PMTiles and range requests are unaffected.
Keep places/groups.mjs, places/facilities.mjs and rx/tiers.mjs on Pages.
The offline shell imports tier data. National county downloads still use
bundled price examples and do not promise offline map, directory or formulary access.
The catalog fallback and legacy visit estimates remain unchanged.

Build the source directory **before** packing. Its scanner reads all national
JSON and its project references link to GitHub source files. The checkout
also supplies national report and audit scripts, test_launch.py map completeness
checks, test_national.py county and formulary checks, state drug tests
(test_ri, test_nevada_rx and test_wellpoint), national.test.mjs and
national-browser.cjs. Keep these inputs in Git for this phase. Removing them
later requires a separate plan for broad audit coverage and source links.

Only the candidate calculator body carries the release pin. County entry
pages copy that body. The browser uses immutable HTTPS URLs with no cookies,
referrer or redirects. Integrity checks run at staging time. The browser
does not hash each response. The Chromium smoke test intercepts both origins
locally and exercises county entry, maps, distance controls and drug search.
It does not establish live CORS behavior or offline service worker behavior.

Before cutover, obtain approval for publication, verify every hosted object
against the manifest, check JSON MIME types, immutable caching and CORS from
the site origin, and run the full browser suites including offline workflows.
The national browser suite currently asserts same-origin URLs and needs a
candidate-aware allowlist for that run. Check older cached clients during
transition. Retain the prior full artifact for rollback. Only after validation
and approval should the deploy job package the verified pages directory.
