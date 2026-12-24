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
