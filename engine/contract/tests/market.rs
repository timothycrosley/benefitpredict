use benefitpredict_contract::execute_json;
use serde_json::{json, Value};

fn call(op: &str, input: &Value) -> Value {
    let req = json!({"schema_version":1,"operation":op,"input":input}).to_string();
    let response = execute_json(&req);
    assert_eq!(response, execute_json(&req));
    serde_json::from_str(&response).unwrap()
}

fn market() -> Value {
    json!({"state":"WA","county":"53033","revision":"fixture-v1","year":2027,
 "household":{"ages":[45,10],"months":2},
 "plans":[{"id":"a","name":"One","metal":"Gold","carrier":"Example",
 "premiums_cents":vec![10000;51],"details":{},"benefits":{
 "deductible":100,"oop_max":250,"rx_deductible":10,
 "family":{"deductible":150,"oop":300,"rxDeductible":15},
 "rules":{"pcp":{"ded":true,"coins":0.2},"rx1":{"ded":true,"copay":5}},
 "first":[{"rows":["pcp"],"count":1,"copay":0}]}}],
 "care":[{"service":"pcp","count":2,"allowed_cents":20000},
 {"service":"pcp","member":1,"count":2,"allowed_cents":20000},
 {"service":"rx_generic","allowed_cents":5000}]})
}
#[test]
fn embedded_and_ordered() {
    let mut m = market();
    let result = call("rank_plans", &m);
    let q = &result["result"][0];
    assert_eq!(q["annual_cost_cents"], 61500, "{q}");
    assert_eq!(q["worst_case_cents"], 70000);
    let parts = &q["breakdown"];
    assert_eq!(parts[1]["owe_cents"], 12000);
    assert_eq!(parts[3]["owe_cents"], 8000);
    assert_eq!(parts[4]["payment"]["deductible_cents"], 1000);
    assert_eq!(
        parts[4]["family_remaining"]["deductible_cents"],
        json!([0, 500])
    );
    m["plan_id"] = json!("a");
    assert_eq!(&call("estimate", &m)["result"], q);
}
#[test]
fn missing_is_not_zero() {
    let mut m = market();
    m["care"] = json!([{"service":"pcp"}]);
    let result = call("rank_plans", &m);
    let q = &result["result"][0];
    assert!(q["annual_cost_cents"].is_null());
    assert_eq!(q["issues"][0]["code"], "missing_price");
    m["plans"][0]["prices"] = json!({"pcp":{"allowed_cents":0,"provenance":{"basis":"fixture"}}});
    let result = call("rank_plans", &m);
    assert_eq!(result["result"][0]["care_cents"], 0);
    assert_eq!(
        result["result"][0]["breakdown"][0]["provenance"]["basis"],
        "fixture"
    );
}
#[test]
fn national_caps_and_prior() {
    let mut m = market();
    m["state"] = json!("AL");
    m["county"] = json!("01001");
    m["household"] = json!({"ages":[31],"prior":[{"deductible_cents":1000,"paid_cents":1500}]});
    m["plans"][0]["details"] =
        json!({"ded":[50,0],"max":[200,100],"annualCopayCaps":{"Specialist":15}});
    m["plans"][0]["benefits"] = json!({"Specialist":"25% up to $10 after deductible","Generic drugs":"20% after deductible with $5 total cap"});
    m["care"] = json!([{"service":"specialist","count":2,"allowed_cents":10000},{"service":"rx_generic","allowed_cents":5000}]);
    let result = call("rank_plans", &m);
    let q = &result["result"][0];
    assert_eq!(q["care_cents"], 6000, "{q}");
    assert_eq!(
        q["breakdown"][2]["member_remaining"]["room_cents"],
        json!([13000, 9500])
    );
    assert_eq!(q["worst_case_cents"], 148500);
}
#[test]
fn filter_and_batch() {
    let mut m = market();
    m["care"] = json!([]);
    let mut cat = m["plans"][0].clone();
    cat["metal"] = json!("Catastrophic");
    cat["id"] = json!("0");
    cat["zips"] = json!(["98101"]);
    m["plans"].as_array_mut().unwrap().push(cat);
    assert_eq!(call("rank_plans", &m)["error"]["code"], "missing_zip");
    m.as_object_mut().unwrap().remove("household");
    m["households"] = json!([{"ages":[29],"zip_code":"98101"},{"ages":[30],"zip_code":"98101"},{"ages":[29],"zip_code":"98102"}]);
    let result = call("simulate", &m);
    assert_eq!(result["result"][0][0]["id"], "0");
    assert_eq!(result["result"][1][0]["id"], "a");
    assert_eq!(result["result"][2][0]["id"], "a");
}
#[test]
fn reject_bad_inputs() {
    for (path, x) in [
        ("/county", json!("01001")),
        ("/year", json!(2028)),
        ("/plans/0/premiums_cents/3", json!(-1)),
        ("/care/1/member", json!(2)),
        ("/household/months", json!(0)),
        ("/household/ages/0", json!(121)),
    ] {
        let mut m = market();
        *m.pointer_mut(path).unwrap() = x;
        assert!(call("rank_plans", &m)["error"].is_object(), "{path}")
    }
}

#[test]
fn confirmed_wa_insulin() {
    let mut m = market();
    m["plans"][0]["benefits"]["rules"]["rx2"] = json!({"coins":0.5,"ded":true});
    m["care"] = json!([{"service":"rx2","allowed_cents":0,"insulin":true},
 {"service":"rx2","allowed_cents":3001,"insulin":true},
 {"service":"rx2","allowed_cents":18000,"count":2,"insulin":true}]);
    let result = call("rank_plans", &m);
    let q = &result["result"][0];
    assert_eq!(q["care_cents"], 8501, "{q}");
    assert_eq!(
        q["breakdown"][3]["member_remaining"]["deductible_cents"],
        json!([10000, 1000])
    );
    m["household"]["prior"] = json!([{"paid_cents":24000},{}]);
    assert_eq!(call("rank_plans", &m)["result"][0]["care_cents"], 1000);
    m["care"][0]["service"] = json!("pcp");
    assert_eq!(call("rank_plans", &m)["error"]["code"], "invalid_input");
}

#[test]
fn daily_copays_stop_at_filed_maximum() {
    let mut m = market();
    m["household"] = json!({"ages":[34]});
    m["plans"][0]["benefits"] = json!({"oop_max":11800,"deductible":0,"max_days":3,
 "rules":{"inpatient":{"copay":2500,"ded":false},"virtual":{"copay":15,"ded":false}},"assumed":["virtual"]});
    m["care"] = json!([{"service":"inpatient","allowed_cents":3000000,"days":10},{"service":"virtual","allowed_cents":20000}]);
    let result = call("rank_plans", &m);
    let q = &result["result"][0];
    assert_eq!(q["care_cents"], 751500);
    assert_eq!(q["breakdown"][0]["rule"]["charged_days"], 3);
    assert_eq!(q["breakdown"][1]["estimated_rule"], true);
    m["care"][1]["days"] = json!(3);
    assert_eq!(call("rank_plans", &m)["error"]["code"], "invalid_input");
}
#[test]
fn conflicting_price_metadata_and_subcent_rules() {
    let mut m = market();
    m["plans"][0]["prices"] = json!({"99213":{"allowed_cents":0,"provenance":{"county":"11001"}}});
    assert_eq!(call("rank_plans", &m)["error"]["code"], "invalid_input");
    m["plans"][0]["prices"] = json!({});
    m["plans"][0]["benefits"]["rules"]["rx1"]["copay"] = json!(1e-8);
    assert_eq!(call("rank_plans", &m)["result"][0]["status"], "incomplete");
}

#[test]
fn hospital_components_and_uncovered_cash() {
    let mut m = market();
    m["household"] = json!({"ages":[31]});
    m["plans"][0]["benefits"] = json!({"oop_max":500,"deductible":200,"rules":{
 "imaging":{"copay":15,"ded":false},"facility":{"copay":50,"ded":false},
 "lab":{"copay":10,"ded":false},"er":{"coins":0.1,"ded":false}},
 "hospital":{"lab":{"coins":0.5,"ded":false}}});
    m["care"] = json!([
 {"service":"imaging","allowed_cents":3000,"facility_cents":8000,"count":2},
 {"service":"lab","allowed_cents":2000,"facility_cents":16000},
 {"service":"er","allowed_cents":40000,"facility_cents":10000},
 {"service":"prescription","allowed_cents":30000,"uncovered":true,"cash_cents":10000}]);
    let result = call("rank_plans", &m);
    let q = &result["result"][0];
    let entries = q["breakdown"].as_array().unwrap();
    let charges: Vec<_> = entries
        .iter()
        .map(|x| x["owe_cents"].as_u64().unwrap())
        .collect();
    assert_eq!(charges, [1500, 5000, 1500, 5000, 8000, 5000, 10000]);
    assert_eq!(q["care_cents"], 36000);
    assert_eq!(q["worst_case_cents"], Value::Null);
    assert_eq!(entries[6]["member_remaining"]["room_cents"], json!([24000]));
    assert_eq!(
        entries[6]["member_remaining"]["deductible_cents"],
        json!([20000])
    );
    m["care"][3]["uncovered"] = json!(false);
    assert_eq!(call("rank_plans", &m)["error"]["code"], "invalid_input");
}

#[test]
fn protect_private_answers_and_reject_invalid_market_totals() {
    let mut m = market();
    m["household"]["no_federal"] = json!(true);
    let response = call("rank_plans", &m);
    assert!(response["result"][0]["assistance"].is_object());
    assert!(!response.to_string().contains("no_federal"));
    m["household"]["income_cents"] = json!(12_000_000);
    let excluded = call("rank_plans", &m);
    assert_eq!(excluded["result"][0]["assistance"]["status"], "ineligible");
    assert!(!excluded.to_string().contains("no_federal"));
    m["plans"][0]["premiums_cents"] = json!(vec![(1u64 << 53) - 1; 51]);
    assert_eq!(call("rank_plans", &m)["error"]["code"], "overflow");
    m["plans"][0]["prices"] = json!({"99213":{"code":"99214","allowed_cents":5000}});
    assert_eq!(call("rank_plans", &m)["error"]["code"], "invalid_input");
}

#[test]
fn limit_expanded_simulation_before_allocating_results() {
    let mut m = market();
    m["households"] = json!(vec![
        m.as_object_mut().unwrap().remove("household").unwrap();
        11
    ]);
    m["care"] = json!([{"service":"pcp","allowed_cents":1,"count":10000}]);
    assert_eq!(call("simulate", &m)["error"]["code"], "invalid_input");
}

#[test]
fn malformed_bytes_do_not_drop_the_next_request() {
    use std::{
        io::Write,
        process::{Command, Stdio},
    };
    let mut child = Command::new(env!("CARGO_BIN_EXE_bp-engine"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = child.stdin.take().unwrap();
    input.write_all(b"\xff\n").unwrap();
    writeln!(
        input,
        "{}",
        json!({"operation":"rank_plans","schema_version":1,"input":market()})
    )
    .unwrap();
    drop(input);
    let out = child.wait_with_output().unwrap();
    assert!(out.status.success());
    let rows: Vec<Value> = String::from_utf8(out.stdout)
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0]["error"]["code"], "invalid_input");
    assert_eq!(rows[1]["result"][0]["annual_cost_cents"], 61500);
}
