// Offline integration test. Pass the public WA code website directory as argv[2].
// Other public mirrors use the same build paths as scripts/wa_site_r2.py.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { countyData, marketInfo } from '../../site/guides/market.mjs';

assert(process.argv[2], 'Usage: node engine/data/check.mjs WA_WEBSITE_DIRECTORY');
const get = async url => {
  const [, , version, state, ...path] = new URL(url).pathname.split('/');
  const filename = version.startsWith('wa-') ? join(process.argv[2], ...path)
    : version.startsWith('marketplace-bundle-') ? 'build/broad-bundle/index.json'
    : version.startsWith('marketplace-prices-') ? join('build/broad-public', state, ...path)
    : join('build', version, state, ...path);
  return new Response(await readFile(filename));
};

const areas = (await readFile('site/zip-areas.txt', 'utf8')).trim().split('\n')
  .map(line => line.split('|'));
const tested = new Set();
// These states have disclosures for other codes, but none for 99213.
const alternatives = { NJ: ['34003', '90460'], ND: ['38101', '10004'], VT: ['50021', '36415'] };
for (const state of new Set(areas.map(([slug]) => slug.slice(0, 2).toUpperCase()))) {
  const info = await marketInfo(state, get);
  const [selected, code] = alternatives[state] ?? [null, '99213'];
  assert(info.codes.includes(code), state);
  const counties = areas.filter(([slug,,, fips]) =>
    slug.startsWith(state.toLowerCase() + '/') && (!selected || fips === selected)
  ).sort((a, b) => b[2].length - a[2].length);
  for (const [,, zips, county] of counties) {
    const year = state === 'WA' ? 2027 : info.years[0];
    const query = { state, county, year, code, zip: zips.split(' ')[0] };
    const book = await countyData(query, get);
    assert.equal(book.revision, info.revision);
    assert(info.counties[county] && book.plans.length);
    if (!book.prices.length) continue;
    assert(book.prices.every(row => row.provider && row.cents.every(Number.isSafeInteger)));
    if (selected) assert.deepEqual((await countyData({ ...query, code: '99213' }, get)).prices, []);
    tested.add(state);
    break;
  }
  assert(tested.has(state), state);
}
assert.equal(tested.size, 51);
console.log('Found plans and disclosed prices in all 50 states and DC.');
