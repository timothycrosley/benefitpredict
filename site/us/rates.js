import { distanceFilter, distanceLabel } from './distance.mjs';
import { groupRows } from './group-prices.mjs';
import {
  applies,
  benchmark,
  buildExamples,
  buildServices,
  sampleLabel,
  scopesLabel,
  withSurgeryCenters,
} from './examples.mjs';
let catalog, key, cache;
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const node = (tag, text) => {
  const n = document.createElement(tag);
  n.textContent = text;
  return n;
};

async function load(file) {
  const response = await fetch('./prices/' + file + '.json');
  if (!response.ok) throw new Error('Rate reference unavailable');
  return response.json();
}
async function sources(fips) {
  if (!catalog) {
    const index = await load('index');
    catalog = { ...index, ...withSurgeryCenters(index) };
  }
  if (cache?.id !== fips) {
    const requests = [load('benchmarks/' + fips.slice(0, 2)).then((sample) => [{ sample }])];
    if (catalog.counties.includes(fips))
      requests.push(load(fips).then((d) => [{ ...d, carrier: 'Ambetter' }]));
    if (catalog.sanford?.includes(fips))
      requests.push(
        load('sanford/' + fips).then((d) => [
          { ...d, carrier: 'Sanford county benchmark', benchmarkOnly: true, related: d.prices },
        ]),
      );
    if (catalog.kaiser?.includes(fips))
      requests.push(
        load('kaiser/' + fips).then((arr) => arr.map((d) => ({ ...d, carrier: 'Kaiser Permanente' }))),
      );
    if (catalog.networks?.includes(fips)) requests.push(load('networks/' + fips));
    if (catalog.moda?.includes(fips))
      requests.push(load('moda/' + fips).then((d) => [{ ...d, carrier: 'Moda Health' }]));
    cache = { id: fips, request: Promise.allSettled(requests).then((r) => r.flatMap((x) => x.value || [])) };
  }
  const files = await cache.request;
  return {
    files: files.filter((d) => d.prices),
    sample: { ...files.find((d) => d.sample)?.sample, ...catalog.samples },
  };
}

function sampleRange([, , , low, high]) {
  return 'Middle half ' + money.format(low) + '–' + money.format(high);
}
function sampleNote() {
  return node(
    'p',
    'Illustrative prices from Ambetter, Kaiser, Regence, BridgeSpan, Mountain Health CO-OP, Blue Cross Blue Shield of Wyoming and North Dakota, Moda and Sanford schedules across other areas. These are not local quotes or verified rates for your plan. Ask for the allowed price before booking.',
  );
}
const normalize = (text) =>
  text
    .toLowerCase()
    .replace(/x[ -]?rays?/g, 'xray')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
const billingCode = (code) => code?.replace(/-SG$/, '') ?? null;
const aliases = {
  43239: 'egd esophagus barrett gastroscopy digestive scope',
  43235: 'egd esophagus gastroscopy digestive scope',
  45380: 'colon lower gi digestive scope',
  45385: 'colon polyp gi digestive scope',
  95806: 'apnea snoring sleep test',
  95810: 'apnea polysomnography sleep test',
  93306: 'echo cardiology cardiac',
  93000: 'heart cardiology cardiac',
  93015: 'heart cardiology cardiac treadmill',
  77080: 'dexa osteoporosis',
  76700: 'sonogram gallbladder liver',
  76536: 'thyroid sonogram',
  80048: 'bmp kidney',
  80076: 'hepatic',
  85610: 'pt inr',
  86140: 'crp',
  85652: 'esr',
  84153: 'prostate',
  87804: 'flu',
  90832: 'therapist counseling',
  E0470: 'bipap sleep apnea',
  E0601: 'sleep apnea',
  85025: 'cbc blood count',
  80053: 'cmp blood chemistry',
  80061: 'cholesterol',
  84443: 'tsh',
  83036: 'diabetes hemoglobin',
  82728: 'iron',
  81001: 'urine',
  90791: 'therapy intake',
  90834: 'therapist counseling',
  90837: 'therapist counseling',
  97161: 'pt rehab',
  74177: 'abdominal stomach cat scan',
  70450: 'cat scan brain',
  72148: 'lumbar spine',
  99213: 'pcp doctor',
  99203: 'pcp doctor',
};

// Match only services available for this plan and ZIP. Search runs against
// the loaded county schedules, with no request for the query or billing code.
function searchPrices(files, sample, plan, use) {
  const lookup = document.getElementById('priceLookup');
  const input = document.getElementById('findPrice');
  const list = document.getElementById('priceChoices');
  const categories = new Set([...document.getElementById('service').options].map((opt) => opt.value));
  const choices = [];
  for (const [code, [service, label]] of Object.entries(catalog.codes)) {
    if (!categories.has(service) || plan.benefits[service] === 'Not covered') continue;
    const available = files.filter((file) => file.prices[code]);
    const match = available.find((file) => applies(file, plan));
    const file = match || available[0];
    const terms = normalize(label + ' ' + service + ' ' + (aliases[billingCode(code)] || ''));
    if (!file) {
      const row = sample[code];
      if (row)
        choices.push({
          code,
          service,
          label,
          amount: row[0],
          source: sampleLabel(row),
          terms,
          scope:
            (code.endsWith('-SG') ? 'Ambetter · nonlocal facility sample · ' : 'Nonlocal · ') +
            sampleRange(row),
          n: row[1],
        });
      continue;
    }
    const chosen = benchmark(file, code);
    const [amount, n] = chosen;
    const source = match || file.benchmarkOnly ? file.carrier : file.carrier + ' · Different product';
    const scope = chosen === file.related?.[code] ? 'Related specialties' : 'Broad fee schedules';
    choices.push({ code, service, label, amount, source, terms, scope, n });
  }
  const combined =
    categories.has('Outpatient surgery professional fee') &&
    buildExamples([plan], files, sample, catalog.codes, false, scopesLabel)[0]?.[1][0];
  if (combined && categories.has(combined.service)) {
    const match = combined.localRates.get(plan.id);
    choices.push({
      code: null,
      service: combined.service,
      label: scopesLabel,
      amount: match?.amount ?? combined.allowed,
      source: match?.carrier ?? (combined.nonlocal ? 'Nonlocal sample' : 'County benchmark'),
      scope: '45380 + 43239 · one visit, no discount · excludes facility, anesthesia and pathology',
      terms: normalize(scopesLabel + ' combined same day egd colon scope barrett 45380 43239'),
    });
  }
  lookup.hidden = !choices.length;
  input.oninput = () => {
    list.replaceChildren();
    const query = normalize(input.value);
    if (!query) return;
    const words = query.split(' ');
    for (const { code, service, label, amount, source, terms, scope, n } of choices) {
      if (!words.every((w) => terms.split(' ').some((t) => t.startsWith(w)))) continue;
      const button = node(
        'button',
        label +
          ' · ' +
          money.format(amount) +
          ' · ' +
          source +
          ' · ' +
          scope +
          (n < 10 ? ' · Limited data' : ''),
      );
      button.className = 'secondary';
      button.onclick = () => use(amount, source + ' · ' + label + ' · ' + scope, service, billingCode(code));
      list.append(button);
    }
    if (!list.childElementCount)
      list.textContent = 'No matching price. Choose a category below and enter a quote from your insurer.';
  };
  input.oninput();
}

export async function display(fips, p, service, use, quote) {
  const box = document.getElementById('rates');
  const token = (key = {});
  box.hidden = true;
  box.replaceChildren();
  if (!fips || !p) return;
  try {
    const { files, sample } = await sources(fips);
    if (key !== token) return;
    const zip = document.getElementById('zip').value.trim();
    searchPrices(
      files.filter((d) => !d.zips || d.zips.includes(zip)),
      sample,
      p,
      use,
    );
    const eligible = files.filter(
      (d) =>
        (!d.zips || d.zips.includes(zip)) &&
        Object.keys(d.prices).some((code) => catalog.codes[code][0] === service),
    );
    const data = eligible.find((d) => applies(d, p)) || eligible[0];
    const available = Object.entries(sample).filter(
      ([code]) =>
        catalog.codes[code]?.[0] === service &&
        !eligible.some((d) => d.prices[code]) &&
        p.benefits[service] !== 'Not covered',
    );
    // Keep the estimate close to the inputs even for categories with many codes.
    function addPrices(count, kind) {
      if (count <= 6) return box;
      const more = node('details', '');
      more.append(node('summary', 'Browse ' + count + ' ' + kind + ' prices'));
      box.append(more);
      return more;
    }
    function addSamples() {
      if (!available.length) return;
      box.append(node('strong', 'Nonlocal price examples'));
      if (service === 'Outpatient facility fee') {
        const info = node(
          'p',
          'Ambulatory surgery center fees only. These samples exclude hospital, doctor, anesthesia and pathology charges. Use a separate quote for combined procedures. ',
        );
        const source = node('a', 'Ambetter rate files ↗');
        source.href = 'https://www.centene.com/price-transparency-files.html';
        source.target = '_blank';
        source.rel = 'noopener noreferrer';
        info.append(source);
        box.append(info);
      } else box.append(sampleNote());
      const samples = addPrices(available.length, 'nonlocal');
      for (const [code, row] of available) {
        const label = catalog.codes[code][1];
        const btn = node('button', label + ' · Use ' + money.format(row[0]));
        btn.className = 'secondary';
        btn.onclick = () => use(row[0], sampleLabel(row) + ' · ' + label, null, billingCode(code));
        const states = catalog.surgeryCenters?.[billingCode(code)]?.states;
        const range = node(
          'p',
          sampleLabel(row) +
            ' · ' +
            sampleRange(row) +
            (code.endsWith('-SG') && states ? ' · ' + states.join(', ') : ''),
        );
        range.className = 'hint';
        samples.append(btn, range);
      }
      box.hidden = false;
    }
    if (!data) return addSamples();
    const matches = Object.entries(data.prices).filter(([code]) => catalog.codes[code][0] === service);
    const head = node('strong', 'Local price examples · ' + data.carrier + ' · ' + data.date);
    const same = applies(data, p);
    const note = node(
      'p',
      (same
        ? (data.plans ? 'This plan ID' : 'This product') + ' appears in the rate index. '
        : data.benchmarkOnly
          ? data.schedule
            ? 'These Regence prices use an earlier Idaho catalog. Treat them as county benchmarks. '
            : 'These Sanford rates combine several networks. We couldn’t match them to a specific plan. '
          : 'Different product. Use these prices only as a rough benchmark. ') +
        (data.derived
          ? 'Highmark assigns these amounts for accounting or reporting. Ask for the negotiated price before booking. '
          : '') +
        'County medians for a single billing code. Prices can differ by clinic and year. Confirm the allowed price and network. Additional charges may apply.',
    );
    box.replaceChildren(head, note);
    const choose = (price, code) => use(price, data.carrier + ' · ' + code, null, code);
    const prices = addPrices(matches.length, 'local');
    for (const [code] of matches) {
      const chosen = benchmark(data, code);
      const [amount, n, q1, q3] = chosen;
      const scope = chosen === data.related?.[code] ? ' · Related specialties' : ' · Broad fee schedules';
      const btn = node('button', catalog.codes[code][1] + ' · Use ' + money.format(amount));
      btn.className = 'secondary';
      btn.onclick = () => choose(amount, code);
      const range = node(
        'p',
        n +
          ' billing ' +
          (n === 1 ? 'group' : 'groups') +
          scope +
          (n < 10
            ? ' · Limited data'
            : q1 === q3
              ? ''
              : ' · Middle half ' + money.format(q1) + '–' + money.format(q3)),
      );
      range.className = 'hint';
      prices.append(btn, range);
    }
    if (same) box.append(groupSearch(fips, matches, use, quote, data));
    const a = node('a', data.carrier + ' rate source ↗');
    a.href = data.index || 'https://www.centene.com/price-transparency-files.html';
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    box.append(a);
    addSamples();
    box.hidden = false;
  } catch {
    if (key === token) box.hidden = true;
  }
}
export async function presets(fips, plans, year, restoring = false) {
  // Split-region rates require a ZIP. Historical comparisons use samples only.
  const { files: all, sample } = await sources(fips);
  const files = year === 2027 ? all.filter((d) => !d.zips) : [];
  const args = [plans, files, sample, catalog.codes, restoring];
  const examples = buildExamples(...args);
  const services = buildServices(...args);
  return restoring ? examples.concat(services) : { examples, services };
}

export function showChoices({ examples, services }, add) {
  const get = (id) => document.getElementById(id);
  const category = get('careCategory'),
    query = get('presetQuery'),
    qty = get('careQty');
  const categories = new Set(services.map(([, [item]]) => item.service));
  for (const name of [...categories].sort()) category.add(new Option(name, name));
  const choices = [];
  for (const group of [examples, services]) {
    const single = group === services;
    const list = get(single ? 'singleList' : 'presetsList');
    for (const [label, items] of group) {
      const item = items[0];
      const button = node('button', '+ ' + label);
      button.className = 'secondary';
      if (single) {
        button.append(
          node(
            'span',
            item.service +
              ' · ' +
              money.format(item.allowed) +
              (item.nonlocal ? ' nonlocal sample' : ' county benchmark'),
          ),
        );
      } else if (items.some((i) => i.nonlocal)) button.append(' · nonlocal');
      const terms = normalize(
        [
          label,
          ...items.map(
            (i) =>
              i.label + ' ' + i.service + ' ' + (aliases[billingCode(i.reference.split(' · ').at(-1))] || ''),
          ),
          /upper endoscopy/i.test(label) ? 'barrett egd digestive gi' : '',
          /CPAP/.test(label) ? 'sleep apnea' : '',
        ].join(' '),
      );
      button.onclick = () => {
        if (single && !qty.reportValidity()) return;
        add(
          items.map((i) => ({
            ...i,
            member: Number(get('careMember').value),
            qty: single ? qty.valueAsNumber : i.qty,
          })),
        );
        if (single) qty.value = '1';
      };
      list.append(button);
      choices.push({ single, button, terms, service: item.service });
    }
  }
  function filter() {
    const words = normalize(query.value).split(' ');
    let singles = 0,
      bundles = 0;
    for (const { single, button, terms, service } of choices) {
      button.hidden =
        (!!category.value &&
          (single ? !['single', service].includes(category.value) : category.value !== 'examples')) ||
        !words.every((word) => terms.includes(word));
      if (!button.hidden) single ? singles++ : bundles++;
    }
    get('exampleGroup').hidden = !bundles;
    get('serviceGroup').hidden = !singles;
    const box = get('careChoices');
    box.prepend(get(query.value.trim() ? 'serviceGroup' : 'exampleGroup'));
    box.scrollTop = 0;
    const count = singles + bundles;
    get('careStatus').textContent = !choices.length
      ? 'No prices available. Enter a quote instead.'
      : count
        ? count + (count === 1 ? ' match' : ' matches') + ' · Select to add to your year.'
        : 'No matches. Try another search or choose All care.';
  }
  query.oninput = category.onchange = filter;
  filter();
}

// Download each available county schedule together so a plan, code or search
// string is never part of the request. Keep only the most recent county.
let groupFile;
function groupSearch(fips, matches, use, quote, data) {
  const details = document.createElement('details');
  details.id = 'groupPrices';
  const title = node(
    'summary',
    data.derived ? 'Compare derived estimates by billing group and map' : 'Compare billing group prices and map',
  );
  const caution = node(
    'p',
    'Groups shown have a provider with a related specialty in the same city and ZIP. A fee schedule can include services the group does not provide. Confirm the service, office and network. Your estimated share uses the balances and visit count above.',
  );
  const serviceLabel = node('label', 'Compare the same service');
  const select = document.createElement('select');
  for (const [code] of matches) select.add(new Option(catalog.codes[code][1], code));
  serviceLabel.append(select);
  const label = node('label', 'Billing group, street, city or ZIP');
  const input = document.createElement('input');
  input.type = 'search';
  input.placeholder = 'Search or browse all groups';
  input.autocomplete = 'off';
  label.append(input);
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const results = document.createElement('div');
  const more = node('button', 'Show more groups');
  more.hidden = true;
  const mapToggle = node('button', 'Show prices on map');
  mapToggle.className = 'secondary';
  mapToggle.id = 'showPriceMap';
  const mapBox = node('section', '');
  mapBox.id = 'priceGeography';
  mapBox.hidden = true;
  mapToggle.setAttribute('aria-controls', mapBox.id);
  mapToggle.setAttribute('aria-expanded', 'false');
  let draw;
  mapToggle.onclick = async () => {
    mapBox.hidden = !mapBox.hidden;
    mapToggle.textContent = mapBox.hidden ? 'Show prices on map' : 'Hide map';
    mapToggle.setAttribute('aria-expanded', String(!mapBox.hidden));
    if (!mapBox.hidden && !draw) {
      mapBox.textContent = 'Loading county map…';
      try {
        const [m, geography] = await Promise.all([import('./price-map.js'), load('maps/' + fips)]);
        draw = m.priceMap(mapBox, geography, reset, money);
      } catch {
        mapBox.textContent = 'Map unavailable. Search by ZIP above or close and reopen the map to retry.';
      }
    }
    reset();
  };
  const distanceBox = node('section', '');
  const distance = distanceFilter(distanceBox, fips, 'group', reset);
  details.append(title, caution, serviceLabel, label, distanceBox, mapToggle, mapBox, status, results, more);
  const contactFilter = node('label', '');
  contactFilter.className = 'check';
  const contactOnly = document.createElement('input');
  contactOnly.type = 'checkbox';
  contactOnly.id = 'groupContactOnly';
  contactFilter.append(contactOnly, ' Only groups with a registry phone number');
  label.after(contactFilter);
  contactFilter.hidden = true;
  let records,
    limit = 10;
  function filter() {
    if (!records || !details.open) return;
    const query = input.value.toLowerCase().trim();
    const code = select.value;
    const candidates = groupRows(records, code, catalog.codes, query);
    contactFilter.hidden = !contactOnly.checked && !candidates.some((row) => row.phone);
    const { rows: matches, distances } = distance.apply(
      contactOnly.checked ? candidates.filter((row) => row.phone) : candidates,
      (row) => row.postal,
    );
    const estimates = new Map();
    const share = (price) => {
      if (!estimates.has(price)) estimates.set(price, quote(price));
      return estimates.get(price);
    };
    const rows = draw && !mapBox.hidden ? draw(matches, share) : matches;
    status.textContent = rows.length
      ? 'Showing ' +
        Math.min(limit, rows.length) +
        ' of ' +
        rows.length +
        ' group locations, lowest allowed price first.'
      : contactOnly.checked
        ? 'No registry contacts match. Clear the phone filter or change your search.'
        : distance.limited
          ? 'No matches within that distance. Try a wider radius.'
          : 'No match for this service. Try a different name or location.';
    results.replaceChildren();
    more.hidden = rows.length <= limit;
    for (const row of rows.slice(0, limit)) {
      const { price, name, city, postal } = row;
      const owe = share(price / 100);
      const button = node(
        'button',
        name + ' · ' + city + ' ' + postal + (distances ? ' · ' + distanceLabel(distances.get(row)) : ''),
      );
      button.className = 'secondary';
      button.append(
        document.createElement('br'),
        node(
          'strong',
          (owe == null ? 'Check cost sharing' : 'You’d owe ' + money.format(owe) + ' total') +
            ' · Use ' +
            money.format(price / 100) +
            ' per visit',
        ),
      );
      button.onclick = () => {
        details.open = false;
        use(price / 100, data.carrier + ' · ' + code + ' · ' + name + ' · ' + postal, null, code);
      };
      if (row.street && /^[2-9]\d{2}[2-9]\d{6}$/.test(row.phone)) {
        const item = node('div', '');
        item.className = 'groupOffice';
        const phone = node('a', row.phone.replace(/(\d{3})(\d{3})(\d{4})/, '($1) $2-$3'));
        phone.href = 'tel:+1' + row.phone;
        phone.setAttribute('aria-label', 'Call ' + name + ' at ' + phone.textContent);
        item.append(button, node('div', 'Registry address · ' + row.street), phone);
        results.append(item);
      } else results.append(button);
    }
  }
  more.onclick = () => {
    limit += 15;
    filter();
  };
  function reset() {
    limit = 10;
    filter();
  }
  contactOnly.onchange = input.oninput = select.onchange = reset;
  details.addEventListener('requote', filter);
  details.ontoggle = async () => {
    if (!details.open) return;
    if (records) return filter();
    status.textContent = 'Loading local billing groups…';
    const path = data.schedule
      ? 'networks/groups/' + data.schedule + '/' + fips
      : (data.carrier === 'Moda Health' ? 'moda/' : data.region ? 'kaiser/' : '') + 'groups/' + fips;
    try {
      if (groupFile?.path !== path) groupFile = { path, request: load(path) };
      const file = await groupFile.request;
      records = data.region ? file?.[data.region] : file;
      if (records?.contacts)
        caution.append(
          ' Registry contacts are for the organization. Call to confirm the office, service and price before booking.',
        );
      if (!records) throw new Error('Missing group prices');
      filter();
    } catch {
      if (groupFile?.path === path) groupFile = null;
      status.textContent = 'Group prices unavailable. Use a quote from your insurer.';
    }
  };
  return details;
}
