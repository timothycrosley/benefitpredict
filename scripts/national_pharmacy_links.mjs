// Check the public destinations separately from store-level matches.
import { readFileSync } from 'node:fs';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { hasSupplement } from '../site/us/compare.mjs';
import { pharmacyLink } from '../site/us/pharmacy-finders.mjs';

const read = (path) =>
  JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url)));
const links = new Set();
let plans = 0,
  markets = 0;
for (const state of Object.keys(read('states'))) {
  if (state === 'WA') continue;
  const current = hasSupplement(state);
  const matched = new Set();
  const seen = new Set();
  for (const [county, [, , key]] of Object.entries(read(state))) {
    const path = current ? state + '27/' + county : state + '/' + key;
    if (seen.has(path)) continue;
    seen.add(path);
    for (const plan of read(path).plans) {
      if (current) plan.directoryId = plan.id + '@27';
      const lookup = pharmacyLink(plan);
      if (!lookup) continue;
      const url = new URL(lookup[1]);
      if (url.protocol !== 'https:') throw new Error('Expected HTTPS for ' + plan.id);
      matched.add(plan.id);
      links.add(url.href);
    }
  }
  if (matched.size) markets++;
  plans += matched.size;
}
console.log(JSON.stringify({ plans, markets, destinations: links.size }));
if (process.argv.includes('--check')) {
  const run = promisify(execFile);
  const work = links.values();
  async function verify() {
    for (const url of work) {
      try {
        const { stdout } = await run(
          'curl',
          ['-fsSL', '--proto', '=https', '--max-time', '35', '--max-filesize', '12000000', url],
          { maxBuffer: 12000000 },
        );
        if (
          !stdout.trim() ||
          /<title[^>]*>[^<]*(error page|page not found|access denied|404 not found)/i.test(stdout)
        )
          throw new Error('Empty response or error page');
      } catch (error) {
        console.error(url, error.message);
        process.exitCode = 1;
      }
    }
  }
  await Promise.all(Array.from({ length: 4 }, verify));
}
