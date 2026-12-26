# Discovery handoff for the December additive candidate

This is a private replay procedure. Keep the published bundle, map, WA, caches and site pointers unchanged. This audit covers catalog additions and supplemental records. The integration team's full baseline comparison, price checks, interface tests and owner review remain release gates.

## Reproduce

Use the project environment with DuckDB and the existing storage and terminology helpers. Run the exact SSD preflight from the local instructions first. Stop if it fails. Keep a 400 GB reserve and coordinate reservations with integration. Use one thread and retained inputs only. Run these commands from the repository root with the paths to the pinned production index and existing Scan rules.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src
python -B -m unittest discover -s tests -p 'test_discovery*.py'
python -B -m scripts.discovery_release "$INDEX"
python -B -m scripts.discovery_owner_review "$INDEX"
python -B -m scripts.discovery_supplement "$INDEX" "$DENY"
python -B -m scripts.additive_ny
python -B -m scripts.discovery_candidate_audit "$CATALOG" "$UNITS"
python -B -m tests.benchmark_additive_coverage
```

- INDEX is the verified build/broad-bundle/index.json at SHA-256 `7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65`. DENY is build/hf-wa/deny.json.
- The first two scripts use the private review-6yco9g3u inventory and write fresh directories in reports/national-coordination/discovery. UNITS is the resulting units.jsonl.gz. Never package these private files.
- The supplement reads review-2x9q203f and its recorded input manifests. Use only a complete staging/national-discovery/supplement-* directory with a final manifest and passing readback. Keep the separate holds.json private. Use the exact manifest digest for integration. Compare decoded records if a toolchain change affects serialization.
- The NY exporter reads the verified eight-state parent `staging/national-coverage/additive-catalog-76_qz91y` and the private `ny-individual-kltobpw1` evidence under the same staging root. It copies the eight original states byte-for-byte into a fresh directory and adds 40 New York listings. It prints the output directory and manifest digest.
- Set CATALOG to the verified nine-state directory `staging/national-coverage/additive-catalog-rim3gx68` under the project SSD or a byte-identical replay. The final manifest SHA-256 is `10c0ac672fc5075f3dfba5d64302ebccc1c6e5b84b1279dadf94f5a2bb7ae336`. The independent auditor pins both inputs. A changed candidate requires independent verification and updated pins. The audit checks keyed payloads across web and library, listing sources, ZIP status, eligibility notices and the presence of schedules and benefits. It does not determine quote eligibility.
- The coverage benchmark uses the pinned final catalog and `additive-prices-88wu_ocb`. Its private output includes a per-listing ledger for both the original and expanded 2027 inventories. Compare decoded rows across runs because the gzip timestamp varies. This measures lookup presence. Review changes to the use of inpatient prices in estimates separately.

## Results and limits

The nine-state catalog had 14,807 matching website and Parquet listings. The independent audit found zero discrepancies across 11,055 discovery additions, 1,209 benefit associations and 36 age schedules. Those measures overlap. All 1,152 Virginia records with preferred-network fields retained them in the displayed summary.

New York adds 40 county listings for MVP Secure (`56184NY0220002`). Five existing counties plus those 40 match both the 2027 HMO counties on page 37 of DFS filing MVPH-134941994 and federal service area NYS001. The filing identifies the on-exchange catastrophic plan on pages 8 and 28 and describes eligibility restrictions on page 43. The 40 listings use eight approved household premium values apiece across seven rating areas. The five prior listings agree on the standard benefits. Special federal eligibility applies. The geographic expansion adds no procedure prices.

The supplement had 337,220 records in 2,406 counties across 36 states. Each record is keyed by state, 2027, county, original published plan ID and kind. Preserve the original key and use canonical_plan for traceability. Enforce ZIP scope and any explicit variant. Display supplemental information separately. Never overwrite a baseline result or transfer standard benefits to cost-sharing variants.

| Kind | Records | Interpretation |
| --- | ---: | --- |
| age_schedule | 110,956 | Monthly cents aligned with 51 age bands, separate tobacco vector |
| household_schedule | 4,053 | Four household amounts in monthly cents with applicable dependent limits |
| standard_benefits | 109,800 | Source design values and limits where available |
| plan_references | 105,385 | Public document, directory or formulary links |
| pharmacy_tiers | 7,026 | Standard design labels only, no drug coverage inference |

These counts measure supplemental records, including information already available through existing interfaces. They do not measure unique new prices. The export withheld 406 source conflicts, 28 ZIP discrepancies and 76 schedules outside the baseline. The separate catalog additions cover the 36 Pennsylvania schedules and the 40 New York schedules outside that baseline. Count each listing only once.

The owner review flags 378 New York and seven Pennsylvania live county listings missing from research, plus 537 identifier changes. Keep the original rows recoverable. Review network flags at the actual lookup level before making any correction. Overlapping flags do not establish a wrong quote. Defer disputed geography, uncertain billing, direct pricing investigations and unresolved variants.

## Rollback

Before publication discard the candidate selection and point local preview and tests back to the pinned baseline. Preserve both manifests and the review files. Verify prior lookup fixtures and caches against the original hashes. After any separately authorized publication, restoring the previous public pointers and compatible clients requires owner authorization and the integration release procedure. Never delete or overwrite the previous distribution.
