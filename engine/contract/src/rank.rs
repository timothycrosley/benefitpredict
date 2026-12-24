use super::*;
use std::collections::HashSet;

const STATES:&str="AL AK -- AZ AR CA -- CO CT DE DC FL GA -- HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA -- RI SC SD TN TX UT VT VA -- WA WV WI WY";

fn digits(s: &str) -> bool {
    s.len() == 5 && s.bytes().all(|v| v.is_ascii_digit())
}
fn fields(v: &Value, names: &str) -> Result<()> {
    if !v
        .as_object()
        .is_some_and(|o| o.keys().all(|k| names.split_whitespace().any(|n| k == n)))
    {
        return Err(invalid("Expected an object with only supported fields"));
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Market {
    state: String,
    county: String,
    year: u16,
    revision: String,
    plans: Vec<Value>,
    household: Option<Value>,
    households: Option<Vec<Value>>,
    plan_id: Option<String>,
    #[serde(default)]
    care: Vec<Event>,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Event {
    pub service: String,
    #[serde(default)]
    pub insulin: bool,
    #[serde(default)]
    pub uncovered: bool,
    pub cash_cents: Option<u64>,
    pub facility_cents: Option<u64>,
    #[serde(default)]
    pub member: usize,
    pub allowed_cents: Option<u64>,
    #[serde(default = "one")]
    pub count: u16,
    #[serde(default = "one")]
    pub days: u16,
    pub code: Option<String>,
    #[serde(default)]
    pub provenance: Value,
}

#[derive(Default, Deserialize, Clone, Copy)]
#[serde(default, deny_unknown_fields)]
pub(super) struct Prior {
    pub paid_cents: u64,
    pub deductible_cents: u64,
    pub rx_deductible_cents: u64,
    pub rx_paid_cents: u64,
}

fn validate_plan(p: &Value, m: &Market) -> Result<()> {
    let bad = || invalid("Invalid plan identity, location or revision");
    if !assistance::valid_plan(p) {
        return Err(invalid("Invalid assistance metadata"));
    }
    for key in ["id", "name", "metal", "carrier"] {
        if p[key].as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(bad());
        }
    }
    for (key, value) in [
        ("state", &m.state),
        ("county", &m.county),
        ("revision", &m.revision),
    ] {
        if p.get(key).is_some_and(|s| s != value) {
            return Err(bad());
        }
    }
    if p.get("year").is_some_and(|s| s != m.year) {
        return Err(bad());
    }
    if p.get("standard")
        .is_some_and(|v| !v.is_null() && !v.is_boolean())
    {
        return Err(invalid("Invalid standard flag"));
    }
    for key in ["details", "benefits", "prices", "provenance"] {
        if !p[key].is_null() && !p[key].is_object() {
            return Err(invalid("Expected plan object field"));
        }
    }
    for key in ["network", "evidence"] {
        if !p[key].is_null() && !p[key].is_string() {
            return Err(bad());
        }
    }
    if p["details"].get("id").is_some_and(|id| *id != p["id"]) {
        return Err(bad());
    }
    let consistent = |v: &Value| {
        (v.is_null() || v.is_object())
            && v.get("state").is_none_or(|s| s == &m.state)
            && v.get("county").is_none_or(|s| s == &m.county)
            && v.get("revision").is_none_or(|s| s == &m.revision)
            && v.get("network").is_none_or(|s| s == &p["network"])
            && v.get("plan_id").is_none_or(|s| s == &p["id"])
            && v.get("benefit_year").is_none_or(|s| s == m.year)
    };
    if !consistent(&p["provenance"]) {
        return Err(bad());
    }
    if let Some(prices) = p["prices"].as_object() {
        for (code, price) in prices {
            if !price.is_object()
                || !consistent(price)
                || !consistent(&price["provenance"])
                || code.trim().is_empty()
                || price.get("code").is_some_and(|c| c != code)
                || price["provenance"].get("code").is_some_and(|c| c != code)
            {
                return Err(invalid("Price identity conflicts with plan or market"));
            }
            if !price["allowed_cents"].is_null() {
                checked(
                    price["allowed_cents"]
                        .as_u64()
                        .ok_or_else(|| invalid("Invalid plan price"))?,
                )?;
            }
        }
    }
    if !p["premiums_cents"].is_null() {
        let band = p["premiums_cents"].as_array().ok_or_else(bad)?;
        if !matches!(band.len(), 1 | 8 | 47 | 51) {
            return Err(invalid("Unsupported premium band length"));
        }
        for n in band.iter().filter(|n| !n.is_null()) {
            checked(
                n.as_u64()
                    .ok_or_else(|| invalid("Expected nonnegative cent premium"))?,
            )?;
        }
    }
    if !p["zips"].is_null()
        && !p["zips"]
            .as_array()
            .is_some_and(|a| a.iter().all(|z| z.as_str().is_some_and(digits)))
    {
        return Err(invalid("Expected five-digit ZIP codes"));
    }
    Ok(())
}

pub(super) fn execute(operation: &str, input: Value) -> Result<Value> {
    let mut m: Market = decode(input)?;
    if !digits(&m.county)
        || m.county.ends_with("000")
        || m.state == "--"
        || STATES
            .split_whitespace()
            .nth(m.county[..2].parse::<usize>().unwrap().wrapping_sub(1))
            != Some(m.state.as_str())
        || m.revision.trim().is_empty()
    {
        return Err(invalid(
            "Expected matching state and county FIPS and a data revision",
        ));
    }
    if !matches!(m.year, 2026 | 2027) {
        return Err(issue("unsupported_year", "No policy for that benefit year"));
    }
    if (operation == "estimate") != m.plan_id.is_some()
        || (operation == "simulate") != m.households.is_some()
        || (operation == "simulate") == m.household.is_some()
    {
        return Err(invalid("Wrong fields for requested operation"));
    }
    let mut ids = HashSet::new();
    for p in &m.plans {
        validate_plan(p, &m)?;
        if !ids.insert(p["id"].as_str()) {
            return Err(invalid("Duplicate plan ID"));
        }
    }
    let mut count = 0;
    for e in &m.care {
        count += usize::from(e.count) * if e.facility_cents.is_some() { 2 } else { 1 };
        if let Some(fee) = e.facility_cents {
            checked(fee)?;
            if m.state != "WA"
                || !matches!(
                    e.service.as_str(),
                    "lab" | "imaging" | "xray" | "surgery" | "er"
                )
                || e.uncovered
            {
                return Err(invalid(
                    "A bundled facility amount requires a supported Washington service",
                ));
            }
        }
        if let Some(n) = e.cash_cents {
            checked(n)?;
            if !e.uncovered {
                return Err(invalid(
                    "Cash alternative requires confirmed uncovered care",
                ));
            }
        }
        if e.uncovered && (e.insulin || e.allowed_cents.is_none()) {
            return Err(invalid(
                "Uncovered care requires a confirmed charge and no covered drug override",
            ));
        }
        if e.insulin
            && (m.state != "WA"
                || e.days != 1
                || !(e.service == "rx_generic"
                    || e.service
                        .strip_prefix("rx")
                        .and_then(|tier| tier.parse::<u8>().ok())
                        .is_some_and(|tier| tier > 0)))
        {
            return Err(invalid(
                "Insulin requires an explicit WA drug tier and a single 30-day supply per fill",
            ));
        }
        if e.service.trim().is_empty()
            || e.count == 0
            || count > 10000
            || e.days == 0
            || e.days > 366
            || (e.days > 1 && e.service != "inpatient")
            || e.code.as_ref().is_some_and(|s| {
                s.is_empty()
                    || s.to_ascii_uppercase().starts_with('D') && digits(&format!("0{}", &s[1..]))
            })
            || !(e.provenance.is_null() || e.provenance.is_object())
        {
            return Err(invalid("Invalid service, code, quantity or duration"));
        }
        if let Some(n) = e.allowed_cents {
            checked(n)?;
        }
    }
    // Bound the cross product before materializing quote and breakdown trees.
    let offerings = if m.plan_id.is_some() {
        1
    } else {
        m.plans.len()
    };
    let households = m.households.as_ref().map_or(1, Vec::len);
    if households
        .saturating_mul(offerings.max(1))
        .saturating_mul(count + 1)
        > 100_000
    {
        return Err(invalid(
            "Too many quotes and claim lines. Reduce batch size or estimate one plan",
        ));
    }
    if let Some(hs) = m.households.take() {
        return hs
            .iter()
            .map(|h| rank(&m, h))
            .collect::<Result<Vec<_>>>()
            .map(Value::Array);
    }
    rank(&m, m.household.as_ref().unwrap())
}

fn rank(m: &Market, h: &Value) -> Result<Value> {
    fields(h,
            "ages size income_cents months zip_code no_federal employer medicare_clear pregnancies prior")?;
    let ages: Vec<u8> = decode(h["ages"].clone())?;
    let months = h
        .get("months")
        .map_or(Some(12), Value::as_u64)
        .filter(|n| (1..=12).contains(n))
        .ok_or_else(|| invalid("Expected 1 to 12 months"))?;
    if !ages_valid(&ages)
        || m.care.iter().any(|e| e.member >= ages.len())
        || h.get("size").is_some_and(|s| {
            !s.as_u64()
                .is_some_and(|n| (ages.len() as u64..=99).contains(&n))
        })
    {
        return Err(invalid("Invalid ages, household size or member index"));
    }
    if !h["income_cents"].is_null() {
        checked(
            h["income_cents"]
                .as_u64()
                .ok_or_else(|| invalid("Expected annual income in cents"))?,
        )?;
    }
    for key in ["no_federal", "employer", "medicare_clear"] {
        if h.get(key).is_some_and(|v| !v.is_boolean()) {
            return Err(invalid("Expected boolean eligibility flag"));
        }
    }
    if let Some(ps) = h.get("pregnancies") {
        if ps.as_array().is_some_and(|a| a.len() > 99) {
            return Err(invalid("Too many pregnancies"));
        }
        for p in ps
            .as_array()
            .ok_or_else(|| invalid("Expected pregnancies array"))?
        {
            fields(p, "age ended")?;
            if p["age"].as_u64().is_none_or(|n| n > 120)
                || p.get("ended").is_some_and(|s| !s.is_boolean())
            {
                return Err(invalid("Invalid pregnancy"));
            }
        }
    }
    let prior: Vec<Prior> = match h.get("prior") {
        Some(v) => decode(v.clone())?,
        None => vec![Prior::default(); ages.len()],
    };
    if prior.len() != ages.len() {
        return Err(invalid("Prior balances must align with ages"));
    }
    for p in &prior {
        for n in [
            p.paid_cents,
            p.deductible_cents,
            p.rx_paid_cents,
            p.rx_deductible_cents,
        ] {
            checked(n)?;
        }
    }
    if h.get("zip_code")
        .is_some_and(|z| !z.as_str().is_some_and(digits))
    {
        return Err(invalid("Invalid ZIP code"));
    }
    if h["zip_code"].is_null() && m.plans.iter().any(|p| p["zips"].is_array()) {
        return Err(issue(
            "missing_zip",
            "Supply ZIP to resolve restricted offerings",
        ));
    }
    let local;
    let plans = if m.plans.iter().any(|p| p["zips"].is_array()) {
        local = m
            .plans
            .iter()
            .filter(|p| {
                p["zips"]
                    .as_array()
                    .is_none_or(|a| a.contains(&h["zip_code"]))
            })
            .cloned()
            .collect::<Vec<_>>();
        &local
    } else {
        &m.plans
    };
    let aid = assistance::assistance(&m.state, m.year, h, plans);
    if !h["income_cents"].is_null() && aid["status"] == "not_requested" {
        return Err(issue("unsupported_policy", "Income assistance unavailable"));
    }
    let covered: Vec<usize> = decode(aid["covered"].clone())?;
    let rated = covered
        .iter()
        .map(|&i| {
            ages.get(i)
                .copied()
                .ok_or_else(|| invalid("Invalid eligibility index"))
        })
        .collect::<Result<Vec<_>>>()?;
    // Eligibility answers are inputs to discounts only. Keep them out of
    // quote payloads, including responses forwarded by local tool adapters.
    let mut summary = aid.clone();
    if let Some(fields) = summary.as_object_mut() {
        fields.remove("no_federal");
        if fields.get("reason").is_some_and(|v| v == "no_federal") {
            fields.remove("reason");
        }
    }
    let mut quotes = Vec::new();
    for p in plans {
        if m.plan_id.as_ref().is_some_and(|id| p["id"] != *id) {
            continue;
        }
        // Match WA canBuy. V1 has no hardship exemption input.
        if p["metal"] == "Catastrophic" && rated.iter().any(|&age| age >= 30) {
            if m.plan_id.is_some() {
                return Err(issue(
                    "ineligible_plan",
                    "Catastrophic exemption not modeled",
                ));
            }
            continue;
        }
        let gross = raw_monthly(p, &rated).map(checked).transpose()?;
        // Without assistance we can borrow the original schedule instead of
        // cloning all benefit tables for each household in a simulation.
        let adjusted = (aid["status"] != "not_requested")
            .then(|| assistance::apply(&aid, p, gross.unwrap_or_default()));
        let mut issues = adjusted
            .as_ref()
            .and_then(|a| a["issues"].as_array())
            .cloned()
            .unwrap_or_default();
        if gross.is_none() {
            issues.push(json!(issue(
                "missing_premium",
                "No premium for covered members"
            )))
        }
        let (net, subsidy) = match adjusted.as_ref() {
            Some(a) => (
                gross.and_then(|_| a["monthly_premium_cents"].as_u64()),
                gross.and_then(|_| a["subsidy_cents"].as_u64()),
            ),
            None => (gross, gross.map(|_| 0)),
        };
        let premiums = net
            .map(|n| checked(n.checked_mul(months).ok_or_else(overflow)?))
            .transpose()?;
        let care::Estimate {
            care,
            breakdown,
            exposure,
            estimated_limits,
        } = care::price(
            m.state == "WA",
            p,
            adjusted.as_ref().unwrap_or(p),
            &m.care,
            &covered,
            &prior,
        );
        let care = match care {
            Ok(n) => Some(n),
            Err(e) => {
                issues.push(json!(e));
                None
            }
        };
        let complete = issues.is_empty() && premiums.is_some() && care.is_some();
        let annual = premiums
            .zip(care)
            .filter(|_| complete)
            .map(|(n, x)| checked(n + x))
            .transpose()?;
        let worst = premiums
            .filter(|_| complete && !breakdown.iter().any(|e| e["uncovered"] == true))
            .zip(exposure)
            .map(|(n, x)| checked(n + x))
            .transpose()?;
        let mut provenance = p["provenance"].as_object().cloned().unwrap_or_default();
        let schedule = adjusted.as_ref().unwrap_or(p);
        if m.state == "WA" {
            for key in ["partial_csr", "assumed", "stale", "source", "limits_source"] {
                if let Some(v) = schedule["benefits"].get(key) {
                    provenance.insert(key.to_string(), v.clone());
                }
            }
        }
        if let Some(v) = schedule["details"].get("referral") {
            provenance.insert("referral".into(), v.clone());
        }
        let mut quote = json!({
            "id":p["id"],
            "name":p["name"],
            "metal":p["metal"],
            "carrier":p["carrier"],
            "network":p["network"],
            "evidence":p["evidence"],
            "state":m.state,
            "county":m.county,
            "year":m.year,
            "revision":m.revision,
            "policy_version":format!("{}.1",m.year),
            "status":if complete{"complete"}else{"incomplete"},
            "gross_monthly_cents":gross,
            "monthly_premium_cents":net,
            "subsidy_cents":subsidy,
            "premiums_cents":premiums,
            "care_cents":care,
            "annual_cost_cents":annual,
            "estimated_limits":estimated_limits,
            "worst_case_cents":worst,
            "issues":issues,
            "assistance":summary,
            "provenance":provenance});
        quote["breakdown"] = Value::Array(breakdown);
        if m.plan_id.is_some() {
            return Ok(quote);
        }
        quotes.push(quote);
    }
    if m.plan_id.is_some() {
        return Err(issue("plan_not_found", "No matching local plan"));
    }
    quotes.sort_by(|a, b| {
        let key = |v: &Value| {
            (
                v["annual_cost_cents"].as_u64().unwrap_or(u64::MAX),
                v["monthly_premium_cents"].as_u64().unwrap_or(u64::MAX),
            )
        };
        key(a)
            .cmp(&key(b))
            .then_with(|| a["id"].as_str().cmp(&b["id"].as_str()))
    });
    Ok(Value::Array(quotes))
}
