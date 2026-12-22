import { distanceFilter, distanceLabel } from './distance.mjs?v=9678f6e1e2';
import { groupRows } from './group-prices.mjs';
import {
  applies,
  isFeeSchedule,
  rateSource,
  benchmark,
  buildExamples,
  buildServices,
  sampleLabel,
  scopesLabel,
  withSurgeryCenters,
} from './examples.mjs?v=294e257d72';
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
async function sources(fips, strict = false) {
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
    cache = { id: fips, request: Promise.allSettled(requests) };
  }
  const results = await cache.request;
  if (results.some(r => r.status === 'rejected')) {
    if (cache?.id === fips) cache = null;
    if (strict) throw new Error('Incomplete rate download');
  }
  const files = results.flatMap(r => r.value || []);
  return {
    files: files.filter((d) => d.prices && (!d.facilityOnly ||
      Object.keys(d.prices).every(code => code.startsWith('MS-DRG-') ? d.inpatientVerified : d.outpatientVerified))),
    sample: { ...files.find((d) => d.sample)?.sample, ...catalog.samples },
  };
}

function sampleRange([, , , low, high]) {
  return 'Middle half ' + money.format(low) + '–' + money.format(high);
}
function sampleNote() {
  return node(
    'p',
    'Illustrative prices from public insurer schedules across other areas. These are not local quotes or verified rates for your plan. Ask for the allowed price before booking.',
  );
}
const normalize = (text) =>
  text
    .toLowerCase()
    .replace(/x[ -]?rays?/g, 'xray')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
const billingCode = (code) => code?.replace(/-SG$/, '') ?? null;
const urgentNote = 'Urgent care visit only. The -UC label identifies the setting here. Use the five-digit code to check a bill. Tests, imaging, procedures and facility charges may be billed separately.';
const aliases = {
  'MS-DRG-788-HOSP': 'cesarean c-section birth delivery pregnancy',
  'MS-DRG-807-HOSP': 'birth delivery pregnancy',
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
  '99203-UC': 'walk in walk-in clinic immediate',
  '99213-UC': 'walk in walk-in clinic immediate',
};

// Match only services available for this plan and ZIP. Search runs against
// the loaded county schedules, with no request for the query or billing code.
function searchPrices(files, sample, plan, use, selectedLabel) {
  const lookup = document.getElementById('priceLookup');
  const input = document.getElementById('findPrice');
  const list = document.getElementById('priceChoices');
  const categories = new Set([...document.getElementById('service').options].map((opt) => opt.value));
  const choices = priceOptions(files, sample, plan, categories);
  lookup.hidden = !choices.length;
  const chips = document.getElementById('billCategories');
  const groups = new Map([
    ['Doctor visits', ['Primary care', 'Specialist', 'Urgent care']],
    ['Mental health', ['Outpatient mental health']],
    ['Lab tests', ['Lab tests']],
    ['Imaging', ['Imaging', 'X-rays']],
    ['PT, chiro & acupuncture', ['Rehabilitative PT and OT', 'Chiropractic care', 'Acupuncture']],
    ['Medical equipment', ['Medical equipment']],
    ['Hospital stays', ['Inpatient hospital stay', 'Delivery and inpatient maternity care']],
    ['Procedures', ['Outpatient surgery professional fee', 'Outpatient facility fee']],
  ]);
  const current = document.getElementById('service').value;
  const available = [...groups].filter(([, services]) => choices.some((c) => services.includes(c.service)));
  let selected = available.find(([, services]) => services.includes(current))?.[0];
  chips.replaceChildren();
  for (const [name] of available) {
    const chip = node('button', name);
    chip.className = 'chip';
    chip.onclick = () => {
      selected = selected === name ? null : name;
      input.oninput();
    };
    chips.append(chip);
  }
  input.oninput = () => {
    list.replaceChildren();
    list.scrollTop = 0;
    const query = normalize(input.value);
    chips.hidden = !!query;
    for (const chip of chips.children)
      chip.setAttribute('aria-pressed', String(chip.textContent === selected));
    if (!query && !selected) return;
    const words = query.split(' ');
    for (const { code, service, label, amount, source, terms, scope, n } of choices) {
      if (query ? !words.every((w) => terms.split(' ').some((t) => t.startsWith(w)))
                : !groups.get(selected).includes(service)) continue;
      const button = node('button', label);
      if (label === selectedLabel) button.setAttribute('aria-current', 'true');
      button.append(node('b', money.format(amount)),
        node('small', source + ' · ' + scope + (n < 10 ? ' · Limited data' : '')));
      button.onclick = () => use(amount, source + ' · ' + label + ' · ' + scope +
        (n < 10 ? ' · Limited data' : ''), service, billingCode(code), label, null, code);
      list.append(button);
    }
    if (!list.childElementCount)
      list.textContent = 'No matching price. Choose a category below and enter a quote from your insurer.';
  };
  input.oninput();
}

export async function display(fips, p, service, use, quote, selectedCode, selectedLabel, initialPrice) {
  const box = document.getElementById('rates');
  const token = (key = {});
  box.hidden = true;
  box.replaceChildren();
  if (!fips || !p || !service) return;
  try {
    const { files, sample } = await sources(fips);
    if (key !== token) return;
    const zip = document.getElementById('zip').value.trim();
    searchPrices(
      files.filter((d) => (!d.zips || d.zips.includes(zip)) && (!d.facilityOnly || applies(d, p))),
      sample,
      p,
      use,
      selectedLabel,
    );
    const eligible = files.filter(
      (d) =>
        (!d.zips || d.zips.includes(zip)) && (!d.facilityOnly || applies(d, p)) &&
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
        btn.onclick = () => use(row[0], sampleLabel(row) + ' · ' + label, null, billingCode(code), label, null, code);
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
        ? (data.stateExchange ? 'Matched by insurer and state exchange network. The file uses a claims payer ID in the plan ID field. ' : data.issuerNetwork ? 'Matched by insurer and network in the published rate files. ' : (data.plans ? 'This plan ID' : 'This product') + ' appears in the rate index. ')
        : data.benchmarkOnly
          ? data.schedule
            ? 'These Regence prices use an earlier Idaho catalog. Treat them as county benchmarks. '
            : 'These Sanford rates combine several networks. We couldn’t match them to a specific plan. '
          : 'Different product. Use these prices only as a rough benchmark. ') +
        (data.unspecifiedPlace ? 'The file includes outpatient care but omits the place of service. The professional price may vary by site and excludes facility fees. ' : '') +
        (data.inpatientVerified ? 'These are hospital charges for a specific inpatient diagnosis group (MS-DRG). CC and MCC indicate complications or other conditions, including major ones. Clinician fees and newborn care can be billed separately. ' :
          data.facilityOnly ? 'The facility charge excludes professional fees, anesthesia and pathology. An ambulatory surgery center can have different benefits from a hospital outpatient department. ' : '') +
        (data.derived
          ? 'Highmark assigns these amounts for accounting or reporting. Ask for the negotiated price before booking. '
          : '') +
        'County medians for a single billing code. Prices can differ by clinic and year. Confirm the allowed price and network. Additional charges may apply.',
    );
    if (service === 'Urgent care') note.append(' ' + urgentNote);
    box.replaceChildren(head, note);
    const choose = (price, code) => {
      const picker = box.querySelector('#groupPrices select');
      if (picker) {
        picker.value = code;
        picker.onchange();
      }
      const source = rateSource(data, code) + (same ? '' : ' · County benchmark');
      use(price, source + ' · ' + catalog.codes[code][1], null, code, catalog.codes[code][1], null, code);
    };
    const prices = addPrices(matches.length, 'local');
    for (const [code] of matches) {
      const chosen = benchmark(data, code);
      const [amount, n, q1, q3] = chosen;
      const scope = chosen === data.related?.[code] ? ' · Related specialties' : ' · Broad fee schedules';
      const btn = node('button', serviceLabelFor(data, code) + ' · Use ' + money.format(amount));
      btn.className = 'secondary';
      btn.onclick = () => choose(amount, code);
      const range = node(
        'p',
        n +
          (data.individualNpi ? (n === 1 ? ' provider listing' : ' provider listings') : (n === 1 ? ' billing group' : ' billing groups')) +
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
    if (initialPrice && same && !data.derived && !data.facilityOnly && !data.unspecifiedPlace &&
        matches.some(([code]) => code === '99213') && p.benefits[service] !== 'Not covered') {
      const [amount, count] = benchmark(data, '99213');
      if (count >= 10 && amount > 0) {
        const label = catalog.codes['99213'][1];
        initialPrice(amount, rateSource(data, '99213') + ' · County median · ' + label, '99213', label);
      }
    }
    if (same) {
      const groups = groupSearch(fips, matches, use, quote, data);
      if (matches.some(([code]) => code === selectedCode))
        groups.querySelector('select').value = selectedCode;
      box.append(groups);
    }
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
function groupPath(data, fips) {
  return data.schedule
      ? 'networks/groups/' + data.schedule + '/' + fips
      : (data.carrier === 'Moda Health' ? 'moda/' : data.region ? 'kaiser/' : '') + 'groups/' + fips;
}

function serviceLabelFor(data, code) {
  return catalog.codes[code][1] + (data.feeCodes?.includes(code) ? ' · Fee schedule' : '');
}

let groupFile;
function groupSearch(fips, matches, use, quote, data) {
  const details = document.createElement('details');
  const readOnly = !use;
  const prefix = readOnly ? 'reference' : 'group';
  const locations = data.inpatientVerified ? 'hospitals' : data.facilityOnly ? 'facilities' : data.individualNpi ? 'providers' : 'groups';
  details.id = prefix + 'Prices';
  const title = node(
    'summary',
    readOnly ? 'Local prices without cost-sharing estimates' :
    data.inpatientVerified ? 'Compare hospital prices and map' : data.facilityOnly ? 'Compare facility prices and map' : data.individualNpi ? 'Compare provider prices and map' : data.derived ? 'Compare derived estimates by billing group and map' : 'Compare billing group prices and map',
  );
  const caution = node(
    'p',
    (readOnly ? data.carrier + ' · ' + data.date + '. These services have local prices, but the plan details don’t establish coverage or your share. ' : '') +
    (data.organizationNpi ? 'Organization names come from the federal provider registry using the NPI linked to each price. ' : '') +
    (data.registryFallback ? 'Billing group names come from the insurer or, if missing, the organization’s registered NPI. ' : '') +
    (data.individualNpi ? 'Names with an NPI identify individual clinicians from the federal registry. Other names identify billing groups. ' : '') +
    (data.facilityOnly
      ? 'A hospital or surgery center may bill for several locations. The registry address may differ from where you receive care. Confirm the location and network with the facility.'
      : 'Listings have a related specialty in the same city and ZIP. A fee schedule can include services the provider does not offer. Confirm the service, office and network.') + (readOnly ? '' : ' Your estimated share uses the balances and visit count above.'),
  );
  const serviceLabel = node('label', 'Compare the same service');
  const select = document.createElement('select');
  for (const [code] of matches) select.add(new Option(serviceLabelFor(data, code), code));
  serviceLabel.append(select);
  const label = node('label', data.inpatientVerified ? 'Hospital, street, city or ZIP' : data.facilityOnly ? 'Facility, street, city or ZIP' : data.individualNpi ? 'Provider, NPI, city or ZIP' : 'Billing group, street, city or ZIP');
  const input = document.createElement('input');
  input.type = 'search';
  input.placeholder = 'Search or browse ' + locations;
  input.autocomplete = 'off';
  label.append(input);
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const results = document.createElement('div');
  results.className = 'groupPriceResults';
  const more = node('button', 'Show more ' + locations);
  more.hidden = true;
  const mapToggle = node('button', 'Show prices on map');
  mapToggle.className = 'secondary';
  mapToggle.id = readOnly ? 'showReferenceMap' : 'showPriceMap';
  const mapBox = node('section', '');
  mapBox.id = readOnly ? 'referenceGeography' : 'priceGeography';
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
        const [m, geography] = await Promise.all([import('./price-map.js?v=55309c9652'), load('maps/' + fips)]);
        draw = m.priceMap(mapBox, geography, reset, money, readOnly ? 'reference' : 'price', data.inpatientVerified, fips);
      } catch {
        mapBox.textContent = 'Map unavailable. Search by ZIP above or close and reopen the map to retry.';
      }
    }
    reset();
  };
  const distanceBox = node('section', '');
  const distance = distanceFilter(distanceBox, fips, prefix, reset);
  details.append(title, caution, serviceLabel, label, distanceBox, mapToggle, mapBox, status, results, more);
  if (readOnly) {
    const link = node('a', 'Rate source ↗');
    link.href = data.index || 'https://www.centene.com/price-transparency-files.html';
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    details.append(link);
  }
  const contactFilter = node('label', '');
  contactFilter.className = 'check';
  const contactOnly = document.createElement('input');
  contactOnly.type = 'checkbox';
  contactOnly.id = prefix + 'ContactOnly';
  contactFilter.append(contactOnly, ' Only ' + locations + ' with a registry phone number');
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
        (data.inpatientVerified ? ' hospital listings' : data.facilityOnly ? ' facility listings' : data.individualNpi ? ' provider listings' : ' group locations') + ', lowest allowed price first.'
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
        readOnly ? 'div' : 'button',
        name + ' · ' + city + ' ' + postal + (distances ? ' · ' + distanceLabel(distances.get(row)) : ''),
      );
      button.className = readOnly ? 'referencePrice' : 'secondary';
      button.append(
        document.createElement('br'),
        node(
          'strong',
          (readOnly ? 'Allowed price · ' : (owe == null ? 'Check cost sharing' : 'You could owe ' + money.format(owe) + ' total') + ' · Use ') +
            money.format(price / 100) +
            (data.inpatientVerified ? ' per admission' : ' per visit'),
        ),
      );
      if (!readOnly) button.onclick = () => {
        details.open = false;
        use(price / 100, rateSource(data, code) + ' · ' + code + ' · ' + name + ' · ' + postal, null, code, catalog.codes[code][1],
          { name, city, postal, code, schedule: scheduleKey(data) });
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
    status.textContent = 'Loading local ' + locations + '…';
    const path = groupPath(data, fips);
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

// The plan can publish an allowed amount even when its benefit rule is missing.
export async function referencePrices(fips, zip, plan, all) {
  const { files } = await sources(fips, true);
  for (const d of files) {
    if ((d.zips && !d.zips.includes(zip)) || !applies(d, plan)) continue;
    const matches = Object.entries(d.related || {}).filter(([code]) => {
      const benefit = plan.benefits[catalog.codes[code][0]];
      return benefit !== 'Not covered' && (all || !benefit);
    });
    if (matches.length) return groupSearch(fips, matches, null, () => null, d);
  }
  return null;
}

export async function offlinePrices(fips, zip, plan) {
  const { files, sample } = await sources(fips, true);
  const local = files.filter(d => (!d.zips || d.zips.includes(zip)) && (!d.facilityOnly || applies(d, plan)));
  const categories = new Set(Object.keys(plan.benefits));
  const prices = priceOptions(local, sample, plan, categories);
  // Where benefit terms are missing, only export actual group rows and
  // deliberately leave the member share unknown.
  for (const [code, [service, label]] of Object.entries(catalog.codes)) {
    if (categories.has(service)) continue;
    const match = local.find(d => d.related?.[code] && applies(d, plan));
    if (!match) continue;
    const [amount, n] = match.related[code];
    prices.push({code, service, label, amount, n, terms:aliases[code], source:rateSource(match, code),
      scope:'Related specialties · Allowed prices only'});
  }
  // Keep one label per billing group across all procedures. The export contains
  // only the selected product's rows, even for multi-region county files.
  const groups = [], contacts = {}, ids = new Map(), downloads = new Map(), services = [];
  for (const {code, label, amount, terms, source, scope, n, service} of prices) {
    const item = {name: label, price: amount, terms, service,
      source: source + ' · ' + scope + (n < 10 ? ' · Limited data' : '')};
    if (!categories.has(service)) item.priceOnly = true;
    services.push(item);
    if (!code) continue;
    const file = local.find(d => d.prices[code] && applies(d, plan));
    if (!file) continue;
    const path = groupPath(file, fips);
    if (!downloads.has(path)) downloads.set(path, await load(path));
    const raw = downloads.get(path);
    const records = file.region ? raw[file.region] : raw;
    if (!records?.rows) throw new Error('Missing billing groups');
    const rows = groupRows(records, code, catalog.codes);
    if (!rows.length) continue;
    if (file.individualNpi) item.individualNpi = true;
    item.groupSource = [file.carrier, code, file.date, file.issuerNetwork ? 'Issuer and network match' : file.plans ? 'Plan ID match' : 'Product match',
      file.inpatientVerified ? 'Inpatient hospital only · CC/MCC indicate complications or other conditions · Clinicians and newborn care may be billed separately' : file.unspecifiedPlace ? 'Professional rate · Place of service unspecified · Excludes facility fees' : file.facilityOnly ? 'Negotiated facility charge only · Excludes doctor, anesthesia and pathology' : file.derived ? 'Derived estimate for reporting' : isFeeSchedule(file, code) ? (file.organizationNpi ? 'Published fee schedule · Organization matched by NPI' : 'Published fee schedule') : file.individualNpi ? 'Published rate · Individual NPI or billing group' : 'Published billing group rate'].join(' · ');
    if (code.endsWith('-UC')) item.groupSource += ' · ' + urgentNote.slice(0, -1);
    item.sites = rows.map(({name, city, postal, price, street, phone}) => {
      const label = [name, city, postal].filter(Boolean).join(' · ');
      // Keep contact details tied to their exact source row. Identical labels
      // across schedules cannot supply each other’s phone number or address.
      const office = street && /^[2-9]\d{2}[2-9]\d{6}$/.test(phone) ? [street, phone] : null;
      const key = JSON.stringify([label, office]);
      if (!ids.has(key)) {
        ids.set(key, groups.length);
        if (office) contacts[groups.length] = office;
        groups.push(label);
      }
      return [ids.get(key), price / 100];
    });
  }
  for (const service of [...categories].sort()) {
    if (plan.benefits[service] !== 'Not covered')
      services.push({name:service, service, source:'Use an allowed price from your insurer.'});
  }
  return {services: services.filter(s => !s.priceOnly || s.sites), groups, ...(Object.keys(contacts).length ? {contacts} : {})};
}

function priceOptions(files, sample, plan, categories) {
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
    const source = rateSource(file, code) + (match || file.benchmarkOnly ? '' : ' · Different product');
    const scope = (file.derived ? 'Derived estimate · ' : '') + (chosen === file.related?.[code] ? 'Related specialties' : 'Broad fee schedules');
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
  return choices;
}

// A reference to a row is local to a county. Never build a request path from
// saved input, a provider's name, or the procedure code.
function scheduleKey(file) {
  return file.schedule || file.region || file.carrier;
}

// Resolve the original row again on restore. Only cross schedules with the
// same registered identifier or matching registry contact and site identity.
export async function visitRates(fips, plans, items) {
  const { files } = await sources(fips, true);
  const downloads = new Map();
  async function rows(file, code) {
    const path = groupPath(file, fips);
    if (!downloads.has(path)) downloads.set(path, groupFile?.path === path ? groupFile.request : load(path));
    const raw = await downloads.get(path);
    return groupRows(file.region ? raw[file.region] : raw, code, catalog.codes);
  }
  for (const item of items) {
    const { name, city, postal, schedule } = item.siteQuote || {};
    const code = item.siteQuote?.code || item.rateCode;
    if (!Object.hasOwn(catalog.codes, code) || catalog.codes[code][0] !== item.service)
      throw new Error('Invalid saved procedure');
    const candidates = files.filter(file => !file.benchmarkOnly &&
      (item.siteQuote ? file.related?.[code] : file.prices[code]?.[1] >= 3) &&
      plans.some(plan => applies(file, plan)));
    const origin = candidates.find(file => scheduleKey(file) === schedule);
    const sameSite = row => row.name === name && row.city === city && row.postal === postal;
    const originals = origin ? (await rows(origin, code)).filter(sameSite) : [];
    const original = originals.length === 1 ? originals[0] : null;
    const matches = [];
    const identified = / · NPI \d{10}$/.test(name);
    if (item.rateCode) {
      for (const file of candidates) {
        const selected = benchmark(file, code);
        const ids = plans.filter(plan => applies(file, plan)).map(plan => plan.id);
        const scope = selected === file.related?.[code] ? 'Related specialties' : 'Broad fee schedules';
        matches.push({ ids, zips: file.zips, amount: selected[0], carrier: rateSource(file, code) + ' · ' + scope });
      }
    } else if (original) {
      for (const file of candidates) {
        let row = original;
        if (file !== origin) {
          if (!identified && !(original.street && original.phone)) continue;
          const other = (await rows(file, code)).filter(sameSite);
          if (other.length !== 1) continue;
          row = other[0];
          if (!identified && (row.street !== original.street || row.phone !== original.phone)) continue;
        }
        const ids = plans.filter(plan => applies(file, plan)).map(plan => plan.id);
        matches.push({ ids, zips: file.zips, amount: row.price / 100, carrier: rateSource(file, code) });
      }
    }
    // Keep only the selected row, never the downloaded county directories.
    item.visitRates = (zip) => {
      const prices = new Map();
      for (const { ids, zips, amount, carrier } of matches) {
        if (zips && !zips.includes(zip)) continue;
        for (const id of ids) {
          if (prices.has(id)) prices.set(id, null);
          else prices.set(id, { amount, carrier });
        }
      }
      return new Map([...prices].filter(([, value]) => value));
    };
  }
}

// Find care shares the estimator's plan matching, procedure catalog and
// specialty-filtered billing groups. Never substitute a different product.
export async function clinicCatalog(fips, zip, plans) {
  const { files } = await sources(fips, true);
  const local = files.filter(d => !d.benchmarkOnly && (!d.zips || d.zips.includes(zip)));
  const menus = new Map();
  const requests = new Map();
  for (const plan of plans) {
    const choices = [];
    for (const file of local) {
      if (!applies(file, plan)) continue;
      for (const code of Object.keys(file.related || {})) {
        if (!file.prices[code] || !catalog.codes[code]) continue;
        const [service, label] = catalog.codes[code];
        if (plan.benefits[service] === 'Not covered') continue;
        const name = serviceLabelFor(file,code);
        const terms = normalize([code, name, service, aliases[billingCode(code)] || ''].join(' '));
        choices.push({code, service, label, name, file, terms, source:rateSource(file,code)});
      }
    }
    if (choices.length) menus.set(plan.id, choices.sort((a,b) =>
      Number(b.code === '99213') - Number(a.code === '99213') || a.name.localeCompare(b.name)));
  }
  async function rows({file, code}) {
    const path = groupPath(file, fips);
    if (!requests.has(path)) requests.set(path, load(path).catch(error => {requests.delete(path);throw error;}));
    const raw = await requests.get(path);
    const records = file.region ? raw[file.region] : raw;
    if (!records?.rows) throw Error('No group data');
    return groupRows(records, code, catalog.codes).map(row=>({...row,schedule:scheduleKey(file)}));
  }
  return {menus,rows,normalize,geography:()=>load('maps/'+fips)};
}
