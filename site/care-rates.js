import { washingtonPrices } from './us/fill-price.mjs?v=1cdfdaae39';
import { activePregnancies, marketplacePeople } from './wa/king/people.js?v=d0aac9c7f0';
import { memberTerms } from './care-share.js?v=23c858d849';
import { waJson } from './wa/data-base.js?v=6d6d09de78';
import { marketplaceRelease, inpatientSetting } from './app/releases.js?v=886bf3532f';
import { hasSupplement, attachHistorical, attachRetail } from './us/compare.mjs';
import { priceType, priceTypes } from './care-groups.js?v=ea0366f311';
import { staticURL } from './us/static-data.mjs?v=d024747df9';
import { savingAllowed, writeHousehold } from './app/privacy.js?v=3e4201b58d';
import { decode, storageKey } from './us/saved.mjs?v=e3cd7163a0';
import { quick, extraServices } from './wa/king/examples.js?v=8831ecc9ed';
import { searchServices } from './wa/king/care-search.js?v=a5c820fc0e';

export async function json(path) {
  const response = await fetch(new URL(staticURL(path + '.json'), new URL('./us/', location.href)));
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
    const path = '/releases/' + document.documentElement.dataset.careRelease + '/US/' + key + '.json';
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

export function summary(values) {
  const rows = values.filter(r => Number.isFinite(r.price) && r.price > 0).sort((a,b) => a.price-b.price);
  const sorted = rows.map(r => r.price);
  const n = sorted.length;
  if (!n) return null;
  return { rows, kind:rows[0].kind || 'negotiated', count:n, min: sorted[0], max: sorted.at(-1),
    median: (sorted[Math.floor((n-1)/2)] + sorted[Math.floor(n/2)]) / 2 };
}

export const label = area => area[1] + ', ' + area[0].slice(0,2).toUpperCase();

// Never apply a stale index to a household another tab has edited.
function updateMember(key, raw, index, wa, remove) {
  try {
    if (!savingAllowed() || localStorage.getItem(key) !== raw) {
      alert('Saved details changed. Review the refreshed household before continuing.');
      return false;
    }
    const data = JSON.parse(raw);
    const people = data.people;
    if (remove && people.length === 1) {
      localStorage.removeItem(key);
      return true;
    }
    const active = wa ? people.find(p => p.id === data.activePersonId) : people[data.activeMember ?? 0];
    let next = people[index];
    if (remove) {
      if (Number(data.size) === people.length) data.size = people.length - 1;
      people.splice(index, 1);
      next = people.includes(active) ? active : people[0];
    }
    if (wa) {
      data.activePersonId = next.id;
      if (next !== active) {
        data.care = next.care || {};
        data.keep = next.keep || [];
        data.grouping = next.careGrouping;
        data.mine = {};
        delete data.apple;
      }
      if (remove) {
        data.ages = marketplacePeople(people).map(p => p.age).join(', ');
        data.pregnancy = activePregnancies(people)[0];
      }
    } else data.activeMember = people.indexOf(next);
    return writeHousehold(key, data);
  } catch {
    alert('Could not update this household. Check browser storage settings.');
    return false;
  }
}

export function countyHouseholdKey(area) {
  const [state, slug] = area[0].split('/');
  return state === 'wa' ? 'benefitpredict.wa.' + slug + '.v2' :
    'benefitpredict.household.' + state.toUpperCase() + '.' + area[3];
}

export function households(areas, customized) {
  if (!savingAllowed()) return [];
  const profiles = [];
  let keys;
  try { keys = new Set(Object.keys(localStorage)); } catch { return []; }
  let saved;
  try { saved = decode(localStorage.getItem(storageKey)); } catch {}
  for (const area of areas) {
    const [state] = area[0].split('/');
    const wa = state === 'wa';
    const key = countyHouseholdKey(area);
    if (!keys.has(key) && !(area[0] === 'wa/king' && keys.has('benefitpredict.v2')) &&
        saved?.county !== area[3]) continue;
    const source = !keys.has(key) && area[0] === 'wa/king' ? 'benefitpredict.v2' : key;
    let data, raw;
    try {
      raw = localStorage.getItem(source);
      data = JSON.parse(raw);
    } catch { continue; }
    const comparison = saved?.county === area[3] && saved.state === state.toUpperCase() ? saved : null;
    const people = Array.isArray(data?.people) && (!wa || customized(data, quick['Mostly healthy'])) ? data.people : [];
    for (const [i, p] of people.entries()) {
      if (!p) continue;
      // National plan selection is shared by the household's marketplace members.
      const market = p.choice ? p.choice === 'market' : !(p.age >= 65);
      const selected = wa ? p.selectedPlan : market && data.selectedPlan;
      const id = selected?.kind === 'market' && (!p.coverage || p.coverage === 'market') ? selected.id : null;
      const workplace = wa
        ? p.coverage==='workplace' && p.workplace?.id?.startsWith('workplace-2026-10:') &&
          {payer:p.workplace.payer,name:p.workplace.networkQuery}
        : p.choice==='workplace' && p.network && ['aetna','bcbs','cigna','uhc'].includes(p.payer) &&
          {payer:p.payer,name:p.network};
      profiles.push({ area, source, workplace, last: people.length === 1,
        update: remove => updateMember(source, raw, i, wa, remove),
        name: (p.name || 'Person ' + (i+1)) + ' · ' + label(area),
        id, terms:id ? memberTerms(p,selected,people,wa,data.tier) : undefined,
        year: selected?.year || data.year || 2027,
        active: wa ? p.id != null && p.id === data.activePersonId : data.activeMember === i,
        unavailable: !workplace && !!selected && !id });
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
    ...p, designs:book.designs, year: +year, issuer: meta.carriers.find(c => c.id === p.carrier)?.name || p.carrier,
  })));
  const matches = await ranges(id + '/all').catch(() => null);
  for (const plan of plans) plan.rateNetwork = matches?.plans[plan.year + '/' + plan.id]?.[0];
  let reader;
  const byCode = new Map();
  async function billingRates(code) {
    const { createCodeReader } = await import('./wa/king/code-lookup.js?v=8be76e9413');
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
          county:id, pid:row.pid, role:row.role, modifier:row.mode, snapshot:result.meta?.date,
          detail: [row.basis, row.role, row.mode].filter(Boolean).join(' · '),
        }))));
      }
      byPlan.set(plan, networks.get(result.network));
    }));
    // A shared network contributes once even if many plans use it.
    const all = [...networks.values()].flat();
    return plan => plan ? byPlan.get(plan) || [] : all;
  }
  let catalog;
  async function careCatalog() {
    const [care,cash] = await Promise.all([load('services'),waJson('data/cash-prices.json').catch(() => null)]);
    for (const drug of care.drugs) {
      if (!drug.cash && cash?.drugs?.[drug.id]) drug.cash = cash.drugs[drug.id].cash;
    }
    await washingtonPrices(care.drugs, await load('rx-identity').catch(() => null));
    const items = [...care.services,...extraServices.filter(x => !care.services.some(s => s.id === x.id)),...care.drugs.filter(d => !d.groupedUnder)];
    for (const it of items) {
      if (it.id === 'freeze') it.name = 'Premalignant skin spot freeze';
    }
    return {facility:care.facility, search:q => searchServices(q,'',items,care.groups)};
  }
  return { plans, care:() => catalog ??= careCatalog().catch(() => null), async read(code, filter) {
    if (filter && filter !== 'negotiated') return () => null;
    if (!code) {
      const data = await ranges(id + '/all');
      const read = plan => {
        const network = plan ? data.plans[plan.year + '/' + plan.id]?.[0] : 'all';
        return unpack(data[network]?.negotiated, row => row.county === id && (!plan || row.network === network));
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

export async function county(area, zip) {
  const [state, slug] = area[0].split('/');
  if (state === 'wa') return washington(slug,area[3]);
  const region = state.toUpperCase(), id = area[3];
  const directory = await json('data/' + region);
  const files = [region + '/' + directory[id][2]];
  if (hasSupplement(region)) files.push(region + '27/' + id);
  const books = await Promise.all(files.map(file => json('data/' + file)));
  // Use the same supplementary benefits as the national bill calculator.
  if (['IL','NM','KY','MN'].includes(region)) {
    const history = await fetch('./us/standards/' + region + '2026.json')
      .then(r => r.ok ? r.json() : null).catch(() => null);
    for (const book of books) for (const plan of book.plans) attachHistorical(plan,history,book.year);
  }
  if (['FL','OH','AL','LA','MT','NC','NH','OK','TX','WY'].includes(region)) {
    const retail = await json('rx/retail/' + region + '2027').catch(() => null);
    for (const book of books) if (book.year === 2027 && (retail || region === 'OH'))
      for (const plan of book.plans) attachRetail(plan,retail);
  }
  const plans = books.flatMap(book => book.plans.filter(p => !zip || !p.zips || p.zips.includes(zip))
    .map(p => ({ ...p, year: book.year })));
  const data = await ranges(id + '/all');
  for (const plan of plans) {
    const match = data.plans[plan.year + '/' + plan.id];
    if (match) [plan.rateNetwork, plan.evidence] = match;
  }
  const release = marketplaceRelease((url, options) =>
    fetch(['localhost', '127.0.0.1'].includes(location.hostname) ? new URL(url).pathname : url, options));
  return { plans, async read(code, filter) {
    const kinds = filter ? [filter] : Object.keys(priceTypes);
    if (!code) return plan => {
      const network = plan ? plan.rateNetwork : 'all';
      const table = data[network];
      const kind = kinds.find(k => table?.[k]);
      return kind ? unpack({...table[kind], kind}, row =>
        row.county === id && (!plan || row.network === network)) : null;
    };
    const { providers, rows } = await release.procedure(region, code);
    const names = new Map(providers.filter(p => p.county === id).map(p => [p.provider_id, p]));
    const groups = new Map();
    for (const [network, county, pid, basis, role, modifier, cents, date, scope, sources] of rows) {
      if (inpatientSetting(sources)) continue;
      if (county !== id) continue;
      const kind = priceType(basis,role);
      if (!kinds.includes(kind)) continue;
      // A schedule or an unverified provider link is not a service location.
      // Retain every amount in the distribution, but omit directory pins.
      const schedule = kind === 'fee' || scope === 'provider scope unverified';
      const { provider:name, city } = schedule ?
        {provider:kind === 'fee' ? 'Network fee schedule' : 'Network price', city:''} : names.get(pid);
      const detail = [role,modifier,scope,date].filter(Boolean).join(' · ');
      if (!groups.has(kind)) groups.set(kind, []);
      for (const amount of cents) groups.get(kind).push({
        price:amount/100, code, kind, network, name, city, state:region, county, detail, schedule,
        pid, role, modifier, snapshot:date,
      });
    }
    const results = new Map();
    return plan => {
      const key = plan ? plan.rateNetwork : 'all';
      if (!results.has(key)) {
        let result = null;
        for (const kind of kinds) {
          const values = groups.get(kind) || [];
          result = summary(plan ? values.filter(row => row.network === key) : values);
          if (result) break;
        }
        results.set(key, result);
      }
      return results.get(key);
    };
  }};
}
