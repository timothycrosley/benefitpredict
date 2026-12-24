import { waDataPath } from './wa-data-root.mjs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { applyWashingtonPrices, fillPrice, poolStrengths, retailChoices, washingtonCatalogURL, washingtonPrices } from '../site/us/fill-price.mjs';

const source = JSON.parse(readFileSync(new URL('../site/us/rx/products.json', import.meta.url)));

test('pantoprazole strengths share a price, preserving identity, quantity and brand', () => {
  const { products } = poolStrengths(source);
  assert.equal(fillPrice(source.products['251872'], 30), '11.28');
  assert.equal(fillPrice(source.products['314200'], 30), '11.13');
  for (const id of ['251872', '314200']) {
    assert.equal(products[id][0], source.products[id][0]);
    assert.equal(fillPrice(products[id], 30), '11.20');
    assert.equal(fillPrice(products[id], 60), '12.41');
  }
  assert.equal(fillPrice(products['284400'], 30), '437.78');
});

test('median preserves release, unit, combination and liquid distinctions', () => {
  const products = {
    a: ['example 0.5 MG Oral Tablet', 3.1, 'tablet'],
    b: ['example 1 MG Oral Tablet', 2.9, 'tablet'],
    c: ['example 2 MG Oral Tablet', 3, 'tablet'],
    er: ['example 5 MG Extended Release Oral Tablet', 4, 'tablet'],
    capsule: ['example 1 MG Oral Capsule', 6, 'capsule'],
    combo: ['example 1 MG / other 2 MG Oral Tablet', 7, 'tablet'],
    combo2: ['example 5 MG / other 2 MG Oral Tablet', 8, 'tablet'],
    ml: ['example 1 MG/ML Oral Solution', 5, 'ML'],
    mcg: ['example 10 MCG Oral Tablet', 9, 'tablet'],
  };
  const pooled = poolStrengths({ products });
  for (const [id, product] of Object.entries(products)) {
    if (['a', 'b', 'c'].includes(id)) assert.equal(pooled.products[id][1], 3);
    else assert.equal(pooled.products[id], product);
  }
});

test('a single Washington listing retains its original fill, coverage and cash', () => {
  const drug = { id: 'rx', name: 'Pantoprazole 40 mg', price: 11.13, cash: 11.2, on: { plan: '1' } };
  const record = { rxcui: '314200', quantity: 30, unit: 'EA', surveyDate: source.date };
  for (const patch of [{ unit: 'ML' }, { surveyDate: 'old' }, { quantity: 60 }, { rxcui: 'unknown' }]) {
    const copy = structuredClone(drug);
    applyWashingtonPrices([copy], { drugs: { rx: { ...record, ...patch } } }, source);
    assert.deepEqual(copy, drug);
  }
  const copy = structuredClone(drug);
  applyWashingtonPrices([copy], { drugs: { rx: record } }, source);
  assert.deepEqual(copy, drug);
});

test('30-pill spread uses the lower fill including fee and splits at exactly 10%', () => {
  for (const cents of [2199, 2200, 2201]) {
    const catalog = poolStrengths({ products: {
      a: ['example 1 MG Oral Tablet', 10 / 30, 'tablet'],
      b: ['example 2 MG Oral Tablet', (cents / 100 - 10) / 30, 'tablet'],
    } });
    const rows = [['one', 'a'], ['two', 'b']];
    const choices = retailChoices(rows, rows, catalog);
    assert.equal(choices[0][0], 'example Oral Tablet · All strengths');
    assert.equal(choices.length, cents >= 2200 ? 3 : 1);
    if (cents >= 2200) assert.equal(fillPrice(catalog.products.a, 30), '20.00');
    else assert.equal(catalog.products.a[1], catalog.products.b[1]);
    assert.deepEqual(retailChoices([rows[1]], rows, catalog)[0].members, rows);
  }
});

test('Washington exposes exact products independently for different coverage and cash offers', () => {
  const items = ['251872', '314200'].map((id, i) => ({
    id, price: [11.28, 11.13][i], name: 'Pantoprazole ' + (i ? 40 : 20) + ' mg',
    on: { plan: '1' },
  }));
  const identity = { drugs: Object.fromEntries(items.map(({ id }) =>
    [id, { rxcui: id, unit: 'EA', quantity: 30, surveyDate: source.date }])) };
  for (const [patch, expectedRule, count] of [
    [{}, '1', 1],
    [{ cash: 9 }, '1', 3],
    [{ on: { plan: '1q|30 EA per 30 days' } }, '1q', 3],
    [{ on: { plan: '2' } }, '?', 3],
    [{ on: {} }, '?', 3],
  ]) {
    const drugs = structuredClone(items);
    Object.assign(drugs[0], patch);
    applyWashingtonPrices(drugs, identity, source);
    const choices = drugs.filter(d => !d.groupedUnder);
    assert.equal(choices.length, count);
    assert.equal(choices[0].name, 'Pantoprazole · All strengths');
    assert.equal(choices[0].on.plan, expectedRule);
    assert.equal(choices[0].cash, undefined);
    assert.equal(drugs[1].cash, patch.cash);
    assert.equal(drugs[2].price, 11.13);
  }
});

test('expensive strengths split at $10 even below 10%, including Ingrezza', () => {
  for (const gap of [9.99, 10]) {
    const { families } = poolStrengths({ products: {
      a: ['example 1 MG Oral Tablet', 100, 'tablet'],
      b: ['example 2 MG Oral Tablet', 100 + gap / 30, 'tablet'],
    } });
    assert.equal(families.get('a').separate, gap === 10);
  }
  const { families } = poolStrengths(source);
  assert.ok([...families.values()].find(f => f.label.includes('[Ingrezza]'))?.separate);
});

test('retail lists retain exact choices with differing or missing coverage', () => {
  const catalog = poolStrengths(source);
  const one = ['20 mg', '251872', 4];
  const two = ['40 mg', '314200', 4];
  for (const rows of [[one], [one, [two[0], two[1], 5]], [one, [two[0], two[1], 4, '001']]]) {
    const options = retailChoices([one], rows, catalog);
    assert.equal(options[1], one);
    assert.equal(options[0].family.separate, false);
  }
  assert.equal(retailChoices([one], [one, two], catalog).length, 1);
});

test('Washington combined and exact IDs survive a network outage and preserve cash offers', async t => {
  const load = file => JSON.parse(readFileSync(waDataPath('king/data/' + file + '.json')));
  const { drugs } = load('services');
  const identity = load('rx-identity');
  const original = structuredClone(drugs);
  applyWashingtonPrices(drugs, identity, source);
  const id = 'rx_pantoprazole_20_all';
  const combined = drugs.find(d => d.id === id);
  assert.equal(combined.price, 11.2);
  for (const key of ['ambetter-cascade', 'ambetter', 'chpw', 'molina']) {
    for (const year of [2026, 2027]) assert.equal(combined.on[key + '@' + year], '1q');
  }
  for (const exact of ['rx_pantoprazole_20', 'rx_pantoprazole']) {
    const drug = drugs.find(d => d.id === exact);
    assert.ok(drug.cash && !drug.groupedUnder);
    assert.equal(drug.price, original.find(d => d.id === exact).price);
  }
  t.mock.method(globalThis, 'fetch', async () => { throw Error('offline'); });
  await washingtonPrices(original, null);
  for (const drug of drugs.filter(d => d.combined)) assert.ok(original.some(d => d.id === drug.id));
});

test('WA uses the pinned national release for the catalog and the module base locally', t => {
  const release = 'us-static-' + 'a'.repeat(64);
  const old = globalThis.location;
  globalThis.location = new URL('https://benefitpredict.org/wa/king/');
  t.after(() => { if (old) globalThis.location = old; else delete globalThis.location; });
  assert.equal(washingtonCatalogURL(release), 'https://data.benefitpredict.org/releases/' + release + '/us/rx/products.json');
  assert.equal(washingtonCatalogURL(''), new URL('../site/us/rx/products.json', import.meta.url).href);
});
