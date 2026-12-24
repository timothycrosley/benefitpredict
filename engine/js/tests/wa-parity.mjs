// Compare every resolved plan, schedule and direct price with the installed reader.
import { readFile } from 'node:fs/promises';
import { once } from 'node:events';
import { downloadMarket, localPlans } from '../../../build/engine-wasm/package/index.mjs';
const market = await downloadMarket('WA', {
  fetch: async url => new Response(await readFile(new URL('../../../build/wa-site-r2/WA/' +
    url.split('/WA/')[1], import.meta.url))),
});
for (const county of Object.keys(market.books)) {
  for (const year of [2026, 2027]) {
    if (!process.stdout.write(JSON.stringify(localPlans(market, {county, year})) + '\n'))
      await once(process.stdout, 'drain');
  }
}
