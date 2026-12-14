// Run the real offline exporter against every applicable national county schedule.
// One plan per schedule exercises the physical file, including ZIP-split regions.
// The separate issuer audit checks applicability across all local plan listings.
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { attachHistorical, hasSupplement } from '../site/us/compare.mjs';
import { applies, isFeeSchedule } from '../site/us/examples.mjs';
import { groupRows } from '../site/us/group-prices.mjs';
import { offlinePrices } from '../site/us/rates.js';

const path = (file) => new URL('../site/us/' + file + '.json', import.meta.url);
const read = (file) => JSON.parse(readFileSync(path(file)));
globalThis.fetch = async (url) => {
  assert.match(url, /^\.\/prices\/[\w/-]+\.json$/);
  return { ok: true, json: async () => read(url.slice(2, -5)) };
};
const { codes, counties, kaiser, moda, networks } = read('prices/index');
const checked = new Set();
const contactCounties = new Set();
let contactRows = 0;
const byType = {};
const urgent = { negotiated: 0, feeSchedule: 0, counties: new Set(), states: new Set(), npis: new Set() };
const inpatient = { prices: 0, counties: new Set(), states: new Set(), codes: new Set() };
let schedules = 0,
  prices = 0,
  regional = 0;
for (const state of Object.keys(read('data/states'))) {
  if (state === 'WA') continue;
  for (const [county, [, , hash]] of Object.entries(read('data/' + state))) {
    const files = [];
    if (counties.includes(county)) files.push([read('prices/' + county), '']);
    if (kaiser.includes(county)) for (const d of read('prices/kaiser/' + county)) files.push([d, 'kaiser/']);
    if (moda.includes(county)) files.push([read('prices/moda/' + county), 'moda/']);
    if (networks.includes(county))
      for (const d of read('prices/networks/' + county)) files.push([d, 'networks/']);
    if (!files.length) continue;
    const catalog = hasSupplement(state) ? state + '27/' + county : state + '/' + hash;
    const primary = read('data/' + catalog);
    let { plans, year } = primary;
    const historical = 'standards/' + state + year;
    if (year !== 2027 && existsSync(path(historical))) {
      const standards = read(historical);
      for (const p of plans) attachHistorical(p, standards, year);
    }
    for (const [d, folder] of files) {
      // Some December contracts only match the historical individual catalog.
      // Exercise those exact IDs without counting them as current-year matches.
      ({ plans, year } = primary);
      const matches = (p) => applies(d, p) && (!d.zips || !p.zips || p.zips.some((zip) => d.zips.includes(zip)));
      let p = plans.find(matches);
      if (!p && hasSupplement(state) && (d.plans?.length || d.products?.length) && !d.benchmarkOnly) {
        const older = read('data/' + state + '/' + hash);
        year = older.year;
        p = older.plans.find(matches);
        const terms = 'standards/' + state + year;
        if (p && existsSync(path(terms))) attachHistorical(p, read(terms), year);
      }
      if (!p) continue;
      const postal = d.zips?.find((zip) => !p.zips || p.zips.includes(zip)) || p.zips?.[0] || '';
      const raw = read('prices/' + folder + 'groups/' + (d.schedule ? d.schedule + '/' : '') + county);
      const records = d.region ? raw[d.region] : raw;
      const { services, groups, contacts } = await offlinePrices(county, postal, p);
      const actual = services.filter((s) => s.sites);
      const context = county + ' ' + p.id + ' ' + (d.schedule || d.region || folder);
      const contactIds = new Set();
      let n = 0;
      for (const code of Object.keys(d.prices)) {
        if (p.benefits[codes[code][0]] === 'Not covered') continue;
        const rows = groupRows(records, code, codes);
        if (!rows.length) continue;
        const item = actual.find((s) => s.groupSource.includes(' · ' + code + ' · '));
        assert.equal(item?.sites.length, rows.length, context + ' ' + code);
        for (const [i, { name, city, postal, price, street, phone }] of rows.entries()) {
          const [id, amount] = item.sites[i];
          assert.equal(groups[id], [name, city, postal].filter(Boolean).join(' · '), context);
          assert.equal(Math.round(amount * 100), price, context + ' ' + code);
          const office = street && /^[2-9]\d{2}[2-9]\d{6}$/.test(phone);
          if (office) {
            contactIds.add(id);
            assert.equal(contacts?.[id]?.[0], street, context);
            assert.equal(contacts?.[id]?.[1], phone, context);
          } else assert.equal(contacts?.[id], undefined, context);
        }
        if (d.feeCodes) {
          assert.equal(item.groupSource.includes('Published fee schedule'), isFeeSchedule(d, code), context);
          assert.equal(item.source.includes('Fee schedule'), isFeeSchedule(d, code), context);
        }
        const type = isFeeSchedule(d, code) ? 'feeSchedule' : d.derived ? 'derived' : 'negotiated';
        const key = year + '-' + type;
        byType[key] = (byType[key] || 0) + rows.length;
        if (code.endsWith('-UC')) {
          assert.equal(codes[code][0], 'Urgent care', context);
          assert.notEqual(type, 'derived', context);
          const centers = new Set();
          for (const { name, postal, price } of rows) {
            const npi = name.match(/ · NPI (\d{10})$/)?.[1];
            assert.ok(npi && price > 0 && !centers.has(npi), context + ' ' + name);
            assert.ok(!d.zips || d.zips.includes(postal), context + ' ' + postal);
            centers.add(npi);
            urgent.npis.add(npi);
          }
          urgent[type] += rows.length;
          urgent.counties.add(county);
          urgent.states.add(state);
        }
        if (d.inpatientVerified) {
          assert.match(code, /^MS-DRG-\d+-HOSP$/);
          assert.equal(codes[code][2], 'Hospital');
          assert.match(item.groupSource, /Inpatient hospital only/);
          inpatient.prices += rows.length;
          inpatient.counties.add(county);
          inpatient.states.add(state);
          inpatient.codes.add(code);
        }
        prices += rows.length;
        n++;
      }
      assert.equal(actual.length, n, context + ' unexpected additional services');
      assert.equal(contactIds.size, Object.keys(contacts || {}).length, context + ' extra registry contacts');
      if (contactIds.size) {
        contactRows += contactIds.size;
        contactCounties.add(county);
      }
      if (n) {
        schedules++;
        checked.add(county);
        if (d.zips) regional++;
      }
    }
  }
}
assert.ok(regional && prices && schedules && checked.size);
console.log(JSON.stringify({ countyAreas: checked.size, schedules, regional, prices, byType, contactRows, contactCounties: contactCounties.size,
  urgent: { ...urgent, counties: urgent.counties.size, states: [...urgent.states].sort(), npis: urgent.npis.size },
  inpatient: { prices: inpatient.prices, counties: inpatient.counties.size,
    states: [...inpatient.states].sort(), codes: inpatient.codes.size },
}));
