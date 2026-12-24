use benefitpredict_contract::{
    assistance::{apply, assistance, valid_plan},
    monthly,
};
use serde_json::{json, Value};
use std::process::Command;

fn plans() -> [Value; 2] {
    [50000,60000].map(|premium|json!({"metal":"Silver","premiums_cents":vec![premium;51],"details":{"ehb":1},"benefits":{"base":true}}))
}

#[test]
fn js_marketplace_and_apple_health() {
    let output = Command::new("node")
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .arg("tests/assistance-reference.mjs")
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let fixture: Value = serde_json::from_slice(&output.stdout).unwrap();
    let plans = fixture["plans"].as_array().unwrap();
    assert!(plans.iter().all(valid_plan));
    let cases = fixture["cases"].as_array().unwrap();
    let mut quotes = 0;
    for case in cases {
        let h = &case["h"];
        let a = assistance(case["state"].as_str().unwrap(), 2027, h, plans);
        let shoppers: Vec<_> = a["covered"]
            .as_array()
            .unwrap()
            .iter()
            .map(|i| h["ages"][i.as_u64().unwrap() as usize].as_u64().unwrap() as u8)
            .collect();
        assert_eq!(json!(shoppers), case["shoppers"], "{case} {a}");
        if case["blocked"] == true {
            assert_eq!(a["status"], "screening_only", "{case} {a}");
            assert_eq!(a["credit_cents"], Value::Null);
            continue;
        }
        assert_eq!(a["credit_cents"], case["federal"], "{case} {a}");
        assert_eq!(a["state_credit_cents"], case["local"], "{case} {a}");
        assert_eq!(a["variant"], case["variant"], "{case} {a}");
        if case["state"] == "WA" {
            assert_eq!(a["kids"], case["kids"]);
            assert_eq!(a["pregnant_count"], case["pregnant"]);
        }
        for (i, plan) in plans.iter().enumerate() {
            let gross = monthly(plan, &shoppers).unwrap();
            let adjusted = apply(&a, plan, gross);
            assert_eq!(adjusted["issues"], json!([]), "{case} {a}");
            assert_eq!(
                adjusted["monthly_premium_cents"], case["net"][i][0],
                "{case} {a}, plan {i}"
            );
            assert_eq!(
                adjusted["benefits"]["marker"], case["net"][i][1],
                "{case} {a}, plan {i}"
            );
            assert_eq!(
                adjusted["subsidy_cents"].as_u64().unwrap()
                    + adjusted["monthly_premium_cents"].as_u64().unwrap(),
                gross
            );
            quotes += 1;
        }
    }
    println!(
        "{} household scenarios and {quotes} priced offerings compared",
        cases.len()
    );
    assert_eq!(
        fixture["levels"],
        serde_json::from_str::<Value>(include_str!("../../policies/screening-2027.json")).unwrap()
    );
    // mcp/catalog.mjs passes annual dollars into a monthly comparison.
    assert!(fixture["guide"].as_array().unwrap().iter().any(|row| row
        .as_str()
        .unwrap()
        .starts_with("Adults")
        && row.as_str().unwrap().contains("Above")));
    assert!(fixture["normalized"]
        .as_array()
        .unwrap()
        .iter()
        .any(|row| row.as_str().unwrap().starts_with("Adults")
            && row.as_str().unwrap().contains("Within")));
}

#[test]
fn independent_federal_and_state_examples() {
    let h = json!({"ages":[40],"income_cents":3192000});
    // $31,920 = 200% FPL. 6.78% annual contribution = $180.348/month.
    let aid = assistance("TX", 2027, &h, &plans());
    assert_eq!(aid["benchmark_cents"], 60000);
    assert_eq!(aid["credit_cents"], 41965);
    assert_eq!(aid["variant"], "05");
    let ca = assistance("CA", 2027, &h, &plans());
    // CA 5.28% contribution = $140.448 per month, $39.90 extra savings.
    assert_eq!(ca["state_credit_cents"], 3990);
    let md = assistance(
        "MD",
        2027,
        &json!({"ages":[18],"income_cents":3192000}),
        &plans(),
    );
    assert_eq!(md["state_credit_cents"], 18035);
    let wa = assistance("WA", 2027, &h, &plans());
    assert_eq!(wa["state_credit_cents"], 3500);
    let cascade = json!({"standard":true,"metal":"Gold","details":{"state_aid":true}});
    assert_eq!(apply(&wa, &cascade, 50000)["monthly_premium_cents"], 4535);
    assert_eq!(apply(&wa, &cascade, 40000)["monthly_premium_cents"], 0);
    assert_eq!(
        apply(
            &wa,
            &json!({"metal":"Silver","details":{"offExchange":true}}),
            50000
        )["monthly_premium_cents"],
        50000
    );
    let nonfederal = assistance(
        "WA",
        2027,
        &json!({"ages":[25],"no_federal":true,"income_cents":3192000}),
        &[],
    );
    assert_eq!(
        apply(
            &nonfederal,
            &json!({"standard":true,"metal":"Bronze"}),
            30000
        )["subsidy_cents"],
        18500
    );
}

#[test]
fn screening_mixed_members_and_no_income() {
    let h = json!({"ages":[40,40,7],"income_cents":5000000,"pregnancies":[{"age":40}]});
    let wa = assistance("WA", 2027, &h, &plans());
    assert_eq!(wa["covered"], json!([1]));
    assert_eq!(wa["kids"], 1);
    assert_eq!(wa["pregnant_count"], 1);
    let national = assistance("CA", 2027, &h, &plans());
    assert_eq!(national["covered"], json!([0, 1, 2]));
    assert_eq!(national["screening"]["pregnancy"]["status"], "within");
    let single = json!({"ages":[30],"income_cents":2000000});
    assert_eq!(
        assistance("CA", 2027, &single, &plans())["screening"]["members"][0]["status"],
        "within"
    );
    for (percent, status) in [
        (133, "within"),
        (134, "close"),
        (138, "close"),
        (139, "above"),
    ] {
        let h = json!({"ages":[30],"income_cents":15960*percent});
        assert_eq!(
            assistance("CA", 2027, &h, &plans())["screening"]["members"][0]["status"],
            status
        );
    }
    assert_eq!(
        assistance("WA", 2027, &json!({"ages":[40],"income_cents":null}), &[])["status"],
        "not_requested"
    );
    assert_eq!(
        assistance("WA", 2027, &json!({"ages":[40],"income_cents":0}), &[])["status"],
        "screening_only"
    );
    assert_eq!(
        assistance(
            "TX",
            2027,
            &json!({"ages":[65],"income_cents":3000000}),
            &plans()
        )["issues"][0]["code"],
        "medicare_check"
    );
}

#[test]
fn missing_and_malformed_data() {
    let h = json!({"ages":[40],"income_cents":3192000});
    for (state, year) in [
        ("TX", 2026),
        ("WA", 2026),
        ("WA", 2028),
        ("NY", 2027),
        ("CO", 2027),
        ("OR", 2027),
        ("DC", 2027),
    ] {
        let a = assistance(state, year, &h, &plans());
        assert_eq!(a["status"], "unavailable");
        assert!(apply(&a, &plans()[0], 50000)["monthly_premium_cents"].is_null());
    }
    let mut ps = plans().to_vec();
    ps.push(json!({"metal":"Silver","premiums_cents":null}));
    assert_eq!(
        assistance("WA", 2027, &h, &ps)["issues"][0]["code"],
        "missing_benchmark"
    );
    let a = assistance("CA", 2027, &h, &ps);
    assert_eq!(a["benchmark_cents"], 60000);
    let mut row = ps[0].clone();
    row["details"]["unverifiedCSR"] = json!(true);
    let reduced = apply(&a, &row, 50000);
    assert!(reduced["benefits"].is_null());
    assert_eq!(reduced["issues"][0]["code"], "missing_reduction");
    let unavailable = apply(&a, &json!({"metal":"Gold"}), 50000);
    assert!(unavailable["monthly_premium_cents"].is_null());
    assert_eq!(unavailable["issues"][0]["code"], "missing_ehb");
    for details in [
        json!({"ehb":-1}),
        json!({"ehb":1.1}),
        json!({"state_aid":1}),
        json!({"csr_designs":[]}),
        json!({"offExchange":"no"}),
    ] {
        assert!(!valid_plan(&json!({"details":details})));
    }
    let a = assistance("WA", 2027, &h, &plans());
    let missing = apply(
        &a,
        &json!({"metal":"Silver","details":{"csr":"standard"}}),
        50000,
    );
    assert!(missing["benefits"].is_null());
    assert_eq!(missing["issues"][0]["code"], "missing_reduction");
}

#[test]
fn js_released_financial_schedules() {
    let output = Command::new("node")
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .arg("tests/assistance-catalog.mjs")
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let markets: Vec<Value> = serde_json::from_slice(&output.stdout).unwrap();
    let mut offerings = 0;
    let mut missing = 0;
    for m in &markets {
        let state = m["state"].as_str().unwrap();
        let ages: Vec<u8> = serde_json::from_value(m["ages"].clone()).unwrap();
        let h = json!({"ages":ages,"income_cents":m["income"].as_u64().unwrap()*100});
        let plans = m["plans"].as_array().unwrap();
        assert!(!plans.is_empty());
        let aid = assistance(state, 2027, &h, plans);
        assert_eq!(aid["credit_cents"], m["credit"], "{state}");
        assert_eq!(aid["state_credit_cents"], m["state_credit"], "{state}");
        assert_eq!(aid["variant"], m["variant"], "{state}");
        for plan in plans {
            assert!(valid_plan(plan), "{state} {plan}");
            let Some(gross) = monthly(plan, &ages) else {
                assert!(plan["expected"]["premium"].is_null(), "{state} {plan}");
                continue;
            };
            offerings += 1;
            let adjusted = apply(&aid, plan, gross);
            let expected = &plan["expected"];
            assert_eq!(
                adjusted["monthly_premium_cents"], expected["premium"],
                "{state} {plan}"
            );
            if expected["missing"] == true {
                missing += 1;
                assert_eq!(
                    adjusted["issues"][0]["code"], "missing_reduction",
                    "{state} {plan}"
                );
            } else {
                assert_eq!(adjusted["issues"], json!([]), "{state} {plan}");
                for key in ["ded", "max", "deductible", "oop_max"] {
                    let terms = &adjusted[if state == "WA" { "benefits" } else { "details" }];
                    assert_eq!(terms[key], expected[key], "{state} {key} {plan}");
                }
            }
        }
    }
    println!(
        "{} released catalogs, {offerings} rated offerings, {missing} unavailable CSR schedules",
        markets.len()
    );
}
