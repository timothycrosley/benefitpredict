//! Compare to the actual JS calculators, without checked-in generated fixtures.
use benefitpredict_core::policy::{Region, FEDERAL_2027};
use benefitpredict_core::{
    annual_total, cost_share, premium_for, Benefit, Cents, Claim, Deductible, PlanYear,
};
use serde_json::{from_value, Value};
use std::process::Command;

#[test]
fn browser_parity() {
    let output = Command::new("node")
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .arg("tests/reference.mjs")
        .output()
        .expect("Node.js is required to run the browser parity tests");
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let data: Value = serde_json::from_slice(&output.stdout).unwrap();
    for (name, cases) in data.as_object().unwrap() {
        let count = cases.as_array().unwrap().len();
        assert!(count > 0);
        println!("{name}: {count}");
    }
    for case in data["premiums"].as_array().unwrap() {
        let (band, ages, tier, expected): (Vec<Option<u64>>, Vec<u8>, usize, Option<u64>) =
            from_value(case.clone()).unwrap();
        let rates: Vec<_> = band.into_iter().map(|rate| rate.map(Cents)).collect();
        assert_eq!(
            premium_for(&rates, &ages, tier),
            expected.map(Cents),
            "{case}"
        );
    }
    for case in data["guidelines"].as_array().unwrap() {
        let (state, size, expected): (String, u16, u64) = from_value(case.clone()).unwrap();
        let region = match state.as_str() {
            "AK" => Region::Alaska,
            "HI" => Region::Hawaii,
            _ => Region::ContiguousAndDc,
        };
        assert_eq!(
            FEDERAL_2027.poverty_guideline(region, size),
            Cents(expected)
        );
    }
    for case in data["credits"].as_array().unwrap() {
        let (percent, income, share, credit): (f64, u64, Option<f64>, Option<u64>) =
            from_value(case.clone()).unwrap();
        match (FEDERAL_2027.expected_share(percent), share) {
            (Some(a), Some(b)) => assert!((a - b).abs() < 1e-14),
            (a, b) => assert_eq!(a, b),
        }
        assert_eq!(
            FEDERAL_2027.benchmark_credit(Cents(90123), Cents(income), percent),
            credit.map(Cents),
            "{case}"
        );
    }
    for case in data["totals"].as_array().unwrap() {
        let (months, expected): (u8, Option<u64>) = from_value(case.clone()).unwrap();
        assert_eq!(
            annual_total(Cents(13000), Cents(1481), months),
            expected.map(Cents)
        );
    }
    type Event = (u64, u64, u64, bool, u16, Option<u64>, f64, u64, u64, bool);
    for case in data["claims"].as_array().unwrap() {
        let (allowed, remaining, room, ded, days, copay, coins, toward, owe, limited): Event =
            from_value(case.clone()).unwrap();
        let event = Claim {
            allowed: Cents(allowed),
            deductible: if ded {
                Deductible::Medical
            } else {
                Deductible::Waived
            },
            benefit: match copay {
                Some(n) => Benefit::Copay {
                    daily: Cents(n),
                    days,
                },
                None => Benefit::Coinsurance(coins),
            },
        };
        let result = cost_share(event, Cents(remaining), Cents(room)).unwrap();
        assert_eq!(
            (result.deductible.0, result.owe.0, result.limited),
            (toward, owe, limited),
            "{case}"
        );
        assert_eq!(result.owe.0 + result.plan_pays.0, allowed);
        assert_eq!(
            result.deductible.0 + result.copay.0 + result.coinsurance.0,
            owe
        );
    }
    type Visit = (String, u64, u64, u64, u64, u64, u64);
    for case in data["years"].as_array().unwrap() {
        let (rx, events): (u64, Vec<Visit>) = from_value(case.clone()).unwrap();
        let mut year = PlanYear {
            medical_remaining: Cents(110000),
            pharmacy_remaining: (rx > 0).then_some(Cents(rx)),
            out_of_pocket_remaining: Cents(230000),
        };
        for (row, allowed, owe, paid, medical, pharmacy, oop) in events {
            let (deductible, benefit) = match row.as_str() {
                "primary" => (
                    Deductible::Waived,
                    Benefit::Copay {
                        daily: Cents(2500),
                        days: 1,
                    },
                ),
                "lab" => (Deductible::Medical, Benefit::Coinsurance(0.2)),
                "rx" => (
                    Deductible::Pharmacy,
                    Benefit::Copay {
                        daily: Cents(3000),
                        days: 1,
                    },
                ),
                _ => unreachable!(),
            };
            let q = year
                .apply(Claim {
                    allowed: Cents(allowed),
                    deductible,
                    benefit,
                })
                .unwrap();
            assert_eq!((q.owe.0, q.plan_pays.0), (owe, paid));
            assert_eq!(year.medical_remaining, Cents(110000 - medical));
            assert_eq!(
                year.pharmacy_remaining.unwrap_or_default(),
                Cents(rx - pharmacy)
            );
            assert_eq!(year.out_of_pocket_remaining, Cents(230000 - oop));
        }
    }
}
