# Pricing data foundation

Current product: the simple pipeline (find -> normalize -> filter -> group ->
package), defined in [publication standard](docs/publication-standard.md) and
`scripts/wa_simple.py`. It feeds the website and the Python library from one
published dataset.

Goal 3 research ingestion and the strict Goal 3 verifier are retired. Do not
resume them, and ignore older Goal 3 documents unless the owner asks. Keep
scheduled refreshes paused.

Publish CPT code numbers only. Never publish AMA (CPT) or ADA (CDT) descriptor
text. Exclude CDT codes for now.

Keep the production snapshot, map tiles and Pages upload unchanged until a
replacement has been validated and publication authorized. Write candidate
snapshots, caches and test data only under ignored local build directories.
Do not put large files or raw disclosures in Git. Get owner approval before
any push, upload, deploy, material spending or external publication.

## Distribution decision (2026-12-14)

- Source of truth: one Parquet dataset per state on Hugging Face
  (`benefitpredict/rates`, e.g. `WA/plans.parquet`, `WA/providers.parquet`,
  `WA/prices.parquet`). Sort prices by code, then network, then county. Use
  zstd and dictionary encoding. Keep providers in a separate table.
  `benefitpredict/rates` is public and holds only released states (WA since
  2026-12-16, built by `scripts/wa_hf.py`). Unreleased states stay in the
  private `benefitpredict/rates-staging`. Never make a repo with unreleased
  history public: its commit history stays downloadable.
- Python library: `bp.download("WA")` fetches and caches those Parquet files,
  then works offline. Queries never download silently.
- Website: small per-code JSON files generated from the same Parquet, hosted on
  Cloudflare R2 and fetched on demand. Do not add this data to GitHub Pages,
  which is near its 1 GB limit.
- Compare the Parquet size with the 60 MB compact WA build before switching.
- Dataset card: sources (public Transparency in Coverage files, CMS PUFs),
  snapshot date, coverage caveats, "CPT is a registered trademark of the
  American Medical Association", and a license for BenefitPredict's own labels
  and structure.
- Retired Goal 3 material is archived outside the repo. Do not restore or
  resume it unless the owner asks.

## Client-side household storage decision (2026-12-17)

- Save household inputs locally in browser `localStorage` by default so users
  do not lose their setup across refreshes or visits. Data never leaves the
  user's device.
- Provide a clear opt-out in Privacy (**Remember my details on this device** /
  **Remove saved details**): turning it off deletes saved household data and
  records only a boolean opt-out flag (`benefitpredict.no_remember`).
- Never save the federal tax credit / immigration eligibility answer
  (`noFederal`), and never include personal inputs in shared URLs by default
  or restore sensitive local-only fields from ordinary URL hashes.
- The only exception is a user-initiated Home Screen installation. A locally
  generated manifest may put an authenticated, encrypted installation payload
  for the selected people in the launch URL fragment. Explain persistence and
  sync risks, offer encrypted file transfer, and respect the saving opt-out.
  Never include the key, plaintext, or `noFederal` in the launch URL. Keep
  the random key in a separate, restricted cookie for at most ten minutes.
  Never request that cookie path or send the key or payload to a server.
  Clear the visible fragment promptly. Only a standalone app with no saved
  household may restore a valid, unexpired payload for its own county. Delete
  the app's key after use. Fall back to file import on failure.

## Pre-merge verification

Before merging any branch into `main` (and before pushing or deploying), run
the full CI test suite locally and confirm everything passes:

1. `python3 scripts/check_pages.py`
2. `.venv/bin/python -B scripts/build_procedure_vocab.py --validate --require-scanner`
3. `node --test tests/*.test.mjs`
4. `uv run --with pytest pytest -q`
5. Against a local `python3 scripts/wa_site_r2.py serve --port 8123` server
   (hydrating first with `python3 scripts/wa_site_r2.py hydrate` if needed),
   run all four browser suites from `.github/workflows/browser.yml`:
   - `node tests/browser.cjs`
   - `node tests/national-browser.cjs`
   - `node tests/state-workflows.cjs`
   - `node tests/offline-browser.cjs`

See [hosting notes](docs/hosting.md).
