# Portable checks v1

Run from the project root after building the appropriate runner.

```sh
CARGO_TARGET_DIR=$PWD/build/engine-target cargo build --locked --release --manifest-path engine/Cargo.toml
node engine/conformance/run.mjs --engine rust --suite all
node engine/conformance/run.mjs --engine python
node engine/conformance/run.mjs --engine wasm
node engine/conformance/run.mjs --emit > build/cases.jsonl
node engine/conformance/run.mjs --runner /absolute/path/to/executable --replay build/cases.jsonl
```

Set BP_PYTHON to the interpreter containing the native extension. The WASM command expects the output of node engine/js/build.mjs. The default suite includes golden and synthetic checks. The first uses hand-calculated amounts, including a $25 deductible plus $20 on $100 remaining. The second runs 100,000 seed 20261224 cases against the live JavaScript primitives. For coinsurance we derive the cent component by subtracting deductible from rounded combined liability, since the reference returns fractional component cents. The plan pays the remainder. Flags compare strictly.

Each UTF-8 fixture line contains id, request and expected. Runners receive only request as one line on standard input and flush exactly one envelope per line in order. Do not wait for EOF. Reserve standard output for results. Any nonzero exit, missing or extra response, missing engine version, invalid envelope or mismatch fails verification. Expected objects describe required fields recursively, arrays require equal length and order, primitives including null must match exactly. Additional object fields are allowed. Use --suite golden or --suite synthetic to select a subset. Generating and replaying vectors requires no Rust toolchain. Keep large captures out of version control and use only synthetic or approved public test inputs as discrepancies are printed.

Use --suite real with the hydrated WA cache for public website comparisons. It selects one loaded county per market and year and one ZIP or rating prefix where required. Age 28, no income, $150 primary visits four times then $250 specialist visits twice. Per plan it compares gross and net premium, policy version and assistance status against the no-assistance scenario. It checks liability and deductible credits on each reference-priced event and totals. Unpriced care is checked for explicit incompleteness. Logs count unpriced care and missing premiums independently, so the two groups can overlap. Real fixtures are separate from the portable default to keep ordinary CI independent of public downloads.

The default suite also includes --suite household. It reuses the independent JavaScript policy inputs for 1245 Silver estimates at income boundaries and in mixed households, with the full synthetic benchmark set submitted for each single-plan estimate. Three additional vectors check member and family ledger balances across two simulations, an unpriced request and a mixed market. The combined default suite contains 101257 cases. Repeat with --engine python and --engine wasm after rebuilding native and browser packages. A subset may deliberately exercise unavailable results. Passing means the expected status and specified fields matched.
