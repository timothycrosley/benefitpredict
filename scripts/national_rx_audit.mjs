// Measure the overlap of same-year formularies, product prices and standard
// benefits. Run the production cost engine so an unknown rule stays unknown.
import { readFileSync } from 'node:fs';
import {
  attachHistorical,
  attachRetail,
  estimateCare,
  formularyRows,
  hasSupplement,
  planDrugRules,
} from '../site/us/compare.mjs';

function read(file) {
  return JSON.parse(readFileSync(new URL('../site/us/' + file + '.json', import.meta.url)));
}
const { products, date } = read('rx/products');
let confirmedNC = 0;
const states = {},
  manualKaiser = {},
  matched = new Set(),
  priced = new Set();
for (const [state, [, year]] of Object.entries(read('data/states'))) {
  if (state === 'WA') continue;
  if (state === 'RI' || state === 'VT') {
    states[state] = 0;
    continue;
  }
  const current = hasSupplement(state);
  const folder = current ? 'rx/2027/' : 'rx/';
  const mapping = read(folder + state);
  const retail =
    ['AL', 'FL', 'LA', 'MT', 'NC', 'NH', 'OH', 'OK', 'TX', 'WY'].includes(state) && year === 2027
      ? read('rx/retail/' + state + year)
      : null;
  const historical =
    ['IL', 'NM', 'KY', 'MN'].includes(state) && !current && year === 2026
      ? read('standards/' + state + year)
      : null;
  const known = new Set(),
    byList = new Map();
  let plans = 0;
  for (const [county, [, , hash]] of Object.entries(read('data/' + state))) {
    const data = read(current ? 'data/' + state + '27/' + county : 'data/' + state + '/' + hash);
    for (const plan of data.plans) {
      const file = mapping[plan.id];
      if (!file || known.has(plan.id)) continue;
      known.add(plan.id);
      if (retail) attachRetail(plan, retail);
      if (historical) attachHistorical(plan, historical, data.year);
      const groupKey = plan.retail?.laBlue ? file + ':' + plan.retail.charges.length : file;
      if (!byList.has(groupKey)) {
        const list = read(folder + file);
        if (list.year !== (current ? 2027 : year)) throw Error('Wrong drug year for ' + plan.id);
        const groups = new Map();
        for (const [, rule, code] of formularyRows(list)) {
          if (!products[code]) continue;
          matched.add(code);
          if (!groups.has(code)) groups.set(code, new Set());
          groups.get(code).add(rule);
        }
        const tiers = new Map();
        for (const [code, refs] of groups) {
          if (refs.size !== 1) continue;
          const raw = list.rules[[...refs][0]];
          const entry = plan.retail?.laBlue ? planDrugRules(plan, [raw], products[code][0])[0] : raw;
          if (!tiers.has(entry[0])) tiers.set(entry[0], { entry, codes: [] });
          tiers.get(entry[0]).codes.push(code);
        }
        byList.set(groupKey, tiers);
      }
      let used = false;
      for (const { entry, codes } of byList.get(groupKey).values()) {
        const rules = new Map([[plan.id, [entry]]]);
        // Probe tier interpretability with a fixed price, independent of fill size.
        const cost = estimateCare(plan, [{ rules, allowed: 100 }]);
        if (!cost) continue;
        if (!Number.isFinite(cost.owe) || cost.owe < 0) throw Error(plan.id);
        used = true;
        for (const code of codes) priced.add(code);
      }
      if (used) plans++;
      else if (plan.retail?.nc) {
        const raw = byList.get(groupKey).get('GENERIC-BRAND-SPECIALTY')?.entry;
        const rules = new Map([[plan.id, [raw]]]);
        if (
          raw &&
          plan.retail.charges.every((_, i) =>
            Number.isFinite(
              estimateCare(plan, [{ rules, allowed: 100, ncTiers: { [plan.retail.nc]: i + 1 } }])?.owe,
            ),
          )
        )
          confirmedNC++;
      } else if (current && /^(89942GA|90296MD|94506DC)/.test(plan.id)) {
        // These lists omit strengths. Check a name with a single retail rule
        // using a supplied quote without counting it as an RxNorm price.
        const list = read(folder + file);
        const refs = new Set(list.rows.filter(([name]) => name === 'gabapentin').map(([, i]) => i));
        const rules = new Map([[plan.id, [...refs].map((i) => list.rules[i])]]);
        const quote = estimateCare(plan, [{ rules, allowed: 100 }]);
        if (quote && Number.isFinite(quote.owe)) manualKaiser[state] = (manualKaiser[state] || 0) + 1;
      }
    }
  }
  states[state] = plans;
}
const measured = [...matched].filter((code) => ['ML', 'GM'].includes(products[code][2])).length;
console.log(
  JSON.stringify({
    confirmedNC,
    states,
    manualKaiser,
    date,
    matched: matched.size,
    measured,
    priced: priced.size,
  }),
);
