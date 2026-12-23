# Local pricing file checks

The archive downloader and the warehouse ingest command use the same pricing check in `benefitpredict.rate_inputs`. Keep raw archives immutable. Apply the check before recording successful downloads, skipping existing inputs, accepting local mirrors or counting plans. The storage and publication rules in AGENTS.md still apply.

## Download and reuse

- In the local archive job, import `available_rates` and `has_payload` from `benefitpredict.rate_inputs`. Use `available_rates(db, urls, rosters, cache=private_cache_path)` to select the newest passing fetch per URL. Pass each freshly stored path and expected stored size to `has_payload(path, size, rosters)` before recording success. Keep failed fetches out of coverage. A failed refresh may leave an older passing copy available. Review its disclosure date.
- The optional local SQLite cache is invalidated by changes to the reader source, roster contents, file identity, metadata or size. It does not replace the archive checksum check.
- Use `warehouse.download_mrf(..., rate_file=True)` for in-network prices. Generic transfers of indexes, registries and maps omit this option. The warehouse ingest CLI enables it and checks cached files too.
- Use `rate_inputs.validate(path, rosters)` for member-level reports. Require at least one price in a successfully parsed file. Count a plan only after separately verifying that the source applies to the plan. Report incomplete rosters, unmatched sources and partial files separately.

## Supported inputs

The reader streams JSON, gzip, zstd, ZIP and bounded nested archives. It can remove one final comma after a complete root provider list immediately preceding the in-network array in the buffered header. The rest of the document must parse through EOF. Unknown errors, trailing documents, truncation and ambiguous provider scope are rejected.

A qualifying record links a supported medical code to a finite price of at least $0.20 and a ten-digit NPI beginning with 1 or 2 in the same rate block, directly or by reference within the member. Percentage, capitation and per diem rates do not qualify. This is evidence of price availability. Network applicability, current dates, provider credentials and publication rules still require separate checks.

## Normalization

Use `benefitpredict.rate_ingest.ingest(path, out, binary, rosters=...)` for validated raw inputs. This adapter handles singular price arrays, CareSource item-level references and Price objects, encoded Denver NPI lists and external rosters before invoking the Rust executable. It stages one compressed member at a time beside the output and keeps ID ranges disjoint when merging Parquet tables. It verifies linked rows after filtering. Reserve space for scratch and output on the project volume. Direct invocation of the low-level Rust binary bypasses this adapter.

For external references, supply a private JSON object mapping each reviewed disclosure URL to its local single-member roster ZIP path. Load it with `rate_inputs.load_rosters` or use the warehouse CLI option `--roster-manifest`. The local archive wrapper reads `BP_ROSTER_MANIFEST`. No referenced URLs are fetched by the reader. Missing groups cannot supply price evidence. Review the missing roster counts in the ingestion metadata before use.

Run the synthetic regression tests with `.venv/bin/python -m unittest discover -s tests -p test_rate_inputs.py`. The end-to-end test uses a locally compiled Rust reader when available.
