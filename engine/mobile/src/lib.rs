//! Experimental foreign bindings. Local calls only.
uniffi::setup_scaffolding!();

/// One v1 envelope. Decode result or error before reading amounts.
#[uniffi::export]
pub fn execute_json(request: String) -> String {
    benefitpredict_contract::execute_json(&request)
}

#[test]
fn zero_and_error_are_distinct() {
    let zero = execute_json(
        r#"{"schema_version":1,"operation":"annual_total","input":{"monthly_cents":0,"care_cents":0,"months":12}}"#.into(),
    );
    assert!(zero.contains(r#""total_cents":0"#));
    assert!(execute_json("{}".into()).contains(r#""error":"#));
}
