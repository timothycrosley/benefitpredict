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
