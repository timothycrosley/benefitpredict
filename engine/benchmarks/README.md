# Offline workload v1

Build the release CLI and both adapters as in [conformance](../conformance/README.md), then run these commands at the checkout root on Linux with GNU time installed.

```sh
python3 engine/benchmarks/run.py
node engine/benchmarks/profile.mjs > build/engine-bench/profile.json
CARGO_TARGET_DIR="$PWD/build/engine-target" cargo run --locked --release --manifest-path engine/Cargo.toml --example profile < build/engine-bench/profile.json
```

[Workload definitions](workloads.json) apply to all runners. Read the two King County books from the hydrated site. Use 2027, one $150 primary event, a three-person household, no assistance. Compare a single offering, then all county offerings. Larger populations use just the named offering and deterministic adults aged 21 + (index modulo 44), 36, and one child aged index modulo 18. Send 100 households per request. Each warmed runner handles three repetitions per size. Verify ordered IDs, monthly premiums, care charges and annual totals against the JS projection for every iteration. The standalone claim checks liability. These projections supplement the stricter component conformance checks.

## Local observation

Linux x86-64 AMD Ryzen AI Max+ 395, rustc 1.100.0 release, Python 3.12.16, Node 22.23.4, WASM size optimization and LTO. WA plans SHA-256 a2f66a1d5d4f42ed3e8c97655a3842eeceb2d5c0a2809f102a89331aa2b9e0ca. Measured at fbd0ea444 before the explicit insulin event addition. Single process per runner. Times in milliseconds are medians of three loop averages, except one cold process launch including the first claim. Peak resident memory in KiB covers the child process only.

| Runner | Cold | Claim | Household | County | 1k | 10k | 100k | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| JavaScript | 72.69 | .0130 | .0228 | .848 | 2.92 | 13.58 | 151.72 | 73140 |
| Rust CLI | 1.26 | .0043 | .0300 | 1.502 | 7.54 | 84.57 | 820.40 | 5544 |
| Python native | 7.74 | .0072 | .0442 | 2.310 | 8.20 | 81.22 | 856.99 | 12092 |
| Node WASM | 81.13 | .0323 | .0952 | 4.018 | 17.64 | 165.34 | 1748.13 | 100628 |

The clock includes transport, runner JSON, calculation and response. Parent encoding and decoding are recorded separately in build/engine-bench/results.json with environment details. Downloads are excluded. The JS projection returns 22,213,000 bytes in the largest run compared with 121,057,000 including detailed explanations in the Rust-backed runs. This is a throughput test of these particular interfaces. It cannot isolate language speed or predict speeds with full county simulations or assistance.

The 200-iteration release profile on a 100-person batch measured 1.876 ms including envelope handling initially. Borrowing unmodified schedules and moving result objects into the envelope reduced this to .740 ms with the same response size. Post-change means were .024 ms parsing, .471 ms validating, calculating and allocating, .103 ms serializing results and .109 ms disposing of them. These component probes exclude envelope construction. One local read and normalization of both WA books took 2.74 ms. Background test activity and clock scaling can affect timings.

## Native call and thread measurements

Run `build/python-candidate-tools/bin/python -I engine/benchmarks/threads.py` after creating profile.json. This uses the installed PyO3 extension directly and verifies response bytes. With the review fixes, three repeated trials gave 107.3 ms median for 100,000 pre-encoded single claims. Repeating the same 100-household profile 1,000 times took 1020.5, 516.8, 268.1 and 170.6 ms median at one, two, four and eight workers respectively. These timings include the native JSON transport and byte comparisons. They exclude creating Python objects for each quote. The public simulation API therefore offers explicit workers and keeps a serial default.

For the full public interface, run `BENEFITPREDICT_CACHE="$PWD/build/sdk-test" build/python-candidate-tools/bin/python -I engine/benchmarks/sdk.py` with a cached WA release. The measurement includes county reading, building requests, computing, decoding and materializing Python estimates. On the same machine the cache handle opened in 0.21 ms. Ranking 51 plans each for 1,000 households in batches of 16 took median 1.654 s, 1.283 s and 1.293 s for one, two and four workers respectively. Every ordered plan ID, status and annual cost agreed. More than two workers did not improve this end-to-end measurement.

For arithmetic alone run `cargo run --locked --release --manifest-path engine/Cargo.toml --example claim_bench` with CARGO_TARGET_DIR set as above. Using the single workload, three one-million-call runs returned 13.02, 13.05 and 12.90 ns per claim on the local CPU. The loop verifies accumulated liability and uses optimizer barriers on inputs and outputs. It excludes all market processing, loading, allocation of quotes, foreign calls and JSON.

## Interleaved Python markets

A separate comparison used 64 synthetic households alternating between King
and Pierce counties in the cached 2027 WA Parquet release. Each had one adult
aged 24 + (index modulo 25), 1 + (index modulo 12) months of coverage and one
$150 allowed primary care visit. With one worker and batches of 16, the reader
at 833ea04c4 loaded 64 markets and made 64 native calls. Grouping within each
batch and retaining eight recent locations reduced that to two loads and
eight calls. All 3,506 ordered estimates, including their breakdowns, matched.

Median elapsed time over three local runs fell from 2.675 s to 0.210 s.
Both measurements include Python result construction and call counters.
Other tests were running concurrently. The savings depend on repeated
locations and do not change the JSON protocol or the single-offering
measurements above.
