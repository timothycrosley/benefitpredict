// Offline replay against real, unpacked npm tarballs (strip the package/ prefix).
// node scripts/additive_js_check.mjs ROOT/r2 DATA_PACKAGE WASM_PACKAGE
// No network or build writes. The caller validates the SSD before this read.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { PIN } from '../site/app/releases.js';
import { premiumFor } from '../site/app/engine.js';
import * as website from '../site/guides/market.mjs';

const [r2, reader, wasm] = process.argv.slice(2);
assert(r2 && reader && wasm, 'Expected staged r2, unpacked data package and unpacked WASM package');
globalThis.fetch = () => assert.fail('Network access forbidden');
const load = (root, path) => import(pathToFileURL(resolve(root, path)));
const clients = {
  website,
  data: await load(reader, 'guides/market.mjs'),
  wasm: await load(wasm, 'county.mjs'),
};
const engine = await (await load(wasm, 'index.mjs')).createEngine();
const revision = website.additionsRevision;
assert.match(revision, /^[a-f0-9]{64}$/);
const start = performance.now();
const release = 'releases/additions-' + revision;
const local = key => readFileSync(join(r2, release, key));
const sha = raw => createHash('sha256').update(raw).digest('hex');
const index = local('index.json');
assert.equal(sha(index), revision);
const { schema, parent, states } = JSON.parse(index);
assert.equal(schema, 1);
assert.equal(parent, PIN);
const report = {
  revision, parent, states: Object.keys(states).length, counties: 0, listings: 0,
  details: 0, priceGroups: 0, historicalPrices: 0, premiums: 0, premiumChecks: 0,
  householdSchedules: 0, householdChecks: 0, ageSchedules: 0, ageChecks: 0, clients: {},
};
// Explicitly select each filed family tier. Ages are fixtures for comparison,
// never a substitute for checking eligibility or determining the correct tier.
const households = [
  ['Individual', [26]],
  ['Couple', [26, 27]],
  ['Subscriber and one dependent', [26, 7]],
  ['Subscriber and two dependents', [26, 7, 4]],
  ['Subscriber and three or more dependents', [26, 7, 4, 2]],
  ['Couple and one dependent', [26, 27, 7]],
  ['Couple and two dependents', [26, 27, 7, 4]],
  ['Couple and three or more dependents', [26, 27, 7, 4, 2]],
];
const householdCounties = new Set();
function checkHousehold(listing, county) {
  const {premium, benefits, plan_id} = listing;
  assert.equal(plan_id, '56184NY0220002');
  assert.equal(listing.submission, 'MVPH-134941994');
  assert.equal(listing.metal, 'Catastrophic');
  assert.match(premium.scope, /Catastrophic coverage requires special federal eligibility/);
  assert.match(premium.scope, /child-only/);
  assert(benefits.sharedVisits);
  assert.deepEqual(benefits.freeVisits, {'Primary care': 3, 'Outpatient mental health': 3});
  assert(!('age_bands' in premium || 'tobacco_monthly_cents' in premium));
  assert.equal(Object.keys(premium.monthly_cents).length, households.length);
  const band = households.map(([label]) => premium.monthly_cents[label]);
  assert(band.every(value => Number.isSafeInteger(value) && value > 0));
  assert.equal(new Set(band.slice(2, 5)).size, 1);
  assert.equal(new Set(band.slice(5)).size, 1);
  for (const [tier, [, ages]] of households.entries()) {
    assert.equal(premiumFor(band, ages, tier), band[tier]);
    const result = engine.run('premium_for', {ages, premiums_cents: band, tier});
    assert.equal(result.monthly_cents, band[tier]);
    ++report.householdChecks;
    ++report.premiumChecks;
  }
  assert(!householdCounties.has(county));
  householdCounties.add(county);
  ++report.householdSchedules;
}
const root = 'https://data.benefitpredict.org/' + release + '/';
const expectedOptions = { credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer' };
const hash = obj => sha(JSON.stringify(obj));
const totals = Object.keys(clients).map(name =>
  report.clients[name] = {lookups: 0, filters: 0, integrityFailuresRejected: 0});
const projection = createHash('sha256');
const filters = new Set();

for (const [state, counties] of Object.entries(states)) {
  assert.match(state, /^[A-Z]{2}$/);
  for (const [county, entries] of Object.entries(counties)) {
    assert.match(county, /^\d{5}$/);
    const payloads = new Map([['index.json', index]]);
    const expected = {state, county, year: 2027, revision, listings: [], details: [], historicalPrices: []};
    for (const [kind, [n, bytes, digest]] of Object.entries(entries)) {
      assert(['catalog', 'supplement', 'prices'].includes(kind));
      const key = kind + '/' + state + '/' + county + '.json.gz';
      const body = local(key);
      assert.equal(body.length, bytes);
      assert.equal(sha(body), digest);
      payloads.set(key, body);
      const data = JSON.parse(gunzipSync(body));
      assert.deepEqual([data.state, data.county, data.year], [state, county, 2027]);
      if (kind === 'prices') {
        assert.equal(new Set(data.fields).size, data.fields.length);
        let prices = 0;
        for (const row of data.rows) {
          assert.equal(row.length, data.fields.length);
          const group = {};
          data.fields.forEach((name, i) => { group[name] = row[i]; });
          assert(group.plans.length && group.plans.length === new Set(group.plans).size);
          assert(['plan','product'].includes(group.disclosure_level));
          assert(Number.isSafeInteger(group.cents) && group.cents > 0);
          assert(!('patient_estimate' in group || 'participation_confirmed' in group));
          prices += group.plans.length;
          group.participation_confirmed = false;
          group.patient_estimate = false;
          expected.historicalPrices.push(group);
        }
        assert.equal(prices, n);
        report.historicalPrices += prices;
        report.priceGroups += data.rows.length;
      } else if (kind === 'catalog') {
        assert.equal(data.plans.length, n);
        expected.listings = data.plans;
        report.listings += n;
      } else {
        assert.equal(data.records.length, n);
        expected.details = data.records;
        report.details += n;
      }
    }
    const expectedHash = hash(expected);
    projection.update(expectedHash);
    ++report.counties;
    const get = async (url, options) => {
      assert.deepEqual(options, expectedOptions);
      assert(url.startsWith(root));
      const key = url.slice(root.length);
      assert(payloads.has(key), 'Unexpected URL or query parameter');
      return new Response(payloads.get(key));
    };
    const sampleKey = [state, ...Object.keys(entries)].join('-');
    const sample = !filters.has(sampleKey);
    filters.add(sampleKey);
    for (const [name, client] of Object.entries(clients)) {
      assert.equal(client.additionsRevision, revision);
      const counts = report.clients[name];
      const actual = await client.additionalCountyData({state, county}, get);
      assert.equal(hash(actual), expectedHash, [name, state, county].join(' '));
      counts.lookups++;
      if (name === 'wasm') {
        for (const listing of actual.listings) {
          const {premium} = listing;
          if (!premium) continue;
          ++report.premiums;
          if (state === 'NY') {
            checkHousehold(listing, county);
            continue;
          }
          ++report.ageSchedules;
          assert.deepEqual(premium.age_bands, ['0-14', ...Array.from({length: 49}, (_,i) => String(15+i)), '64+']);
          for (const band of [premium.monthly_cents, premium.tobacco_monthly_cents]) {
            assert.equal(band.length, 51);
            for (const [i, cents] of band.entries()) {
              ++report.ageChecks;
              assert.equal(premiumFor(band, [14+i], 0), cents);
              const result = engine.run('premium_for', {ages: [14+i], premiums_cents: band, tier: 0});
              assert.equal(result.monthly_cents, cents);
              ++report.premiumChecks;
            }
          }
        }
      }
      if (sample) {
        const first = expected.historicalPrices[0];
        const planId = first?.plans[0] ?? expected.listings[0]?.plan_id ?? expected.details[0]?.plan_id;
        assert(planId);
        const code = first?.code;
        const one = await client.additionalCountyData({state, county, planId, code}, get);
        assert.equal(hash(one), hash({
          ...expected,
          listings: expected.listings.filter(p => p.plan_id === planId),
          details: expected.details.filter(p => p.plan_id === planId),
          historicalPrices: expected.historicalPrices.filter(p => p.plans.includes(planId) && p.code === code),
        }));
        counts.filters++;
      }
      if (counts.lookups === 1) {
        for (const badKey of payloads.keys()) {
          await assert.rejects(client.additionalCountyData({state, county}, async (url, opts) => {
            if (url !== root + badKey) return get(url, opts);
            const broken = Buffer.from(payloads.get(badKey));
            broken[0] ^= 1;
            return new Response(broken);
          }), /Unexpected marketplace release data/);
          counts.integrityFailuresRejected++;
        }
      }
    }
  }
}
assert(report.counties && report.premiumChecks && report.details && report.historicalPrices);
assert.equal(report.ageSchedules, 848);
assert.equal(report.ageChecks, 848 * 51 * 2);
assert.equal(report.householdSchedules, 40);
assert.equal(report.householdChecks, 40 * 8);
for (const stats of totals) assert.equal(stats.lookups, report.counties);
console.log(JSON.stringify({...report, projection: projection.digest('hex'),
  elapsedSeconds: (performance.now() - start) / 1000}, null, 2));
