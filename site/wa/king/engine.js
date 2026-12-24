import { povertyGuideline, premiumFor, expectedShare, benchmarkCredit, costShare, annualTotal } from "../../app/engine.js?v=92a9f40a06";
export { expectedShare };
import { annualReward, rewardProgram } from "./rewards.js";
import { breastBenefit } from "./coverage.js?v=dc51857fbe";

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
export function newYear(design, { paid = 0, met = null, deductible = met, rxDeductible = 0, firstVisits = [], visits = {} } = {}) {
  const rx = Math.min(design.rx_deductible || 0, Math.max(0, rxDeductible));
  const total = Math.max(paid, (deductible ?? 0) + rx);
  return {
    deductible: Math.min(deductible ?? (total - rx), design.deductible),
    rxDeductible: rx,
    oop: Math.min(total, design.oop_max),
    firstVisits: (design.first || []).map((offer, i) => Math.max(0, Math.min(offer.count, firstVisits[i] || 0))),
    visits: { ...visits },
  };
}

/**
 * Apply one claim. Mutates `year` and returns the EOB breakdown.
 * `row` is a key of design.rules, or "preventive".
 */
export function claim(design, year, row, allowed, { days = 1, insulin = false, rule: override = null } = {}) {
  if (!Number.isFinite(allowed) || allowed < 0) throw new RangeError("Missing allowed amount");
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

  const target = usesRxDeductible ? design.rx_deductible : design.deductible;
  const met = usesRxDeductible ? year.rxDeductible : year.deductible;
  const split = costShare({
    allowed, remaining: rule.ded ? Math.max(0, target - met) : 0,
    // Workplace plans may omit the annual cap. A claim can use at most its allowed amount.
    room: design.oop_max === Infinity ? allowed : Math.max(0, design.oop_max - year.oop),
    deductible: rule.ded,
    copay: rule.copay, coins: rule.coins, days,
  });
  if (!split) throw new Error("Missing price or invalid benefit");
  out.deductible = split.deductible;
  out.copay = split.copay;
  out.coinsurance = split.coinsurance;
  if (split.limited) return finish("limit");
  const rest = allowed - out.deductible;
  if (!rule.ded) return finish("copay" in rule ? "copay" : "coinsurance");
  if (!out.deductible) return finish("after");
  return finish(rest > 0 ? "split" : "deductible");
}

/**
 * Every claim one visit, scan, fill, or birth generates.
 * `price` is the negotiated price; `fee` is the typical hospital charge, if one applies.
 * `hospitalPrice` is set when a scan or procedure is done at a hospital, which bills its own fee on top.
 * `visitPrice` is the office visit a procedure is done during (item.visitRow): that visit is billed first,
 * at its own copay, and the procedure on top under the procedure's row.
 */
export function visit(design, year, item, price, fee = 0, hospitalPrice = 0, visitPrice = 0) {
  if (item.visitRow && visitPrice > 0 && !item.preventive && !item.free && !item.uncovered) {
    const office = claim(design, year, item.visitRow, visitPrice);
    return [office, ...visit(design, year, { ...item, visitRow: null }, price, fee, hospitalPrice)];
  }
  const opts = { insulin: Boolean(item.insulin), rule: item.rule };
  const limit = design.visits?.[item.benefit];
  if (limit && !item.free && !item.preventive) {
    const count = year.visits[item.benefit] || 0;
    if (count >= limit) {
      const owe = cents(price);
      return [{ row: item.benefit, allowed: owe, deductible: 0, copay: 0, coinsurance: 0, owe, planPays: 0, why: "visitLimit" }];
    }
    year.visits[item.benefit] = count + 1;
  }
  if (item.uncovered) {
    // Not on the drug list: the plan pays nothing, and it counts toward nothing. Pay cash if that's cheaper.
    const owe = cents(Math.min(price, item.cash ?? price));
    return [{ row: item.benefit, allowed: owe, deductible: 0, copay: 0, coinsurance: 0, owe, planPays: 0, why: "uncovered" }];
  }
  if (item.noChargeExam) {
    const exam = claim(design, year, "preventive", price + hospitalPrice);
    return [{ ...exam, row: item.benefit, why: "breastExam" }];
  }
  if (item.preventive || item.free) return [claim(design, year, "preventive", price)];
  if (item.facility === "er") return [claim(design, year, "er", price + fee)];
  if (hospitalPrice) {
    // Some plans set a higher share at hospitals; the rest charge their outpatient facility share as well.
    const rule = design.hospital?.[item.benefit];
    if (rule) return [claim(design, year, item.benefit, Math.max(price, hospitalPrice), { rule })];
    return [claim(design, year, item.benefit, price), claim(design, year, "facility", hospitalPrice)];
  }
  if (item.any_generic) {
    // We don't know the drug, so assume it costs at least the plan's flat generic copay.
    const rule = design.rules[item.benefit];
    if ("copay" in rule && !rule.ded) price = Math.max(price, rule.copay);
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
  const usable = n => Number.isFinite(n) && n >= 0;
  if (usable(item?.price)) return item.price;
  const data = item?.price;
  if (!data || typeof data !== "object") return null;
  if (usable(data[carrier]?.[level])) return data[carrier][level];
  const vals = Object.values(data).map(p => p?.[level]).filter(usable).sort((a, b) => a - b);
  return vals.length ? vals[Math.floor(vals.length / 2)] : null;
}

/**
 * How a plan's drug list covers a medicine: { tier, pa, st, ql, limit }, or { out } if it isn't listed,
 * or { unsure }, { other } (only in other strengths or forms), or { medical }. Null if we have no list for it.
 */
export function coverage(plan, item) {
  const code = item.on?.[plan.drugs];
  if (!code) return null;
  const special = { "-": "out", "?": "unsure", o: "other", m: "medical" }[code[0]];
  if (special) return { [special]: true };
  const [head, limit, condition] = code.split("|");
  const found = { tier: Number(head[0]), pa: head.includes("p"), st: head.includes("s"), ql: head.includes("q"), limit: limit || undefined };
  if (head.includes("a")) found.ageLimit = true;
  if (/^\d+-\d+$/.test(condition)) {
    found.freeAges = condition.split("-").map(Number);
    found.conditional = "$0 for ages " + found.freeAges.join("–");
  } else if (condition === "prep") found.conditional = "$0 for qualifying HIV prevention (PrEP)";
  else if (condition || (item.preventive && found.tier)) found.conditional = "$0 may apply for qualifying preventive use";
  return found;
}

/**
 * A medicine as this plan covers it: its real tier, free if preventive, or full price if it isn't listed.
 * With `swap`, an unlisted brand is filled as its generic (or the reverse) when the plan lists that instead.
 */
export function asListed(plan, item, swap = false, { age, denied = false } = {}) {
  if (item.id === "mammo_dx") return { ...item, noChargeExam: breastBenefit(plan).noCharge };
  // The generic placeholder already models a covered tier 1 fill, with no specific drug to look up.
  if (item.any_generic) return item;
  if (item.tierSet) return { ...item, preventive: false };
  const found = coverage(plan, item) ?? (item.group === "rx" ? { unsure: true } : null);
  if (!found) return item;
  if (found.out) {
    const twin = swap && item.twinItem && coverage(plan, item.twinItem);
    if (twin && twin.tier != null) return { ...asListed(plan, item.twinItem, false, { age, denied }), insteadOf: item };
    return { ...item, found, uncovered: true, preventive: false };
  }
  found.risk = Boolean(found.tier == null || found.pa || found.st || found.ageLimit);
  if (denied && found.risk) return { ...item, found, uncovered: true, preventive: false };
  const qualifies = found.freeAges && Number.isInteger(age) && age >= found.freeAges[0] && age <= found.freeAges[1];
  return { ...item, found, benefit: found.tier ? `rx${found.tier}` : item.benefit, preventive: found.tier === 0 || Boolean(qualifies) };
}

/** Visits that can usually be done by video, and the plan row each falls under. */
const BY_VIDEO = { pcp: "pcp", pcp_new: "pcp", urgent: "urgent", therapy: "mental", therapy60: "mental", therapy_new: "mental", couples: "mental", psych: "mental", psych_new: "mental" };

/**
 * The same care by video, if this plan charges less for it; otherwise the item unchanged.
 * `willing` is whether the person would swap an in-person visit for video.
 */
export function byVideo(plan, item, willing) {
  const offer = plan.virtual;
  if (!offer) return item;
  if (item.benefit === "virtual") {
    if (offer.free) return { ...item, free: true };
    return offer.same_as ? { ...item, benefit: offer.same_as } : item;
  }
  const row = willing && BY_VIDEO[item.id];
  if (!row) return item;
  if (offer.free?.includes(row)) return { ...item, free: true, video: true };
  if (offer.copay?.[row] != null) return { ...item, rule: { copay: offer.copay[row], ded: false }, video: true };
  return item;
}

/** Annual limits actually available to this household. */
export function familyLimits(design, count) {
  if (count > 1 && design.family) return design.family;
  const multiplier = count > 1 ? 2 : 1;
  return { deductible: multiplier * design.deductible, rxDeductible: multiplier * (design.rx_deductible || 0),
    oop: multiplier * design.oop_max, estimated: count > 1 };
}

// Cap each person's remaining deductible and liability at what the whole family still owes.
// Using the person's actual balance as the baseline keeps uncovered care out of both ledgers.
function currentDesign(design, year, family, totals) {
  const remaining = (key, individual) => Math.min(individual, cents(year[key] + family[key] - totals[key]));
  return { ...design, deductible: remaining("deductible", family.aggregate ? family.deductible : design.deductible),
    rx_deductible: remaining("rxDeductible", design.rx_deductible || 0),
    oop_max: remaining("oop", design.oop_max) };
}

/** Evenly space each person's visits and fills. Ties retain the order of the basket. */
export function simulate(plan, design, care, options = {}) {
  const { level = "mid", fees = {}, video = false, start, ages = [undefined], swap = true, denied = false, hospital = false } = options;
  const startList = Array.isArray(start) ? start : null;
  const people = ages.map((age, index) => ({
    age,
    year: newYear(design, startList ? startList[index] : (index === 0 ? start : undefined)),
    owe: 0,
  }));
  const family = familyLimits(design, people.length);
  const totals = {
    deductible: Math.min(family.deductible, cents(people.reduce((s, p) => s + p.year.deductible, 0))),
    rxDeductible: Math.min(family.rxDeductible, cents(people.reduce((s, p) => s + p.year.rxDeductible, 0))),
    oop: Math.min(family.oop, cents(people.reduce((s, p) => s + p.year.oop, 0))),
  };
  const events = [];
  const lines = care.map(({ item, qty, person = 0 }, order) => {
    if (!people[person]) person = 0;
    const used = asListed(plan, byVideo(plan, item, video), swap, { age: people[person].age, denied });
    for (let i = 0; i < qty; i++) events.push({ order, when: (i + 0.5) / qty });
    return { item: used, qty, person, owe: 0, allowed: 0, beyondLimit: 0, uncovered: 0 };
  });
  events.sort((a, b) => a.when - b.when || a.order - b.order);
  const feeKey = level === "mid" ? "typical" : level;
  for (const { order } of events) {
    const line = lines[order];
    const { item, person } = line;
    const member = people[person];
    const { year } = member;
    const facility = fees[item.facility];
    const fee = item.facility ? facility?.[feeKey] ?? facility?.typical : 0;
    const hospitalFee = hospital && item.hospital ? item.hospital[feeKey] ?? item.hospital.typical : 0;
    const effective = people.length === 1 ? design : currentDesign(design, year, family, totals);
    const before = { ...year };
    const network = plan.net || plan.carrier;
    const office = item.visitRow && item.visitPrice ? priceFor({ price: item.visitPrice }, network, level) : 0;
    const price = priceFor(item, network, level);
    if (![price, fee, hospitalFee, office].every(n => Number.isFinite(n) && n >= 0)) {
      // Later claims would have the wrong deductible and other balances.
      // Keep the premium available but do not compute a partial annual bill.
      return { lines, incomplete: true, owe: null, uncovered: null };
    }
    const claims = visit(effective, year, item, price, fee, hospitalFee, office);
    for (const key of ["deductible", "rxDeductible", "oop"]) totals[key] = cents(totals[key] + year[key] - before[key]);
    const owe = sum(claims, "owe");
    if (claims[0].why === "visitLimit") line.beyondLimit++;
    if (item.uncovered || claims[0].why === "visitLimit") line.uncovered = cents(line.uncovered + owe);
    member.owe = cents(member.owe + owe);
    line.owe = cents(line.owe + owe);
    line.allowed = cents(line.allowed + sum(claims, "allowed"));
  }
  return { lines, people, year: people.length === 1 ? people[0].year : totals,
    uncovered: sum(lines, "uncovered"), owe: sum(lines, "owe") };
}

// ---------------------------------------------------------------- premiums and financial help

/** 2026 federal poverty guideline, used for 2027 coverage. */
export const povertyLine = (size) => povertyGuideline("WA", size);

/** Children under 19 qualify for Apple Health for Kids up to this share of the poverty line. */
const KIDS_LIMIT = 317;
/** Apple Health for Pregnant Individuals, any immigration status (HCA 19-0096, April 2026). */
const PREGNANCY_LIMIT = 215;

export const ageRate = (plan, age) => plan.premiums[Math.min(64, Math.max(14, age)) - 14];

/** Full monthly price for everyone covered. Only the three oldest children under 21 are charged. */
export function fullPremium(plan, ages) {
  const total = premiumFor(plan.premiums, ages);
  return total == null ? null : cents(total);
}

/**
 * What help a household gets. `income` null means "don't count on any".
 * `noFederal` is for people who can't get federal credits, such as many immigrants from 2027.
 * `pregnantAge` is the age of an adult who is pregnant or was in the past 12 months, who can get Apple Health at a higher income.
 * `pregnancyEnded` means a born baby is already counted in `size`, so it isn't added again.
 * `pregnancies` is an optional list of `{ age, ended }` entries when more than one adult is pregnant or recently gave birth.
 * Returns { fpl, credit, csr, stateAid, medicaid, kids, pregnant, pregnantCount, ages }, where `ages` is who needs a
 * marketplace plan (`nobodyLeft` if Apple Health could cover them all) and `kids` is how many children Apple Health for Kids should cover instead.
 */
export function financialHelp(plans, { ages: everyone, income, size, noFederal = false, pregnantAge = null, pregnancyEnded = false, pregnancies = null, employer = false, medicareClear = false }) {
  const unknown = { fpl: null, credit: 0, csr: null, stateAid: 0, medicaid: false, kids: 0, pregnant: false, pregnantCount: 0, ages: everyone, nobodyLeft: false, noFederal };
  // Age alone does not determine Medicare eligibility. Withhold aid until the
  // visitor confirms that everyone listed needs a Marketplace plan.
  if (!medicareClear && everyone.some(age => age >= 65)) return { ...unknown, medicareCheck: true };
  if (income == null || !everyone.length) return unknown;
  const baseSize = Math.max(size || 1, everyone.length);
  const fpl = (income / povertyLine(baseSize)) * 100;
  const ages = everyone.filter((a) => a >= 19 || fpl > KIDS_LIMIT);
  const none = { ...unknown, ages, kids: everyone.length - ages.length };
  const pregList = Array.isArray(pregnancies) && pregnancies.length
    ? pregnancies.filter((p) => Number.isFinite(p?.age) && p.age >= 19)
    : (pregnantAge !== null && pregnantAge >= 19 ? [{ age: pregnantAge, ended: pregnancyEnded }] : []);
  if (pregList.length) {
    // Each unborn baby counts as a household member for pregnancy coverage.
    const unborn = pregList.filter((p) => !p.ended).length;
    if ((income / povertyLine(baseSize + unborn)) * 100 <= PREGNANCY_LIMIT) {
      let matched = 0;
      for (const p of pregList) {
        const who = ages.findIndex((a) => a === p.age && a >= 19);
        if (who >= 0) {
          ages.splice(who, 1);
          matched += 1;
        }
      }
      none.pregnant = matched > 0;
      none.pregnantCount = matched;
    }
  }
  // Everyone may have Apple Health. Still price plans for them, at full cost, in case they don't.
  if (!ages.length) return { ...none, fpl, ages: everyone, nobodyLeft: true };
  // Older adults have different Medicaid pathways. Do not present the adult
  // expansion screening threshold as an eligibility determination for them.
  if (fpl <= 138 && ages.some(age => age >= 65)) return { ...none, fpl, seniorCheck: true };
  if (employer) return { ...none, fpl, employer, medicaid: fpl <= 138 };
  if (noFederal) return { ...none, fpl, medicaid: fpl <= 138, stateAid: fpl <= 250 ? 185 * ages.length : 0 };
  if (fpl <= 138) return { ...none, fpl, medicaid: true };
  const share = expectedShare(fpl);
  if (share === null) return { ...none, fpl };
  const silver = plans.filter((p) => p.metal === "Silver" && !p.offExchange).map((p) => fullPremium(p, ages)).sort((a, b) => a - b);
  const benchmark = silver.every(Number.isFinite) ? silver[1] : null;
  const creditCents = benchmarkCredit(benchmark == null ? null : Math.round(benchmark * 100), income, fpl);
  if (creditCents == null) return { ...none, fpl, benchmarkMissing: true };
  const credit = creditCents / 100;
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
export const getsStateAid = (plan, help) => !plan.offExchange && Boolean(plan.state_aid || (help.noFederal && plan.standard && plan.metal === "Bronze"));

export function netPremium(plan, ages, help) {
  const full = fullPremium(plan, ages);
  if (full == null || plan.metal === "Catastrophic" || plan.offExchange) return full;
  const afterCredit = Math.max(0, full - help.credit);
  return cents(getsStateAid(plan, help) ? Math.max(0, afterCredit - help.stateAid) : afterCredit);
}

/**
 * Allocate household APTC and per-person state aid to a subgroup of Marketplace members
 * when people in the same tax household enroll in different Marketplace plans.
 */
export function subgroupHelp(plans, fullHelp, subAges) {
  if (!subAges.length || subAges.length >= fullHelp.ages.length) return { ...fullHelp, ages: subAges };
  const benchmarkFor = (ages) => {
    const silver = plans.filter((p) => p.metal === "Silver" && !p.offExchange).map((p) => fullPremium(p, ages)).sort((a, b) => a - b);
    return silver.every(Number.isFinite) ? silver[1] ?? null : null;
  };
  const allBench = benchmarkFor(fullHelp.ages);
  const subBench = benchmarkFor(subAges);
  const ratio = allBench > 0 && subBench != null ? Math.min(1, subBench / allBench) : subAges.length / fullHelp.ages.length;
  return {
    ...fullHelp,
    ages: subAges,
    credit: cents(fullHelp.credit * ratio),
    stateAid: cents(fullHelp.stateAid * (subAges.length / fullHelp.ages.length)),
  };
}

/** The plan's cost sharing once income-based Silver savings are applied. */
export function designFor(plan, designs, csr) {
  if (plan.offExchange) return designs[plan.design];
  if (csr && plan.csr === "limits") return designs[`${plan.design}-${csr}`] || designs[plan.design];
  return designs[csr && plan.csr === "standard" ? `silver${csr}` : plan.design];
}

/** Catastrophic plans are only sold to people under 30 (or with a hardship exemption). */
export const canBuy = (plan, ages) => plan.metal !== "Catastrophic" || ages.every((a) => a < 30);

/** Rank every plan by total yearly cost: premiums plus your share of care, less optional rewards. */
export function rankPlans({ plans, designs }, care, household, options = {}) {
  const help = options.help || financialHelp(plans, household);
  const { ages } = help;
  options = { ...options, ages };
  const months = Math.min(12, Math.max(1, Math.round(options.months || 12)));
  const unavailable = [];
  const rows = plans
    .filter((p) => canBuy(p, ages))
    .map((plan) => {
      const design = designFor(plan, designs, help.csr);
      const monthly = netPremium(plan, ages, help);
      const missing = () => {
        unavailable.push({ plan, monthly });
        return null;
      };
      if (!Number.isFinite(monthly) || !Number.isFinite(design?.deductible) ||
          !Number.isFinite(design.oop_max)) return missing();
      const run = simulate(plan, design, care, options);
      const total = annualTotal(Math.round(monthly * 100), run.owe, months);
      if (total == null) return missing();
      const premium = cents(monthly * months);
      const family = familyLimits(design, ages.length);
      const high = simulate(plan, design, care, { ...options, level: "high" }).owe;
      // Best case: the same care, all at clinics priced near the bottom of the insurer's range.
      const thrifty = simulate(plan, design, care, { ...options, level: "low" }).owe;
      const full = fullPremium(plan, ages);
      const credit = (plan.metal === "Catastrophic" || plan.offExchange) ? 0 : cents(Math.min(full, help.credit));
      const savings = { full, credit, state: cents(full - credit - monthly) };
      const videoSaves = run.lines.some((l) => l.item.video) ? cents(simulate(plan, design, care, { ...options, video: false }).owe - run.owe) : 0;
      const program = rewardProgram(plan, Number(plan.drugs?.split("@")[1]));
      const reward = options.rewards === true ? Math.max(0, Math.min(annualReward(program, ages), options.rewardCaps?.[plan.carrier] ?? Infinity)) : 0;
      const gross = {
        best: thrifty == null ? null : cents(premium + Math.min(thrifty, run.owe)),
        total: total / 100,
        worst: cents(premium + family.oop + run.uncovered),
      };
      const net = amount => amount == null ? null : cents(Math.max(0, amount - reward));
      return {
        plan, design, run, monthly, months, family, high: high == null ? null : net(premium + high), savings, videoSaves, premium, care: run.owe, program, reward, gross,
        best: net(gross.best), total: net(gross.total), worst: net(gross.worst),
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.total - b.total || a.worst - b.worst);
  return { help, rows, unavailable };
}

/** Miles between two [lat, lon] points. */
export function miles([aLat, aLon], [bLat, bLon]) {
  const rad = Math.PI / 180;
  const h = Math.sin(((bLat - aLat) * rad) / 2) ** 2 + Math.cos(aLat * rad) * Math.cos(bLat * rad) * Math.sin(((bLon - aLon) * rad) / 2) ** 2;
  return 7918 * Math.asin(Math.sqrt(h));
}

/** Check the actual priced drug (including substitutions) even after a manual tier change. */
export function preapprovals({ plan, run }) {
  return run.lines.filter(({ item }) => coverage(plan, item)?.pa).map(({ item }) => item);
}

/** Compare one exact drug, without the annual estimator's brand/generic substitutions. */
export function formularyGroups(plans, drug) {
  const groups = new Map();
  for (const plan of plans) {
    if (!groups.has(plan.drugs)) {
      groups.set(plan.drugs, { plans: [], rule: coverage(plan, drug) });
    }
    groups.get(plan.drugs).plans.push(plan);
  }
  return [...groups.values()];
}
