import { waJson } from './wa/data-base.js?v=6d6d09de78';
import { exampleSources } from './app/benchmarks.js?v=e0047e8257';
import { hasSupplement } from './us/compare.mjs';
import { applies } from './us/examples.mjs?v=294e257d72';
import { groupFile, groupRecords, priceType, priceTypes } from './care-groups.js?v=3cdbe3469d';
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

// One immutable object per service, shared across the US and state views.
// Never infer the range from the short list of example providers.
const objects = new Map();
export function ranges(key) {
  if (!objects.has(key)) {
    const host = ['localhost','127.0.0.1'].includes(location.hostname) ? '' : 'https://data.benefitpredict.org';
    const path = '/releases/care-2026.12.23.2/US/' + key + '.json';
    objects.set(key, fetch(host + path).then(response => {
      if (!response.ok) throw Error('Range unavailable');
      return response.json();
    }).catch(error => {
      objects.delete(key);
      throw error;
    }));
  }
  return objects.get(key);
}

export function unpack(record, includes) {
  if (!record) return null;
  const kind = record.kind || 'negotiated';
  const rows = record.rows.map(row => ({...row,kind,price:row.price/100})).sort((a,b) => a.price-b.price);
  return {rows, kind, includes, count:record.count, min:record.low/100, median:record.mid/100,
    max:record.high/100, bins:record.bins};
}

export function rates(groups, code, codes) {
  return groups.flatMap(({records,state,network,county,kind}) => groupRows(records, code, codes).map(row => ({
    ...row, price: row.price / 100, state, network, county, code, kind,
  })));
}

export function summary(values) {
  const rows = values.filter(r => Number.isFinite(r.price) && r.price > 0).sort((a,b) => a.price-b.price);
  const sorted = rows.map(r => r.price);
  const n = sorted.length;
  if (!n) return null;
  return { rows, kind:rows[0].kind || 'negotiated', count:n, min: sorted[0], max: sorted.at(-1),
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

async function washington(slug, id) {
  const load = name => waJson(slug + '/data/' + name + '.json');
  const [books, meta] = await Promise.all(['plans','meta'].map(load));
  const plans = Object.entries(books).flatMap(([year, book]) => (book.plans || []).map(p => ({
    ...p, year: +year, issuer: meta.carriers.find(c => c.id === p.carrier)?.name || p.carrier,
  })));
  let reader;
  const byCode = new Map();
  async function billingRates(code) {
    const { createCodeReader } = await import('./wa/king/code-lookup.js?v=fcca0a6772');
    reader ??= createCodeReader({ local: ['localhost', '127.0.0.1'].includes(location.hostname) });
    // The county calculator shares one plan book and one shard across all
    // these lookups. Match each plan by year and ID, never by carrier alone.
    const networks = new Map(), byPlan = new Map();
    await Promise.all(plans.map(async plan => {
      const result = await reader.lookup(slug, plan.id, plan.year, code);
      if (!result.found) return;
      if (!networks.has(result.network)) {
        networks.set(result.network, result.rows.filter(row => row.basis === 'negotiated').flatMap(row => row.prices.map(price => ({
          price, code, kind:'negotiated', name: row.name, city: row.city, state: 'WA', network: result.network,
          detail: [row.basis, row.role, row.mode].filter(Boolean).join(' · '),
        }))));
      }
      byPlan.set(plan, networks.get(result.network));
    }));
    // A shared network contributes once even if many plans use it.
    const all = [...networks.values()].flat();
    return plan => plan ? byPlan.get(plan) || [] : all;
  }
  return { plans, async read(code, filter) {
    if (filter && filter !== 'negotiated') return () => null;
    if (!code) {
      const data = await ranges(id + '/all');
      const read = plan => {
        const network = plan ? data.plans[plan.year + '/' + plan.id] : 'all';
        return unpack(data[network], row => row.county === id && (!plan || row.network === network));
      };
      return read;
    }
    if (!byCode.has(code)) byCode.set(code, billingRates(code).catch(error => {
      byCode.delete(code);
      throw error;
    }));
    const read = await byCode.get(code);
    return plan => summary(read(plan));
  }};
}

export async function county(area, index, zip) {
  const [state, slug] = area[0].split('/');
  if (state === 'wa') return washington(slug,area[3]);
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
    (!d.zips || !zip || d.zips.includes(zip)));
  const cache = new Map();
  return { plans, async read(code, filter) {
    const matches = sources.flatMap(d => (code ? [code] : Object.keys(d.related || {}))
      .map(code => ({d, code, kind:priceType(d,code)}))
      .filter(m => index.codes[m.code] && m.kind && (!filter || m.kind === filter)));
    const groups = await Promise.all(matches.map(async ({d,code,kind}) => {
      const file = groupFile(d,id);
      if (!cache.has(file)) cache.set(file, prices(file).catch(error => {
        cache.delete(file);
        throw error;
      }));
      return { d, kind, values: rates([{
        records: groupRecords(await cache.get(file),d), state: region, network: d.carrier, kind,
      }], code, index.codes) };
    }));
    const results = new Map();
    return plan => {
      const matching = groups.filter(({d}) => !plan || applies(d,plan));
      const key = matching.map(({d}) => sources.indexOf(d)).join(',');
      if (!results.has(key)) {
        const kind = Object.keys(priceTypes).find(k => matching.some(g => g.kind === k && g.values.length));
        results.set(key, summary(matching.flatMap(g => g.kind === kind ? g.values : [])));
      }
      return results.get(key);
    };
  }};
}
