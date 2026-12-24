use super::*;
type Rule<'a> = Result<(Option<Terms>, Value, &'a str)>;
fn terms(pharmacy: bool, after_deductible: bool, benefit: Benefit) -> Terms {
    Terms {
        pharmacy,
        after_deductible,
        benefit,
        total_cap: None,
        share_cap: None,
        credit_copay: false,
    }
}
fn flat(n: Cents) -> Benefit {
    Benefit::Copay { daily: n, days: 1 }
}

pub(super) fn washington<'a>(
    b: &Value,
    e: &'a Event,
    c: &mut Counters,
    allowed: Cents,
) -> Rule<'a> {
    let row = match e.service.as_str() {
        "rx_generic" => "rx1",
        s => s,
    };
    let rx = row.starts_with("rx");
    if row == "preventive" {
        return Ok((
            Some(terms(false, false, flat(Cents(0)))),
            json!("preventive"),
            row,
        ));
    }
    if let Some(max) = b["visits"][row].as_u64() {
        if c.next(row) > max {
            return Ok((None, json!("visit_limit"), row));
        }
    }
    for (i, f) in b["first"].as_array().into_iter().flatten().enumerate() {
        if f["rows"]
            .as_array()
            .is_some_and(|a| a.iter().any(|r| r == row))
            && c.next(&format!("first:{i}")) <= f["count"].as_u64().ok_or_else(error)?
        {
            return Ok((
                Some(terms(
                    rx,
                    false,
                    flat(dollars(&f["copay"]).ok_or_else(error)?),
                )),
                json!({"first":i,"copay":f["copay"]}),
                row,
            ));
        }
    }
    let rule = if e.facility_cents.is_some() && b["hospital"][row].is_object() && row != "er" {
        &b["hospital"][row]
    } else {
        &b["rules"][row]
    };
    let benefit = match (rule.get("copay"), rule.get("coins")) {
        (Some(n), None) => Benefit::Copay {
            daily: dollars(n).ok_or_else(error)?,
            days: if row == "inpatient" {
                let max = match b.get("max_days") {
                    None | Some(Value::Null) => 5,
                    Some(n) => n.as_u64().filter(|&d| d > 0).ok_or_else(error)?,
                };
                u64::from(e.days).min(max) as u16
            } else {
                1
            },
        },
        (None, Some(n)) => Benefit::Coinsurance(n.as_f64().ok_or_else(error)?),
        _ => return Err(error()),
    };
    if e.insulin {
        // RCW 48.43.780. A confirmed covered 30-day fill, never inferred
        // from drug names. The WA reference records the charge as a copay.
        let cap = Cents(3500);
        let share = cost_share(
            Claim {
                allowed,
                deductible: Deductible::Waived,
                benefit,
            },
            Cents(0),
            cap,
        )
        .ok_or_else(error)?
        .owe;
        return Ok((
            Some(terms(true, false, flat(share))),
            json!({"tier":rule,"insulin_cap_cents":cap.0}),
            row,
        ));
    }
    let mut explanation = rule.clone();
    if row == "inpatient" {
        if let Benefit::Copay { days, .. } = benefit {
            explanation["charged_days"] = json!(days);
        }
    }
    Ok((
        Some(terms(rx, rule["ded"].as_bool().ok_or_else(error)?, benefit)),
        explanation,
        row,
    ))
}

fn number(s: &str) -> Option<f64> {
    if s.is_empty() || !s.bytes().all(|n| n.is_ascii_digit() || n == b'.') {
        return None;
    }
    s.parse().ok()
}
fn amount(s: &str) -> Option<Cents> {
    let n = s.strip_prefix('$')?;
    if n.contains(',') {
        let mut groups = n.split('.').next()?.split(',');
        if !(1..=3).contains(&groups.next()?.len())
            || !groups.all(|g| g.len() == 3)
            || n.split_once('.').is_some_and(|(_, d)| d.contains(','))
        {
            return None;
        }
    }
    money(number(&n.replace(',', ""))?)
}
fn parse(rule: &str, rx: bool) -> Option<Terms> {
    let lower = rule.to_ascii_lowercase();
    let mut s = lower.as_str();
    let after = " after deductible";
    if let Some((a, b)) = s.split_once(" + ") {
        if a.ends_with(after) != b.ends_with(after) {
            return None;
        }
        let free = |p: &str| p == "no charge" || p == "no charge after deductible";
        s = if free(a) {
            b
        } else if free(b) {
            a
        } else {
            return None;
        };
    }
    let mut total_cap = None;
    let mut share_cap = None;
    if let Some((base, cap)) = s.split_once(" with ") {
        total_cap = Some(amount(cap.strip_suffix(" total cap")?)?);
        s = base;
    }
    let ded = s.ends_with(after);
    if ded {
        s = s.strip_suffix(after)?.trim_end_matches(" copay")
    }
    if let Some((base, cap)) = s.split_once(" up to ") {
        share_cap = Some(amount(cap)?);
        s = base
    }
    let benefit = if s == "no charge" {
        flat(Cents(0))
    } else if s.starts_with('$') {
        flat(amount(s)?)
    } else {
        let n = number(
            s.strip_suffix(" coinsurance")
                .unwrap_or(s)
                .strip_suffix('%')?,
        )?;
        if n > 100. {
            return None;
        }
        Benefit::Coinsurance(n / 100.)
    };
    Some(Terms {
        total_cap,
        share_cap,
        ..terms(rx, ded, benefit)
    })
}
fn name(s: &str) -> &str {
    match s {
        "pcp" => "Primary care",
        "specialist" => "Specialist",
        "preventive" => "Eligible preventive care",
        "lab" => "Lab tests",
        "imaging" => "Imaging",
        "mental" => "Outpatient mental health",
        "er" => "Emergency room",
        "urgent" => "Urgent care",
        "xray" => "X-rays",
        "inpatient" => "Inpatient hospital stay",
        "dme" => "Medical equipment",
        "pt" => "Rehabilitative PT and OT",
        "chiro" => "Chiropractic care",
        "acupuncture" => "Acupuncture",
        "surgery" => "Outpatient surgery professional fee",
        "facility" => "Outpatient facility fee",
        "rx_generic" => "Generic drugs",
        "rx_preferred" => "Preferred brand drugs",
        "rx_specialty" => "Specialty drugs",
        _ => s,
    }
}
pub(super) fn national<'a>(
    b: &Value,
    d: &Value,
    e: &'a Event,
    c: &mut Counters,
    left: &mut u64,
) -> Rule<'a> {
    let s = name(&e.service);
    let info = &d["limits"][s];
    if info["excluded"] == true || info["unspecified"] == true {
        return Err(error());
    }
    if let Some(n) = info["quantity"].as_u64() {
        if !matches!(
            info["unit"].as_str(),
            Some("Visit(s) per Year" | "Visit(s) per Benefit Period")
        ) {
            return Err(error());
        }
        if c.next(&format!("limit:{}", info["pool"].as_str().unwrap_or(s))) > n {
            return Err(issue(
                "visit_limit",
                "Check coverage beyond the listed visit limit",
            ));
        }
    }
    let mut rule = b[s].as_str().unwrap_or_default().to_string();
    let mut credit = false;
    let common = matches!(
        s,
        "Primary care" | "Urgent care" | "Outpatient mental health"
    );
    let first = &d["initialCopays"][s];
    if first.is_array() {
        if c.next(s) <= first[0].as_u64().ok_or_else(error)? {
            rule = format!("${}", first[1])
        }
    } else if let Some(n) = d["freeVisits"][s].as_u64() {
        credit = d["creditOfficeCopays"] == true;
        let pool = if d["sharedVisits"] == true || s.starts_with("Primary care") {
            "primary"
        } else {
            "mental"
        };
        if c.next(pool) <= n && *left > 0 {
            rule = "No Charge".into();
            *left -= 1
        }
    } else if !d["initialCopays"].is_object() {
        let early = if !d["earlyCopay"].is_null() {
            matches!(s, "Primary care" | "Urgent care")
        } else if !d["primaryAllowance"].is_null() || !d["firstPrimaryCopay"].is_null() {
            s == "Primary care"
        } else if !d["beforeDeductibleVisits"].is_null() {
            matches!(
                s,
                "Primary care" | "Outpatient mental health" | "Specialist" | "Chiropractic care"
            )
        } else if d["freeVisits"].is_object() {
            false
        } else if let Some(rows) = d["introVisits"].as_array() {
            rows.iter().any(|r| r == s)
        } else {
            (d["design"] == "Bronze" && (common || s == "Specialist"))
                || (d["design"] == "Catastrophic" && common)
        };
        if early {
            let visit = c.next("early");
            if let Some(n) = d.get("firstPrimaryCopay").or_else(|| d.get("earlyCopay")) {
                if visit <= 3 {
                    rule = format!("${n}")
                }
            } else if let Some(n) = d["beforeDeductibleVisits"]
                .as_u64()
                .or(d["primaryAllowance"].as_u64())
            {
                if visit <= n {
                    rule = rule.trim_end_matches(" after deductible").into();
                    credit = d["creditEarlyCopays"] == true
                }
            } else if d["introVisits"].is_array() && visit <= 3 {
                rule = "$5".into()
            } else if d["design"] == "Bronze" && visit > 3 {
                rule.push_str(" after deductible")
            } else if d["design"] == "Catastrophic" && visit <= 3 {
                rule = "No Charge".into()
            }
        }
    }
    let mut t = parse(&rule, s.ends_with(" drugs")).ok_or_else(error)?;
    if e.days > 1 && matches!(t.benefit, Benefit::Copay { .. }) {
        return Err(error());
    }
    t.credit_copay = credit;
    if !d["annualCopayCaps"][s].is_null() {
        let cap = *c
            .caps
            .entry(s.to_string())
            .or_insert(dollars(&d["annualCopayCaps"][s]).ok_or_else(error)?);
        t.share_cap = Some(t.share_cap.unwrap_or(cap).min(cap))
    }
    Ok((Some(t), json!(rule), s))
}
