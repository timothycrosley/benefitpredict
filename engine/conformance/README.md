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

Set BP_PYTHON to the interpreter containing the native extension. The WASM command expects the output of node engine/js/build.mjs. The default suite consists of golden and synthetic checks. The first uses hand-calculated amounts, including a $25 deductible plus $20 on $100 remaining. The second runs 100,000 seed 20261224 cases against the live JavaScript primitives. For coinsurance we derive the cent component by subtracting deductible from rounded combined liability, since the reference returns fractional component cents. The plan pays the remainder. Flags compare strictly.

Each UTF-8 fixture line contains id, request and expected. Runners receive only request as one line on standard input and flush exactly one envelope per line in order. Do not wait for EOF. Reserve standard output for results. Any nonzero exit, missing or extra response, missing engine version, invalid envelope or mismatch fails verification. Expected objects describe required fields recursively, arrays require equal length and order, primitives including null must match exactly. Additional object fields are allowed. Use --suite golden or --suite synthetic to select a subset. Generating and replaying vectors requires no Rust toolchain. Keep large captures out of version control and use only synthetic or approved public test inputs as discrepancies are printed.
