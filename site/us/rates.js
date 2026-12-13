let catalog, county, data, key;

async function load(file) {
  const response = await fetch('./prices/' + file + '.json');
  if (!response.ok) throw new Error('Rate reference unavailable');
  return response.json();
}
export async function display(fips, p, service, use) {
  const box = document.getElementById('rates');
  const token = (key = {});
  box.hidden = true;
  if (!fips || !p) return;
  try {
    catalog ??= await load('index');
    if (!catalog.counties.includes(fips) || key !== token) return;
    if (county !== fips) {
      const snapshot = await load(fips);
      if (key !== token) return;
      data = snapshot;
      county = fips;
    }
    const matches = Object.entries(data.prices).filter(([code]) => catalog.codes[code][0] === service);
    if (!matches.length) return;
    const head = document.createElement('strong');
    head.textContent = 'Local price examples · Ambetter · ' + data.date;
    const note = document.createElement('p');
    const same = data.products.includes(p.id.slice(0, 10));
    note.textContent =
      (same ? 'This product appears in the rate file. ' : 'These prices come from a different product. ') +
      'County medians for a single billing code. The prices can differ by clinic and year. Confirm the allowed price and network. Additional charges may apply.';
    box.replaceChildren(head, note);
    for (const [code, [amount, n, q1, q3]] of matches) {
      const btn = document.createElement('button');
      btn.className = 'secondary';
      btn.textContent = catalog.codes[code][1] + ' · Use $' + amount.toFixed(2);
      btn.onclick = () => use(amount, code);
      const range = document.createElement('p');
      range.className = 'hint';
      range.textContent =
        n +
        ' billing ' +
        (n === 1 ? 'group' : 'groups') +
        (n < 10
          ? ' · Limited data'
          : q1 === q3
            ? ''
            : ' · Middle half $' + q1.toFixed(2) + '–$' + q3.toFixed(2));
      box.append(btn, range);
    }
    if (same) box.append(groupSearch(fips, matches, use));
    const a = document.createElement('a');
    a.href = 'https://www.centene.com/price-transparency-files.html';
    a.textContent = 'Centene rate files ↗';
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
export async function presets(fips) {
  catalog ??= await load('index');
  if (!catalog.counties.includes(fips)) return [];
  const file = await load(fips);
  if (document.getElementById('county').value !== fips) return [];
  data = file;
  county = fips;
  return examples
    .filter(([, items]) => items.every(([code]) => file.prices[code]?.[1] >= 3))
    .map(([label, items]) => [
      label,
      items.map(([code, qty]) => ({
        reference: code,
        qty,
        allowed: file.prices[code][0],
        service: catalog.codes[code][0],
      })),
    ]);
}

// The county file is fetched once per location. A name or billing code never
// appears in a request, and a rate alone never creates a network match.
let groupFile;
function groupSearch(fips, matches, use) {
  const details = document.createElement('details');
  const title = document.createElement('summary');
  title.textContent = 'Find a billing group’s price';
  const caution = document.createElement('p');
  caution.textContent =
    'Search for the billing name on your insurance statement. These are group fee schedules. A listed rate does not confirm the group offers this service, accepts your plan or practices at a particular address.';
  const label = document.createElement('label');
  label.textContent = 'Billing group';
  const input = document.createElement('input');
  input.type = 'search';
  input.placeholder = 'Enter at least two characters';
  input.autocomplete = 'off';
  label.append(input);
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const results = document.createElement('div');
  details.append(title, caution, label, status, results);
  let records;
  function filter() {
    const query = input.value.toLowerCase().trim();
    results.replaceChildren();
    if (!records) return;
    status.textContent = '';
    if (query.length < 2) return;
    const rows = [];
    for (const [name, city, postal, idx] of records.rows) {
      if (!name.toLowerCase().includes(query)) continue;
      for (const [code] of matches) {
        const price = records.schedules[idx][code];
        if (price) rows.push({ price, code, name, city, postal });
      }
    }
    rows.sort((a, b) => a.price - b.price);
    status.textContent = rows.length
      ? 'Showing ' + Math.min(20, rows.length) + ' of ' + rows.length + ' matching rates, lowest first.'
      : 'No match for this service. Try another billing name or use a quote.';
    for (const { price, code, name, city, postal } of rows.slice(0, 20)) {
      const button = document.createElement('button');
      button.className = 'secondary';
      button.textContent =
        name +
        ' · ' +
        city +
        ' ' +
        postal +
        ' · ' +
        catalog.codes[code][1] +
        ' · Use $' +
        (price / 100).toFixed(2);
      button.onclick = () => use(price / 100, code + ' · ' + name + ' · ' + postal);
      results.append(button);
    }
  }
  input.oninput = filter;
  details.ontoggle = async () => {
    if (!details.open || records) return;
    status.textContent = 'Loading local billing groups…';
    try {
      if (groupFile?.id !== fips) groupFile = { id: fips, request: load('groups/' + fips) };
      records = await groupFile.request;
      filter();
    } catch {
      if (groupFile?.id === fips) groupFile = null;
      status.textContent = 'Group prices unavailable. Use a quote from your insurer.';
    }
  };
  return details;
}
