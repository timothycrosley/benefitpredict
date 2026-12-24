//! In-process primitive timing, separate from the JSON Lines harness.
use benefitpredict_core::{cost_share, Benefit, Cents, Claim, Deductible};
use std::{hint::black_box, time::Instant};

fn main() {
    let work: serde_json::Value =
        serde_json::from_str(include_str!("../../benchmarks/workloads.json")).unwrap();
    let input = &work["single"];
    let allowed = Cents(input["allowed_cents"].as_u64().unwrap());
    let claim = Claim {
        allowed,
        deductible: Deductible::Medical,
        benefit: Benefit::Coinsurance(input["coinsurance"].as_f64().unwrap()),
    };
    let remaining = Cents(input["remaining_cents"].as_u64().unwrap());
    let room = Cents(input["room_cents"].as_u64().unwrap());
    let count = 1_000_000;
    let mut ns = vec![];
    for _ in 0..work["repetitions"].as_u64().unwrap() {
        let now = Instant::now();
        let total: u64 = (0..count)
            .map(|_| {
                black_box(
                    cost_share(black_box(claim), black_box(remaining), black_box(room)).unwrap(),
                )
                .owe
                .0
            })
            .sum();
        ns.push(now.elapsed().as_nanos() as f64 / count as f64);
        assert_eq!(total, 7400 * count);
    }
    println!(
        "{}",
        serde_json::json!({"iterations":count,"ns_per_event":ns})
    );
}
