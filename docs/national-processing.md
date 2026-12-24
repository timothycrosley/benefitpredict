# December 2026 Marketplace and workplace pricing

In December 2026, we processed **over 3.1 TB of pricing data from 13,027 files**. The price explorer covers **2,972,600,530 searchable prices** across Marketplace and workplace networks in all 50 states and DC.

## December input volume

| Source | Distinct files | Stored bytes | Expanded bytes counted |
| --- | ---: | ---: | ---: |
| Marketplace archives | 12,363 | 577,653,680,022 | 2,975,544,995,745 |
| RateCommons workplace Parquet | 664 | 114,160,575,145 | 207,942,322,891 |
| **Total** | **13,027** | **691,814,255,167** | **3,183,487,318,636** |

The headline uses decimal terabytes and rounds the expanded input down. These figures measure the files we processed. Public downloads and website files have different sizes.

### Searchable prices

The [Marketplace release](../scripts/care_release.json) contributes 574,641,289 amounts and the [workplace release](../scripts/workplace_release.json) adds 2,397,959,241. The default negotiated rate view shows 1,459,657,391 of these prices. The full count also includes fee schedules, facility charges, daily rates and derived estimates. One provider or service can have multiple prices.

### RateCommons workplace inputs

The [nationwide workplace build](wa-ratecommons.md) used the October 2026 RateCommons serving files for Aetna, BCBS, Cigna and UnitedHealthcare. We checked the 664 distinct file digests and stored sizes against the pinned inventories in `scripts.rc_national.inputs`. We summed `total_uncompressed_size` once per column chunk in the Parquet metadata. This measures the expanded Parquet inputs without estimating the size of the original insurer disclosures. The input totals exclude separate pilot runs and generated files.

### Marketplace inputs

The Marketplace batch processes audited source archives in descending order of 2027 projected Marketplace member months per state. Each digest enters normalization once. Shared inputs are applied to each eligible market separately. The Washington release is preserved. This batch does not change the site, trigger a refresh or update a live release pointer.

The lower bound comes from joining completed digests from `scripts.national_progress` to the original archive metadata. Count each digest once, even if its data serves several states or was processed again for the expanded lookup.

| Input format | Files | Expanded bytes counted |
| --- | ---: | ---: |
| Zstandard | 8,830 | 1,384,310,350,669 |
| Gzip | 3,201 | 1,374,705,885,419 |
| ZIP | 332 | 216,528,759,657 |
| Total | 12,363 | 2,975,544,995,745 |

For Zstandard use the original served size from the archive catalog after matching the stored size. For ZIP sum the uncompressed sizes of JSON members. For gzip use the final member’s ISIZE field. That field wraps at 2³² bytes and omits earlier members, so this method can undercount large inputs.

## Expanded lookup release

The December 23 [coverage report](pricing-breadth.md) describes the expansion from 85 estimator codes to a much broader lookup. The baseline steps below reproduce the original December 20 candidates. Stop using the baseline publisher once the lookup release is active. The expanded publisher refuses to replace an unexpected public revision.

Use the verified project volume and retained December inputs. The full lookup runs locally. It needs the earlier handoff and candidate folders, the normalized tables, the registry, source inventories, descriptor scanner and the three public Washington tables from the pinned December release under `compact/broad-20261223/published-WA`. It requires the local release environment, including the offline PyArrow environment for tiny tables. With the volume and free space checks complete, build `benefitpredict-breadth` using the locked Rust manifest with its Cargo target directory on the data SSD. Run the following from the project root.

```bash
.venv/bin/python -B -m scripts.national_pipeline --lookup-reader /mnt/benefitpredict/cache/broad-cargo/release/benefitpredict-breadth
```

* `national_breadth` verifies county, plan and network routing. It limits each disclosure to its accepted plan counties. The manifest pins 10,399 unique source files.
* `broad_roster` derives settings, modifiers and practitioner taxonomies from Washington’s rules. The streaming reader checks provider and rate groups within each file, including group zero. Duplicate roster members count once. Price bases remain separate. The input and rule hashes are tied to this release. Use fresh work and release directories when changing the rules, registry or inputs.
* `broad_release` uses the existing network and county restrictions, including the California regions. It selects the newest disclosure for each unit, screens outliers and preserves all prior price rows and practice identifiers. The tables under `staging/broad-20261223/release` use the original schema, Zstandard and dictionary encoding. California’s three tables use 311 MB, Texas uses 43 MB and the earlier compact Washington build used about 60 MB. The website never downloads these tables.
* `broad_web` produces the immutable state index, plan and directory tables and compressed price blocks from the sorted Parquet. In `blocks-1`, each code points to a display group. Each `parts` entry is a row count and block number. The block digest protects a JSON object keyed by exact code. The client reads one requested code from that object and checks its row count. Small codes can share a file. A single code is never split.
* `broad_verify` compares every decompressed code and price with the Parquet in order, checks both companion tables and emits a local candidate bundle. `broad_coverage` calculates the table in the coverage report. For local browser verification, set `BP_RELEASE_MIRROR=/mnt/benefitpredict/staging` when running `tests/shared-browser.cjs` against the preview server. This extra path requires the verified mirror. CI runs the other shared scenarios without it.
* Only after approval, `broad_publish --upload` writes immutable R2 objects and verifies each read-back. A full upload automatically [regenerates and verifies the homepage](hosting.md#automatic-homepage-refresh-during-pricing-publication) before writing the bundle last. Include the generated homepage and release pin with the calculator update. `broad_hf --upload` requires matching homepage and R2 receipts and an exact public bundle before changing the public revision in one commit. It preserves all plan catalogs, the Washington tables, Medicaid and the private repository. `broad_hf --verify` compares the public inventory anonymously. The website must pin the same bundle digest and pass the complete pre-merge suite.

These are release-specific tools. Keep scheduled refreshes paused.

## Baseline processing

Run modules from the project root with the project Python environment on the verified host. The storage guard verifies the project SSD and reserves scratch. Inputs under ignored build directories include the December 19 price audit, December 20 reconciliation, corrections and expansion review. Large results remain on the project SSD.

* `scripts.national_batch` checks hashes, applies the validated member reader and builds private normalized Parquet. Completion is atomic per digest. The progress log contains attempts. A later successful result supersedes an earlier error.
* `scripts.national_progress` prints CSV to stdout. A normalized count is not a published plan count. Per-state totals may overlap. The summary on stderr counts each file once.
* `scripts.national_registry` reads the pinned December NPPES archive and Census crosswalk. ZIP areas mapped to multiple counties within a state do not provide county evidence.
* `scripts.national_catalog` builds versioned catalog Parquet and county indexes from the existing public calculator files, including historical plan years and 2027 supplements. It checks the JSON round trip.
* `scripts.national_pipeline --follow` consumes completed inputs for this batch and builds private state candidates. The initial `national_screen` pilot only assessed negotiated rate availability. The subsequent `national_prices` step also includes fee schedules, derived amounts and the combined billing class. It uses source-local provider groups, specialty thresholds, allowed service settings, modifier preference and weighted practice medians. Internal practice keys never enter the distribution tables.
* `scripts.national_release STATE` rebuilds a candidate from existing practice tables. Candidates use a version derived from the website index digest. An incomplete candidate is useful for local checks. Verify every state separately before distribution.

The California Kaiser file uses its documented Windows-1252 decoding. Five specific Santa Clara exports contain invalid Windows punctuation in descriptions. Each correction is bound to its source digest. Four items with duplicate conflicting prices in the Georgia CareSource archive are omitted. The original archives are preserved. Unrecognized malformed input stays quarantined.

## Release layout

The catalog version is `marketplace-2026.12.20.1`. The public website catalog prefix is `releases/<catalog version>/<state>/`. Each price version lives under `releases/marketplace-prices-2026.12.20.<index hash prefix>/<state>/`. Private staging on Hugging Face uses the same paths. Website objects are gzip files and the price index is plain JSON. The state price index lists counts, compressed file digests and the positional fields in each code file. Preserve the published Washington tables under `WA/`.

Use the county FIPS and provider ID to look up practice names and cities. Use county FIPS and network to link to the plan table. The catalog key and zero-based ordinal recover the full plan including premium bands, benefit terms and ZIP limits. Preserve the distinction between exact plan-ID evidence and inferred network names. Check the provider scope warning separately. The snapshot is the insurer disclosure date. Missing amounts are unknown. Prices are in cents for individual billing units. Keep derived amounts, fee schedules and negotiated prices separate.

Run `scripts.national_publish ABSOLUTE_CANDIDATE_PATH` without an upload option for independent read-back. The verifier checks the input inventory, catalog links, source joins, provider keys, storage encoding, price order and all web rows. With publication authorization, `--upload` checks Pages, verifies private staging, creates immutable R2 objects, checks each remote body and writes the state index last. No site cutover occurs.

## Original public Hugging Face release

The [December release](https://huggingface.co/datasets/benefitpredict/rates/tree/2877ba590e1c6fde083f5aea45184802f3109763) adds 49 states and DC to the existing Washington repository. It includes the Medicaid document directory for those 50 markets. The [dataset guide](rates-dataset.md) describes the schemas, coverage gaps and an example query. Each state table has a separate viewer configuration. Washington keeps its original tables and viewer configurations.

Keep `benefitpredict/rates-staging` private. Its history includes older review drafts. The publisher selects 355 files from a pinned staging revision, validates them against local bytes and updates the public dataset card. It never copies repository history. The public commit requires the exact reviewed parent and refuses to overwrite existing tables.

On the verified processing host, run these checks from the repository root in the project Python environment. They require the retained December inputs, release map, handoff, candidate tables, verification cache and scanner vocabulary.

* `python -m scripts.national_public_check` checks the local bundle, catalog reconstruction, state price and provider joins, website outputs and both representations of the Medicaid directory.
* `python -m scripts.national_public --verify` repeats the audit, checks private staging and compares the entire current public file inventory anonymously. It requires `huggingface_hub`, `PyYAML` and read access to staging. The check targets the December release and will flag a later change to public HEAD.

The original `--upload` operation is complete. Future releases require new reviewed inputs, revision pins and owner approval. No scheduled publishing is enabled.

The seven modules in `scripts/december_release/` preserve the December batch tools for catalog distribution, state uploads, encoding repair, receipt collection, website checks, bundle assembly and Medicaid directory generation. They depend on batch-specific local logs, caches and versions. The publishing tools also use the R2 and Hugging Face clients. The read-only checks above do not require rerunning these tools.

## Standard input acceleration

For the December batch, set `BP_STANDARD_READER` to the absolute path of the tested release build of `benefitpredict-ingest`. Build from `ingest/Cargo.toml` with the locked dependencies. Run the Rust tests and `tests/test_rate_inputs.py` with the environment variable set before switching. Leave the variable unset to use canonical conversion for every member.

The accelerated path is for single gzip and Zstandard documents. The reader checks structure, duplicate keys, provider IDs, UTF-8 and document termination before direct deserialization. Unsupported files return to the adapter, including external rosters, nonstandard price fields and wrapped archives. Both paths require a qualifying medical price joined to a provider before a cache is promoted. A checksum and a complete parser pass are separate requirements.

The 2027 PA, NJ, OR, SD and RI catalogs can also use reviewed county schedules listed in `national_schedules.py`. These fill missing routes only. The county file, plan or permitted single-network product, network and family restrictions, unique source digest, disclosure date and provider roster checks must agree. Exclude ambiguous or restricted schedules. Treat `inferred county schedule` as inferred and the provider scope as unverified. Synthetic exchange identifiers do not thereby become HIOS identifiers for enrollment weighting.

Run `python -m scripts.national_coverage >build/national-coverage.csv` to report distribution progress. The report requires receipts for both destinations, checks each web object against its index, and compares the Parquet tables to the verified private download cache. It counts a 2027 plan once if any county has prices, assigning exact evidence priority over inferred evidence. The county pair counts indicate local availability. Projected member months describe whole filings, so they are an upper bound on the population with local evidence. No 2026 prices are counted toward 2027. Blank results indicate that there is no verified price release yet.

## December release audit notes

All state files use versioned paths. The separate index in `build/national-handoff.json` links the catalogs and state web indexes. Use the same state directory prefix on private Hugging Face staging for the Parquet files. No production pointer or Washington object was updated. Inspect the years in each index before choosing a plan year.

The Idaho and Montana files with unsigned keys use a member-local integer mapping shared by the provider groups and references. A single two-character billing modifier is accepted as one element. The provider check seeks a positive joined witness in a bounded sample first and falls back to a complete join if that fails. The full input still must parse before the witness check.

The December archive repairs are pinned by SHA-256. The abbreviated Washington NPI array is omitted in full. The Georgia and Wisconsin CareSource files each contain repeated price fields. Ambiguous records are dropped and the nonspecific files with an Ohio plan header are excluded from local price attribution. The Northwest, Hawaii and Moda encoding exceptions preserve valid UTF-8. These corrections grant no approval to apply a fallback to unrelated disclosures.

New Jersey and Vermont required PyArrow Zstandard dictionary re-encoding of small tables before publication. Values and order were compared and the full release verifier was rerun. Do not replace released snapshots if a later writer emits different Parquet bytes.
