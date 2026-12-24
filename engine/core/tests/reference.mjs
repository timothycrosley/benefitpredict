// Generate synthetic cases in memory from the current browser implementation.
import * as shared from '../../../site/app/engine.js';
import { claim, newYear } from '../../../site/wa/king/engine.js';

const cases = { premiums: [], guidelines: [], credits: [], totals: [], claims: [], years: [] };
for (const length of [1, 8, 47, 51]) {
  const band = Array.from({ length }, (_, i) => 10001 + i * 137);
  for (const ages of [[0], [17], [18], [64], [90], [32, 20, 15, 1, 19, 65], [5, 4, 3, 2]]) {
    for (const tier of [0, 4, 7, 8]) {
      for (const rates of [band, [null, ...band.slice(1)]]) {
        cases.premiums.push([rates, ages, tier, shared.premiumFor(rates, ages, tier)]);
      }
    }
  }
}
for (const state of ['WA', 'AK', 'HI', 'DC']) {
  for (const size of [0, 1, 2, 8, 99]) {
    cases.guidelines.push([state, size, shared.povertyGuideline(state, size) * 100]);
  }
}
for (const threshold of [100, 133, 150, 200, 250, 300, 400]) {
  for (const offset of [-0.01, 0, 0.01]) {
    const percent = threshold + offset;
    for (const income of [0, 1234567, 4000000, 12000000]) {
      cases.credits.push([percent, income, shared.expectedShare(percent),
        shared.benchmarkCredit(90123, income / 100, percent)]);
    }
  }
}
for (let months = 0; months <= 13; months++) {
  cases.totals.push([months, shared.annualTotal(13000, 14.81, months)]);
}

let seed = 2027;
function draw(n) {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
  return Math.floor((seed / 2 ** 32) * n);
}
const cents = n => Math.round(n * 100);
for (let i = 0; i < 5000; i++) {
  const allowed = draw(500000), remaining = draw(200000), room = draw(400000);
  const deductible = draw(2) === 1, days = 1 + draw(5);
  const copay = draw(2) ? draw(20000) : null;
  const coins = [0, 0.05, 0.15, 0.2, 0.333, 0.5, 1][draw(7)];
  const result = shared.costShare({
    allowed: allowed / 100, remaining: remaining / 100, room: room / 100,
    deductible, days, copay: copay === null ? null : copay / 100, coins,
  });
  cases.claims.push([allowed, remaining, room, deductible, days, copay, coins,
    cents(result.deductible), cents(result.owe), result.limited]);
}

// Use the WA adapter for running balances. Exclude first visits and statutory
// overrides, which must be resolved before the core sees a claim.
for (const rx of [0, 250]) {
  const design = { deductible: 1100, rx_deductible: rx, oop_max: 2300, rules: {
    primary: { copay: 25 }, lab: { ded: true, coins: 0.2 }, rx: { ded: true, copay: 30 },
  }};
  for (let i = 0; i < 50; i++) {
    const year = newYear(design), events = [];
    for (let j = 0; j < 25; j++) {
      const row = ['primary', 'lab', 'rx'][draw(3)], allowed = draw(90000);
      const q = claim(design, year, row, allowed / 100);
      events.push([row, allowed, cents(q.owe), cents(q.planPays),
        cents(year.deductible), cents(year.rxDeductible), cents(year.oop)]);
    }
    cases.years.push([rx * 100, events]);
  }
}
process.stdout.write(JSON.stringify(cases));
