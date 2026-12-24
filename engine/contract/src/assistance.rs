//! Household assistance is evaluated once on the complete local catalog.
//! All public functions take validated v1 inputs. No exchange eligibility decisions.
use crate::monthly;
use benefitpredict_core::{
    policy::{Region, FEDERAL_2027},
    Cents,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{collections::BTreeMap, sync::OnceLock};

type Bands = Vec<[f64; 4]>;
type Screening = BTreeMap<String, [u16; 8]>;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Young {
    from_age: u8,
    stop_age: u8,
    maximum: f64,
    step: f64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Vermont {
    maximum_fpl: f64,
    percent: f64,
    maximum_csr_fpl: f64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Washington {
    adult_fpl: f64,
    child_fpl: f64,
    pregnancy_fpl: f64,
    cascade_per_member_cents: [(f64, u64); 2],
    without_federal_cents: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Policy {
    schema_version: u16,
    policy_version: String,
    year: u16,
    coverage: [String; 2],
    assistance: bool,
    scope: String,
    guidelines: String,
    contributions: String,
    screening: String,
    sources: BTreeMap<String, String>,
    unsupported_markets: Vec<String>,
    federal_fpl: [f64; 2],
    csr: [(f64, String, String); 3],
    screening_margin: u16,
    state_screening_only: BTreeMap<String, u16>,
    ca: Bands,
    md: Bands,
    md_young: Young,
    ri: Bands,
    ri_above_ceiling: f64,
    vt: Vermont,
    wa: Washington,
}

fn valid_bands(bands: &[[f64; 4]], first: f64, last: f64) -> bool {
    let mut boundary = first;
    for &[lo, hi, from, to] in bands {
        if lo != boundary
            || hi <= lo
            || !(0.0..=100.0).contains(&from)
            || !(from..=100.0).contains(&to)
        {
            return false;
        }
        boundary = hi;
    }
    boundary == last
}

fn parse_policy(raw: &str, rows: &str) -> Option<(Policy, Screening)> {
    let p: Policy = serde_json::from_str(raw).ok()?;
    let screens: Screening = serde_json::from_str(rows).ok()?;
    let valid = p.schema_version == 1
        && p.year == 2027
        && p.assistance
        && p.policy_version == "2027.1"
        && p.coverage == ["2027-01-01", "2027-12-31"]
        && !p.scope.is_empty()
        && p.guidelines == "guidelines-2027.json"
        && p.contributions == "contributions-2027.json"
        && p.screening == "screening-2027.json"
        && [
            "guidelines",
            "contributions",
            "screening",
            "benchmark",
            "credit",
            "WA",
            "apple_health",
            "RI",
            "VT",
            "MD",
            "CA",
        ]
        .iter()
        .all(|&key| {
            p.sources
                .get(key)
                .is_some_and(|s| s.starts_with("https://"))
        })
        && p.federal_fpl == [100., 400.]
        && p.csr.windows(2).all(|pair| pair[0].0 < pair[1].0)
        && p.csr.iter().all(|(threshold, num, wa)| {
            (100.0..=400.0).contains(threshold) && num.len() == 2 && wa.len() == 2
        })
        && valid_bands(&p.ca, 100., 200.)
        && valid_bands(&p.ri, 100., 200.)
        && valid_bands(&p.md, 100., 400.)
        && p.md_young.from_age < p.md_young.stop_age
        && (0.0..=100.0).contains(&p.md_young.maximum)
        && (0.0..=p.md_young.maximum).contains(&p.md_young.step)
        && (0.0..=100.0).contains(&p.ri_above_ceiling)
        && (0.0..=100.0).contains(&p.vt.percent)
        && (100.0..=400.0).contains(&p.vt.maximum_fpl)
        && (100.0..=p.vt.maximum_fpl).contains(&p.vt.maximum_csr_fpl)
        && [p.wa.adult_fpl, p.wa.child_fpl, p.wa.pregnancy_fpl]
            .iter()
            .all(|n| (100.0..=400.0).contains(n))
        && p.wa.cascade_per_member_cents[0].0 < p.wa.cascade_per_member_cents[1].0
        && p.wa.cascade_per_member_cents.iter().all(|&(fpl, rate)| {
            (100.0..=400.0).contains(&fpl) && rate <= p.wa.without_federal_cents
        })
        && p.wa.without_federal_cents <= crate::JS_MAX / 99
        && screens.len() == 51
        && p.screening_margin <= 100
        && screens.values().all(|row| {
            row[..5].iter().all(|v| (100..=400).contains(v)) && row[5..].iter().all(|v| *v <= 400)
        })
        && p.unsupported_markets
            .iter()
            .all(|state| screens.contains_key(state))
        && p.state_screening_only
            .iter()
            .all(|(state, level)| screens.contains_key(state) && (1..=1000).contains(level));
    valid.then_some((p, screens))
}

// Immutable, validated embedded data. Initialization is independent of all requests.
fn policy() -> Option<&'static (Policy, Screening)> {
    static RULES: OnceLock<Option<(Policy, Screening)>> = OnceLock::new();
    RULES
        .get_or_init(|| {
            parse_policy(
                include_str!("../../policies/2027.json"),
                include_str!("../../policies/screening-2027.json"),
            )
        })
        .as_ref()
}

fn guideline(state: &str, size: u16) -> f64 {
    let region = match state {
        "AK" => Region::Alaska,
        "HI" => Region::Hawaii,
        _ => Region::ContiguousAndDc,
    };
    FEDERAL_2027.poverty_guideline(region, size).0 as f64 / 100.
}

fn screening(
    levels: &[u16; 8],
    margin: u16,
    ages: &[u8],
    income: f64,
    line: f64,
    pregnancy_line: Option<f64>,
) -> Value {
    let classify = |limit: u16, base: f64| {
        if limit == 0 {
            return Value::Null;
        }
        let threshold = base * f64::from(limit) / 100.;
        let status = if income <= threshold {
            "within"
        } else if income <= base * f64::from(limit + margin) / 100. {
            "close"
        } else {
            "above"
        };
        json!({"limit_fpl":limit,"status":status})
    };
    let members: Vec<_> = ages
        .iter()
        .map(|&age| {
            let index = match age {
                0 => 0,
                1 => 1,
                2..=5 => 2,
                6..=18 => 3,
                19..=20 if levels[7] > 0 => 7,
                19..=64 => 6,
                _ => return Value::Null,
            };
            classify(levels[index], line)
        })
        .collect();
    json!({"members":members,"parent_or_caretaker":classify(levels[5],line),
        "pregnancy":pregnancy_line.map(|base|classify(levels[4],base))})
}

fn eligible_premium(plan: &Value, gross: u64) -> Option<u64> {
    let fraction = plan["details"]["ehb"].as_f64()?;
    (0.0..=1.0)
        .contains(&fraction)
        .then(|| (gross as f64 * fraction).round() as u64)
}

fn benchmark(plans: &[Value], ages: &[u8], wa: bool) -> Option<u64> {
    let (mut lowest, mut second) = (u64::MAX, u64::MAX);
    for plan in plans {
        if plan["metal"] != "Silver" || plan["details"]["offExchange"] == true {
            continue;
        }
        let amount = if wa {
            monthly(plan, ages)?
        } else if let Some(amount) = monthly(plan, ages).and_then(|n| eligible_premium(plan, n)) {
            amount
        } else {
            continue;
        };
        if amount < lowest {
            second = lowest;
            lowest = amount;
        } else if amount < second {
            second = amount;
        }
    }
    (second != u64::MAX).then_some(second)
}

fn interpolate(bands: &Bands, percent: f64) -> Option<f64> {
    let &[lo, hi, from, to] = bands.iter().find(|b| percent <= b[1])?;
    Some(from + ((to - from) * (percent - lo)) / (hi - lo))
}

fn supplement(
    p: &Policy,
    state: &str,
    percent: f64,
    income: f64,
    benchmark: u64,
    credit: u64,
    single_age: Option<u8>,
) -> u64 {
    let share = match state {
        "MD" => {
            let young = &p.md_young;
            let adjustment = single_age
                .filter(|age| (young.from_age..young.stop_age).contains(age))
                .map_or(0., |age| {
                    young
                        .maximum
                        .min(f64::from(young.stop_age - age) * young.step)
                });
            interpolate(&p.md, percent).map(|share| (share - adjustment).max(0.))
        }
        "RI" if percent > p.federal_fpl[1] => Some(p.ri_above_ceiling),
        "RI" if percent < p.ri.last().unwrap()[1] => interpolate(&p.ri, percent),
        "CA" => interpolate(&p.ca, percent),
        "VT" if percent <= p.vt.maximum_fpl => return (income * p.vt.percent / 12.).round() as u64,
        _ => None,
    };
    share.map_or(0, |share| {
        let combined = (benchmark as f64 - income * share / 12.).max(0.).round() as u64;
        combined.saturating_sub(credit)
    })
}

fn blocked(mut aid: Value, status: &str, code: &str, message: &str) -> Value {
    aid["status"] = json!(status);
    aid["credit_cents"] = Value::Null;
    aid["state_credit_cents"] = Value::Null;
    aid["issues"] = json!([{"code":code,"message":message}]);
    aid
}

fn excluded(mut aid: Value, reason: &str) -> Value {
    aid["status"] = json!("ineligible");
    aid["reason"] = json!(reason);
    aid
}

fn apple_health(
    wa: &Washington,
    ages: &[u8],
    pregnancies: &[Value],
    percent: f64,
    pregnancy_percent: f64,
    aid: &mut Value,
) -> Vec<usize> {
    let mut covered: Vec<_> = (0..ages.len())
        .filter(|&i| ages[i] >= 19 || percent > wa.child_fpl)
        .collect();
    aid["kids"] = json!(ages.len() - covered.len());
    let mut matched = 0;
    if pregnancy_percent <= wa.pregnancy_fpl {
        for pregnancy in pregnancies {
            if let Some(index) = covered
                .iter()
                .position(|&i| ages[i] >= 19 && pregnancy["age"] == ages[i])
            {
                covered.remove(index);
                matched += 1;
            }
        }
    }
    aid["pregnant_count"] = json!(matched);
    aid["medicaid"] = json!(
        percent <= wa.adult_fpl && !covered.is_empty() && covered.iter().all(|&i| ages[i] < 65)
    );
    covered
}

/// The caller selects the local offerings by county, rating area and ZIP before
/// calling this function. Plan display filters are applied only afterwards.
pub fn assistance(state: &str, year: u16, household: &Value, plans: &[Value]) -> Value {
    let ages: Vec<u8> = household["ages"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|v| u8::try_from(v.as_u64()?).ok())
        .collect();
    let mut covered: Vec<_> = (0..ages.len()).collect();
    let no_federal = household["no_federal"] == true;
    let mut aid = json!({"state":state,"year":year,"covered":covered,"status":"not_requested",
        "credit_cents":0,"state_credit_cents":0,"variant":null,"benchmark_cents":null,
        "fpl_percent":null,"no_federal":no_federal,"issues":[]});
    if household["income_cents"].is_null() {
        return aid;
    }
    let Some(income_cents) = household["income_cents"].as_u64() else {
        return blocked(aid, "unavailable", "invalid_input", "Invalid annual income");
    };
    let Some((p, screens)) = policy().filter(|(p, _)| p.year == year) else {
        return blocked(
            aid,
            "unavailable",
            "unsupported_policy",
            "No assistance policy for this year",
        );
    };
    let Some(levels) = screens.get(state) else {
        return blocked(
            aid,
            "unavailable",
            "unsupported_policy",
            "No policy for this market",
        );
    };
    let wa = state == "WA";
    let size = household["size"].as_u64().unwrap_or(ages.len() as u64);
    let pregnancies = household["pregnancies"]
        .as_array()
        .map_or(&[][..], Vec::as_slice);
    if ages.is_empty() || size < ages.len() as u64 || size > 99 || pregnancies.len() > 99 {
        return blocked(
            aid,
            "unavailable",
            "invalid_input",
            "Invalid household size or pregnancy count",
        );
    }
    let size = size as u16;
    let unborn = pregnancies
        .iter()
        .filter(|v| v["ended"] != true && (!wa || v["age"].as_u64().is_some_and(|a| a >= 19)))
        .count() as u16;
    let line = guideline(state, size);
    let pregnancy_line = guideline(state, size + unborn);
    let income = income_cents as f64 / 100.;
    let percent = if wa {
        income / line * 100.
    } else {
        income * 100. / line
    };
    aid["fpl_percent"] = json!(percent);
    aid["guideline_cents"] = json!(line as u64 * 100);
    if !wa {
        aid["screening"] = screening(
            levels,
            p.screening_margin,
            &ages,
            income,
            line,
            (unborn > 0).then_some(pregnancy_line),
        );
    }
    if let Some(limit) = p.state_screening_only.get(state) {
        aid["state_screening"] = json!({"limit_fpl":limit,"within":percent<=f64::from(*limit)});
    }
    if p.unsupported_markets.iter().any(|s| s == state) {
        return blocked(
            aid,
            "unavailable",
            "unsupported_policy",
            "Marketplace assistance unavailable for this market",
        );
    }
    if household["medicare_clear"] != true && ages.iter().any(|&age| age >= 65) {
        return blocked(
            aid,
            "screening_only",
            "medicare_check",
            "Confirm Marketplace enrollment for shoppers 65 or older",
        );
    }
    if wa {
        covered = apple_health(
            &p.wa,
            &ages,
            pregnancies,
            percent,
            income / pregnancy_line * 100.,
            &mut aid,
        );
        if covered.is_empty() {
            aid["nobody_left"] = json!(true);
            return blocked(
                aid,
                "screening_only",
                "apple_health",
                "All listed shoppers may have Apple Health. Gross premium covers everyone",
            );
        }
        aid["covered"] = json!(covered);
        if percent <= p.wa.adult_fpl && covered.iter().any(|&i| ages[i] >= 65) {
            return blocked(
                aid,
                "screening_only",
                "senior_check",
                "Confirm eligibility under older adult coverage rules",
            );
        }
    }
    if household["employer"] == true {
        return excluded(aid, "employer");
    }
    if no_federal {
        if wa && percent <= p.wa.cascade_per_member_cents[1].0 {
            aid["status"] = json!("estimated");
            aid["state_credit_cents"] = json!(p.wa.without_federal_cents * covered.len() as u64);
            return aid;
        }
        return excluded(aid, "no_federal");
    }
    if wa && percent <= p.wa.adult_fpl {
        return blocked(
            aid,
            "screening_only",
            "apple_health",
            "Confirm potential Apple Health coverage",
        );
    }
    let [floor, ceiling] = p.federal_fpl;
    if percent < floor || (percent > ceiling && state != "RI") {
        return excluded(aid, "income");
    }
    let shoppers: Vec<_> = covered.iter().map(|&i| ages[i]).collect();
    let Some(benchmark) = benchmark(plans, &shoppers, wa) else {
        return blocked(
            aid,
            "unavailable",
            "missing_benchmark",
            "Second local Silver benchmark could not be priced",
        );
    };
    let credit = if percent > ceiling {
        0
    } else {
        let Some(cents) =
            FEDERAL_2027.benchmark_credit(Cents(benchmark), Cents(income_cents), percent)
        else {
            return blocked(
                aid,
                "unavailable",
                "unsupported_policy",
                "Invalid benchmark or contribution table",
            );
        };
        cents.0
    };
    let state_credit = if wa {
        let rate =
            p.wa.cascade_per_member_cents
                .iter()
                .find(|&&(limit, _)| credit > 0 && percent <= limit);
        rate.map_or(0, |&(_, amount)| amount * shoppers.len() as u64)
    } else {
        supplement(
            p,
            state,
            percent,
            income,
            benchmark,
            credit,
            (size == 1).then_some(ages[0]),
        )
    };
    if let Some((_, national, local)) = p.csr.iter().find(|(limit, _, _)| percent <= *limit) {
        if state != "VT" || percent <= p.vt.maximum_csr_fpl {
            aid["variant"] = json!(if wa { local } else { national });
        }
    }
    aid["benchmark_cents"] = json!(benchmark);
    aid["credit_cents"] = json!(credit);
    aid["state_credit_cents"] = json!(state_credit);
    aid["status"] = json!("estimated");
    aid
}

/// Apply a household estimate to a single offering. The household credit can
/// exceed a plan's premium. The actual discount never does.
pub fn apply(aid: &Value, plan: &Value, gross_cents: u64) -> Value {
    let wa = aid["state"] == "WA";
    let mut details = plan["details"].clone();
    let mut benefits = &plan["benefits"];
    let mut issues = aid["issues"].as_array().cloned().unwrap_or_default();
    let exchange = details["offExchange"] != true && plan["metal"] != "Catastrophic";
    if let Some(csr) = aid["variant"]
        .as_str()
        .filter(|_| exchange && plan["metal"] == "Silver")
    {
        let mut missing = false;
        if wa {
            let design = &plan["details"]["csr_designs"][csr];
            if design.is_object() && matches!(details["csr"].as_str(), Some("standard" | "limits"))
            {
                benefits = design;
            } else {
                missing = true;
            }
        } else if let Some(change) = plan["details"]["variants"][csr]
            .as_object()
            .filter(|_| details["unverifiedCSR"] != true)
        {
            if let Some(target) = details.as_object_mut() {
                target.extend(change.clone());
                target.insert("suffix".into(), json!(csr));
            }
            if let Some(reduced) = change.get("benefits") {
                benefits = reduced;
            }
        } else {
            missing = true;
        }
        if missing {
            issues.push(
                json!({"code":"missing_reduction","message":"Reduced Silver benefits unavailable"}),
            );
            benefits = &Value::Null;
            if let Some(obj) = details.as_object_mut() {
                for key in ["limits", "benefits", "family", "ded", "max", "examples"] {
                    obj.remove(key);
                }
                obj.insert("missingReduction".into(), json!(true));
            }
        }
    }
    let federal = aid["credit_cents"].as_u64();
    let state = aid["state_credit_cents"].as_u64();
    let cascade = details["state_aid"] == true
        || (aid["no_federal"] == true && plan["standard"] == true && plan["metal"] == "Bronze");
    let discount = if !exchange {
        Some(0)
    } else if let (Some(federal), Some(state)) = (federal, state) {
        let total = federal.saturating_add(if !wa || cascade { state } else { 0 });
        if wa || total == 0 {
            Some(total.min(gross_cents))
        } else if let Some(cap) = eligible_premium(plan, gross_cents) {
            Some(total.min(cap))
        } else {
            issues.push(json!({"code":"missing_ehb","message":"Missing or invalid essential benefit premium share"}));
            None
        }
    } else {
        None
    };
    let mut adjusted = json!({"monthly_premium_cents":discount.map(|n|gross_cents-n),
        "subsidy_cents":discount,"issues":issues});
    adjusted["details"] = details;
    adjusted["benefits"] = benefits.clone();
    adjusted
}

/// Reject malformed eligibility fields at the catalog boundary. Explicitly
/// missing information is allowed and handled separately during estimation.
pub fn valid_plan(plan: &Value) -> bool {
    let d = &plan["details"];
    let optional_bool = |v: &Value| v.is_null() || v.is_boolean();
    let variants = |v: &Value| {
        v.is_null()
            || v.as_object()
                .is_some_and(|items| items.values().all(|o| o.is_null() || o.is_object()))
    };
    optional_bool(&plan["standard"])
        && ["offExchange", "state_aid", "unverifiedCSR"]
            .iter()
            .all(|key| optional_bool(&d[*key]))
        && (d["ehb"].is_null() || d["ehb"].as_f64().is_some_and(|n| (0.0..=1.0).contains(&n)))
        && (d["csr"].is_null()
            || matches!(d["csr"].as_str(), Some("limits" | "unknown" | "standard")))
        && variants(&d["variants"])
        && variants(&d["csr_designs"])
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn validate_embedded_policy() {
        let raw = include_str!("../../policies/2027.json");
        let rows = include_str!("../../policies/screening-2027.json");
        assert!(parse_policy(raw, rows).is_some());
        for (from, to) in [
            ("2027.1", "2028.1"),
            ("\"schema_version\": 1", "\"schema_version\": 2"),
            ("[150, 200, 2.8", "[151, 200, 2.8"),
            ("18500", "-1"),
            ("18500", "null"),
            ("screening-2027.json", "screening-2026.json"),
        ] {
            assert!(
                parse_policy(&raw.replace(from, to), rows).is_none(),
                "{from}"
            );
        }
        assert!(parse_policy(raw, "{}").is_none());
        let historical: Value =
            serde_json::from_str(include_str!("../../policies/2026.json")).unwrap();
        assert_eq!(historical["year"], 2026);
        assert_eq!(historical["policy_version"], "2026.1");
        assert_eq!(historical["assistance"], false);
        let guidelines: [[u64; 2]; 3] =
            serde_json::from_str(include_str!("../../policies/guidelines-2027.json")).unwrap();
        assert!(guidelines
            .iter()
            .all(|&[base, extra]| base > extra && extra > 0));
        let bands: Bands =
            serde_json::from_str(include_str!("../../policies/contributions-2027.json")).unwrap();
        assert!(valid_bands(&bands, 0., 400.));
    }
}
