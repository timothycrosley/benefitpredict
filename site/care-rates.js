import { waJson } from './wa/data-base.js?v=6d6d09de78';
import { exampleSources } from './app/benchmarks.js?v=e0047e8257';
import { hasSupplement } from './us/compare.mjs';
import { applies, isFeeSchedule } from './us/examples.mjs?v=294e257d72';
import { groupRows } from './us/group-prices.mjs';
import { savingAllowed } from './app/privacy.js?v=297f80c86f';
import { decode, storageKey } from './us/saved.mjs?v=4';
import { quick } from './wa/king/examples.js?v=20261218t';

async function json(path) {
  const response = await fetch('./us/' + path + '.json');
  if (!response.ok) throw Error('Unavailable schedule');
  return response.json();
}
const prices = file => json('prices/' + file);
export const catalog = () => prices('index');

// Fixed public sample keeps first load bounded and independent of search text.
const sample = [
  ['groups/01073','AL','Ambetter'], ['groups/12009','FL','Ambetter'],
  ['groups/37063','NC','Ambetter'],
  ['networks/groups/BCBSTNS/47037','TN','BlueCross BlueShield of Tennessee · Network S'],
  ['networks/groups/BSCAPPO/06085','CA','Blue Shield of California · PPO'],
];
export async function starter() {
  const files = await Promise.allSettled(sample.map(async ([path,state,network]) =>
    ({ records: await prices(path), state, network, county: path.slice(-5) })));
  return files.flatMap(f => f.value || []);
}

export function rates(groups, code, codes) {
  return groups.flatMap(({records,state,network,county}) => groupRows(records, code, codes).map(row => ({
    ...row, price: row.price / 100, state, network, county, code,
  })));
}

export function summary(values) {
  const rows = values.filter(r => Number.isFinite(r.price) && r.price > 0).sort((a,b) => a.price-b.price);
  const sorted = rows.map(r => r.price);
  const n = sorted.length;
  if (!n) return null;
  return { rows, sorted, min: sorted[0], max: sorted.at(-1),
    median: (sorted[Math.floor((n-1)/2)] + sorted[Math.floor(n/2)]) / 2 };
}

export const label = area => area[1] + ', ' + area[0].slice(0,2).toUpperCase();

export function households(areas, customized) {
  if (!savingAllowed()) return [];
  const profiles = [];
  let keys;
  try { keys = new Set(Object.keys(localStorage)); } catch { return []; }
  let saved;
  try { saved = decode(localStorage.getItem(storageKey)); } catch {}
  for (const area of areas) {
    const [state, slug] = area[0].split('/');
    const wa = state === 'wa';
    const key = wa ? 'benefitpredict.wa.' + slug + '.v2' :
      'benefitpredict.household.' + state.toUpperCase() + '.' + area[3];
    if (!keys.has(key) && !(area[0] === 'wa/king' && keys.has('benefitpredict.v2')) &&
        saved?.county !== area[3]) continue;
    let data;
    try {
      data = JSON.parse(localStorage.getItem(key) ??
        (area[0] === 'wa/king' ? localStorage.getItem('benefitpredict.v2') : null));
    } catch { continue; }
    const comparison = saved?.county === area[3] && saved.state === state.toUpperCase() ? saved : null;
    const people = Array.isArray(data?.people) && (!wa || customized(data, quick['Mostly healthy'])) ? data.people : [];
    for (const [i, p] of people.entries()) {
      if (!p) continue;
      // National plan selection is shared by the household's marketplace members.
      const selected = wa ? p.selectedPlan : (!p.choice || p.choice === 'market') && data.selectedPlan;
      const id = selected?.kind === 'market' && (!p.coverage || p.coverage === 'market') ? selected.id : null;
      profiles.push({ area, name: (p.name || 'Person ' + (i+1)) + ' · ' + label(area),
        id, year: selected?.year || data.year || 2027, active: p.id != null && p.id === data.activePersonId,
        unavailable: !!selected && !id });
    }
    // A comparison shortlist isn't an enrollment or a per-person assignment.
    for (const id of comparison?.selected || []) {
      profiles.push({ area, id, shortlist: true, year: comparison.year, zip: comparison.inputs?.zip,
        name: 'Saved comparison · ' + id + ' · ' + label(area) });
    }
  }
  return profiles.sort((a,b) => Number(!!b.id && !b.shortlist)-Number(!!a.id && !a.shortlist) || Number(b.active)-Number(a.active));
}

async function washington(slug) {
  const load = name => waJson(slug + '/data/' + name + '.json');
  const [books, meta, { services }] = await Promise.all(['plans','meta','services'].map(load));
  const plans = Object.entries(books).flatMap(([year, book]) => (book.plans || []).map(p => ({
    ...p, year: +year, issuer: meta.carriers.find(c => c.id === p.carrier)?.name || p.carrier,
  })));
  let bundle, reader;
  const byCode = new Map();
  async function billingRates(code) {
    const { createCodeReader } = await import('./wa/king/code-lookup.js?v=cd3201b405');
    reader ??= createCodeReader({ local: ['localhost', '127.0.0.1'].includes(location.hostname) });
    // The county calculator shares one plan book and one shard across all
    // these lookups. Match each plan by year and ID, never by carrier alone.
    const networks = new Map(), byPlan = new Map();
    await Promise.all(plans.map(async plan => {
      const result = await reader.lookup(slug, plan.id, plan.year, code);
      if (!result.found) return;
      if (!networks.has(result.network)) {
        networks.set(result.network, result.rows.flatMap(row => row.prices.map(price => ({
          price, code, name: row.name, city: row.city, state: 'WA', network: result.network,
          detail: [row.basis, row.role, row.mode].filter(Boolean).join(' · '),
        }))));
      }
      byPlan.set(plan, networks.get(result.network));
    }));
    // A shared network contributes once even if many plans use it.
    const all = [...networks.values()].flat();
    return plan => plan ? byPlan.get(plan) || [] : all;
  }
  return { plans, async read(code) {
    const service = services.find(s => s.codes?.length === 1 && s.codes[0] === code &&
      !['virtual','psych'].includes(s.id));
    if (!service) {
      if (!byCode.has(code)) byCode.set(code, billingRates(code).catch(error => {
        byCode.delete(code);
        throw error;
      }));
      return byCode.get(code);
    }
    bundle ??= Promise.all([load('clinic-prices'), load('clinics')]).catch(error => { bundle = null; throw error; });
    const [prices, clinics] = await bundle;
    const rows = prices[service.id] || [];
    // First column is the clinic ID. Last column is a separate BlueCard reference.
    const networks = new Map(meta.carriers.map((carrier,i) => [carrier.id, rows.flatMap(row => {
      if (!(row[i+1] > 0)) return [];
      const clinic = clinics[row[0]];
      return [{ price: row[i+1], code, name: clinic.n, city: clinic.c, state: 'WA', network: carrier.name }];
    })]));
    return plan => plan ? networks.get(plan.carrier) || [] : [...networks.values()].flat();
  }};
}

export async function county(area, index, zip) {
  const [state, slug] = area[0].split('/');
  if (state === 'wa') return washington(slug);
  const region = state.toUpperCase(), id = area[3];
  const directory = await json('data/' + region);
  const files = [region + '/' + directory[id][2]];
  if (hasSupplement(region)) files.push(region + '27/' + id);
  const books = await Promise.all(files.map(file => json('data/' + file)));
  const plans = books.flatMap(book => book.plans.filter(p => !zip || !p.zips || p.zips.includes(zip))
    .map(p => ({ ...p, year: book.year })));
  const schedules = [];
  for (const [file, parse] of exampleSources(index, id)) {
    if (!file.startsWith('benchmarks/')) schedules.push(prices(file).then(parse));
  }
  const sources = (await Promise.all(schedules)).flat().filter(d => !d.benchmarkOnly &&
    !d.facilityOnly && (!d.zips || !zip || d.zips.includes(zip)));
  const cache = new Map();
  return { plans, async read(code) {
    const matches = sources.filter(d => d.related?.[code] && !isFeeSchedule(d, code));
    const groups = await Promise.all(matches.map(async d => {
      const prefix = d.schedule ? 'networks/groups/' + d.schedule + '/' :
        (d.carrier === 'Moda Health' ? 'moda/' : d.region ? 'kaiser/' : '') + 'groups/';
      if (!cache.has(prefix)) cache.set(prefix, prices(prefix + id).catch(error => {
        cache.delete(prefix);
        throw error;
      }));
      return { d, values: rates([{
        records: await cache.get(prefix), state: region, network: d.carrier,
      }], code, index.codes) };
    }));
    return plan => groups.flatMap(({d, values}) => !plan || applies(d, plan) ? values : []);
  }};
}

// Bound the download per state. Prefer the opening example, then counties
// with more ZIPs. Use the very same provider evidence as county searches.
export function stateReader(state, areas, index) {
  const covered = new Set([...index.counties,...index.networks || [],...index.kaiser || [],...index.moda || []]);
  const starterId = sample.find(([,region]) => region === state)?.[0].slice(-5);
  const choices = areas.filter(a => a[0].startsWith(state.toLowerCase() + '/') &&
    (state === 'WA' || covered.has(a[3]))).sort((a,b) =>
      Number(b[3] === starterId) - Number(a[3] === starterId) || b[2].length - a[2].length).slice(0,3);
  const books = new Map();
  return async code => {
    const results = await Promise.allSettled(choices.map(async area => {
      const id = area[3];
      if (!books.has(id)) books.set(id,county(area,index).catch(error => {
        books.delete(id);
        throw error;
      }));
      const read = await (await books.get(id)).read(code);
      return read().map(row => ({...row, county:id}));
    }));
    const rows = results.flatMap(result => result.value || []);
    if (!rows.length && results.some(result => result.status === 'rejected')) throw Error('Sample unavailable');
    return rows;
  };
}
