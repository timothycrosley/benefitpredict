import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { applyWashingtonPrices, fillPrice, poolStrengths } from '../site/us/fill-price.mjs';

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
    a: ['example 0.5 MG Oral Tablet', 10, 'tablet'],
    b: ['example 1 MG Oral Tablet', 2, 'tablet'],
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

test('Washington only updates matching survey fills, leaving coverage and cash unchanged', () => {
  const drug = { id: 'rx', price: 11.13, cash: 11.2, on: { plan: '1' } };
  const record = { rxcui: '314200', quantity: 30, unit: 'EA', surveyDate: source.date };
  for (const patch of [{ unit: 'ML' }, { surveyDate: 'old' }, { quantity: 60 }, { rxcui: 'unknown' }]) {
    const copy = structuredClone(drug);
    applyWashingtonPrices([copy], { drugs: { rx: { ...record, ...patch } } }, source);
    assert.deepEqual(copy, drug);
  }
  const copy = structuredClone(drug);
  applyWashingtonPrices([copy], { drugs: { rx: record } }, source);
  assert.deepEqual(copy, { ...drug, price: 11.2, strengthCount: 2 });
});
