# BenefitPredict local engineering handoff

December 24, 2026 · codex/rust-pricing-engine · base 78fbde2e3 · verified implementation 3cdde5f62

For the subsequent fixes, new checks and release status, see the [branch review](REVIEW.md). The numbers below record the earlier implementation.

## Result

The shared Rust calculator now handles real, offline household comparisons through Python and WebAssembly. The website and MCP experiments run alongside existing JavaScript. All work is local. [Progress and commit history](PROGRESS.md) tracks the milestones. Use `git log --oneline 78fbde2e3..HEAD` for the full local history. Published Python 0.1.0, hosted data, account settings and production assets remain unchanged. This is a candidate for review. A complete arithmetic result can still depend on uncertain eligibility, estimated benefits or prices that require confirmation.

Run this example in the [candidate Python environment](../python/README.md) after explicitly downloading WA once. The example uses invented shoppers and allowed amounts with real plan terms.

```python
import benefitpredict as bp

wa = bp.load("WA")
household = bp.Household("King", [34, 36, 5], income=85000)
care = bp.Care(events=[
    bp.Claim("pcp", allowed=150, count=4),
    bp.Claim("specialist", member=1, allowed=240, count=2),
])
quotes = wa.rank_plans(household, care, year=2027)
if quotes:
    print(quotes[0].explain())
```

For plan 18581WA0140003, gross $896.25 less estimated monthly assistance of $724.58 gave $171.67 per month. Twelve premiums totaled $2,060.04 and care totaled $292. The first two complete annual estimates were **$2,352.04** and **$2,579.08**. The installed Python reader, candidate MCP WebAssembly comparison and original WA MCP calculation agreed. The [longer example](../python/examples/compare.py) also looks up one disclosed practice price, carries prior spending forward, varies income, compares DC and writes Parquet. The two input sources have distinct revision IDs. No rows were joined across releases.

## Evidence by interface

[Market-by-market results](MARKETS.md) include every sampled county and year. [Policy documentation](spec/assistance.md) separates current legal sources from implementation parity. [Technical specification](spec/operations.md) describes amounts, coverage and sequence semantics.

| Feature | Implemented and verified locally | Limits |
| --- | --- | --- |
| Premiums and explicit events | CLI, installed native Python and Node WASM passed the same 65 county-years across 50 states and DC | One sample county per available state-year. 2026 and 2027 availability differs. Direct Parquet exercises used WA and DC |
| Household pricing | Ordered care, individual and family accumulators, aggregate deductibles, separate Rx, prior credits, capped shares, intro visits, explicit insulin, inpatient days, uncovered cash options and WA hospital components | National terms and exclusions can be unresolved. Supply separate components in order or a supported WA facility amount |
| Assistance | 2027 threshold and policy checks, including WA, CA, MD, RI and VT. Screenings cover all states and DC | No 2026 aid. No 2027 credit model for CO, DC, NY or OR. Some programs are screening only. WA public Parquet omits alternate Silver schedules |
| Python | Data-only reader plus optional ABI3 extension, estimates, rankings, ordered simulation, workers, Parquet, Pandas, Polars, Arrow | Linux x86-64 Python 3.12 tested. A bare procedure or drug name does not establish a bill |
| JS and TypeScript | Packed ESM, strict TS 5.9, Node 22, Chromium, explicit pinned loading and offline snapshots. All 39 WA counties exercised for both years | WA network midpoints only on supported direct services. National events require supplied amounts or matching price evidence |
| Website | Explicit local overlay and worker, unchanged default app, gross premium comparisons, WA six-visit scenario, NY and VT tiers | Separate preview. No saved baskets, full aid UI, workplace logic, manual premium overrides or replacement offline app |
| MCP | Optional offline rank and estimate output, WA and DC tests, unchanged normal responses | Candidate excludes unsupported settings, drug substitutions and some manual inputs. Original tools retain these workflows |
| Mobile | UniFFI generated Swift and Kotlin, host JVM smoke and 100-household parity | Swift compile, device execution, Android and iOS distribution unverified |
| Future alternative | [Blood acceptance plan](../docs/alternative-engines/blood.md) with pinned sources | No Blood dependency or compiler test |

## Build and reproduce

Use stable Rust, Node 22, Python 3.12, uv, maturin, Playwright Chromium, axe-core and TypeScript 5.9. Run from the repository root. Follow AGENTS.md and local storage checks before any large operation. Build artifacts belong under ignored build paths. Existing approved caches suffice for these instructions. On this development host the JS build can use the locally extracted Fedora wasm32 toolchain. A rustup installation needs the wasm32-unknown-unknown target.

```sh
export CARGO_TARGET_DIR="$PWD/build/engine-target"
cargo build --manifest-path engine/Cargo.toml --release --locked
cargo run --manifest-path engine/Cargo.toml --locked --example compare
BENEFITPREDICT_TEST_WA_CATALOG=1 cargo test --manifest-path engine/Cargo.toml --locked --release -- --nocapture
cargo clippy --manifest-path engine/Cargo.toml --locked --all-targets -- -D warnings
cargo fmt --manifest-path engine/Cargo.toml --all -- --check

python3.12 -m venv build/engine-demo
. build/engine-demo/bin/activate
python -m pip install 'maturin>=1.9,<2' duckdb
python python/build_library.py
(cd engine && maturin build --locked --release --interpreter python --out ../build/python-candidate-dist)
python -m pip install --no-index --find-links build/python-library --find-links build/python-candidate-dist 'benefitpredict[native]==0.2.0'
python -I -m unittest discover -s tests -p 'test_python*.py'
export BP_PYTHON="$PWD/build/engine-demo/bin/python"
export BENEFITPREDICT_CACHE="$PWD/build/sdk-test"
python -I python/examples/compare.py --output build/engine-demo/comparisons.parquet

node engine/js/build.mjs
node engine/js/tests/install.mjs
node engine/js/tests/catalogs.mjs
node engine/js/tests/size.mjs
node --test engine/mcp/candidate.test.mjs
for mode in rust python wasm; do
  node engine/conformance/run.mjs --engine "$mode"
  node engine/conformance/run.mjs --engine "$mode" --suite real
done
uv run --no-project --with jsonschema==4.26.0 python engine/schemas/check.py --runner build/engine-target/release/bp-engine --real
```

The local cache path above contains WA and DC here. On a new machine [explicitly obtain them](../python/README.md) before running the example. Use a fresh output file. The [JS installation guide](js/README.md) includes the standalone npm install, Node and browser examples. See the [MCP command and request](../mcp/README.md#local-comparison-with-the-experimental-rust-engine) and [mobile commands](mobile/README.md).

```sh
python3 scripts/check_pages.py
.venv/bin/python -B scripts/build_procedure_vocab.py --validate --require-scanner
python3 -m scripts.care_publish --check-pins
node scripts/ai_guides.mjs --check
node --test tests/*.test.mjs
uv run --with pytest pytest -q
node engine/browser/stage.mjs
python3 scripts/wa_site_r2.py serve --port 8123
```

With that loopback server running, in another terminal run

```sh
node tests/browser.cjs
node tests/national-browser.cjs
node tests/state-workflows.cjs
node tests/offline-browser.cjs
node engine/browser/test.mjs
node engine/browser/server.mjs --wasm
```

Open [the local preview](http://127.0.0.1:8124/wa/king/) and select **Experimental Rust plan comparison**. The original calculator remains available. To reproduce the separate static-split run, use the [browser workflow](../.github/workflows/browser.yml) with a fresh output name and the approved volume. This checkout already has an isolated browser build. Do not overwrite it. The [candidate workflow](../.github/workflows/engine.yml) prepares PR and manual tests without publishing.

## Verification results

| Gate | Observation |
| --- | --- |
| Rust | 25 tests passed including five assistance and nine market tests. Formatting and Clippy clean. Baseline comparisons also retained |
| Finite bounds | 5,151,505 single events, 98,304 ordered sequences. Finite properties, no universal proof |
| Default conformance | Each interface passed 101,257 requests with seed 20261224. 80,004 share, 15,001 premium, 5,004 total, 1,245 estimate, one batch and two rank cases |
| Real fixtures | Each interface passed 2,876 expected outcomes. 1,927 care sequences compared, 949 unresolved care cases. 97 missing premiums counted separately |
| Assistance | 1,245 household cases with 7,242 priced offerings. 627 ratings in 11 local catalogs with 18 unavailable reduced-benefit schedules. Eligibility tables compared to source extraction |
| Schemas | 32 envelope cases, malformed responses, policy tables and all 2,876 sampled plans |
| Python | 16 tests passed on both final wheel and clean source installs. The clean data-only wheel run passed 12 and skipped four native tests. Adding the native wheel enabled all 16. Example completed in both environments |
| JS | Six isolated package tests, strict compilation, 22 DC quotes offline in Chromium, 612 repeated insulin comparisons, 255 hospital and uncovered sequences and 43 of 51 complete King visit-basket estimates |
| Repository | 551 Node tests passed. Default pytest 501 passed, eight skipped and five subtests passed. Optional native and synthetic reader fixture configuration 509 passed, five subtests passed, zero skips |
| Site | Pages 983,036,378 of 1,068,000,000 bytes, 285 vocabulary concepts passed scanner, care pins and AI guides passed. Standard four browser suites passed. National split checked 46 local responses and all seven workflow suites passed |
| Opt-in integrations | Four MCP tests passed. Browser gross premiums agreed for 51 King and 35 Benton plans and all eight tiers on 26 Addison and 73 Queens plans. Worker failure visible, original calculator operational. Scoped accessibility and network-blocked checks passed |

All counts describe tested inputs only. Tests that require unknown results verify that uncertainty survives transport. The standard build skips four native tests and four optional reader tests. To reproduce the additional test run using only synthetic reader inputs, set BP_STANDARD_READER and RC_INGEST to the compiled benefitpredict-ingest fixture executable, BP_BREADTH_READER to benefitpredict-breadth, then run `uv run --with pytest --with build/python-candidate-dist/*.whl pytest -q -rs`. Local logs are in build/engine-gates, build/check-*.log and build/real-*.log.

## Performance and artifacts

See [measured workloads](benchmarks/README.md) for versions, sizes, memory, computation, protocol overhead and caveats. In the single-offering 100,000-household workload the median runner times were 152 ms for the compact JavaScript reference, 820 ms Rust CLI, 857 ms Python native and 1,748 ms Node WASM. Output fields differ, with larger explanations in the Rust-backed runners. The later full Python API test priced 51,000 offerings in 1.28 s with two workers. Downloads were excluded.

* build/python-library and build/python-candidate-dist contain the local data wheel (48,631 bytes), native Linux wheel (498,903 bytes) and source archives.
* build/engine-wasm contains the 149,966-byte npm tarball. WASM occupies 334,841 bytes raw, 134,070 gzip and 111,701 Brotli. Across nine fresh Node runs median initialization was 2.22 ms, first call 1.48 ms, cached initialization 0.056 ms. See build/engine-wasm/size.json.
* build/engine-bench contains machine-readable timings. build/engine-browser is a disposable local preview. build/engine-mobile holds generated sources and the host demo. None belong in Git or Pages.

## Decisions and remaining work

Review the [discrepancy register](conformance/DISCREPANCIES.md) before widening exposure. Continue to require explicit service order, tier, coverage and price inputs wherever the release cannot establish them. Exact plan and provider joins, product-level formulary interpretation, automated facility fee discovery, referral and prior authorization checks, detailed state exceptions, optional rewards and non-marketplace workflows need additional evidence or adapter work before full calculator replacement. No new payment, tobacco or eligibility assumptions were added for unknown terms. The goal of complete feature parity with every existing UI workflow remains open.

Keep comparisons local. The opt-in browser panel creates no additional saved household fields or shared URLs. MCP preview requires offline mode. Treat any exported results and request JSON as sensitive. The source data and attribution rules are in the [dataset guide](../docs/rates-dataset.md). BenefitPredict labels and structure use CC BY 4.0. Underlying materials retain their own terms. CPT is a registered trademark of the American Medical Association.

Before a release, independently check policy and clinical benefit interpretations, replace unverified schedules with authorized source data, run the hosted platform matrix and review native wheel compatibility, distribution names and staged rollout. Decide whether to release the two Python distributions together and which opt-in comparisons to expand first. Any publication, remote action or production switch requires separate authorization.
