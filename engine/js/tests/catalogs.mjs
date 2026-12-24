// Read-only access to the approved WA mirror and small tracked national samples.
import { readFile } from 'node:fs/promises';
import { strict as assert } from 'node:assert';
import { BenefitPredict, fromNational, localPlans } from '../../../build/engine-wasm/package/index.mjs';
import { premiumFor } from '../../../site/app/engine.js';

const root = new URL('../../../', import.meta.url);
const json = async path => JSON.parse(await readFile(new URL(path, root)));
const local = async url => {
  assert.match(url, /^https:\/\/data\.benefitpredict\.org\/releases\/wa-site-[\d.]+\/WA\/[a-z/.-]+$/);
  return new Response(await readFile(new URL('build/wa-site-r2/WA/' + url.split('/WA/')[1], root)));
};
const wa = await BenefitPredict.load('WA', { fetch: local });
const snapshot = wa.snapshot();
assert.equal(Object.keys(snapshot.books).length, 39);
let total = 0, complete = 0;
for (const county of Object.keys(snapshot.books)) {
  for (const year of [2026, 2027]) {
    const options = { county, year, ages: [34,36,5], income: 85000, care: { primaryCare: 4, specialist: 2 } };
    const plans = wa.rankPlans(options);
    assert(plans.length && plans.every(q => q.county === county && q.year === year));
    const valid = plans.filter(q => q.status === 'complete');
    if (county === '53033' && year === 2027) {
      assert(valid.length > 0);
      assert.deepEqual(wa.estimate({ ...options, planId: valid[0].id }), valid[0]);
      assert.equal(valid[0].breakdown.length, 6);
      assert.equal(valid[0].breakdown[0].provenance.source, 'services.json');
      console.log('King', year, valid.length, 'of', plans.length, 'complete');
    }
    total += plans.length;
    complete += valid.length;
  }
}
console.log('WA all counties, 2026 and 2027', { total, complete });
for (const [state, county, zip] of [['DC','11001'], ['TX','48201','77002'], ['CA','06037','90001'], ['VT','50001','05753']]) {
  const counties = await json('site/us/data/' + state + '.json');
  const key = state + '/' + counties[county][2];
  const catalog = await json('site/us/data/' + key + '.json');
  const book = { state, base_year: catalog.year, counties, catalogs: { [key]: catalog } };
  const market = fromNational({ book, revision: 'site-test' });
  const options = { county, year: catalog.year, ages: [24], zip };
  const api = await BenefitPredict.load(state, { market });
  const { plans } = localPlans(market, options);
  if (state === 'CA') assert.throws(() => api.rankPlans({ ...options, zip: undefined }));
  const quotes = api.rankPlans(options);
  assert(quotes.length > 0);
  for (const quote of quotes) {
    const plan = plans.find(p => p.id === quote.id);
    assert.equal(quote.monthly_premium_cents, premiumFor(plan.premiums_cents, options.ages, 0));
  }
  console.log(state, county, catalog.year, quotes.length, 'gross premiums matched JS');
}

// Explicit confirmed tiers only, against live reference claims. Prices are
// arbitrary test inputs and never inferred from a named drug.
import { claim, newYear, visit } from '../../../site/wa/king/engine.js';

const location = { county: 'King', year: 2027, ages: [34] };
const king = localPlans(snapshot, location);
let matched = 0, unavailable = 0;
for (const service of ['rx1', 'rx2', 'rx3']) {
  for (const allowedCents of [0, 999, 3599, 18000]) {
    const care = [{ service, insulin: true, allowedCents, count: 2 }];
    const results = wa.rankPlans({ ...location, care });
    for (const result of results) {
      const design = king.plans.find(p => p.id === result.id).benefits;
      if (!design?.rules?.[service]) {
        assert.equal(result.care_cents, null);
        unavailable++;
        continue;
      }
      const year = newYear(design);
      const fill = () => claim(design, year, service, allowedCents / 100, { insulin: true });
      const expected = Math.round((fill().owe + fill().owe) * 100);
      assert.equal(result.care_cents, expected, result.id + ' ' + service);
      assert(result.breakdown.every(line => line.payment.deductible_cents === 0));
      matched++;
    }
  }
}
console.log('King confirmed WA tier insulin, two fills', { matched, unavailable });
for (const event of [{ service: 'pcp', insulin: true }, { service: 'rx1', insulin: true, days: 2 }]) {
  assert.throws(() => wa.rankPlans({ ...location, care: [event] }), { code: 'invalid_input' });
}
const coded = wa.rankPlans({ ...location, care: [{ service: 'pcp', code: '99213' }] });
assert(coded.every(q => q.issues.some(issue => issue.code === 'missing_price')));
const overridden = wa.rankPlans({ ...location, care: [{ service: 'pcp', allowedCents: 12500,
  provenance: { source: 'scenario' } }] });
assert(overridden.every(q => q.breakdown[0]?.allowed_cents === 12500 && q.breakdown[0].provenance.source === 'scenario'));

// Long stays stop at the filed daily copay count.
const dailyLocation = {county:'53033', year:2027, ages:[34]};
const longStay = wa.estimate({...dailyLocation,planId:'62650WA0020017',
  care:[{service:'inpatient', allowedCents:3000000, days:10}]});
assert.equal(longStay.care_cents,750000);
assert.equal(longStay.breakdown[0].rule.charged_days,3);
const assumed = wa.estimate({...dailyLocation,planId:'49831WA1940001',
  care:[{service:'virtual', allowedCents:20000}]});
assert.equal(assumed.breakdown[0].estimated_rule,true);

// Check the order of professional and facility charges and the WA hospital override.
let visits = 0;
for (const service of ['lab','imaging','surgery','xray','er']) {
  const care = [{service, allowedCents:12000, facilityCents:94000, count:2},
    {service:'rx1', allowedCents:20000, uncovered:true, cashCents:3200}];
  for (const quote of wa.rankPlans({...location,care})) {
    const b = king.plans.find(p=>p.id===quote.id).benefits;
    const ledger = newYear(b);
    const lines = () => service === 'er'
      ? visit(b,ledger,{benefit:service,facility:'er'},120,940)
      : visit(b,ledger,{benefit:service},120,0,940);
    const reference = [...lines(), ...lines(), ...visit(b,ledger,{benefit:'rx1',uncovered:true,cash:32},200)];
    assert.deepEqual(quote.breakdown.map(q=>q.owe_cents),reference.map(q=>Math.round(q.owe*100)),quote.id+' '+service);
    assert.equal(quote.worst_case_cents,null);
    assert.equal(quote.breakdown.at(-1).uncovered,true);
    visits++;
  }
}
console.log('Hospital and uncovered sequences',visits);
