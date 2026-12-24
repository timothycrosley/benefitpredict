// Run with node scripts/rx-strength-pilot.mjs [path to King County data].
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { poolStrengths, fillPrice, applyWashingtonPrices } from '../site/us/fill-price.mjs';
import { simulate } from '../site/wa/king/engine.js';

const read = file => JSON.parse(readFileSync(file, 'utf8'));
const source = read(new URL('../site/us/rx/products.json', import.meta.url));
const pooled = poolStrengths(source);
const cents = value => Math.round(100 * value);
function compare(label, rows) {
  const changes = rows.map(([before, after]) => cents(after) - cents(before));
  const absolute = changes.map(Math.abs).sort((a, b) => a - b);
  const count = predicate => changes.filter(predicate).length;
  console.log(label, {
    total: rows.length, higher: count(d => d > 0), lower: count(d => d < 0),
    unchanged: count(d => d === 0),
    medianAbsolute: (absolute[Math.floor((rows.length - 1) / 2)] + absolute[Math.floor(rows.length / 2)]) / 200,
    atLeast10: count(d => Math.abs(d) >= 1000),
    atLeast100: count(d => Math.abs(d) >= 10000),
  });
}
const pills = Object.entries(pooled.products).filter(([, product]) => product[3]);
const families = [...new Set(pooled.families.values())];
console.log('Survey', source.date, 'groups', families.length, 'separate', families.filter(f => f.separate).length,
  'combined', families.filter(f => !f.separate).length);
const fills = pills.map(([id, p]) => [+fillPrice(source.products[id], 30), +fillPrice(p, 30), p[0]]);
const largest = rows => rows.slice().sort(([a,b], [c,d]) => Math.abs(d-c) - Math.abs(b-a)).slice(0, 5);
compare('National, 30 units per product', fills);
compare('Unbranded pills', fills.filter(([, , name]) => !name.includes('[')));
compare('Branded pills', fills.filter(([, , name]) => name.includes('[')));
console.table(largest(fills));
console.table(fills.filter(([, , name]) => /^pantoprazole /.test(name)));

if (process.argv[2]) {
  const load = name => read(join(process.argv[2], name + '.json'));
  const { drugs } = load('services');
  const { plans, designs } = load('plans')[2027];
  const pilot = structuredClone(drugs);
  applyWashingtonPrices(pilot, load('rx-identity'), source);
  const monthly = [], annual = [], pantoprazole = [];
  for (const [i, drug] of pilot.entries()) {
    if (drug.combined || !drug.strengthCount) continue;
    const selected = drug.groupedUnder ? pilot.find(d => d.id === drug.groupedUnder) : drug;
    monthly.push([drugs[i].price, drug.price, drug.name]);
    for (const plan of plans) {
      const run = item => simulate(plan, designs[plan.design], [{ item, qty: 12 }], { swap: false }).owe;
      const row = [run(drugs[i]), run(selected), drug.name];
      annual.push(row);
      if (drug.name.startsWith('Pantoprazole ')) pantoprazole.push(row);
    }
  }
  console.log('King County 2027 plans', plans.length);
  compare('Estimated price per configured fill', monthly);
  console.table(largest(monthly));
  compare('Annual member cost, 12 fills alone per plan and product', annual);
  compare('Generic pantoprazole annual member cost', pantoprazole);
  console.log('Pantoprazole annual changes in cents', [...new Set(pantoprazole.map(([a,b]) => cents(b)-cents(a)))]);
}
