# Local engine progress

Started on codex/rust-pricing-engine at 78fbde2e3. See [handoff](REPORT.md) and [market coverage](MARKETS.md) for the final review. Local only. Preserve the released reader and the production website.

Baseline verified with CARGO_TARGET_DIR=$PWD/build/engine-target and cargo test --locked --offline --manifest-path engine/Cargo.toml -- --nocapture. Six independent tests and one JS comparison passed with 5000 claims, 100 ordered years, 224 premium cases, 20 guidelines, 84 credits and 14 totals. The compare example returned 5400 and 5925 dollars.

## Starting inventory

See spec/wire.md for the shared v1 boundary. Rust owns calculations and error semantics. Separate optional wrappers keep build dependencies out of the data reader and core.

| Feature | Initial status | Next verification |
| --- | --- | --- |
| Single-member primitives | Partial, baseline tested | Portable vectors and exhaustive bounds |
| Household, WA and national catalog calculations | Pending | Real WA, DC and other released plan comparisons |
| Policy versions | Partial, hardcoded | Source validation and direct JS comparison |
| Python native and WASM | Pending | Clean installation and SDK tests |
| Candidate website and MCP | Pending | Explicit opt-in with legacy paths tested |
| Release gates and benchmarks | Pending | Full local suites on final candidate |

## Household ledgers

After c44aca745, ran cargo test --release --offline --locked --manifest-path engine/Cargo.toml --test bounds -- --nocapture. Three tests passed including 5,151,505 bounded single events and 98,304 ordered family sequences. Finite checks only. The ledgers support shared and separate pharmacy limits, aggregate and embedded deductibles, prior spending and capped shares. Catalog interpretation and cross-interface parity remain separate gates.

## V1 comparison and differential checks

Local rank_plans, estimate and simulate now consume normalized plans. See spec/wire.md. Five market tests passed with cargo test --manifest-path engine/Cargo.toml --locked --offline --test market. With the SDK adapter, 2027 ages 34/36/5, four $150 primary visits and two $250 specialist visits, no income, the local Rust CLI returned complete estimates for 51/51 King, 135/135 Harris and 12/22 DC offerings after removing catastrophic plans. Ten DC premiums are missing. At $85k DC assistance was unavailable and all DC totals stayed null. King and Harris first estimates were 235204 and 246376 cents respectively. Synthetic care assumptions only. See build/check-ranks.py and build/check-{WA,DC,TX}.json locally.

Initial differential gate passed separately for Rust release, installed native Python and WASM with node engine/conformance/run.mjs --engine NAME. Each passed 100009 cases, 80004 claims, 15001 premium, 5004 annual total including nine golden cases. Logs build/check-{rust,python,wasm}.log. Node child pipes require host mode here. This covers primitives only. Server port 8123 is in standard mode because the optional national overlay has not yet been built. Next run real market coverage, benchmarks, CI and final gates.

After 8ada3e88a, the --suite real check passed on Rust, Python and WASM for 2876 plans in 65 sampled county-years covering all states and DC. Each interface compared 1927 care sequences and required incomplete status on 949 unresolved care schedules. 97 missing premiums, overlapping the care counts. Observed non-null premium bands 8 and 51. See build/real-{rust,python,wasm}.log. The single-plan no-income comparison does not establish assisted household parity. See separate policy tests. Project drive host checks passed, 859 GiB available before the isolated browser overlay.

## Package and site milestones

Optional native Python 0.2.0, JS tarball, WASM and MCP adapters have installed and run locally. Browser staging is separate from site/. All four standard port 8123 suites passed. National static pack browser passed with 46 local responses. Node 551 passed and pytest 500 passed with seven skips before final review. Static split workflow running separately. See build/engine-gates. Hosted builds untested. Benchmarks at fbd0ea444 cover 100k simulations per runner, with details in benchmarks/README.md. Optional UniFFI bindings generated, Kotlin JVM compiled and matched the Rust 100-household profile. Swift compiler absent.

Independent review found an overcharge for WA 62650WA0020017 2027, age 34, one ten-day inpatient stay with $30000 allowed. Ignoring max_days charged $11800 instead of $7500. Fixed daily caps and added component checks. Also fixed subcent amounts silently becoming zero, conflicting price source metadata and absent inferred-rule warnings. Rerun adapters after this change.


## Final local review

The pricing, package and browser changes run through ceda2653f. See [report](REPORT.md) for installation, policy limits, verification, examples and outstanding rollout work. The final handoff commit can be resolved with `git log -1 -- engine/PROGRESS.md`. The original branch point was 78fbde2e3.

* 068e1f8d5 fixed daily copay caps, evidence checks, sub-cent amounts and inferred benefit reporting. 101257 default requests plus 2876 real-plan cases passed separately through Rust, Python native and Node WASM. The expanded default includes 1245 household assistance checks. The final schema pass validated 32 cases, policy tables and 2876 plan inputs.
* fa1dd93bf added optional mobile demos. Kotlin matched a real batch. Swift only generated. 285e2e4b7 added opt-in Python workers. The final wheels and clean source distribution each passed 16 tests. Full SDK measurements are in build/engine-bench/sdk.log.
* The agent review uncovered an obsolete missing-price fixture after Washington urgent visits acquired network evidence. The new test retains the missing-evidence assertions with a deliberately empty local service book and checks the actual observed price separately. The later build/engine-gates/mcp-final.log supersedes the earlier MCP failure at the end of js-final.log.
* Pages and scanner passed. 551 Node tests passed. Default pytest 501 passed, 8 skipped. Rebuilt local synthetic fixture readers and enabled the native wheel, 509 passed with no skips. Standard and split browser runs passed. All eight tiers in NY and VT passed the separate overlay checks. See build/engine-gates/candidate-browser.log.
* No remote changes, publication, ingestion runs, private household data or production switch. Remaining release decisions and coverage limits are in REPORT.md. The [Blood evaluation](../docs/alternative-engines/blood.md) is documentation only.

## Hospital and cash review

After 44e1ad453, added explicit uncovered cash and WA facility handling and tested 255 repeated hospital and uncovered sequences against the original JS over 51 eligible King plans. See wire.md for precedence. Both final Python archives rebuilt successfully after fetching the missing maturin dependency. The final logs are build/engine-gates/python-components.log and js-components.log, superseding the earlier build attempts. Kotlin host output matched the rebuilt release profile again. No production source or release was changed.

## Handoff

Final verified implementation 3cdde5f62, starting at 78fbde2e3, 22 local implementation and review commits. Documentation-only handoff follows. All mandatory local checks passed. The standard browser server was stopped after all four final reruns returned 0. All 509 pytest tests passed when the optional wheel and fixture binaries were enabled. The default run passed 501 with eight skips. Schema and CLI tests passed, as did replay of 1248 portable household cases from a standalone JSON Lines capture. Package sizes and report links checked. No tracked changes to site/ or generated artifacts. See [REPORT.md](REPORT.md) and [the discrepancy register](conformance/DISCREPANCIES.md) before any follow-up work.
