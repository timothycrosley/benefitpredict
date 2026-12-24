import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import test from 'node:test';
import { BenefitPredict, createEngine, EngineError, downloadMarket, fromWashington, localPlans } from 'benefitpredict';

const data = JSON.parse(await readFile('dc-market.json'));
const bytes = await readFile(new URL(import.meta.resolve('benefitpredict/benefitpredict.wasm')));
const engine = await createEngine(bytes);
const dc = new BenefitPredict(engine, data);
const query = { county: '11001', year: 2027, ages: [35] };

test('errors remain distinct from zero, and memory can grow between calls', async () => {
  const request = { schema_version: 1, operation: 'annual_total', input: { months: 1, monthly_cents: 0, care_cents: 0 } };
  assert.equal(engine.execute(request).result.total_cents, 0);
  assert.equal(engine.execute({ ...request, schema_version: 2 }).error.code, 'unsupported_version');
  assert.equal(engine.execute({ ...request, operation: 'x'.repeat(900000) }).error.code, 'unsupported_operation');
  assert.equal(engine.execute(request).result.total_cents, 0);
  assert.throws(() => engine.execute({ income: NaN }), EngineError);
  assert.throws(() => engine.run('annual_total', {}), { code: 'invalid_input' });
  await assert.rejects(createEngine(bytes.slice(0, 6)), { code: 'wasm_init' });
  await assert.rejects(createEngine(new Uint8Array([0,97,115,109,1,0,0,0])), { code: 'wasm_init' });
});

test('offline snapshot, no fetch, and ordered batches with different ages', async () => {
  const before = globalThis.fetch;
  globalThis.fetch = () => { throw Error('No network'); };
  try {
    const first = dc.rankPlans(query);
    assert.ok(first.length > 1);
    assert.equal(first[0].status, 'complete');
    assert.equal(first[0].annual_cost_cents, first[0].monthly_premium_cents * 12);
    assert.deepEqual(first[0], dc.estimate({ ...query, planId: first[0].id }));
    const market = dc.snapshot();
    const offline = await BenefitPredict.load('DC', { market, wasm: bytes });
    market.book.catalogs = {};
    assert.deepEqual(offline.rankPlans(query), first);
    const households = [35, 34, 65].map(age => ({ ages: [age] }));
    const options = { county: query.county, year: query.year, households, batchSize: 2 };
    const expected = households.map(h => dc.rankPlans({ ...query, ...h }));
    assert.deepEqual(dc.simulate(options), expected);
    assert.deepEqual(Array.from(dc.batches(options), chunk => chunk.length), [2, 1]);
  } finally { globalThis.fetch = before; }
});

test('missing inputs remain visible', async () => {
  for (const invalid of [{ ages: [] }, { income: 1.001 }, { county: 'King' }, { zip: 12345 },
    { care: { primaryCare: 0 } }, { ages: [1], prior: [] }, { income_cents: 1 }]) {
    assert.throws(() => dc.rankPlans({ ...query, ...invalid }), EngineError);
  }
  assert.throws(() => dc.estimate({ ...query, planId: 'unknown' }), { code: 'plan_not_found' });
  const unknown = dc.rankPlans({ ...query, care: { unknown_service: 1 } });
  assert(unknown.every(q => q.status === 'incomplete' && q.annual_cost_cents === null && q.issues.length));
  await assert.rejects(BenefitPredict.load('WA', { market: data, wasm: bytes }), EngineError);
});

test('Washington dollars and CSR variants use the correct design', () => {
  const designs = { silver: {}, silver94: { deductible: 100 } };
  const plans = [{ id: 'sample', design: 'silver', csr: 'standard', premiums: [50.29, null] }];
  const wa = fromWashington({ county: 'King County', book: { 2027: { plans, designs } }, revision: 'test' });
  const { county, plans: [plan] } = localPlans(wa, { county: 'King', year: 2027 });
  assert.equal(county, '53033');
  assert.deepEqual(plan.premiums_cents, [5029, null]);
  assert.equal(plan.details.csr_designs['94'].deductible, 100);
});

test('no release fallback after digest failure, no household fields in URLs', async () => {
  const urls = [];
  async function get(url, options) {
    assert.equal(options.credentials, 'omit');
    assert.equal(options.referrerPolicy, 'no-referrer');
    assert.equal(options.redirect, 'error');
    urls.push(new URL(url));
    return new Response('{}');
  }
  for (const state of ['WA', 'DC']) {
    await assert.rejects(downloadMarket(state, { fetch: get }), { code: 'dataset' });
  }
  assert.equal(urls.length, 2);
  assert(urls.every(url => url.origin === 'https://data.benefitpredict.org' && !url.search));
});

test('exact service and network, no estimate or facility fallback', () => {
  const plans = [{ id: 'sample', carrier: 'a', net: 'b', premiums: [100] }];
  const book = { 2027: { plans, designs: {} } };
  const service = { id: 'urgent', benefit: 'urgent', per: 'visit', price: {
    a: { mid: 80, n: 4 }, b: { mid: 110.5, n: 3 },
  } };
  function getPrices(...services) {
    const wa = fromWashington({ county: 'King', book, revision: 'test', services });
    return localPlans(wa, { county: 'King', year: 2027 }).plans[0].prices;
  }
  assert.equal(getPrices(service).urgent.allowed_cents, 11050);
  assert.deepEqual(getPrices(service, service), {});
  assert.deepEqual(getPrices({ ...service, price: { a: service.price.a } }), {});
  assert.deepEqual(getPrices({ ...service, price: { b: { ...service.price.b, est: true } } }), {});
  assert.deepEqual(getPrices({ ...service, facility: 'urgent' }), {});
  assert.deepEqual(getPrices({ ...service, benefit: 'pcp' }), {});
  assert.deepEqual(getPrices({ ...service, id: 'virtual', benefit: 'virtual' }), {});
});

test('eligibility answers stay out of quote payloads', () => {
  const results = dc.rankPlans({...query, noFederal: true});
  assert(results.length && results.every(q => !Object.hasOwn(q.assistance, 'no_federal')));
});

test('a federal exclusion does not echo the private reason', () => {
  const plans = [{ id: 'a', name: 'Test', carrier: 'Test', metal: 'Gold', premiums_cents: [25000] }];
  const result = engine.run('rank_plans', {
    state: 'CA', county: '06001', revision: 'fixture', year: 2027,
    plans: [{ ...plans[0], zips: null }], household: {ages:[34], income_cents:12000000, no_federal:true},
  });
  assert.equal(result[0].assistance.status, 'ineligible');
  assert(!JSON.stringify(result).includes('no_federal'));
});

test('county API validates before fetching and rejects unverified releases', async () => {
  const { countyData, marketInfo } = await import('benefitpredict/data');
  const query = { state: 'WA', county: '11001', year: 2026, code: '99213' };
  const invalid = async () => new Response('{}');
  await assert.rejects(countyData(query, invalid), /county FIPS/);
  await assert.rejects(countyData({ ...query, county: '53033' }, invalid), /Unexpected marketplace/);
  await assert.rejects(marketInfo('DC', invalid), /Unexpected marketplace/);
});
