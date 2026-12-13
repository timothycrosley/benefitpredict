// Measure the overlap of same-year formularies, product prices and standard
// benefits. Run the production cost engine so an unknown rule stays unknown.
import { readFileSync } from 'node:fs';
import { estimateCare } from '../site/us/compare.mjs';

function read(file) {
  return JSON.parse(readFileSync(new URL('../site/us/' + file + '.json', import.meta.url)));
}
const { products, date } = read('rx/products');
const states = {},
  matched = new Set(),
  priced = new Set();
for (const [state, [, year]] of Object.entries(read('data/states'))) {
  if (state === 'WA') continue;
  if (state === 'CA' || state === 'RI' || state === 'VT') {
    states[state] = 0;
    continue;
  }
  const current = ['OR', 'GA', 'NJ', 'NV', 'PA', 'NY', 'ID'].includes(state);
  const folder = current ? 'rx/2027/' : 'rx/';
  const mapping = read(folder + state);
  const known = new Set(),
    byList = new Map();
  let plans = 0;
  for (const [county, [, , hash]] of Object.entries(read('data/' + state))) {
    const data = read(current ? 'data/' + state + '27/' + county : 'data/' + state + '/' + hash);
    for (const plan of data.plans) {
      const file = mapping[plan.id];
      if (!file || known.has(plan.id)) continue;
      known.add(plan.id);
      if (!byList.has(file)) {
        const list = read(folder + file);
        if (list.year !== (current ? 2027 : year)) throw Error('Wrong drug year for ' + plan.id);
        const groups = new Map();
        for (const [, rule, code] of list.rows) {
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
        const cost = estimateCare(plan, [{ rules, allowed: products[codes[0]][1] * 30 + 10 }]);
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
console.log(JSON.stringify({ states, date, matched: matched.size, priced: priced.size }));
