import { PIN, marketplaceRelease, verified, countyCatalog } from './release.mjs';
import { ensure, EngineError } from './wasm.mjs';

// Named in-person visits whose published row defines one billable event.
// The mid amount for a multi-code visit is the whole published visit amount.
const DIRECT = ['pcp', 'specialist', 'urgent', 'pt', 'chiro', 'acupuncture'];
const ORIGIN = 'https://data.benefitpredict.org/';
const WA_VERSION = 'wa-site-2026.12.21.1';
const WA_BASE = ORIGIN + 'releases/' + WA_VERSION + '/WA/';
const WA_PIN = '61d73a9db5df931c1c5d51c1242617d43d62c1b9269b74cdb09f014c99487630';
// Washington's assigned county codes are consecutive odd numbers.
const WA = Object.fromEntries([
  'Adams', 'Asotin', 'Benton', 'Chelan', 'Clallam', 'Clark', 'Columbia', 'Cowlitz',
  'Douglas', 'Ferry', 'Franklin', 'Garfield', 'Grant', 'Grays Harbor', 'Island',
  'Jefferson', 'King', 'Kitsap', 'Kittitas', 'Klickitat', 'Lewis', 'Lincoln',
  'Mason', 'Okanogan', 'Pacific', 'Pend Oreille', 'Pierce', 'San Juan', 'Skagit',
  'Skamania', 'Snohomish', 'Spokane', 'Stevens', 'Thurston', 'Wahkiakum', 'Walla Walla',
  'Whatcom', 'Whitman', 'Yakima',
].map((name, i) => [String(53001 + i * 2), [name]]));

function resolve(counties, county) {
  ensure(typeof county === 'string' && county.trim(), 'Supply a county name or FIPS');
  if (/^\d{5}$/.test(county) && Object.hasOwn(counties, county)) return county;
  const name = s => s.trim().toLowerCase().replace(/ county$/, '');
  const matches = Object.keys(counties).filter(key => name(counties[key][0]) === name(county));
  ensure(matches.length === 1, 'Unknown or ambiguous county. Supply a loaded county FIPS');
  return matches[0];
}

function revisionValid(value) {
  ensure(typeof value === 'string' && value.trim(), 'A dataset revision is required');
}

export function fromWashington({ county, book, revision, services = [] }) {
  revisionValid(revision);
  const fips = resolve(WA, county);
  ensure(book?.[2026]?.plans || book?.[2027]?.plans, 'Washington county book missing');
  return { state: 'WA', revision, books: { [fips]: book }, services: { [fips]: services } };
}

export function fromNational({ book, revision, links = [] }) {
  revisionValid(revision);
  ensure(/^[A-Z]{2}$/.test(book?.state) && book.state !== 'WA' && book.counties && book.catalogs &&
    Array.isArray(links), 'National catalog missing or incompatible');
  return { state: book.state, revision, book, links };
}

async function download(state, { county, signal, fetch: get = fetch }) {
  ensure(/^[A-Z]{2}$/.test(state), 'Use an uppercase state code');
  const read = async (url, digest) => verified(await get(url, {
    credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer', signal,
  }), digest, signal);
  if (state === 'WA') {
    const keys = county == null ? Object.keys(WA) : [resolve(WA, county)];
    const manifest = await read(WA_BASE + 'manifest.json', WA_PIN);
    ensure(manifest.version === WA_VERSION && manifest.base === WA_BASE, 'Invalid WA release', 'dataset');
    const books = {}, services = {};
    for (let i = 0; i < keys.length; i += 5) {
      await Promise.all(keys.slice(i, i + 5).map(async key => {
        async function file(name) {
          const path = WA[key][0].toLowerCase().replaceAll(' ', '-') + '/data/' + name;
          const entry = manifest.entries.find(item => item.path === path);
          ensure(entry?.sha256, 'County unavailable', 'dataset');
          return read(WA_BASE + path, entry.sha256);
        }
        books[key] = await file('plans.json');
        const data = await file('services.json');
        services[key] = data.services.filter(row => DIRECT.includes(row.id));
      }));
    }
    return { state, revision: WA_VERSION, books, services };
  }
  const release = marketplaceRelease(get);
  const { entry } = await release.manifest(state, signal);
  const book = await release.catalog(state, signal);
  if (county != null) resolve(book.counties, county);
  const index = await release.index(state, signal);
  const [count, digest] = index.tables.plans;
  const links = await read(ORIGIN + entry.prices.slice(0, -10) + 'plans.json.gz', digest);
  ensure(Array.isArray(links) && links.length === count, 'Invalid plan links', 'dataset');
  return fromNational({ book, revision: PIN, links });
}

export async function downloadMarket(state, options = {}) {
  try { return await download(state, options); }
  catch (cause) {
    if (cause instanceof EngineError || cause?.name === 'AbortError') throw cause;
    throw new EngineError('dataset', 'Cannot load and verify the public market release', { cause });
  }
}

// Accept only exact, non-negative dollar amounts with at most two decimal places.
export function cents(value) {
  const amount = Math.round(value * 100);
  ensure(typeof value === 'number' && value >= 0 && Number.isSafeInteger(amount) &&
    amount / 100 === value, 'Expected non-negative dollars with at most two decimal places');
  return amount;
}

// Only explicitly named visits have a 1:1 mapping here. A code alone,
// an estimated fallback or a carrier with a different network is insufficient.
function pricesFor(services, network) {
  const prices = {};
  for (const id of DIRECT) {
    const rows = services.filter(row => row.id === id);
    if (rows.length !== 1 || rows[0].benefit !== id || rows[0].per !== 'visit' ||
      rows[0].hospital || rows[0].visitRow || rows[0].facility) continue;
    const { price, codes } = rows[0];
    const quote = price?.[network];
    if (!quote || quote.est || !Number.isSafeInteger(quote.n) || quote.n <= 0 || !(quote.mid > 0)) continue;
    prices[id] = {
      allowed_cents: cents(quote.mid),
      provenance: { source: 'services.json', field: 'mid', network, codes, observations: quote.n },
    };
  }
  return prices;
}

function washington({ plans, designs }, services = []) {
  return plans.map(({ premiums, ...details }) => {
    const { id, name, metal, carrier, standard, design, csr, net } = details;
    if (csr === 'standard' || csr === 'limits') {
      details.csr_designs = {};
      for (const level of ['94', '87', '73']) {
        const key = csr === 'standard' ? 'silver' + level : design + '-' + level;
        if (designs[key]) details.csr_designs[level] = designs[key];
      }
    }
    return {
      id, name, metal, carrier, standard: standard ?? null, details,
      premiums_cents: premiums?.map(n => n == null ? null : cents(n)) ?? null,
      benefits: designs[design] ?? null, network: net || carrier, evidence: null, zips: null,
      provenance: { design: design ?? null }, prices: pricesFor(services, net || carrier),
    };
  });
}

function national({ book, links }, county, year, zip) {
  const { key, catalog } = countyCatalog(book, book.state, county, year);
  const areas = catalog.areas ?? book.counties[county][1];
  if (typeof areas !== 'string' || catalog.plans.some(plan => plan.zips)) {
    ensure(zip, 'A ZIP is required for available plans or rating areas');
  }
  const area = typeof areas === 'string' ? areas : areas[zip] ?? areas[zip.slice(0, 3)];
  ensure(area, 'No matching rating area for this ZIP');
  const routes = new Map();
  for (const row of links) {
    if (row.county !== county || row.year !== year) continue;
    ensure(row.catalog === key && catalog.plans[row.ordinal]?.id === row.plan_id &&
      !routes.has(row.ordinal), 'Inconsistent plan link', 'dataset');
    routes.set(row.ordinal, row);
  }
  return catalog.plans.flatMap(({ rates, benefits, zips, ...details }, ordinal) => {
    if (zips && !zips.includes(zip)) return [];
    const route = routes.get(ordinal);
    const { id, name, metal, issuer } = details;
    return [{
      id, name, metal, carrier: issuer, standard: details.standard ?? null, details,
      premiums_cents: rates[area] ?? null, benefits, zips: zips ?? null,
      network: route?.network ?? null, evidence: route?.evidence ?? null,
      provenance: { catalog: key, ordinal, rating_area: area },
    }];
  });
}

export function localPlans(market, { county, year, zip }) {
  const { state, revision } = market;
  revisionValid(revision);
  ensure([2026, 2027].includes(year), 'Specify plan year 2026 or 2027');
  ensure(zip === undefined || (typeof zip === 'string' && /^\d{5}$/.test(zip)), 'Use a five-digit ZIP string');
  try {
    const fips = resolve(state === 'WA' ? WA : market.book.counties, county);
    const plans = state === 'WA' ? washington(market.books[fips][year], market.services?.[fips]) : national(market, fips, year, zip);
    ensure(plans.length, 'No available plans for this location');
    return { state, revision, county: fips, year, plans };
  } catch (cause) {
    if (cause instanceof EngineError) throw cause;
    throw new EngineError('dataset', 'Missing or incompatible county and year catalog', { cause });
  }
}
