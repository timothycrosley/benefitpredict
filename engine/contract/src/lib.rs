//! Portable v1 engine facade. Keep transports and catalog fetching outside this crate.
#![forbid(unsafe_code)]
pub mod assistance;
mod care;
mod rank;

use benefitpredict_core::{
    annual_total, cost_share, premium_for, Benefit, Cents, Claim, Deductible,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

const JS_MAX: u64 = (1 << 53) - 1;
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Serialize)]
pub struct Issue {
    pub code: &'static str,
    pub message: String,
}
type Result<T> = std::result::Result<T, Issue>;

fn issue(code: &'static str, message: impl Into<String>) -> Issue {
    Issue {
        code,
        message: message.into(),
    }
}
fn invalid(message: impl Into<String>) -> Issue {
    issue("invalid_input", message)
}
fn overflow() -> Issue {
    issue("overflow", "Amount outside the supported cent range")
}
fn checked(amount: u64) -> Result<u64> {
    if amount <= JS_MAX {
        Ok(amount)
    } else {
        Err(overflow())
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    schema_version: u32,
    operation: String,
    input: Value,
}

fn decode<T: serde::de::DeserializeOwned>(v: Value) -> Result<T> {
    serde_json::from_value(v).map_err(|_| invalid("Invalid, unknown or missing input field"))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ShareInput {
    allowed_cents: u64,
    remaining_cents: u64,
    room_cents: u64,
    deductible: bool,
    copay_cents: Option<u64>,
    coinsurance: Option<f64>,
    #[serde(default = "one")]
    days: u16,
}
fn one() -> u16 {
    1
}

fn share(input: ShareInput) -> Result<Value> {
    let benefit = match (input.copay_cents, input.coinsurance) {
        (Some(n), None) if input.days > 0 => Benefit::Copay {
            daily: Cents(checked(n)?),
            days: input.days,
        },
        (None, Some(rate)) if input.days == 1 && (0.0..=1.0).contains(&rate) => {
            Benefit::Coinsurance(rate)
        }
        _ => {
            return Err(invalid(
                "Supply exactly one valid benefit. Days apply only to a daily copay",
            ))
        }
    };
    let claim = Claim {
        allowed: Cents(checked(input.allowed_cents)?),
        deductible: if input.deductible {
            Deductible::Medical
        } else {
            Deductible::Waived
        },
        benefit,
    };
    let split = cost_share(
        claim,
        Cents(checked(input.remaining_cents)?),
        Cents(checked(input.room_cents)?),
    )
    .ok_or_else(overflow)?;
    Ok(
        json!({"deductible_cents":split.deductible.0,"copay_cents":split.copay.0,"coinsurance_cents":split.coinsurance.0,
        "owe_cents":split.owe.0,"plan_pays_cents":split.plan_pays.0,"limited":split.limited}),
    )
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PremiumInput {
    premiums_cents: Vec<Option<u64>>,
    ages: Vec<u8>,
    #[serde(default)]
    tier: usize,
}
fn ages_valid(ages: &[u8]) -> bool {
    (1..=99).contains(&ages.len()) && ages.iter().all(|&a| a <= 120)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct TotalInput {
    monthly_cents: u64,
    care_cents: u64,
    months: u8,
}

/// Run a v1 calculation directly on structured input without JSON text encoding.
pub fn calculate(operation: &str, input: Value) -> Result<Value> {
    dispatch(Request {
        schema_version: 1,
        operation: operation.into(),
        input,
    })
}

pub fn dispatch(req: Request) -> Result<Value> {
    if req.schema_version != 1 {
        return Err(issue("unsupported_version", "Expected schema version 1"));
    }
    match req.operation.as_str() {
        "estimate" | "rank_plans" | "simulate" => rank::execute(&req.operation, req.input),
        "cost_share" => share(decode(req.input)?),
        "premium_for" => {
            let p: PremiumInput = decode(req.input)?;
            if !ages_valid(&p.ages)
                || !matches!(p.premiums_cents.len(), 1 | 8 | 47 | 51)
                || p.tier > 7
            {
                return Err(invalid("Invalid age, band or tier"));
            }
            let rates = p
                .premiums_cents
                .into_iter()
                .map(|n| n.map(|v| checked(v).map(Cents)).transpose())
                .collect::<Result<Vec<_>>>()?;
            let value = premium_for(&rates, &p.ages, p.tier)
                .ok_or_else(|| issue("missing_price", "No applicable premium"))?;
            Ok(json!({"monthly_cents":checked(value.0)?}))
        }
        "annual_total" => {
            let t: TotalInput = decode(req.input)?;
            if !(1..=12).contains(&t.months) {
                return Err(invalid("Months must be 1 to 12"));
            }
            let n = annual_total(
                Cents(checked(t.monthly_cents)?),
                Cents(checked(t.care_cents)?),
                t.months,
            )
            .ok_or_else(overflow)?;
            Ok(json!({"total_cents":checked(n.0)?}))
        }
        _ => Err(issue(
            "unsupported_operation",
            "Unsupported calculation operation",
        )),
    }
}

/// One request in, one response out. Never substitute an amount for a failure.
pub fn execute_json(request: &str) -> String {
    let result = serde_json::from_str(request)
        .map_err(|_| invalid("Invalid v1 request"))
        .and_then(dispatch);
    match result {
        Ok(v) => {
            // Move a large simulation result directly into the envelope.
            let mut output = json!({"schema_version":1,"engine_version":VERSION});
            output["result"] = v;
            output
        }
        Err(e) => json!({"schema_version":1,"engine_version":VERSION,"error":e}),
    }
    .to_string()
}

/// Resolve a county and ZIP-selected rate band. Mirrors MCP household tier ordering.
pub fn monthly(plan: &Value, ages: &[u8]) -> Option<u64> {
    raw_monthly(plan, ages).filter(|n| *n <= JS_MAX)
}

fn raw_monthly(plan: &Value, ages: &[u8]) -> Option<u64> {
    if !ages_valid(ages) {
        return None;
    }
    let band = plan["premiums_cents"].as_array()?;
    let tier = if band.len() == 8 {
        let adults = ages.iter().filter(|&&a| a >= 21).count();
        if adults > 2 {
            return None;
        }
        let kids = (ages.len() - adults.max(1)).min(3);
        match (adults, kids) {
            (2, 0) => 1,
            (2, n) => 4 + n,
            (_, 0) => 0,
            (_, n) => 1 + n,
        }
    } else {
        0
    };
    let rates: Vec<_> = band.iter().map(|v| v.as_u64().map(Cents)).collect();
    premium_for(&rates, ages, tier).map(|n| n.0)
}
