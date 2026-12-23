# December 2026 Marketplace batch

The current batch processes audited source archives in descending order of 2027 projected Marketplace member months per state. Each digest enters normalization once. Shared inputs are applied to each eligible market separately. The Washington release is preserved. This batch does not change the site, trigger a refresh or update a live release pointer.

## Local processing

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

## Public Hugging Face release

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
