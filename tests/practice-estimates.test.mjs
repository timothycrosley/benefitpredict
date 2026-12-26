import assert from 'node:assert/strict';
import test from 'node:test';
import { priceSearch } from '../site/app/price-search.js';
import { joinPrices } from '../site/app/releases.js';
import { renderCodeClinics } from '../site/wa/king/code-lookup.js';

test('national practice midpoint keeps its basis and estimate label through transfer', async t => {
  const rates = [1000, 1000, 3000, 4000];
  const midpoint = (rates[1] + rates[2]) / 2;
  assert.ok(!rates.includes(midpoint));
  const county = '48201';
  const context = { county, planId: 'p', year: 2027, state: 'TX' };
  const elements = {};
  const element = id => elements[id] ??= {
    replaceChildren(first) { this.value = first?.value; },
    focus() {},
  };
  t.after(() => { delete globalThis.document; delete globalThis.Option; });
  globalThis.document = { getElementById: element };
  globalThis.Option = class { constructor(label, value) { this.value = value; } };
  const inpatient = '9b1c6085ae4d6eb016cf230f27310aa8936052e9edb1eb62b1e9046e3257d789';
  for (const sources of [[inpatient], [inpatient, 'a'.repeat(64)], ['a'.repeat(64)]]) {
    for (const basis of ['negotiated', 'fee schedule', 'derived']) {
      const result = joinPrices({
        ...context, code: '99213', catalogKey: 'TX/key',
        plans: [{ county, plan_id: 'p', year: 2027, network: 'n', evidence: 'exact', catalog: 'TX/key' }],
        providers: [{ county, provider_id: 0, provider: 'Practice', city: 'A' }],
        rows: [['n', county, 0, basis, 'primary', '', [midpoint], '2026-12-01', 'single network', sources]],
      });
      let receipt;
      priceSearch({ lookup: async () => result }, () => context, (value, source) => { receipt = { value, source }; });
      element('unit-query').value = '99213';
      element('unit-search').onclick();
      await Promise.resolve();
      assert.match(element('unit-status').textContent, /can summarize multiple rates/);
      assert.match(element('unit-results').innerHTML, /Practice estimates run from/);
      element('unit-results').onclick({ target: { closest: () => ({
        hasAttribute: name => name === 'data-code-pid', dataset: { codePid: '0' },
      }) } });
      assert.ok(element('unit-label').textContent.includes(basis));
      element('unit-apply').onclick();
      assert.equal(receipt.value, 20);
      assert.match(receipt.source, /Practice estimate/);
      assert.ok(receipt.source.includes(basis));
      assert.match(receipt.source, /participation unverified/);
      const original = renderCodeClinics({ code: '99213', state: { result }, usd: String });
      assert.match(original, /Negotiated prices run from/);
      assert.equal(Boolean(element('unit-apply').disabled), false);
      for (const text of [element('unit-label').textContent, receipt.source]) {
        assert.equal(text.includes('Outpatient prices may differ'), sources.includes(inpatient));
      }
    }
  }
});
