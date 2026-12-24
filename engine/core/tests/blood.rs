//! Differential tests against the independently compiled Blood implementation.
use benefitpredict_core::{
    annual_total, estimate, premium_for, Benefit, Cents, Claim, Deductible, PlanYear,
};
use serde_json::{json, Value};
use std::{
    io::Write,
    process::{Command, Stdio},
};

fn ledger(y: PlanYear) -> Value {
    json!({"medical": y.medical_remaining.0, "pharmacy": y.pharmacy_remaining.map(|n| n.0),
        "room": y.out_of_pocket_remaining.0})
}

#[test]
#[ignore = "run engine/blood/check.sh with Blood installed"]
fn blood_matches_rust() {
    let mut inputs = Vec::new();
    let mut expected = Vec::new();
    let mut seed = 2027u32;
    let mut draw = |n: u32| {
        seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        u64::from((seed >> 4) % n)
    };
    for i in 0..2048 {
        let start = PlanYear {
            medical_remaining: Cents(if i % 4 == 0 { 0 } else { draw(50000) }),
            pharmacy_remaining: (i % 2 == 0).then(|| Cents(draw(10000))),
            out_of_pocket_remaining: Cents(if i % 17 == 0 { 0 } else { draw(250000) }),
        };
        let mut year = start;
        let mut claims = vec![];
        let mut events = vec![];
        let mut payments = vec![];
        for j in 0..(i % 9) {
            let bucket = draw(3);
            let allowed = match (i % 31, j) {
                (0, 0) => 1 << 53,
                (1, 0) => 0,
                (2, 0) => (1 << 53) - 1,
                _ => draw(100001),
            };
            let daily = (draw(2) == 0).then(|| {
                if i % 41 == 0 {
                    (1 << 53) - 1
                } else {
                    draw(7000)
                }
            });
            let days = if i % 41 == 0 {
                u16::MAX
            } else if i % 37 == 0 {
                0
            } else {
                1 + draw(5) as u16
            };
            let rate = [0., 0.05, 0.15, 0.2, 0.333, 0.5, 1., 1.1, -0.1][draw(9) as usize];
            let claim = Claim {
                allowed: Cents(allowed),
                deductible: [
                    Deductible::Waived,
                    Deductible::Medical,
                    Deductible::Pharmacy,
                ][bucket as usize],
                benefit: daily.map_or(Benefit::Coinsurance(rate), |n| Benefit::Copay {
                    daily: Cents(n),
                    days,
                }),
            };
            events.push(json!({"bucket":bucket, "allowed":allowed, "days":days, "daily":daily, "rate":rate}));
            claims.push(claim);
            payments.push(year.apply(claim).map(|p| {
                json!({
                    "deductible":p.deductible.0, "coinsurance":p.coinsurance.0, "copay":p.copay.0,
                    "owe":p.owe.0, "plan_pays":p.plan_pays.0, "limited":p.limited
                })
            }));
        }
        let months = (i % 14) as u8;
        let monthly = if i % 67 == 0 { u64::MAX } else { draw(150000) };
        let care = draw(1000000);
        let tier = draw(10) as usize;
        let len = [1, 8, 47, 51, 51, 51, 0, 46][i % 8];
        let ages = match i % 7 {
            0 => vec![],
            1 => vec![5, 16, 70, 20, 19],
            2 => vec![64, 14, 15, 18, 20, 21],
            3 => (0..10).map(|_| draw(22) as u8).collect(),
            4 => vec![20, 20, 20, 20, 0, 21, 64],
            _ => vec![draw(100) as u8],
        };
        let band: Vec<_> = (0..len)
            .map(|j| {
                if j == 0 && i % 7 == 1 || draw(13) == 0 {
                    None
                } else if i % 53 == 0 {
                    Some(u64::MAX)
                } else {
                    Some(draw(50000))
                }
            })
            .collect();
        let rates: Vec<_> = band.iter().map(|n| n.map(Cents)).collect();
        inputs.push(
            json!({"year":ledger(start),"claims":events,"monthly":monthly,"months":months,
            "care":care,"band":band,"ages":ages,"tier":tier}),
        );
        let quote = estimate(start, Cents(monthly), months, claims).map(|q| {
            json!({
                "premiums":q.premiums.0,"care":q.care.0,"total":q.total.0,"ending":ledger(q.ending)
            })
        });
        expected.push(
            json!({"payments":payments, "ending":ledger(year), "quote":quote,
            "total":annual_total(Cents(monthly), Cents(care), months).map(|n| n.0),
            "premium":premium_for(&rates, &ages, tier).map(|n| n.0)}),
        );
    }
    let mut child =
        Command::new(std::env::var_os("BP_BLOOD_RUNNER").expect("use engine/blood/check.sh"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(&serde_json::to_vec(&inputs).unwrap())
        .unwrap();
    let result = child.wait_with_output().unwrap();
    assert!(result.status.success());
    let lines = std::str::from_utf8(&result.stdout).unwrap();
    assert_eq!(lines.lines().count(), inputs.len());
    for (i, line) in lines.lines().enumerate() {
        assert_eq!(
            serde_json::from_str::<Value>(line).unwrap(),
            expected[i],
            "case {i}: {}",
            inputs[i]
        );
    }
}
