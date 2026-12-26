#!/usr/bin/env node
import { additionalCountyData, countyData, marketInfo } from './guides/market.mjs';

const [state, county, year, code, zip, ...extra] = process.argv.slice(2);
try {
  if (!state || (county && !code && year !== 'updates') || extra.length) throw Error('Usage: bp-county STATE [FIPS YEAR CODE [ZIP] | FIPS updates [CODE [PLAN_ID]]]');
  const data = year === 'updates'
    ? await additionalCountyData({state: state.toUpperCase(), county, code: code?.toUpperCase(), planId: zip})
    : !county ? await marketInfo(state.toUpperCase()) : await countyData({ state: state.toUpperCase(), county,
    year: Number(year), code: code.toUpperCase(), zip });
  process.stdout.write(JSON.stringify(data) + '\n');
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
