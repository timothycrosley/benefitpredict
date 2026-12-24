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
