# December 26 nationwide release candidate

The December 26 additive release is authorized. Scheduled refresh stays paused. Disputed records remain unchanged.

| Inventory or lookup | Frozen | Candidate | Gain |
|---|---:|---:|---:|
| 2027 distinct plan IDs | 5,384 | 5,960 | 576 |
| 2027 county listings | 124,887 | 139,694 | 14,807 |
| Listings with a price in the 256-code basket | 57,222 | 61,172 | 3,950 |
| Basket keys on the original inventory | 4,966,725 | 5,067,920 | 101,195 |
| Basket keys on the expanded inventory | 4,966,725 | 5,079,737 | 113,012 |

A key is one plan, county, year and service. The gain includes 75,342 dated plan-linked fee schedule keys and 37,670 product inferences. Only 126 first-priced listings gained direct evidence. The contribution of new listings is 11,817 keys. The remaining 422,701 overlapping keys earn no incremental credit. Of 6,949,694 additional observations, 874,788 are linked to plan disclosures and 6,074,906 use product inference. Keep their dates, billing classes, modifiers, settings and caveats. No new current negotiated-price or predictive accuracy claim. There is no defensible separate total for prices recovered solely by filtering changes.

The unchanged parent holds 548,324,303 price rows, 432,727 providers, 177,327 plan rows across years, 94,323 catalog records and 50 Medicaid directory rows. All 13,485 original files have identical paths and bytes. Original row ordinals, variants, associations, ZIP limitations, names, links, modifiers and amounts map one to one. Changed or removed parent rows and lost basket keys are zero. Additions live in separate tables and county files. They do not replace selected plans or silently enter patient estimates.

New listings span CT, IL, KY, MA, MN, NM, NY, PA and VA. They include 9,224 benefit summaries, 848 age schedules with tobacco columns and 40 eight-tier household schedules. Preserve catastrophic eligibility and partial county warnings. The separate 337,220 details include references, benefits, premium schedules and pharmacy tier designs. See [discovery reconciliation](discovery-release.md) for overlap, withholding and replay. Its 11,055 discovery listings are already counted. No new Maine county attribution.

## Calculator coverage

The December 26 build supersedes the restricted December 25 preview. Keep the pinned data distribution and use the new Pages tree and Python wheel together. The website again transfers the selected dollar amount unchanged. The Python selector matches production. Both preserve the source setting and explain that an inpatient amount can differ for outpatient care or cover only part of a stay. No automatic adjustment or confidence penalty is applied.

| Original 2027 benchmark, before household eligibility | Production | Restored | Lost |
|---|---:|---:|---:|
| Plan and county listings checked | 124,887 | 124,887 | 0 |
| Listings with basket prices | 57,222 | 57,222 | 0 |
| Plan, county and code keys | 4,966,725 | 4,966,725 | 0 |

All 2,440,578 affected records matched their original price file positions in 15 states. Restoring them reverses the earlier restriction across 207,265 benchmark keys on 3,533 listings in 2027 and 25,834 keys on 352 listings in 2026. These count toward the original inventory only. The 113,012 additional searchable keys above are separate from calculator coverage. Availability does not guarantee an exact outpatient amount, provider participation or an eligible household.

The public entry point, national calculator, price search and release loader matched the bytes at 38dd31fb6. The installed selector and web transfer checks include all 13,390 affected code formats, 15 web callback samples and 30 Python probes. The mobile and desktop tests transferred $350.64 for 40702AZ0060016 in 04013, code 73721, with the setting warning before and after transfer. The original inpatient restriction report is retained as a comparison only.

## Owner review

* Retain the 378 NY and seven PA disputed geographic keys and 537 proposed ID changes unchanged pending adjudication. Their original network pointers are null. Keep review flags separate from evidence of invalidity. See discovery/release-owner-h8ci49ye/review.jsonl.gz. Do not automatically apply the research inventory's 10,738 pointer differences. No new credit for disputed links.
* Keep 406 conflicting supplements and 28 ZIP disagreements in private review. Separate price inputs retain 9,711 taxonomy holds, 587 label holds and 942 duplicate rows outside the new serving tables. Follow up on unresolved market, variant, billing, participation and geography evidence, the wider historical rejection waterfall and held-out estimation research independently.

## Homepage and state coverage

The release scorecard generates the national counters, state map, state directory and statewide summaries from the same verified ledger. Run `.venv/bin/python -m scripts.additive_scorecard "$RC"` in the candidate build after updating the release pins and verified receipts and before packing Pages. Commit the generated scripts/combined_coverage.json and rendered pages with the release. Only aggregate counts and provenance hashes belong in Git. The read-only replay below checks them against the private ledger. The Pages check rejects stale release identifiers or page content.

Count each distinct 2027 plan ID once per state and once per county where offered for the listing total. Each listing with a nonempty service mask counts once as priced. Count each of the 256 services once per listing across original, dated plan-linked and inferred evidence. Maine has only 2026 reference plans in this snapshot. New York and Pennsylvania gained listings without increasing distinct plan counts.

The price explorer has its own release and historical-only flags. Its negotiated rates are included in its searchable total. County observations may overlap and do not increase the explorer count. Directory and formulary metrics still come from the audited base inventory. A tier or document link alone does not establish a complete drug list.

## Frozen replay

Run from codex/national-coverage after the AGENTS SSD checks. Keep all large jobs under wa_storage reservations on that volume with 400 GB remaining. Keep production, source packages, candidate and reports separate. The combined verifier checks every file, replays each county service mask and validates independent receipts pinned under reports/national-coordination/integration. It fails on changed inputs. The release is tied to marketplace bundle 7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65 and rates commit a80bac81c8772bd772cc36fe568fc6b5007e7f9e. The previous rates commit is the immutable comparison baseline. Stop if the production parent differs from that baseline.

~~~sh
export PYTHONPATH=.:src PYTHONDONTWRITEBYTECODE=1
RC=/mnt/benefitpredict/staging/national-coverage/release-candidate-kbw4ik2t
AUDIT=/mnt/benefitpredict/reports/national-coordination/integration/release-shipping-9am0bh_o
GATES=/mnt/benefitpredict/staging/national-coverage/engine-gates-vbj60v4z/final-clients-JbPgRzss
PIN=4ed5d9439d4d79cd82c0303d4cd667dc90e63de53ef556f833057329478b33f3
(cd "$AUDIT" && sha256sum -c SHA256SUMS)
(cd build/us-static/ship1 && sha256sum --quiet -c "$AUDIT/static.sha256")
.venv/bin/python -m tests.benchmark_additive_restored
.venv/bin/python -m scripts.additive_scorecard "$RC" --check | cmp - "$AUDIT/scorecard-final.json"
node scripts/additive_wa_check.mjs | sha256sum
python3 -m scripts.additive_published --local "$RC/r2"
python3 -m scripts.additive_hf_check --local "$RC"
READER=$(mktemp -d build/reader-XXXXXX)
tar -xzf "$AUDIT/benefitpredict-data.tgz" -C "$READER"
node scripts/additive_js_check.mjs "$RC/r2" "$READER/package" "$GATES/wasm"
# Set TMPDIR to reserved private scratch before installed-package tests
for test in additive_reader_check additive_reader_parity; do
  .venv/bin/python -m "scripts.$test" "$RC" "$PIN" "$AUDIT/benefitpredict-0.3.0-py3-none-any.whl"
done
# Preview with build/us-static pointing to /mnt/benefitpredict/staging/national-coverage/additive-qilaekv2/static
python3 -B scripts/wa_site_r2.py serve --port 8132 --candidate /mnt/benefitpredict/staging/national-coverage/release-candidate-kbw4ik2t --national ship1 --codes /mnt/benefitpredict/staging/wa-latest/wa-codes/website
~~~

The SHA256SUMS digest is 3f6dcd0fa5162e32142904d531c140a36f6ee68637928b1b53357bbf6bde0d52. Open http://127.0.0.1:8132/us/#NM/35001 and expand the county additions below the calculator. Use TX/48001 for historical prices. The CLI command is `bp-county STATE FIPS updates [CODE [PLAN_ID]]`. See [Python reader](../python/library.md) for explicit offline access to RC/library/STATE.

To rebuild, run scripts.additive_baseline as a module against the pinned mirrors into a fresh SSD directory. Check every files entry against RC/baseline.json before using it. The receipt includes timing, so use its fresh SHA and expect a different candidate receipt when timing changes. Never assemble over RC. Replay scripts.additive_parity with the new parent directory and baseline SHA. Use scripts.additive_catalog and scripts.additive_prices plus the discovery instructions for the retained sources. Reassemble from these exact verified exports with NEW and BASE_SHA set to the fresh parent directory and receipt digest.

~~~sh
.venv/bin/python -B -m scripts.additive_assemble "$NEW" "$BASE_SHA" --catalog /mnt/benefitpredict/staging/national-coverage/additive-catalog-rim3gx68 10c0ac672fc5075f3dfba5d64302ebccc1c6e5b84b1279dadf94f5a2bb7ae336 --prices /mnt/benefitpredict/staging/national-coverage/additive-prices-88wu_ocb 72bec45b58cbead6d14518783e24f7d0c27fe8b4de39b4962a6fe81731f39c25 --supplement /mnt/benefitpredict/staging/national-discovery/supplement-o5ncsa3h d1c108c8450159aab6667b0df62712baec308628903ab5d45aaebf32594d1290
~~~

Require additions-d2706279edc1c735da89b65e2ae597efb10a4ea33aa2f475ff3f9450a8a81bd4 and exact file maps. Rebuild engine/data/bundle.py, refresh asset hashes via scripts/wa_site_r2.py refresh-assets and pack scripts/us_static_r2.py with an unused name on the reserved volume. Repeat repository CI and browser.yml against the candidate server with TEST_ORIGIN and BP_RELEASE_MIRROR set to the loopback origin and /mnt/benefitpredict/staging. Use the local pinned care mirror in place of the hosted care fetch. Run tests/coverage-browser.cjs, tests/additive-browser.cjs and tests/restored-browser.cjs too.

## Verification boundaries

All 665,815 non-WA code partitions were compared to Parquet, including nested values. WA separately passed all site and reader hashes, all 624 shard checks and 1,248 reader samples. Installed Python preserved original fields for every plan and provider and matched 153 sampled price queries against 38dd31fb6. Row and index identity support the broader preservation claim. UI interactions, filter permutations and patient inputs were sampled. There is no claim of exhaustive personal estimate parity.

All 2,901 counties in 44 states with additions passed web, packaged JS and WASM replay and the installed Python readback. The three JS clients each rejected three corruptions. 86,816 premium checks passed, including 320 NY household values. Native Rust, Python extension and WASM age calculations covered 86,496 values. Household schedule lookup is separate. Linux checks included 558 Node tests, 1,947 Python passes with 87 passing subtests and zero skips, native, parity, offline, mobile and accessibility checks. Hosted OS matrices remain outside local verification.

Use the billing-reader/release binary for typed billing tests. The private optional-replay.sh records the tested paths. Run it from the worktree in a fresh reserved SSD TMPDIR using bash -e. The older benefitpredict-rates fixtures used by python/test_wheels.py are test inputs only. The candidate Python distribution is separately checked by the two installed reader replays above.

Additional delivery totals 99,056,613 bytes across web and library. The web index is 386,110 bytes. County content totals a median 19,840 bytes and maximum 1,571,924 bytes on demand. Pages is 27,686,687 bytes after splitting, with 37,006 national static R2 objects plus manifest. The full three-client replay took 56 seconds locally.

## Publication and rollback

1. Obtain explicit owner approval for disputed-key handling and release channels. Recheck live pins, license scans, CI, rollback identifiers and the approved file allowlist. Leave scheduled refresh paused.
2. Follow [hosting](hosting.md). Preserve existing R2 releases. Only the candidate.json added_files under r2/ belong under the corresponding immutable keys, stripping r2/. Upload the county files first and the index last. Serve .json.gz as application/gzip without Content-Encoding so browsers receive the hashed compressed bytes. Before merging to main, run `python3 -m scripts.additive_published --published --all` to verify every object, CORS and gzip handling. The Pages workflow checks the index and a sample of each kind before deployment. All 3,976 county objects and the index passed public verification. Use build/us-static/ship1/r2 and its matching pages directory for the static split. Never upload the working tree, candidate root, research reports, raw data or private metadata.
3. For the public rates dataset, stage a new revision based on the frozen public commit. Add only the declared library/ additions at state-relative paths and update the dataset card with dates, terms and scope. Run `python3 -m scripts.additive_hf_check --staged NEW_PUBLIC_COMMIT` before updating REVISION in src/benefitpredict/downloads.py. Then run `python3 -m scripts.additive_hf_check --published`, rebuild the 0.3.0 wheel and sdist, repeat installed checks and refresh the pinned receipts before tagging python-v0.3.0. The wheel pins verified public revision 566f7caac702f060b86d97da2228c095548adee7. Reader-only releases use the existing native 0.2.0 package and skip both native uploads. The JS data archive is 0.3.0-rc.1. Keep public installation examples on available releases until publication.
4. Switch the approved site last. Smoke test existing and additional lookups, empty results, privacy and offline recovery. Compare against the scorecard and stop on any unexplained loss.
5. To roll back, restore the previous Pages deployment, package defaults and dataset pointer to the pinned revision. Keep immutable data and old caches available for pinned readers. Verify original plan, price and WA samples. No private storage cleanup or scheduled refresh change is part of this release.
