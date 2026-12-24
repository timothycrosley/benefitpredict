#!/usr/bin/env node
import { countyData, marketInfo } from './guides/market.mjs';

const [state, county, year, code, zip, ...extra] = process.argv.slice(2);
try {
  if (!state || (county && !code) || extra.length) throw Error('Usage: bp-county STATE [FIPS YEAR CODE [ZIP]]');
  const data = !county ? await marketInfo(state.toUpperCase()) : await countyData({ state: state.toUpperCase(), county,
    year: Number(year), code: code.toUpperCase(), zip });
  process.stdout.write(JSON.stringify(data) + '\n');
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
