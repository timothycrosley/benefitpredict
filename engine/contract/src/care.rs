//! Interpret released benefit schedules. Keep balance mutation in the core.
use super::{
    rank::{Event, Prior},
    *,
};
use benefitpredict_core::household::{
    apply_covered, Balances, Buckets, ClaimError,
    Limit::{self, *},
    Terms,
};
use std::collections::BTreeMap;
mod rules;

fn money(n: f64) -> Option<Cents> {
    let cents = n * 100.;
    (n >= 0. && cents <= JS_MAX as f64 && n == cents.round() / 100.0)
        .then(|| Cents(cents.round() as u64))
}
fn dollars(v: &Value) -> Option<Cents> {
    money(v.as_f64()?)
}
fn limit(v: &Value) -> Limit {
    dollars(v).map_or(Unknown, Remaining)
}
fn error() -> Issue {
    issue(
        "unsupported_rule",
        "No unambiguous covered benefit for this event",
    )
}

fn balances(wa: bool, b: &Value, d: &Value, family: bool, group: bool) -> Balances {
    let shared = Buckets::shared;
    if !family && group {
        return Balances {
            deductible: shared(Uncapped),
            out_of_pocket: shared(Uncapped),
            rx_sublimit: Uncapped,
        };
    }
    if wa {
        let f = &b["family"];
        let amount = |key: &str, gkey: &str| {
            if !group {
                limit(&b[key])
            } else if f.is_object() {
                limit(&f[gkey])
            } else {
                dollars(&b[key]).map_or(Unknown, |n| Remaining(Cents(n.0 * 2)))
            }
        };
        let medical = if family && !group && f["aggregate"] == true {
            Uncapped
        } else {
            amount("deductible", "deductible")
        };
        let pharmacy = b["rx_deductible"]
            .as_f64()
            .filter(|n| *n > 0.)
            .map(|_| amount("rx_deductible", "rxDeductible"));
        return Balances {
            deductible: Buckets { medical, pharmacy },
            out_of_pocket: shared(amount("oop_max", "oop")),
            rx_sublimit: Uncapped,
        };
    }
    let buckets = |k: &str| {
        let get = |i: usize| {
            if family {
                limit(&d["family"][k][i][group as usize])
            } else {
                limit(&d[k][i])
            }
        };
        match d[k].as_array().map(Vec::len) {
            Some(1) => shared(get(0)),
            Some(2) => Buckets {
                medical: get(0),
                pharmacy: Some(get(1)),
            },
            _ => shared(Unknown),
        }
    };
    Balances {
        deductible: buckets("ded"),
        out_of_pocket: buckets("max"),
        rx_sublimit: if d["rxSublimit"].is_null() {
            Uncapped
        } else {
            dollars(&d["rxSublimit"]).map_or(Unknown, |n| {
                Remaining(Cents(n.0 * if group { 2 } else { 1 }))
            })
        },
    }
}
fn room(b: Balances) -> Option<u64> {
    let Remaining(n) = b.out_of_pocket.medical else {
        return None;
    };
    match b.out_of_pocket.pharmacy {
        None => Some(n.0),
        Some(Remaining(rx)) => Some(n.0 + rx.0),
        _ => None,
    }
}
fn remaining(b: Balances) -> Value {
    let val = |l: Limit| match l {
        Remaining(n) => json!(n.0),
        Unknown => Value::Null,
        Uncapped => json!("uncapped"),
    };
    let buckets = |b: Buckets| {
        let mut v = vec![val(b.medical)];
        if let Some(rx) = b.pharmacy {
            v.push(val(rx))
        }
        v
    };
    json!({"deductible_cents":buckets(b.deductible),"room_cents":buckets(b.out_of_pocket),"rx_sublimit_cents":val(b.rx_sublimit)})
}
#[derive(Default)]
struct Counters {
    visits: BTreeMap<String, u64>,
    caps: BTreeMap<String, Cents>,
}
impl Counters {
    fn next(&mut self, key: &str) -> u64 {
        let v = self.visits.entry(key.to_owned()).or_default();
        *v += 1;
        *v
    }
}
pub(super) struct Estimate {
    pub care: Result<u64>,
    pub breakdown: Vec<Value>,
    pub exposure: Option<u64>,
    pub estimated_limits: bool,
}
pub(super) fn price(
    wa: bool,
    p: &Value,
    a: &Value,
    events: &[Event],
    covered: &[usize],
    prior: &[Prior],
) -> Estimate {
    let b = &a["benefits"];
    let d = &a["details"];
    let family = covered.len() > 1;
    let mut group = balances(wa, b, d, family, true);
    let mut people = vec![balances(wa, b, d, family, false); prior.len()];
    let mut counters: Vec<_> = prior.iter().map(|_| Counters::default()).collect();
    for &i in covered {
        let v = prior[i];
        for l in [&mut people[i], &mut group] {
            l.prior(false, Cents(v.deductible_cents), Cents(v.paid_cents));
            l.prior(true, Cents(v.rx_deductible_cents), Cents(v.rx_paid_cents));
        }
    }
    let exposure = if family {
        room(group)
    } else {
        covered.first().and_then(|&i| room(people[i]))
    };
    let mut breakdown = vec![];
    let mut visits_left = d["familyVisitLimit"].as_u64().unwrap_or(u64::MAX);
    let care = (|| {
        let mut total = 0;
        for (index, e) in events.iter().enumerate() {
            let i = e.member;
            if !covered.contains(&i) {
                return Err(issue(
                    "member_not_covered",
                    "Care requested outside marketplace coverage",
                ));
            }
            let source = &p["prices"][e.code.as_deref().unwrap_or(&e.service)];
            let amount = checked(
                e.allowed_cents
                    .or_else(|| source["allowed_cents"].as_u64())
                    .ok_or_else(|| {
                        issue(
                            "missing_price",
                            format!("No allowed amount for event {index}"),
                        )
                    })?,
            )?;
            let provenance = if e.allowed_cents.is_some() {
                &e.provenance
            } else {
                &source["provenance"]
            };
            // Match WA visit ordering. A filed hospital override uses
            // the greater charge once. Otherwise post both components in
            // order for EACH occurrence before repeating the visit.
            let mut primary = amount;
            let mut extra = None;
            let mut hospital = None;
            if let Some(fee) = e.facility_cents {
                let treatment = if e.service == "er" {
                    primary = checked(amount + fee)?;
                    "combined_er"
                } else if b["hospital"][&e.service].is_object() {
                    primary = amount.max(fee);
                    "hospital_override"
                } else {
                    let line = Event {
                        service: "facility".into(),
                        code: None,
                        facility_cents: None,
                        allowed_cents: Some(fee),
                        ..e.clone()
                    };
                    extra = Some((line, fee));
                    "separate_facility"
                };
                hospital =
                    Some(json!({"treatment":treatment,"base_cents":amount,"facility_cents":fee}));
            }
            for occurrence in 0..e.count {
                for (e, amount, is_fee) in std::iter::once((e, primary, false))
                    .chain(extra.as_ref().map(|(line, n)| (line, *n, true)))
                {
                    let c = &mut counters[i];
                    let (terms, rule, service) = if e.uncovered {
                        (
                            None,
                            json!({"uncovered":true,"cash_cents":e.cash_cents}),
                            e.service.as_str(),
                        )
                    } else if wa {
                        rules::washington(b, e, c, Cents(amount))?
                    } else {
                        rules::national(b, d, e, c, &mut visits_left)?
                    };
                    let mut entry = json!({"event":index,"occurrence":occurrence,"member":i,"service":service,"code":e.code,"rule":rule,"allowed_cents":amount,"provenance":provenance});
                    if let Some(info) = &hospital {
                        entry["hospital"] = info.clone();
                        if is_fee {
                            entry["provenance"] = json!({"source":"explicit_facility"})
                        }
                    }
                    if wa
                        && !e.uncovered
                        && b["assumed"]
                            .as_array()
                            .is_some_and(|a| a.iter().any(|s| s == service))
                    {
                        entry["estimated_rule"] = json!(true);
                    }
                    let owed = if let Some(t) = terms {
                        let paid = apply_covered(&mut people[i], &mut group, Cents(amount), t)
                            .map_err(|e| match e {
                                ClaimError::MissingLimit => {
                                    issue("missing_limit", "Missing spending limit")
                                }
                                ClaimError::MissingDeductible => {
                                    issue("missing_deductible", "Missing deductible")
                                }
                                ClaimError::InvalidBenefit => error(),
                            })?;
                        let s = paid.split;
                        if let Some(cap) = c.caps.get_mut(service) {
                            cap.0 -= s.owe.0 - s.deductible.0
                        }
                        entry["payment"] = json!({"deductible_cents":s.deductible.0,"deductible_credit_cents":paid.deductible_credit.0,"copay_cents":s.copay.0,"coinsurance_cents":s.coinsurance.0,"plan_pays_cents":s.plan_pays.0,"limited":s.limited});
                        s.owe.0
                    } else {
                        entry["uncovered"] = json!(true);
                        amount.min(e.cash_cents.unwrap_or(amount))
                    };
                    entry["owe_cents"] = json!(owed);
                    entry["member_remaining"] = remaining(people[i]);
                    if family {
                        entry["family_remaining"] = remaining(group)
                    }
                    breakdown.push(entry);
                    total = checked(total + owed)?;
                }
            }
        }
        Ok(total)
    })();
    Estimate {
        care,
        breakdown,
        exposure,
        estimated_limits: wa
            && family
            && (b["family"].is_null() || b["family"]["estimated"] == true),
    }
}
