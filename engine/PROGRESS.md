# Local engine progress

Started on codex/rust-pricing-engine at 78fbde2e3. The goal is in the attached overnight prompt. Local only. Preserve the released reader and the production website.

Baseline verified with CARGO_TARGET_DIR=$PWD/build/engine-target and cargo test --locked --offline --manifest-path engine/Cargo.toml -- --nocapture. Six independent tests and one JS comparison passed with 5000 claims, 100 ordered years, 224 premium cases, 20 guidelines, 84 credits and 14 totals. The compare example returned 5400 and 5925 dollars.

## In progress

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
