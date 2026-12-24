//! Synthetic single-member example. Each plan has its own resolved terms.
use benefitpredict_core::{estimate, Benefit, Cents, Claim, Deductible, PlanYear};

fn main() {
    let mut plans = Vec::new();
    for (name, monthly, deductible, rate) in [
        ("Lower premium", 30000, 200000, 0.30),
        ("Lower deductible", 37500, 50000, 0.15),
    ] {
        let year = PlanYear {
            medical_remaining: Cents(deductible),
            pharmacy_remaining: None,
            out_of_pocket_remaining: Cents(500000),
        };
        let claims = [
            Claim {
                allowed: Cents(15000),
                deductible: Deductible::Waived,
                benefit: Benefit::Copay {
                    daily: Cents(2500),
                    days: 1,
                },
            },
            Claim {
                allowed: Cents(300000),
                deductible: Deductible::Medical,
                benefit: Benefit::Coinsurance(rate),
            },
        ];
        let quote = estimate(year, Cents(monthly), 12, claims).expect("valid sample");
        plans.push((name, quote));
    }
    plans.sort_by_key(|(_, quote)| quote.total);
    println!("Annual cost in US dollars");
    for (name, quote) in plans {
        println!(
            "{name}: ${:.2} premiums + ${:.2} care = ${:.2}",
            quote.premiums.0 as f64 / 100.,
            quote.care.0 as f64 / 100.,
            quote.total.0 as f64 / 100.
        );
    }
}
