// Public immutable release graph. Validate the compressed bytes before parsing.
// URLs contain only publisher keys. Plan IDs, ZIPs and search text stay local.
export const BUNDLE = 'releases/marketplace-bundle-2026.12.20.7a76eb3e1b14a81b/index.json';
export const PIN = '7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65';
const CATALOG = 'marketplace-2026.12.20.1';
const ORIGIN = 'https://data.benefitpredict.org/';
const COLUMNS = 'network,county,provider_id,basis,role,modifier,cents,snapshot,scope,sources';
// Exact digests audited against the original institutional inpatient rate blocks.
const INPATIENT = new Set([
  '03dad96c340771aecd0785ebf81d45f866de23c6855e3e48bd95e176442ef310',
  '09d65cc4d4f4ce4c45c9a32bf48f26be58694499b0ed7fe60c871ee0cdde6d67',
  '0f7681ffb77e0254ec58f43fc69eeae80936b0ef49e407f6cad7eda05b3d1654',
  '1b22ce4b60a900afcd1746b087296829e66c132da1fdc8bf4c425c23ff85d7de',
  '2f29fa909adb9ecbc7efb4d13f1de91f55ab935e01ed8bd9a57f934693b8cb1d',
  '3813a2bc0879bad90fb6f0af676249b03382703fdab72a38a6eb1834e156d726',
  '3b7f7b7cf8ab140fc359dc1588424407058994b645d6ec1a877f5559ec6705e8',
  '3e160a9740693c0abf5e538cc5a6ff72a842a1de03b3ec82261b7e5f550e5eb6',
  '3fda712e831fa2e1fe94ec70f3fd2a2c284bc170e76887de6b48b9219b0df8f9',
  '4059ae3b0992522742a7c8e9e8b9474160d97fe96341f193581993b3dc60c788',
  '4453c5ca013e749f02ece1fd32670c98b92608decdf813c71f249806a0321dad',
  '475d3f277cdffab1f7a4e94e88a15cda783ab2a80b6f857f12808c2a7a822a6a',
  '670539e834a1b1233f4f04157424d07f69b757b6d56ddb58aacea608f4d5c250',
  '7549689c8af9bb88519dac75575d76487143a511fdd12b65b2aa79668941de84',
  '84e2ea43ce243bf5ae6ed60a532794c80ed28b27aee3745707f3357aa69b9f4a',
  '8533b14d450ba0f2d8627c4b063f0838bab5177820994af16adae332786043f7',
  '88879222f8ae35b8bfe43bc5b60e698d55bf759dbaf9c3cebb2f01f6b5dd689d',
  '9702093af1ce5355d54ee28864dfc2d0ce8f594b5108d38455c84b206ac03920',
  '9900642365c259e8031c3c367c324f094c6d05af8bcbca92670ed5eddb5ff185',
  '9b1c6085ae4d6eb016cf230f27310aa8936052e9edb1eb62b1e9046e3257d789',
  'a8faea0b05b69b7101f7d3e9d913d0be5869e4f4270d4c4385bf4de3104a0f43',
  'beec83bfdd14387cc26c11d5b831d4dde4e0665013431a2123aec4b88cd47f43',
  'c228bcf428ef8bda788f694ddef70cd4abf3623d2817f0ae08992db3edd6b345',
  'c4728f1abea4968191d5a79dabd4e160af0e1992049bc426b81c3efe0748aa60',
  'c64b1f7b5db239279e1f7b0a2844ef46e3aa14a2c74ac753fc0de265b262b483',
  'd0532f12e293ac4956ffb6dc73bdbfd2f957e1ed31f0b54717103b988eb34cc6',
  'd156443a8b9cd3930a7aad292c1792e62b2a58fc51bd174a8d251a7ea72b0ac5',
  'd67209244be7d9c0eff5f35818d14e146fe26f7ec86293c7e0f7574d14bade29',
  'd7033de1d7a7d1fc1462b1e72219bc053dd4c4c9286f32f07d2d7ab728d2c41b',
  'db99758d3327a3a6de71bfaa22cf42d415fc0bd6f40baff6f87d48e962b7745e',
  'dce9acb43c342501417d4c511973133f77d05db2a9cd369358c0eef646ef0391',
  'decc828ce93b4449f62e398809695a438baa6efa0308f9d8225f32b74303ac5e',
  'e097db576535a74bdb675739c7faa8d8308e7a848cce5dc4b4fc08c1749063c8',
  'e1789b1a9be7e21375d62a6648735493c42d93d4d534e7320cb20a2a774b8468',
  'e8accb28d01207bdb261ce6766dfa7e766601f419d52488391e20ae012249dc6',
  'ebe6b447e093504e983a908b4eeb66950367cf7b847955985e44fe441e2a9fa1',
  'f46cdcc658e6a12755aa4ac8e9b7f98b78c488f5bebb0902485485cfd5fbf8eb',
  'fcec65ad95aa76c4e917632f8ac664570cbda788bfcbf9ea952e670459e985b2',
]);
export function inpatientSetting(sources) {
  if (!sources?.some(d => INPATIENT.has(d))) return null;
  return sources.every(d => INPATIENT.has(d)) ? 'Inpatient facility only' : 'Mixed inpatient evidence';
}
const PRODUCT = 'inferred product match';
const CONTINUITY = 'exact disclosure ID, inferred network continuity';
const MATCHES = new Set(['exact', 'network-name match', 'inferred county schedule', PRODUCT, CONTINUITY]);

export function matchLabel(evidence) {
  check(MATCHES.has(evidence));
  if (evidence === PRODUCT) return 'Inferred from the insurance product';
  if (evidence === CONTINUITY) return 'Plan ID matches the disclosure. Network inferred from last year';
  if (evidence === 'exact') return 'Exact plan ID';
  return 'Inferred · ' + evidence;
}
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
  const comparable = new Map();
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
    if (evidence === PRODUCT) check(scope === 'provider scope unverified');
    const setting = inpatientSetting(sources);
    if (basis === 'negotiated') {
      const unit = JSON.stringify([role, modifier, setting]);
      if (!comparable.has(unit)) comparable.set(unit, new Set());
      comparable.get(unit).add(pid);
    }
    const prices = amounts.map(n => n / 100).sort((a, b) => a - b);
    // One provider can have several distinct modifiers and billing roles.
    local.push({
      pid: local.length, providerId: pid, sources, name: provider.provider, city: provider.city, basis, role, modifier, snapshot, scope,
      setting, mode: [setting, role, modifier, scope, snapshot].filter(Boolean).join(' · '),
      prices, minPrice: prices[0], maxPrice: prices.at(-1),
      spread: prices.at(-1) > 1.3 * prices[0],
    });
  }
  if (!local.length) return missing('no-prices');
  local.sort((a, b) => a.minPrice - b.minPrice || a.name.localeCompare(b.name));
  return {
    comparableOrganizations: Math.max(0, ...Array.from(comparable.values(), ids => ids.size)),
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
