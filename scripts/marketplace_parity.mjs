// Compare private, local, digest-checked website lookups with the offline Python reader.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { countyCatalog, joinPrices, procedureRows, verified } from '../site/app/releases.js';

const folder = process.argv[2];
const hashes = JSON.parse(await readFile(join(folder, 'checked.json'), 'utf8'));
const read = async (name, digest) => verified(new Response(await readFile(join(folder, name))), digest);
const info = await read('index.json', hashes.index);
const book = await read('catalog.json.gz', hashes.catalog);
const table = key => read(key + '.json.gz', info.tables[key][1]);
const plans = await table('plans');
const providers = await table('providers');
let input = '';
for await (const chunk of process.stdin) input += chunk;
for (const sample of JSON.parse(input)) {
  const { county, year, code, planId, zip } = sample;
  const { key, catalog } = countyCatalog(book, info.state, county, year);
  const offering = catalog.plans.find(p => p.id === planId);
  assert.ok(offering && (!offering.zips || offering.zips.includes(zip)));
  const rows = await procedureRows(info, code, (name, digest) => read(name + '.json.gz', digest));
  const result = joinPrices({ plans, providers, rows, county, planId, year, code, catalogKey: key });
  assert.equal(result.found, true);
  assert.equal(result.evidence, sample.evidence);
  assert.equal(result.comparableOrganizations, sample.comparable);
  assert.equal(new Set(result.rows.map(r => r.providerId)).size, sample.organizations);
  const data = result.rows.map(r => [r.providerId, r.name, r.city, r.basis, r.role, r.modifier,
    r.prices.map(n => Math.round(n * 100)), r.snapshot, r.scope, r.sources]);
  const sorted = values => values.map(v => JSON.stringify(v)).sort();
  assert.deepEqual(sorted(data), sorted(sample.rows));
  console.log(info.state, county, code, data.length, 'rows matched');
}
