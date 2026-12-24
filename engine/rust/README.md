# BenefitPredict

Query plans, premiums and practice prices across all 50 states and DC.
Install the data helper with Node 22+ in your project, then run from that
directory. For offline data use `Market::read` with a saved county snapshot.
Keep revision and evidence with results. A network match alone cannot
confirm active participation.

```sh
npm install https://benefitpredict.org/guides/benefitpredict-data.tgz
cargo add benefitpredict@0.2.0-rc.1
```

## Read a county

```rust,no_run
use benefitpredict::market::Market;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let book = Market::download(
        "node_modules/benefitpredict-data/cli.mjs",
        "DC", "11001", 2026, "99213", None,
    )?;
    println!("{} plans, {} rates", book.plans.len(), book.prices.len());
    for plan in &book.plans {
        if let Some(rate) = book.prices_for(&plan.id)
            .find(|r| r.basis == "negotiated")
        {
            println!("{} | {} | {:?} cents", plan.name, rate.provider, rate.cents);
            break;
        }
    }
    Ok(())
}
```

The crate also provides pricing rules, policy tables and a JSON Lines command.
Calculations perform no network requests.

## Price a claim

Amounts are integer US cents. The coinsurance fraction applies after the
deductible in this synthetic example.

```rust
use benefitpredict::{cost_share, Benefit, Cents, Claim, Deductible};

let claim = Claim {
    allowed: Cents(12_500),
    deductible: Deductible::Medical,
    benefit: Benefit::Coinsurance(0.20),
};
let split = cost_share(claim, Cents(2_500), Cents(8_000)).unwrap();
assert_eq!(split.owe, Cents(4_500));
assert_eq!(split.plan_pays, Cents(8_000));
```

Use [PlanYear] to carry balances between claims, [estimate] for a sequence
with premiums, and [household] for family and pharmacy balances.

## Rank plans

Add `serde_json` to construct structured inputs. Provide all local offerings
before filtering results. These fictional plans use single-person rates and
no care or assistance. Omit income to compare gross premiums.

```rust
use benefitpredict::calculate;
use serde_json::json;

let quotes = calculate("rank_plans", json!({
    "state":"WA", "county":"53033", "year":2027, "revision":"example",
    "household":{"ages":[35]},
    "plans":[
        {"id":"a","name":"A","carrier":"Example","metal":"Gold","premiums_cents":[35000]},
        {"id":"b","name":"B","carrier":"Example","metal":"Bronze","premiums_cents":[25000]}
    ]
}))?;
assert_eq!(quotes[0]["id"], "b");
assert_eq!(quotes[0]["annual_cost_cents"], 300000);
# Ok::<(), benefitpredict::Issue>(())
```

[calculate] supports `rank_plans`, `estimate`, `simulate`, `cost_share`,
`premium_for` and `annual_total`. For an existing v1 envelope use
[execute_json] or pipe one request per line to `bp-engine` after running
`cargo install benefitpredict --version 0.2.0-rc.1 --locked`.

Read the [input specification](https://github.com/timothycrosley/benefitpredict/tree/main/engine/spec)
before interpreting results. The reader loads a user-selected catalog file.
Check status and issues on each quote. Missing evidence can leave costs
unknown. Estimates depend on supplied coverage, benefit schedules, prices
and eligibility assumptions. Assistance is limited to supported 2027
markets. Confirm terms with the insurer or exchange. Keep household inputs
and results private.
