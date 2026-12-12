import { comparisonData } from "./inputs.js?v=17dc044e63";

export function privateComparison(state, keepAll, fields) {
  const result = comparisonData(state, keepAll);
  if (!fields.has("ages")) {
    result.ages = "40";
    result.size = 1;
  }
  if (!fields.has("income") || !fields.has("ages")) result.income = "";
  if (!fields.has("care")) result.care = { physical: 1 };
  if (!fields.has("places")) {
    result.keep = [];
    delete result.listedOnly;
    delete result.includeFinders;
    delete result.travel;
  }
  if (state.customRewards) delete result.rewards;
  if (fields.has("care")) {
    result.swap = state.swap === true;
    result.denied = state.denied === true;
  }
  return result;
}

export function evidence(row) {
  const network = row.plan.net || row.plan.carrier;
  const lines = row.run.lines;
  const borrowed = [], sparse = [], assumed = [], risk = [];
  for (const {item} of lines) {
    const price = item.price?.[network];
    if (price?.est) borrowed.push(item.name);
    else if (price && price.n < 10) sparse.push(`${item.name} (${price.n} ${price.n === 1 ? "rate" : "rates"})`);
    if (row.design.assumed?.includes(item.benefit)) assumed.push(item.name);
    if (item.found?.risk) risk.push(item.name);
  }
  return { borrowed: [...new Set(borrowed)], sparse: [...new Set(sparse)], assumed: [...new Set(assumed)], risk: [...new Set(risk)] };
}

// Equal weight for each selected provider, pharmacy and prescription.
// A missing data point is unconfirmed, never evidence of exclusion.
export function matches(row) {
  const drugs = row.run.lines.filter(l => l.item.group === "rx" && !l.item.any_generic);
  const exact = drugs.filter(({item: i}) => i.found && !i.insteadOf && !i.uncovered &&
    !["pa","st","ql","risk","unsure","other","medical","out"].some(k => i.found[k]));
  return {
    count: row.kept.length - row.missing + row.listedCount + exact.length,
    total: row.kept.length + row.stores.length + drugs.length,
  };
}

export function hsaEstimate({deposit, employer, balance, rate}, family, care) {
  const limit = family ? 9000 : 4500;
  const eligible = Math.min(deposit, Math.max(0, limit - employer));
  return { eligible, limit, savings: eligible * rate / 100, remaining: Math.max(0, care - balance - eligible - employer) };
}

// Compare one adjudicated line after network adjustments. Use pennies throughout.
export function reconcile({charge, allowed, paid, deductible, share, code}, codes, estimate) {
  const notes = [];
  if (code && codes.length && !codes.includes(code.trim())) notes.push("The code differs from the estimate. Ask which service and modifiers were billed.");
  if (allowed > charge) notes.push("The allowed amount exceeds the billed charge. Check that both amounts cover the same line.");
  if (deductible > share) notes.push("The deductible exceeds the patient share. Check for a credit or a separate claim.");
  if (Math.abs(allowed - paid - share) > 1) notes.push("Plan payment and patient share don’t add up to the allowed amount. Check adjustments, other insurance or a denied line.");
  if (Math.abs(share - estimate) > 1) notes.push("Check the network, negotiated rate, separate facility charges and spending credited before this claim.");
  return notes;
}

export function crossing(baseline, calculate, max = 52) {
  const winner = baseline.indexOf(Math.min(...baseline));
  for (let n = 1; n <= max; n++) {
    const totals = calculate(n);
    const other = totals.indexOf(Math.min(...totals));
    if (totals[other] < totals[winner]) return { n, winner, other, totals };
  }
  return null;
}
