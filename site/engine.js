/**
 * The benefits engine: turns a negotiated price plus a plan's rules into what you owe.
 * Pure functions, no DOM. Tested in tests/engine.test.mjs.
 */

export const DAYS_IN_HOSPITAL = { birth: 2, csection: 3 };
export const INSULIN_CAP = 35;

const cents = (n) => Math.round((n + Number.EPSILON) * 100) / 100;

/**
 * Where you stand this year. `paid` is everything you've paid for covered care; it fills the deductible
 * and the out-of-pocket limit together. `deductible` overrides how much of it counted toward the
 * deductible, since copays often count only toward the limit.
 */
export function newYear(design, { paid = 0, deductible = null } = {}) {
  const total = Math.max(paid, deductible ?? 0);
  return {
    deductible: Math.min(deductible ?? total, design.deductible),
    rxDeductible: 0,
    oop: Math.min(total, design.oop_max),
    firstVisits: (design.first || []).map(() => 0),
  };
}

/**
 * Apply one claim. Mutates `year` and returns the EOB breakdown.
 * `row` is a key of design.rules, or "preventive".
 */
export function claim(design, year, row, allowed, { days = 1, insulin = false, rule: override = null } = {}) {
  const out = { row, allowed: cents(allowed), deductible: 0, copay: 0, coinsurance: 0, owe: 0, planPays: 0, why: "" };
  const finish = (why) => {
    const left = design.oop_max - year.oop;
    let total = out.deductible + out.copay + out.coinsurance;
    if (total > left) {
      // The out-of-pocket limit stops the bill; trim the last-applied shares first.
      let over = total - left;
      for (const part of ["coinsurance", "copay", "deductible"]) {
        const cut = Math.min(over, out[part]);
        out[part] -= cut;
        over -= cut;
      }
      total = left;
      why = "limit";
    }
    for (const part of ["deductible", "copay", "coinsurance"]) out[part] = cents(out[part]);
    out.owe = cents(total);
    out.planPays = cents(out.allowed - out.owe);
    out.why = why;
    year.oop = cents(year.oop + out.owe);
    if (usesRxDeductible) year.rxDeductible = cents(year.rxDeductible + out.deductible);
    else year.deductible = cents(year.deductible + out.deductible);
    return out;
  };

  const usesRxDeductible = Boolean(design.rx_deductible && row.startsWith("rx"));
  if (row === "preventive") return finish("preventive");
  if (year.oop >= design.oop_max) return finish("limit");

  const first = (design.first || []).findIndex((f, i) => f.rows.includes(row) && year.firstVisits[i] < f.count);
  if (first >= 0) {
    year.firstVisits[first] += 1;
    out.copay = Math.min(design.first[first].copay, allowed);
    return finish("first");
  }

  const rule = override || design.rules[row];
  if (!rule) throw new Error(`No rule for "${row}"`);

  if (insulin) {
    const share = "copay" in rule ? rule.copay : allowed * rule.coins;
    out.copay = Math.min(share, INSULIN_CAP, allowed);
    return finish("insulin");
  }

  let rest = allowed;
  if (rule.ded) {
    const target = usesRxDeductible ? design.rx_deductible : design.deductible;
    const met = usesRxDeductible ? year.rxDeductible : year.deductible;
    out.deductible = Math.min(rest, Math.max(0, target - met));
    rest -= out.deductible;
  }
  if (rest > 0) {
    if ("copay" in rule) out.copay = Math.min(rule.copay * days, rest);
    else out.coinsurance = rest * rule.coins;
  }
  if (!rule.ded) return finish("copay" in rule ? "copay" : "coinsurance");
  if (!out.deductible) return finish("after");
  return finish(rest > 0 ? "split" : "deductible");
}

/**
 * Every claim one visit, scan, fill, or birth generates.
 * `price` is the negotiated price; `fee` is the typical hospital charge, if one applies.
 * `hospitalPrice` is set when a scan or procedure is done at a hospital, which bills its own fee on top.
 */
export function visit(design, year, item, price, fee = 0, hospitalPrice = 0) {
  const opts = { insulin: Boolean(item.insulin) };
  if (item.preventive) return [claim(design, year, "preventive", price)];
  if (item.facility === "er") return [claim(design, year, "er", price + fee)];
  if (hospitalPrice) {
    // Some plans set a higher share at hospitals; the rest charge their outpatient facility share as well.
    const rule = design.hospital?.[item.benefit];
    if (rule) return [claim(design, year, item.benefit, Math.max(price, hospitalPrice), { rule })];
    return [claim(design, year, item.benefit, price), claim(design, year, "facility", hospitalPrice)];
  }
  const claims = [claim(design, year, item.benefit, price, opts)];
  if (item.facility) {
    const stay = DAYS_IN_HOSPITAL[item.facility];
    const days = stay ? Math.min(stay, design.max_days || 5) : 1;
    claims.push(claim(design, year, stay ? "inpatient" : "facility", fee, { days }));
  }
  return claims;
}

export const sum = (claims, key) => cents(claims.reduce((total, c) => total + c[key], 0));

/** Price for an item under an insurer. `level` is "low", "mid" or "high". */
export function priceFor(item, carrier, level = "mid") {
  return typeof item.price === "number" ? item.price : item.price[carrier][level];
}

/**
 * Run a whole year of care. `care` is [{ item, qty }].
 * Visits are spread evenly over the year so deductibles fill up in a realistic order.
 */
export function simulate(design, care, carrier, { level = "mid", fees = {}, freeVirtual = false, start } = {}) {
  const year = newYear(design, start);
  const events = [];
  care.forEach(({ item, qty }, order) => {
    for (let i = 0; i < qty; i++) events.push({ item, order, when: (i + 0.5) / qty });
  });
  events.sort((a, b) => a.when - b.when || a.order - b.order);
  const lines = care.map(({ item, qty }) => ({ item, qty, owe: 0, allowed: 0 }));
  for (const { item, order } of events) {
    const free = freeVirtual && item.benefit === "virtual";
    const fee = item.facility ? fees[item.facility].typical : 0;
    const claims = visit(design, year, free ? { ...item, preventive: true } : item, priceFor(item, carrier, level), fee);
    lines[order].owe = cents(lines[order].owe + sum(claims, "owe"));
    lines[order].allowed = cents(lines[order].allowed + sum(claims, "allowed"));
  }
  return { lines, year, owe: cents(lines.reduce((t, l) => t + l.owe, 0)) };
}

// ---------------------------------------------------------------- premiums and financial help

/** 2026 federal poverty guideline, used for 2027 coverage. */
export const povertyLine = (size) => 15960 + 5680 * (Math.max(1, size) - 1);

/** Children under 19 qualify for Apple Health for Kids up to this share of the poverty line. */
const KIDS_LIMIT = 317;

/** IRS Rev. Proc. 2026-26: share of income you're expected to pay for the benchmark plan. */
const EXPECTED_SHARE = [
  [0, 133, 2.15, 2.15],
  [133, 150, 3.23, 4.3],
  [150, 200, 4.3, 6.78],
  [200, 250, 6.78, 8.66],
  [250, 300, 8.66, 10.22],
  [300, 400, 10.22, 10.22],
];

export function expectedShare(fpl) {
  if (fpl > 400) return null;
  const [lo, hi, from, to] = EXPECTED_SHARE.find(([, top]) => fpl < top) || EXPECTED_SHARE.at(-1);
  return (from + ((to - from) * (fpl - lo)) / (hi - lo)) / 100;
}

export const ageRate = (plan, age) => plan.premiums[Math.min(64, Math.max(14, age)) - 14];

/** Full monthly price for everyone covered. Only the three oldest children under 21 are charged. */
export function fullPremium(plan, ages) {
  const adults = ages.filter((a) => a >= 21);
  const kids = ages.filter((a) => a < 21).sort((a, b) => b - a).slice(0, 3);
  return cents([...adults, ...kids].reduce((t, a) => t + ageRate(plan, a), 0));
}

/**
 * What help a household gets. `income` null means "don't count on any".
 * `noFederal` is for people who can't get federal credits, such as many immigrants from 2027.
 * Returns { fpl, credit, csr, stateAid, medicaid, kids, ages }, where `ages` is who needs a
 * marketplace plan and `kids` is how many children Apple Health for Kids should cover instead.
 */
export function financialHelp(plans, { ages: everyone, income, size, noFederal = false }) {
  const unknown = { fpl: null, credit: 0, csr: null, stateAid: 0, medicaid: false, kids: 0, ages: everyone, noFederal };
  if (income == null || !everyone.length) return unknown;
  const fpl = (income / povertyLine(Math.max(size || 1, everyone.length))) * 100;
  const ages = fpl <= KIDS_LIMIT ? everyone.filter((a) => a >= 19) : everyone;
  const none = { ...unknown, ages, kids: everyone.length - ages.length };
  if (!ages.length) return { ...none, fpl, ages: everyone };
  if (noFederal) return { ...none, fpl, medicaid: fpl < 138, stateAid: fpl <= 250 ? 185 * ages.length : 0 };
  if (fpl < 138) return { ...none, fpl, medicaid: true };
  const share = expectedShare(fpl);
  if (share === null) return { ...none, fpl };
  const silver = plans.filter((p) => p.metal === "Silver").map((p) => fullPremium(p, ages)).sort((a, b) => a - b);
  const benchmark = silver[Math.min(1, silver.length - 1)];
  const credit = cents(Math.max(0, benchmark - (income * share) / 12));
  return {
    ...none,
    fpl,
    credit,
    csr: fpl <= 150 ? "94" : fpl <= 200 ? "87" : fpl <= 250 ? "73" : null,
    // Cascade Care Savings, per person. netPremium applies it only to eligible Cascade Silver and Gold plans.
    stateAid: credit > 0 ? (fpl <= 200 ? 35 : fpl <= 250 ? 20 : 0) * ages.length : 0,
  };
}

/**
 * Final 2027 Cascade Care Savings policy, section 4: Cascade Silver and Gold for everyone who qualifies,
 * plus Cascade Bronze for people who can't get federal credits.
 */
export const getsStateAid = (plan, help) => Boolean(plan.state_aid || (help.noFederal && plan.standard && plan.metal === "Bronze"));

export function netPremium(plan, ages, help) {
  const full = fullPremium(plan, ages);
  if (plan.metal === "Catastrophic") return full;
  const afterCredit = Math.max(0, full - help.credit);
  return cents(getsStateAid(plan, help) ? Math.max(0, afterCredit - help.stateAid) : afterCredit);
}

/** The plan's cost sharing once income-based Silver savings are applied. */
export function designFor(plan, designs, csr) {
  return designs[csr && plan.csr === "standard" ? `silver${csr}` : plan.design];
}

/** Catastrophic plans are only sold to people under 30 (or with a hardship exemption). */
export const canBuy = (plan, ages) => plan.metal !== "Catastrophic" || ages.every((a) => a < 30);

/** Rank every plan by total yearly cost: premiums plus your share of care. */
export function rankPlans({ plans, designs }, care, household, options = {}) {
  const help = financialHelp(plans, household);
  const { ages } = help;
  const rows = plans
    .filter((p) => canBuy(p, ages))
    .map((plan) => {
      const design = designFor(plan, designs, help.csr);
      const run = simulate(design, care, plan.carrier, { ...options, freeVirtual: plan.free_virtual });
      const monthly = netPremium(plan, ages, help);
      const premium = cents(monthly * 12);
      // Best case: the same care, all at clinics priced near the bottom of the insurer's range.
      const thrifty = simulate(design, care, plan.carrier, { ...options, level: "low", freeVirtual: plan.free_virtual }).owe;
      const full = fullPremium(plan, ages);
      const credit = plan.metal === "Catastrophic" ? 0 : cents(Math.min(full, help.credit));
      const savings = { full, credit, state: cents(full - credit - monthly) };
      return { plan, design, run, monthly, savings, best: cents(premium + Math.min(thrifty, run.owe)), premium, care: run.owe, total: cents(premium + run.owe), worst: cents(premium + design.oop_max) };
    })
    .sort((a, b) => a.total - b.total || a.worst - b.worst);
  return { help, rows };
}

/** Miles between two [lat, lon] points. */
export function miles([aLat, aLon], [bLat, bLon]) {
  const rad = Math.PI / 180;
  const h = Math.sin(((bLat - aLat) * rad) / 2) ** 2 + Math.cos(aLat * rad) * Math.cos(bLat * rad) * Math.sin(((bLon - aLon) * rad) / 2) ** 2;
  return 7918 * Math.asin(Math.sqrt(h));
}
