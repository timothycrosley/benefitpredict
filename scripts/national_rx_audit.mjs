// Measure the overlap of same-year formularies, product prices and standard
// benefits. Run the production cost engine so an unknown rule stays unknown.
import { readFileSync } from 'node:fs';
import {
  attachHistorical,
  attachRetail,
  estimateCare,
  formularyRows,
  hasSupplement,
} from '../site/us/compare.mjs';

function read(file) {
  return JSON.parse(readFileSync(new URL('../site/us/' + file + '.json', import.meta.url)));
}
const { products, date } = read('rx/products');
const states = {},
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
  const retail = ['AL', 'WY'].includes(state) && year === 2027 ? read('rx/retail/' + state + year) : null;
  const historical =
    ['IL', 'NM', 'KY'].includes(state) && !current && year === 2026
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
      if (!byList.has(file)) {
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
          const entry = list.rules[[...refs][0]];
          if (!tiers.has(entry[0])) tiers.set(entry[0], { entry, codes: [] });
          tiers.get(entry[0]).codes.push(code);
        }
        byList.set(file, tiers);
      }
      let used = false;
      for (const { entry, codes } of byList.get(file).values()) {
        const rules = new Map([[plan.id, [entry]]]);
        // Probe tier interpretability with a fixed price, independent of fill size.
        const cost = estimateCare(plan, [{ rules, allowed: 100 }]);
        if (!cost) continue;
        if (!Number.isFinite(cost.owe) || cost.owe < 0) throw Error(plan.id);
        used = true;
        for (const code of codes) priced.add(code);
      }
      if (used) plans++;
    }
  }
  states[state] = plans;
}
const measured = [...matched].filter((code) => ['ML', 'GM'].includes(products[code][2])).length;
console.log(JSON.stringify({ states, date, matched: matched.size, measured, priced: priced.size }));
