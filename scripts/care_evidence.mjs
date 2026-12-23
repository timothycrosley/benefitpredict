// Reuse the website's own county eligibility and provider matching rules.
// No remote requests, raw disclosures or plan-level duplication.
import {readFileSync, writeSync} from 'node:fs';
import {exampleSources} from '../site/app/benchmarks.js';
import {groupRows} from '../site/us/group-prices.mjs';
import {isFeeSchedule} from '../site/us/examples.mjs';

const read = path => readFileSync(new URL('../site/' + path, import.meta.url),'utf8');
const prices = path => JSON.parse(read('us/prices/' + path + '.json'));
const index = prices('index');
for (const line of read('zip-areas.txt').trim().split('\n')) {
  const [path,,,county] = line.split('|');
  const state = path.slice(0,2).toUpperCase();
  if (state === 'WA') continue; // Use the released WA Parquet instead.
  for (const [file, parse] of exampleSources(index, county)) {
    if (file.startsWith('benchmarks/')) continue;
    for (const d of parse(prices(file))) {
      if (d.benchmarkOnly || d.facilityOnly) continue;
      let records;
      for (const code of Object.keys(index.codes)) {
        if (!d.related?.[code] || isFeeSchedule(d,code) || /^D\d{4}/.test(code)) continue;
        const prefix = d.schedule ? 'networks/groups/' + d.schedule + '/' :
          (d.carrier === 'Moda Health' ? 'moda/' : d.region ? 'kaiser/' : '') + 'groups/';
        records ??= prices(prefix + county);
        const rows = groupRows(records,code,index.codes);
        if (rows.length) writeSync(1,rows.map(({price,name,city,postal}) =>
          JSON.stringify({state,county,code,network:d.carrier,price,name,city,postal})+'\n').join(''));
      }
    }
  }
}
