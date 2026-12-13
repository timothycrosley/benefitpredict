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
  catalog ??= await load('index');
  if (cache?.id !== fips) {
    const requests = [];
    if (catalog.counties.includes(fips))
      requests.push(load(fips).then((d) => [{ ...d, carrier: 'Ambetter' }]));
    if (catalog.kaiser?.includes(fips))
      requests.push(
        load('kaiser/' + fips).then((arr) => arr.map((d) => ({ ...d, carrier: 'Kaiser Permanente' }))),
      );
    cache = { id: fips, request: Promise.allSettled(requests).then((r) => r.flatMap((x) => x.value || [])) };
  }
  return cache.request;
}
function benchmark(data, code) {
  const related = data.related?.[code];
  return related?.[1] >= 3 ? related : data.prices[code];
}
function applies(data, p) {
  return data.plans ? data.plans.includes(p.id) : data.products.includes(p.id.slice(0, 10));
}

const aliases = {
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
function searchPrices(files, plan, use) {
  const lookup = document.getElementById('priceLookup');
  const input = document.getElementById('findPrice');
  const list = document.getElementById('priceChoices');
  const categories = new Set([...document.getElementById('service').options].map((opt) => opt.value));
  const normalize = (text) =>
    text
      .toLowerCase()
      .replace(/x[ -]?rays?/g, 'xray')
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();
  const choices = [];
  for (const [code, [service, label]] of Object.entries(catalog.codes)) {
    if (!categories.has(service) || plan.benefits[service] === 'Not covered') continue;
    const available = files.filter((file) => file.prices[code]);
    const match = available.find((file) => applies(file, plan));
    const file = match || available[0];
    if (!file) continue;
    const chosen = benchmark(file, code);
    const [amount, n] = chosen;
    const source = match ? file.carrier : file.carrier + ' · Different product';
    const terms = normalize(label + ' ' + service + ' ' + (aliases[code] || ''));
    const scope = chosen === file.related?.[code] ? 'Related specialties' : 'Broad fee schedules';
    choices.push({ code, service, label, amount, source, terms, scope, n });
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
      button.onclick = () => use(amount, source + ' · ' + label + ' · ' + scope, service);
      list.append(button);
    }
    if (!list.childElementCount)
      list.textContent =
        'No matching local price. Choose a category below and enter a quote from your insurer.';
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
    const files = await sources(fips);
    if (key !== token) return;
    const zip = document.getElementById('zip').value.trim();
    searchPrices(
      files.filter((d) => !d.zips || d.zips.includes(zip)),
      p,
      use,
    );
    const eligible = files.filter(
      (d) =>
        (!d.zips || d.zips.includes(zip)) &&
        Object.keys(d.prices).some((code) => catalog.codes[code][0] === service),
    );
    const data = eligible.find((d) => applies(d, p)) || eligible[0];
    if (!data) return;
    const matches = Object.entries(data.prices).filter(([code]) => catalog.codes[code][0] === service);
    const head = node('strong', 'Local price examples · ' + data.carrier + ' · ' + data.date);
    const same = applies(data, p);
    const note = node(
      'p',
      (same
        ? (data.plans ? 'This plan ID' : 'This product') + ' appears in the rate index. '
        : 'Different product. Use these prices only as a rough benchmark. ') +
        'County medians for a single billing code. Prices can differ by clinic and year. Confirm the allowed price and network. Additional charges may apply.',
    );
    box.replaceChildren(head, note);
    const choose = (price, code) => use(price, data.carrier + ' · ' + code);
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
      box.append(btn, range);
    }
    if (same) box.append(groupSearch(fips, matches, choose, quote, data.region));
    const a = node('a', data.carrier + ' rate source ↗');
    a.href = data.index || 'https://www.centene.com/price-transparency-files.html';
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    box.append(a);
    box.hidden = false;
  } catch {
    if (key === token) box.hidden = true;
  }
}
const examples = [
  [
    'Routine care',
    [
      ['99213', 2],
      ['80053', 1],
      ['80061', 1],
    ],
  ],
  ['Weekly therapy', [['90834', 44]]],
  [
    'Chest X-ray and office visit',
    [
      ['99213', 1],
      ['71046', 1],
    ],
  ],
  [
    'Foot injury and X-ray',
    [
      ['99213', 1],
      ['73630', 1],
    ],
  ],
  [
    'Iron follow-up',
    [
      ['99213', 1],
      ['85025', 1],
      ['82728', 1],
    ],
  ],
  [
    'Mental health intake and follow-ups',
    [
      ['90792', 1],
      ['90834', 6],
    ],
  ],
  ['Physical therapy evaluation', [['97161', 1]]],
  [
    'Back pain with MRI',
    [
      ['99213', 1],
      ['99204', 1],
      ['72148', 1],
      ['99214', 1],
    ],
  ],
  [
    'Diabetes follow-up',
    [
      ['99213', 4],
      ['83036', 2],
      ['80061', 1],
    ],
  ],
  [
    'Heart care follow-up',
    [
      ['99214', 3],
      ['80053', 1],
      ['80061', 1],
    ],
  ],
  [
    'Thyroid follow-up',
    [
      ['99213', 2],
      ['84443', 2],
    ],
  ],
];

export async function presets(fips, plans) {
  // A split-region rate requires a ZIP. It is offered in the estimator only.
  const files = (await sources(fips)).filter((d) => !d.zips);
  if (document.getElementById('county').value !== fips) return [];
  return examples.flatMap(([label, items]) => {
    const base = files.find((d) => items.every(([code]) => d.prices[code]?.[1] >= 3));
    if (!base) return [];
    return [
      [
        label,
        items.map(([code, qty]) => {
          const localRates = new Map();
          for (const plan of plans) {
            const match = files.find((d) => applies(d, plan) && d.prices[code]?.[1] >= 3);
            if (match) localRates.set(plan.id, { amount: benchmark(match, code)[0], carrier: match.carrier });
          }
          return {
            reference: base.carrier + ' · ' + code,
            qty,
            allowed: benchmark(base, code)[0],
            localRates,
            service: catalog.codes[code][0],
          };
        }),
      ],
    ];
  });
}

// Download each available county schedule together so a plan, code or search
// string is never part of the request. Keep only the most recent county.
let groupFile;
function groupSearch(fips, matches, use, quote, region) {
  const details = document.createElement('details');
  const title = node('summary', 'Compare billing group prices');
  const caution = node(
    'p',
    'Groups shown have a provider with a related specialty in the same city and ZIP. A fee schedule can include services the group does not provide. Confirm the service, office and network. Your estimated share uses the balances and visit count above.',
  );
  const serviceLabel = node('label', 'Compare the same service');
  const select = document.createElement('select');
  for (const [code] of matches) select.add(new Option(catalog.codes[code][1], code));
  serviceLabel.append(select);
  const label = node('label', 'Billing group, city or ZIP');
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
  details.append(title, caution, serviceLabel, label, status, results, more);
  let records,
    limit = 10;
  function filter() {
    if (!records || !details.open) return;
    const query = input.value.toLowerCase().trim();
    const code = select.value;
    const rows = [];
    for (const row of records.related?.[catalog.codes[code][0]] || []) {
      const [name, city, postal, idx] = records.rows[row];
      if (query && ![name, city, postal].some((v) => v.toLowerCase().includes(query))) continue;
      const price = records.schedules[idx][code];
      if (price) rows.push({ price, name, city, postal });
    }
    rows.sort((a, b) => a.price - b.price);
    status.textContent = rows.length
      ? 'Showing ' +
        Math.min(limit, rows.length) +
        ' of ' +
        rows.length +
        ' group locations, lowest allowed price first.'
      : 'No match for this service. Try a different name or location.';
    results.replaceChildren();
    more.hidden = rows.length <= limit;
    const estimates = new Map();
    for (const { price, name, city, postal } of rows.slice(0, limit)) {
      if (!estimates.has(price)) estimates.set(price, quote(price / 100));
      const owe = estimates.get(price);
      const button = node('button', name + ' · ' + city + ' ' + postal);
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
        use(price / 100, code + ' · ' + name + ' · ' + postal);
      };
      results.append(button);
    }
  }
  more.onclick = () => {
    limit += 15;
    filter();
  };
  input.oninput = select.onchange = () => {
    limit = 10;
    filter();
  };
  details.addEventListener('requote', filter);
  details.ontoggle = async () => {
    if (!details.open) return;
    if (records) return filter();
    status.textContent = 'Loading local billing groups…';
    try {
      if (groupFile?.id !== fips)
        groupFile = {
          id: fips,
          request: Promise.allSettled([
            catalog.counties.includes(fips) ? load('groups/' + fips) : null,
            catalog.kaiser?.includes(fips) ? load('kaiser/groups/' + fips) : null,
          ]),
        };
      const [ambetter, kaiser] = await groupFile.request;
      records = region ? kaiser.value?.[region] : ambetter.value;
      if (!records) throw new Error('Missing group prices');
      filter();
    } catch {
      if (groupFile?.id === fips) groupFile = null;
      status.textContent = 'Group prices unavailable. Use a quote from your insurer.';
    }
  };
  return details;
}
