import { PIN, verified } from '../app/releases.js?v=886bf3532f';

// Each release is immutable. No plan selection, age or search text leaves this device.
export const revision = 'd2706279edc1c735da89b65e2ae597efb10a4ea33aa2f475ff3f9450a8a81bd4';
function node(tag, text) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  return el;
}
function section(title) {
  const box = node('details');
  box.append(node('summary', title));
  return box;
}
const dollars = cents => (cents / 100).toLocaleString('en-US', { style: 'currency', currency: 'USD' });

export async function additions(state, county, signal, save) {
  const origin = ['127.0.0.1', 'localhost'].includes(location.hostname) ? location.origin : 'https://data.benefitpredict.org';
  async function read(path, hash) {
    const url = origin + '/releases/additions-' + revision + '/' + path;
    const response = await fetch(url, { signal, redirect: 'error', credentials: 'omit', referrerPolicy: 'no-referrer' });
    const value = await verified(save ? response.clone() : response, hash, signal);
    if (save) await save(url, response);
    return value;
  }
  if (!/^[A-Z]{2}$/.test(state) || !/^\d{5}$/.test(county)) return {};
  const index = await read('index.json', revision);
  if (index.schema !== 1 || index.parent !== PIN) throw Error('Unexpected baseline');
  const entries = index.states[state]?.[county] || {};
  return Object.fromEntries(Object.entries(entries).map(([kind, [size, bytes, hash]]) => {
    if (!['catalog', 'prices', 'supplement'].includes(kind)) throw Error('Unknown source');
    return [kind, {size, bytes, async load() {
      const data = await read(kind + '/' + state + '/' + county + '.json.gz', hash);
      if (data.state !== state || data.county !== county || data.year !== 2027) throw Error('Wrong area');
      return data;
    }}];
  }));
}

function source(box, label, href) {
  if (typeof href !== 'string' || !href.startsWith('https://')) return;
  const a = node('a', label);
  a.href = href;
  a.rel = 'noreferrer noopener';
  a.target = '_blank';
  box.append(a, ' ');
}
export function schedule(box, rates) {
  if (!rates?.monthly_cents) return;
  const label = node('label', 'Monthly premium before savings ');
  const output = node('output');
  if (rates.age_bands) {
    if (!rates.age_bands.length) {
      box.append(node('p', 'Check the marketplace for your premium.'));
      return;
    }
    const age = node('select');
    age.setAttribute('aria-label', 'Age band');
    rates.age_bands.forEach(v => age.add(new Option('Age ' + v, v)));
    age.value = '40';
    if (age.selectedIndex < 0) age.selectedIndex = 0;
    age.onchange = () => {
      const i = age.selectedIndex;
      const base = rates.monthly_cents[i], tobacco = rates.tobacco_monthly_cents?.[i];
      if (!Number.isSafeInteger(base) || base < 0) {
        output.textContent = 'Premium unavailable for this age band.';
        return;
      }
      output.textContent = dollars(base) + (Number.isSafeInteger(tobacco) && tobacco >= 0 && base !== tobacco ? ' · With tobacco rating ' + dollars(tobacco) : '');
    };
    age.onchange();
    label.append(age);
    box.append(label, output);
  } else {
    box.append(node('p', 'Monthly premium before savings'));
    for (const [tier, amount] of Object.entries(rates.monthly_cents)) {
      if (Number.isInteger(amount)) box.append(node('p', tier + ' · ' + dollars(amount)));
    }
  }
}

function planCard(p) {
  const box = section(p.carrier + ' · ' + p.name + ' · ' + p.plan_id);
  box.append(node('p', p.metal + ' · ' + p.availability + ' · ' + 'ZIP eligibility · ' + p.zip_status));
  if (p.premium) schedule(box, p.premium);
  else box.append(node('p', 'Check the marketplace for your premium.'));
  if (p.benefit_summary?.length) {
    box.append(node('p', 'Standard plan benefits. Your cost-sharing variant may differ.'));
    for (const [label, value] of p.benefit_summary) box.append(node('p', label.replaceAll('_',' ') + ' · ' + value));
  }
  box.append(node('p', p.source));
  source(box, 'Source document', p.source_url);
  source(box, 'Drug list', p.formulary);
  for (const [title, url] of Object.entries(p.benefits?.links || {})) source(box,title,url);
  return box;
}

function referenceCard(r) {
  const box = section(r.plan_id + ' · ' + r.kind.replaceAll('_',' '));
  const d = r.details;
  if (d.canonical_plan && d.canonical_plan !== r.plan_id) box.append(node('p', 'Also listed as ' + d.canonical_plan));
  if (d.zips) box.append(node('p', 'Restricted ZIPs · ' + (Array.isArray(d.zips) ? d.zips.join(', ') : d.zips)));
  if (d.variant) box.append(node('p', 'Applies to variant ' + d.variant));
  if (d.area) box.append(node('p', 'Rating area ' + d.area));
  if (d.dependent_limit) box.append(node('p', 'Dependent limit · ' + d.dependent_limit));
  schedule(box,d);
  if (d.benefits) {
    for (const [title, amount] of [['Deductible',d.ded],['Out-of-pocket limit',d.max]]) {
      if (amount?.length) box.append(node('p', title + ' · ' + amount.map(v => v == null ? 'Unknown' : '$' + v).join(' / ')));
    }
    for (const [service,value] of Object.entries(d.benefits)) {
      const terms = typeof value === 'string' ? value : JSON.stringify(value);
      const limit = d.limits?.[service];
      box.append(node('p', service + ' · ' + terms + (limit ? ' · ' + JSON.stringify(limit) : '')));
    }
  }
  source(box,'Plan source',d.provenance?.source);
  source(box,'Issuer rules',d.issuer_rule);
  source(box,'Updates',d.update_reference);
  if (d.tiers) box.append(node('p', d.tiers + ' drug tiers · ' + (d.labels || []).join(', ')));
  if (d.scope) box.append(node('p', d.scope));
  source(box,'Benefits summary', d.sbc);
  source(box,'Drug list', d.formulary);
  source(box,'Directory', d.directory);
  const terms = section('Full terms and source details');
  const text = node('pre', JSON.stringify(d, null, 2));
  text.style.cssText = 'white-space:pre-wrap;overflow-wrap:anywhere';
  terms.append(text);
  box.append(terms);
  return box;
}

function priceCard(p) {
  const box = section(p.code + (p.modifier ? ' · ' + p.modifier : '') + ' · ' + dollars(p.cents) + ' · ' + p.provider + ' · ' + p.city);
  box.append(node('p', p.disclosure_level === 'plan' ? 'Plan named in disclosure' : 'Inferred from the insurance product'),
    node('p', p.plans.join(', ')), node('p', [p.basis,p.billing_class,p.role,p.setting].filter(Boolean).join(' · ')),
    node('p', 'Place of service · ' + (p.service_codes || 'Unspecified')),
    node('p', 'Reported ' + p.snapshot + (p.expiration_date ? ' · Listed expiration ' + p.expiration_date : '') +
      (p.directory_date ? ' · Directory ' + p.directory_date : '')),
    node('p', 'Network ' + p.network + ' · Source SHA-256 ' + p.source_sha));
  return box;
}

function results(host, kind, data) {
  const prices = kind === 'prices';
  const input = node('input');
  input.type = 'search';
  input.placeholder = prices ? 'Procedure code, plan ID, practice or city' : 'Plan ID, insurer or name';
  const label = node('label', 'Filter these results ');
  label.append(input);
  const status = node('p');
  status.setAttribute('role','status');
  const list = node('div');
  const next = node('button', 'Show more');
  next.type = 'button';
  const rows = prices ? data.rows.map(row => Object.fromEntries(data.fields.map((key,i)=> [key,row[i]]))) : data.plans || data.records;
  const search = rows.map(p => [p.plan_id,p.carrier,p.name,p.kind,p.code,p.provider,p.city,p.plans?.join(' ')].filter(Boolean).join(' ').toLowerCase());
  let limit = 20;
  function draw() {
    const query = input.value.trim().toLowerCase();
    const hits = rows.filter((p,i)=> search[i].includes(query));
    const card = prices ? priceCard : kind === 'catalog' ? planCard : referenceCard;
    list.replaceChildren(...hits.slice(0,limit).map(card));
    status.textContent = 'Showing ' + Math.min(limit,hits.length) + ' of ' + hits.length;
    next.hidden = limit >= hits.length;
  }
  input.oninput = () => {limit = 20; draw();};
  next.onclick = () => {limit += 20; draw();};
  host.replaceChildren(node('p', prices ?
    'Historical amounts per billing unit. These may exclude other charges. Confirm current rates, participation and benefits with your insurer.' :
    'Confirm your address and plan variant with the marketplace before enrolling.'), label, status, list, next);
  draw();
}

export function attachAdditions(host,state,county,signal) {
  host.open = false;
  host.hidden = true;
  host.replaceChildren();
  if (!county || !/^[a-f0-9]{64}$/.test(revision)) return;
  const names = {catalog:'Additional 2027 plans', supplement:'Plan documents, premiums and benefits', prices:'Historical prices by service'};
  additions(state,county,signal).then(entries => {
    if (signal.aborted || !Object.keys(entries).length) return;
    host.hidden = false;
    host.style.overflowWrap = 'anywhere';
    host.append(node('summary', '2027 county updates'));
    for (const kind of Object.keys(names)) {
      const entry = entries[kind];
      if (!entry) continue;
      const panel = section(names[kind] + ' · ' + Math.ceil(entry.bytes/1024).toLocaleString() + ' KB');
      const body = node('div');
      panel.append(body);
      host.append(panel);
      panel.ontoggle = async () => {
        if (!panel.open || body.dataset.loading) return;
        body.dataset.loading = '1';
        body.textContent = 'Loading…';
        try {
          const data = await entry.load();
          if (!signal.aborted) results(body,kind,data);
        } catch {
          delete body.dataset.loading;
          body.textContent = 'This update could not be verified. Close and reopen to retry.';
        }
      };
    }
  }).catch(() => {
    if (signal.aborted) return;
    host.hidden = false;
    host.append(node('summary','County updates unavailable'),node('p','Earlier listings remain available. Reopen this county to retry.'));
  });
}
