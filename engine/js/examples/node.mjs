// Run after installing the tarball. Supply a previously saved DC market as an
// argument for offline use. Without one, explicitly download and save public data.
import { downloadMarket } from 'benefitpredict';
import { readFile, writeFile } from 'node:fs/promises';
import { compare } from './compare.mjs';

const file = process.argv[2];
const market = file ? JSON.parse(await readFile(file)) : await downloadMarket('DC');
if (!file) await writeFile('dc-market.json', JSON.stringify(market), { flag: 'wx' });
const quotes = await compare(market);
console.log(quotes.length, 'plans');
console.table(quotes.slice(0, 3).map(({ id, monthly_premium_cents, status }) => ({ id, monthly_premium_cents, status })));
