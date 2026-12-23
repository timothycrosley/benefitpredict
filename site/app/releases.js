// Public immutable release graph. Validate the compressed bytes before parsing.
// URLs contain only publisher keys. Plan IDs, ZIPs and search text stay local.
export const BUNDLE = 'releases/marketplace-bundle-2026.12.20.7a76eb3e1b14a81b/index.json';
export const PIN = '7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65';
const CATALOG = 'marketplace-2026.12.20.1';
const ORIGIN = 'https://data.benefitpredict.org/';
const COLUMNS = 'network,county,provider_id,basis,role,modifier,cents,snapshot,scope,sources';
const MATCHES = new Set(['exact', 'network-name match', 'inferred county schedule']);
const DATE = '2026-12-20';
const hash = value => /^[0-9a-f]{64}$/.test(value);

function check(valid) {
  if (!valid) throw new Error('Unexpected marketplace release data');
}

// An action owns its requests. Aborting fetch alone cannot cancel parsing,
// cached promises or results already queued for rendering.
export function requestScope() {
  let controller;
  return {
    start() {
      controller?.abort();
      controller = new AbortController();
      return controller.signal;
    },
    cancel() { controller?.abort(); },
  };
}

export async function verified(response, digest, signal) {
  check(response.ok && !response.redirected && hash(digest));
  const bytes = await response.arrayBuffer();
  const actual = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  check(Array.from(actual, b => b.toString(16).padStart(2, '0')).join('') === digest);
  signal?.throwIfAborted();
  const header = new Uint8Array(bytes);
  const stream = header[0] === 31 && header[1] === 139
    ? new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))
    : bytes;
  const result = await new Response(stream).json();
  signal?.throwIfAborted();
  return result;
}

export function countyCatalog(data, state, county, year) {
  check(data?.state === state && /^\d{5}$/.test(county) && [2026, 2027].includes(year));
  const entry = data.counties?.[county];
  check(Array.isArray(entry) && entry.length === 3);
  const key = data.base_year === year ? state + '/' + entry[2] : state + '27/' + county;
  const catalog = data.catalogs?.[key];
  check(catalog?.year === year && Array.isArray(catalog.plans) && catalog.plans.length &&
    catalog.plans.every(p => p && typeof p.id === 'string' && p.id && p.rates && p.benefits));
  return { key, catalog };
}

export function joinPrices({ plans, providers, rows, county, planId, year, code, catalogKey }) {
  const missing = reason => ({ code, found: false, reason, rows: [] });
  const matches = plans.filter(p => p.county === county && p.year === year && p.plan_id === planId);
  if (!matches.length) return missing('no-plan');
  check(matches.length === 1 && matches[0].catalog === catalogKey);
  const { network, evidence } = matches[0];
  if (!network) return missing('no-network');
  check(MATCHES.has(evidence) && typeof network === 'string');
  const directory = new Map();
  for (const p of providers) {
    if (p.county !== county) continue;
    check(Number.isSafeInteger(p.provider_id) && p.provider_id >= 0 && !directory.has(p.provider_id) &&
      typeof p.provider === 'string' && p.provider && typeof p.city === 'string');
    directory.set(p.provider_id, p);
  }
  const local = [];
  for (const row of rows) {
    check(Array.isArray(row) && row.length === 10);
    const [net, fips, pid, basis, role, modifier, amounts, snapshot, scope, sources] = row;
    if (fips !== county || net !== network) continue;
    const provider = directory.get(pid);
    check(provider && [basis, role, modifier].every(v => typeof v === 'string') &&
      ['provider scope unverified', 'single network'].includes(scope) &&
      /^\d{4}-\d{2}-\d{2}$/.test(snapshot) && snapshot <= DATE &&
      Array.isArray(sources) && sources.length && sources.every(hash) &&
      Array.isArray(amounts) && amounts.length &&
      amounts.every(n => Number.isSafeInteger(n) && n > 0));
    const prices = amounts.map(n => n / 100).sort((a, b) => a - b);
    // One provider can have several distinct modifiers and billing roles.
    local.push({
      pid: local.length, name: provider.provider, city: provider.city, basis, role, modifier, snapshot, scope,
      mode: [role, modifier, scope, snapshot].filter(Boolean).join(' · '),
      prices, minPrice: prices[0], maxPrice: prices.at(-1),
      spread: prices.at(-1) > 1.3 * prices[0],
    });
  }
  if (!local.length) return missing('no-prices');
  local.sort((a, b) => a.minPrice - b.minPrice || a.name.localeCompare(b.name));
  return {
    code, found: true, year, evidence, network, rows: local, low: local[0].minPrice,
    high: local.reduce((n, row) => Math.max(n, row.maxPrice), 0),
  };
}

// Multiple codes can share one signed-off file. Only return rows belonging
// to the requested code, even if another code in the file uses the same plan.
export async function procedureRows(info, code, read) {
  if (info.format === undefined) {
    const [count, digest] = info.codes[code];
    const rows = await read(code, digest);
    check(Array.isArray(rows) && rows.length === count && count > 0);
    return rows;
  }
  check(info.format === 'blocks-1' && Array.isArray(info.parts?.[code]));
  const [count, block] = info.parts[code];
  check(Number.isSafeInteger(count) && count > 0 && Number.isSafeInteger(block) &&
    block >= 0 && hash(info.blocks?.[block]));
  const data = await read('part-' + block, info.blocks[block]);
  check(data && Object.hasOwn(data, code) && Array.isArray(data[code]) && data[code].length === count);
  return data[code];
}

export function marketplaceRelease(fetchImpl = fetch) {
  // Bound the decoded cache to one market and the latest procedure. Never
  // cache errors or share a pending request between two cancellation scopes.
  const cache = new Map();
  let state, generation = 0;
  function select(code) {
    check(/^[A-Z]{2}$/.test(code));
    if (state !== code) {
      cache.clear();
      generation++;
      state = code;
    }
  }
  async function read(path, digest, signal, slot = path) {
    signal?.throwIfAborted();
    const cached = cache.get(slot);
    if (cached?.digest === digest) return cached.data;
    const stamp = generation;
    const response = await fetchImpl(ORIGIN + path, {
      credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error', signal,
    });
    const data = await verified(response, digest, signal);
    if (stamp !== generation) throw new DOMException('Location changed', 'AbortError');
    cache.set(slot, { digest, data });
    return data;
  }
  async function manifest(code, signal) {
    select(code);
    const root = await read(BUNDLE, PIN, signal);
    const entry = root.states?.[code];
    check(root.as_of === DATE && root.catalog === 'releases/' + CATALOG + '/index.json' &&
      entry?.catalog === 'releases/' + CATALOG + '/' + code + '/catalog.json.gz' &&
      hash(entry.sha256) && entry.prices === 'releases/marketplace-prices-2026.12.20.' +
        entry.sha256.slice(0, 16) + '/' + code + '/index.json');
    return { root, entry };
  }
  async function catalog(code, signal) {
    const { root, entry } = await manifest(code, signal);
    const index = await read(root.catalog, root.catalog_sha256, signal);
    const market = index.states?.[code];
    check(index.version === CATALOG && market?.counties > 0);
    const data = await read(entry.catalog, market.sha256['catalog.json.gz'], signal);
    check(data.state === code && Object.keys(data.counties).length === market.counties &&
      market.years.includes(data.base_year));
    return data;
  }
  async function index(state, signal) {
    const { entry } = await manifest(state, signal);
    const data = await read(entry.prices, entry.sha256, signal);
    check(data.state === state && data.catalog === CATALOG && data.as_of === DATE &&
      data.columns.join(',') === COLUMNS && Object.keys(data.codes).length === entry.codes);
    return data;
  }
  // The explorer can show all networks in a county before a plan is chosen.
  async function procedure(state, code, signal) {
    const info = await index(state, signal);
    if (!Object.hasOwn(info.codes, code)) return { providers: [], rows: [] };
    const { entry } = await manifest(state, signal);
    const prefix = entry.prices.slice(0, -10);
    const [count, digest] = info.tables.providers;
    const [providers, rows] = await Promise.all([
      read(prefix + 'providers.json.gz', digest, signal),
      procedureRows(info, code, (name, hash) => read(prefix + name + '.json.gz', hash, signal, 'procedure')),
    ]);
    check(Array.isArray(providers) && providers.length === count && count > 0);
    return { providers, rows };
  }
  async function lookup({ state, county, year, planId, code, zip }, signal) {
    const data = await catalog(state, signal);
    const { key, catalog: book } = countyCatalog(data, state, county, year);
    const plan = book.plans.find(p => p.id === planId);
    if (!plan || (plan.zips && !plan.zips.includes(zip))) return { code, found: false, reason: 'no-plan' };
    const info = await index(state, signal);
    if (!/^(?:\d{5}|\d{4}[A-Z]|[A-CE-Z]\d{4}|MS-DRG-\d{3})$/.test(code) ||
        !Object.hasOwn(info.codes, code)) return { code, found: false, reason: 'unknown-code' };
    const { entry } = await manifest(state, signal);
    async function table(name, descriptor, slot) {
      const [count, digest] = descriptor;
      const values = await read(entry.prices.slice(0, -10) + name + '.json.gz', digest, signal, slot);
      check(Array.isArray(values) && values.length === count && count > 0);
      return values;
    }
    const plans = await table('plans', info.tables.plans);
    if (!plans.some(p => p.county === county && p.plan_id === planId && p.year === year && p.network))
      return { code, found: false, reason: 'no-network' };
    const { providers, rows } = await procedure(state, code, signal);
    return joinPrices({ plans, providers, rows, county, planId, year, code, catalogKey: key });
  }
  return { select, manifest, catalog, index, lookup, procedure };
}
