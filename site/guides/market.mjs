// Read a single code from the site's pinned Marketplace release. ZIP stays local.
import { PIN, verified, marketplaceRelease, countyCatalog } from '../app/releases.js';

export async function countyData({ state, county, year, code, zip }, get = fetch) {
  if (!/^[A-Z]{2}$/.test(state) || !/^\d{5}$/.test(county) ||
      ![2026, 2027].includes(year) || (zip && !/^\d{5}$/.test(zip)) ||
      !/^(?:\d{5}|\d{4}[A-Z]|[A-CE-Z]\d{4}|MS-DRG-\d{3})$/.test(code)) {
    throw Error('Check the state, county FIPS, ZIP, year and billing code.');
  }
  if (state === 'WA') return washingtonCounty(county, year, code, get);
  const api = marketplaceRelease(get);
  const { entry } = await api.manifest(state);
  const book = await api.catalog(state);
  if (!book.counties[county]) throw Error('Check the county FIPS for ' + state + '.');
  if (year !== book.base_year && !book.catalogs[state + '27/' + county]) {
    throw Error('No plans for that year. Try ' + book.base_year + '.');
  }
  const { key, catalog } = countyCatalog(book, state, county, year);
  const areas = catalog.areas ?? book.counties[county][1];
  if (!zip && (typeof areas !== 'string' || catalog.plans.some(p => p.zips))) {
    throw Error('Enter a five-digit ZIP to select the rating area and available plans.');
  }
  const area = typeof areas === 'string' ? areas : areas[zip] ?? areas[zip.slice(0, 3)];
  if (!area) throw Error('No rating area for this ZIP.');
  const index = await api.index(state);
  const [count, digest] = index.tables.plans;
  const url = new URL('plans.json.gz', 'https://data.benefitpredict.org/' + entry.prices);
  const links = await verified(await get(url.href, {
    credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error',
  }), digest);
  if (links.length !== count) throw Error('Incomplete plan index.');
  const routes = new Map();
  for (const link of links) {
    if (link.county !== county || link.year !== year) continue;
    if (link.catalog !== key || catalog.plans[link.ordinal]?.id !== link.plan_id || routes.has(link.ordinal)) {
      throw Error('Plan index does not match the county catalog.');
    }
    routes.set(link.ordinal, link);
  }
  const plans = catalog.plans.flatMap(({ rates, benefits, ...details }, i) => {
    if (details.zips && !details.zips.includes(zip)) return [];
    const link = routes.get(i);
    return [{ id: details.id, name: details.name, carrier: details.issuer,
      network: link?.network ?? null, evidence: link?.evidence ?? null,
      premiums_cents: rates[area] ?? null, benefits, details }];
  });
  if (!plans.length) throw Error('No plans for this location and year.');
  const { providers, rows } = await api.procedure(state, code);
  const directory = new Map(providers.filter(p => p.county === county).map(p => [p.provider_id, p]));
  const prices = [];
  for (const [network, fips, provider_id, basis, role, modifier, cents, snapshot, scope, sources] of rows) {
    if (fips !== county) continue;
    const { provider, city } = directory.get(provider_id);
    prices.push({ network, provider_id, provider, city, basis, role, modifier,
      cents, snapshot, scope, sources, evidence: null });
  }
  return { version: 1, state, county, year, code, revision: PIN, plans, prices };
}

// Washington packages the same county data by county slug and code group.
// Its pinned index lists counties in FIPS order (53001, 53003, …, 53077).
async function washingtonCounty(county, year, code, get) {
  const ordinal = (Number(county) - 53001) / 2;
  if (!Number.isInteger(ordinal) || ordinal < 0 || ordinal >= 39) {
    throw Error('Check the county FIPS for Washington.');
  }
  const { index, hashes, revision, read } = await washingtonIndex(get);
  const slug = index.counties[ordinal].toLowerCase().replaceAll(' ', '-');
  const file = part => read(slug + '/' + part, hashes[slug][part]);
  const book = await file('plans');
  const catalog = book[year];
  if (!catalog?.plans.length) throw Error('No plans for this location and year.');
  const plans = catalog.plans.map(({ id, name, carrier, network, premiums, ...details }) => ({
    id, name, carrier, network: network ?? null, evidence: null,
    premiums_cents: premiums?.map(n => n == null ? null : Math.round(n * 100)) ?? null,
    benefits: catalog.designs[details.design] ?? null, details,
  }));
  const group = index.groups[index.codes[code]];
  const rows = group ? (await file(group.part))[code] ?? [] : [];
  const prices = rows.map(([provider_id, network, basis, role, modifier, cents]) => {
    const [provider, city] = book.providers[provider_id];
    const { date, link, coverage } = index.networks[network];
    return { network, provider_id, provider, city, basis, role, modifier, cents,
      snapshot: date || null, scope: null, sources: null, evidence: link, coverage };
  });
  return { version: 1, state: 'WA', county, year, code, revision, plans, prices };
}

async function washingtonIndex(get) {
  const { revision, indexHash, hashes } = await import('./wa-pins.mjs');
  const read = async (path, digest) => verified(await get(
    'https://data.benefitpredict.org/releases/' + revision + '/WA/' + path + '.json.gz',
    { credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error' }
  ), digest);
  const index = await read('index', indexHash);
  return { index, hashes, revision, read };
}

// A code in the statewide index may have no disclosures in a particular county.
export async function marketInfo(state, get = fetch) {
  if (state === 'WA') {
    const { index, revision } = await washingtonIndex(get);
    return { state, revision, years: [2026, 2027], codes: Object.keys(index.codes),
      counties: Object.fromEntries(index.counties.map((name, i) => [String(53001 + 2 * i), name])) };
  }
  const api = marketplaceRelease(get);
  const book = await api.catalog(state);
  const index = await api.index(state);
  return { state, revision: PIN, codes: Object.keys(index.codes),
    years: [...new Set(Object.values(book.catalogs).map(catalog => catalog.year))].sort(),
    counties: Object.fromEntries(Object.entries(book.counties).map(([fips, [name]]) => [fips, name])) };
}

// Supplemental 2027 evidence uses a separate namespace to preserve existing county results.
export const additionsRevision = 'd2706279edc1c735da89b65e2ae597efb10a4ea33aa2f475ff3f9450a8a81bd4';

export async function additionalCountyData({state, county, planId, code}, get = fetch) {
  if (!/^[A-Z]{2}$/.test(state) || !/^\d{5}$/.test(county)) throw Error('Check the state and county FIPS.');
  const base = 'https://data.benefitpredict.org/releases/additions-' + additionsRevision + '/';
  const read = async (key, hash) => verified(await get(base + key, {
    credentials:'omit', redirect:'error', referrerPolicy:'no-referrer',
  }), hash);
  const index = await read('index.json', additionsRevision);
  if (index.schema !== 1 || index.parent !== PIN) throw Error('Unexpected additions release');
  const parts = index.states[state]?.[county] || {};
  const result = {state, county, year:2027, revision:additionsRevision, listings:[], details:[], historicalPrices:[]};
  for (const kind of ['catalog','supplement','prices']) {
    if (!parts[kind]) continue;
    const data = await read(kind + '/' + state + '/' + county + '.json.gz', parts[kind][2]);
    if (data.state !== state || data.county !== county || data.year !== 2027) throw Error('Area mismatch');
    if (kind === 'prices') {
      for (const row of data.rows) {
        const p = Object.fromEntries(data.fields.map((key,i) => [key,row[i]]));
        if ((!planId || p.plans.includes(planId)) && (!code || p.code === code))
          result.historicalPrices.push({...p, participation_confirmed:false, patient_estimate:false});
      }
    } else {
      result[kind === 'catalog' ? 'listings' : 'details'] = (data.plans || data.records).filter(p => !planId || p.plan_id === planId);
    }
  }
  return result;
}
