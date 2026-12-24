# BenefitPredict pricing engine

This experimental Rust workspace prices a sequence of covered claims for one
member using resolved plan terms. It has no runtime dependencies. The website,
MCP tools and published Python reader still use their existing implementations.

## Run the example

From the repository root with Rust, Cargo and Node.js 22 installed, run

```sh
export CARGO_TARGET_DIR="$PWD/build/engine-target"
cargo run --locked --manifest-path engine/Cargo.toml --example compare
cargo test --locked --manifest-path engine/Cargo.toml -- --nocapture
```

The [example](core/examples/compare.rs) compares two synthetic plans for a
$150 visit and a $3,000 claim. It uses a $25 copay for the visit. The second
claim meets the remaining deductible before coinsurance applies.

| Plan | Annual premiums | Member care costs | Total |
| --- | ---: | ---: | ---: |
| Lower deductible | $4,500 | $900 | $5,400 |
| Lower premium | $3,600 | $2,325 | $5,925 |

## Inputs and scope

- All money crossing the Rust API uses nonnegative integer `Cents`, including
  annual income. Convert dollar amounts from the Python reader once on input.
  Use a fraction such as `0.2` for coinsurance and a percentage such as `150.0`
  for income relative to the poverty guideline.
- `premium_for` accepts a selected rating area's band of optional rates, covered
  ages and a zero-based tier. It supports 51 age rates, 47 adult rates, eight
  household tiers or one individual rate. A missing required rate yields
  `None`. The caller selects the tier and decides who needs coverage.
- `policy::FEDERAL_2027` mirrors the parameters in the shared site code.
  `benchmark_credit` expects an already selected monthly benchmark, annual
  income and poverty percentage. Eligibility screening and state supplements
  remain outside this calculation.
- `cost_share` splits one allowed amount between the member and plan.
  `PlanYear::apply` updates remaining balances in billing order. For pharmacy
  claims, `None` means the medical deductible applies and `Some(Cents(0))`
  means a separate deductible has been met. Both use one out-of-pocket limit.
- `estimate` takes a copy of starting balances, a net monthly premium, a
  coverage period of 1–12 months and claims in that period. It returns new
  spending, premiums, their sum and ending balances. Supply only covered
  events with known prices and rules. Never treat an unknown result as zero.

The caller must resolve network and plan eligibility, service-specific rules,
first-visit exceptions, drug caps and allowed prices. The current model does
not handle family limits, separate out-of-pocket limits or uncovered charges.

## Verification

[Independent Rust cases](core/tests/pricing.rs) check arithmetic, missing
rates, invalid inputs and balance updates. The [parity test](core/tests/parity.rs)
runs a [deterministic Node generator](core/tests/reference.mjs) against the
checkout's [shared calculator](../site/app/engine.js) and [Washington claim
logic](../site/wa/king/engine.js). It checks 5,000 standalone claims and 100
sequences of 25 claims, including shared and separate pharmacy deductibles.
It also exercises premium bands, guideline regions, contribution thresholds
and partial years. Generated cases stay in memory. Agreement on these cases
does not validate policy eligibility or every plan design.
