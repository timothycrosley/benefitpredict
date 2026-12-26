import assert from 'node:assert/strict';
import test from 'node:test';
import { gzipSync } from 'node:zlib';
import { createHash } from 'node:crypto';
import { countyCatalog, joinPrices, procedureRows, requestScope, verified } from '../site/app/releases.js';
import { premiumFor, povertyGuideline, benchmarkCredit } from '../site/app/engine.js';
import { setRemember, savingAllowed, writeHousehold, OPT_OUT } from '../site/app/privacy.js';
import { fullPremium } from '../site/wa/king/engine.js';
import { benchmarkSavings2027 } from '../site/us/compare.mjs';

test('shared rating and federal calculation keep units, states and missing rates distinct', () => {
  const cents = Array.from({ length: 51 }, (_, i) => i + 10001);
  const ages = [68, 32, 18, 9, 8, 4];
  assert.equal(premiumFor(cents, ages) / 100, fullPremium({ premiums: cents.map(v => v / 100) }, ages));
  assert.equal(premiumFor([], ages), null);
  assert.equal(povertyGuideline('HI', 1), 18360);
  assert.equal(povertyGuideline('AK', 2), 27050);
  assert.equal(benchmarkCredit(null, 40000, 200), null);
  for (const fpl of [100, 132.99, 133, 200, 250, 300, 400]) {
    const income = fpl * povertyGuideline('TX', 2) / 100;
    assert.equal(benchmarkSavings2027(90123, 'TX', 2, income).credit, benchmarkCredit(90123, income, fpl));
  }
});

test('a supplement cannot be mistaken for the reference catalog', () => {
  const plan = { id: 'x', rates: {}, benefits: {} };
  const data = { state: 'CA', counties: { '06001': ['Alameda County', '1', 'key'] }, base_year: 2026,
    catalogs: { 'CA/key': { year: 2026, plans: [plan] } } };
  assert.equal(countyCatalog(data, 'CA', '06001', 2026).catalog.year, 2026);
  assert.throws(() => countyCatalog(data, 'CA', '06001', 2027));
  assert.throws(() => countyCatalog(data, 'CA', '06003', 2026));
  assert.throws(() => countyCatalog(data, 'TX', '06001', 2026));
});

test('price joins never fall through to another year, county, network or invalid amount', () => {
  const plan = { county: '48201', year: 2027, plan_id: 'x', network: 'one', evidence: 'network-name match', catalog: 'TX/key' };
  const row = ['one', '48201', 1, 'fee schedule', 'primary', '', [9900, 5000], '2026-12-01', 'provider scope unverified', ['a'.repeat(64)]];
  const input = { plans: [plan], planId: 'x', county: '48201', year: 2027, code: '99213', catalogKey: 'TX/key',
    providers: [{ provider_id: 1, provider: 'One', city: 'A', county: '48201' },
      { provider_id: 1, provider: 'Two', city: 'B', county: '48001' }], rows: [row, ['two', ...row.slice(1)]] };
  const result = joinPrices(input);
  assert.equal(result.evidence, 'network-name match');
  assert.equal(result.rows.length, 1);
  assert.equal(result.rows[0].name, 'One');
  assert.deepEqual([result.low, result.high], [50, 99]);
  for (const changed of [{ year: 2026 }, { county: '48001' }, { planId: 'y' }, { rows: [] }])
    assert.equal(joinPrices({ ...input, ...changed }).found, false);
  for (const amounts of [[], [0], [-1], [null], ['900'], [NaN], [11.5]]) {
    const invalid = row.slice();
    invalid[6] = amounts;
    assert.throws(() => joinPrices({ ...input, rows: [invalid] }));
  }
  assert.throws(() => joinPrices({ ...input, providers: [] }));
  assert.throws(() => joinPrices({ ...input, plans: [plan, plan] }));
});

test('the expanded index isolates one code per search and rejects missing or truncated blocks', async () => {
  const digest = 'f'.repeat(64);
  const data = { J1234: [[1]], 'MS-DRG-788': [[2], [3]] };
  const info = { format: 'blocks-1', parts: { J1234: [1, 0], 'MS-DRG-788': [2, 0] }, blocks: [digest] };
  for (const code of Object.keys(data)) {
    const rows = await procedureRows(info, code, async (file, checksum) => {
      assert.equal(file, 'part-0');
      assert.equal(checksum, digest);
      return data;
    });
    assert.deepEqual(rows, data[code]);
  }
  for (const invalid of [{}, { J1234: [] }, { J1234: [[], []] }])
    await assert.rejects(procedureRows(info, 'J1234', async () => invalid));
  for (const index of [-1, 2, '0', '../']) {
    const bad = { ...info, parts: { J1234: [1, index] } };
    await assert.rejects(procedureRows(bad, 'J1234', () => assert.fail()), /Unexpected/);
  }
  const prior = { codes: { J1234: [1, digest] } };
  assert.deepEqual(await procedureRows(prior, 'J1234', () => data.J1234), data.J1234);
});

test('a location change invalidates a verified cached response and corrupt files fail closed', async () => {
  const body = gzipSync('{"ok":true}');
  const digest = b => createHash('sha256').update(b).digest('hex');
  const scope = requestScope();
  const old = scope.start();
  const pending = verified(new Response(body), digest(body), old);
  const current = scope.start();
  await assert.rejects(pending, { name: 'AbortError' });
  assert.deepEqual(await verified(new Response(body), digest(body), current), { ok: true });
  for (const invalid of [gzipSync(''), gzipSync('{"broken":'), body.subarray(0, 10)])
    await assert.rejects(verified(new Response(invalid), digest(invalid)));
  await assert.rejects(verified(new Response(body), '0'.repeat(64)));
});

test('opt-out purges both household formats without touching unrelated keys', t => {
  const store = () => Object.assign(Object.create({
    setItem(k, v) { this[k] = v; }, getItem(k) { return this[k] ?? null; }, removeItem(k) { delete this[k]; },
  }), { untouched: 'yes' });
  const original = ['sessionStorage', 'localStorage'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]);
  t.after(() => {
    for (const [key, prop] of original) {
      if (prop) Object.defineProperty(globalThis, key, prop);
      else delete globalThis[key];
    }
  });
  for (const [key] of original) Object.defineProperty(globalThis, key, { value: store(), configurable: true });
  for (const k of ['benefitpredict.wa.king.v2', 'benefitpredict.household.TX.48201', 'benefitpredict.us.comparison.v1', 'benefitpredict.workplace.v1']) {
    assert.ok(writeHousehold(k, { people: [{ age: 8, noFederal: true }] }));
    assert.doesNotMatch(localStorage[k], /noFederal/);
  }
  setRemember(false);
  assert.equal(savingAllowed(), false);
  assert.deepEqual(Object.keys(localStorage), ['untouched', OPT_OUT]);
  assert.equal(writeHousehold('benefitpredict.wa.king.v2', {}), false);
});

test('both source schemas agree on copay, coinsurance, deductible and the payment ceiling', async () => {
  const { estimateVisit } = await import('../site/us/compare.mjs');
  const { claim, newYear } = await import('../site/wa/king/engine.js');
  const { annualTotal } = await import('../site/app/engine.js');
  for (const [rule, label] of [
    [{ copay: 30 }, '$30'], [{ coins: .2, ded: true }, '20% after deductible'],
    [{ copay: 15, ded: true }, '$15 after deductible'],
  ]) {
    for (const paid of [0, 80, 120, 190, 200]) {
      const design = { rules: { visit: rule }, oop_max: 200, deductible: 100 };
      const result = claim(design, newYear(design, { paid }), 'visit', 137.25);
      const compare = estimateVisit(label, 137.25, Math.max(0, 100 - paid), 200 - paid);
      assert.deepEqual(compare, { deductible: result.deductible, owe: result.owe });
    }
  }
  assert.equal(annualTotal(null, 0), null);
  assert.equal(annualTotal(0, null), null);
  assert.equal(annualTotal(13000, 14.8, 6), 79480);
});

import { countyRoute, routeInput } from '../site/app/location.js';
import { featuredPlan, rangeBar, planRange, costScale } from '../site/app/plan-view.js';

test('county links keep historical years and discard personal fragments', () => {
  assert.equal(countyRoute('WA','King County'), '/wa/king/');
  assert.equal(countyRoute('LA','St. John the Baptist Parish'), '/la/st-john-the-baptist/');
  assert.equal(countyRoute('AK','Dillingham Census Area',true), '/ak/dillingham/?year=2026');
  const incoming = routeInput({}, { hash: '#CA/06037/2026', search: '' });
  assert.equal(incoming.year, '2026');
  assert.equal(incoming.id, '06037');
  assert.equal(countyRoute('CA', 'Los Angeles County', true), '/ca/los-angeles/?year=2026');
  assert.equal(countyRoute('../', 'King'), '/us/');
});

test('shared plan card escapes plan names and distinguishes premiums from a full bill', () => {
  const html = featuredPlan({name: '<script>', reason: '<issuer>', annual: 1200, premium: 1200, care: null});
  assert.match(html, /Care excluded/);
  assert.doesNotMatch(html, /<script>|<issuer>|Care <b>\$0/);
  const partial = rangeBar({ best: 900, expected: null, worst: 1200 }, { min: 0, span: 1200 });
  assert.match(partial, /Care unavailable/);
  assert.match(partial, /range-dot dot-worst/);
  assert.doesNotMatch(partial, /range-dot dot-expected/);
});

test('annual endpoints use the same household period and rewards as the estimate', () => {
  const costs = planRange({ premium: 6000, expected: 6850, limit: 8200, reward: 150, excluded: 25 });
  assert.deepEqual([costs.best, costs.expected, costs.worst], [5850, 6850, 14075]);
  const noLimit = planRange({ premium: 7800, expected: 8000, limit: null });
  const scale = costScale([costs, noLimit]);
  assert.equal(scale.max, 15075);
  const bar = rangeBar(noLimit, scale);
  assert.match(bar, /Limit unknown/);
  assert.doesNotMatch(bar, /Unbounded|dot-worst|range-span/);
  const only = planRange({ premium: 100, expected: 0, limit: 1000, reward: 110, premiumsOnly: true });
  assert.deepEqual([only.best, only.expected, only.worst], [0, null, 990]);
  assert.match(rangeBar(only, scale), /Care excluded/);
  assert.equal(planRange({ premium: 100, expected: 1300, limit: 1000 }).worst, null);
  const quote = planRange({ premium: null, expected: 0, limit: 200 });
  assert.equal(costScale([quote]), null);
  assert.doesNotMatch(rangeBar(quote, null), /range-dot|\$0/);
});

import { careRows } from '../site/app/care.js';

test('overlapping examples share counts only for the same person and rate', () => {
  const a = { member: 0, example: 'A', service: 'Visit', qty: 2, localRates: new Map(), reference: 'Rate', allowed: 99 };
  const b = { ...a, example: 'B', qty: 3 };
  const rows = careRows([a, b, { ...b, member: 1 }, { ...b, allowed: 55 }, { ...a, example: undefined }]);
  assert.deepEqual(rows.map(row => row.item.qty), [3, 3, 3, 2]);
  assert.deepEqual(rows[0].sources, [a, b]);
  assert.equal(careRows([a])[0].item.qty, 2);
});

test('inferred offers count unique negotiated organizations within one role and modifier', () => {
  const plan = { county: '13001', year: 2027, plan_id: 'x', network: 'n',
    evidence: 'inferred product match', catalog: 'GA/key' };
  const row = ['n', '13001', 1, 'negotiated', 'primary', '', [4500], '2026-12-01',
    'provider scope unverified', ['a'.repeat(64)]];
  const args = { plans: [plan], county: '13001', planId: 'x', code: '99213', year: 2027,
    catalogKey: plan.catalog, providers: [1, 2, 3, 4].map(provider_id =>
      ({ provider_id, county: '13001', provider: 'Group ' + provider_id, city: 'Town' })),
    rows: [row, row, row.with(2, 2), row.with(2, 3).with(5, '25'), row.with(2, 4).with(3, 'fee schedule')] };
  assert.equal(joinPrices(args).comparableOrganizations, 2);
  const facility = row.with(2, 2).with(9, ['03dad96c340771aecd0785ebf81d45f866de23c6855e3e48bd95e176442ef310']);
  const separated = joinPrices({ ...args, rows: [row, facility] });
  assert.equal(separated.comparableOrganizations, 1);
  assert.equal(separated.rows[1].setting, 'Inpatient facility only');
  assert.throws(() => joinPrices({ ...args, rows: [row.with(8, 'single network')] }));
  plan.evidence = 'exact disclosure ID, inferred network continuity';
  assert.equal(joinPrices(args).evidence, plan.evidence);
  assert.equal(joinPrices(args).rows[0].providerId, 1);
  plan.evidence = 'unreviewed';
  assert.throws(() => joinPrices(args));
});
