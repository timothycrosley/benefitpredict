// One county request regardless of specialty, pharmacy or search terms.
const normalize = (s) =>
  s
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/['’]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();

export function indexLocations(data) {
  return data.rows.map(([key, name, site, npi, updated, accepting = 0]) => {
    const [kind, specialty] = data.categories[key];
    const [address, city, zip, phone] = data.sites[site];
    return {
      kind,
      specialty,
      name,
      address,
      city,
      zip,
      phone,
      npi,
      accepting,
      date: data.dates[updated],
      search: normalize([name, kind, specialty, address, city, zip, npi].join(' ')),
    };
  });
}

export function filterLocations(rows, kind, query, onlyAccepting = false) {
  const tokens = normalize(query).split(' ').filter(Boolean);
  return rows.filter(
    (row) =>
      (!kind || row.kind === kind) &&
      (!onlyAccepting || row.accepting === 1) &&
      tokens.every((t) => row.search.includes(t)),
  );
}

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function external(text, url) {
  const link = node('a', text + ' ↗');
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.href = url;
  return link;
}

function display(box, data, state, county) {
  const rows = indexLocations(data);
  const counts = new Map();
  for (const { kind } of rows) counts.set(kind, (counts.get(kind) || 0) + 1);
  const note = node(
    'p',
    'These locations appear for all 2027 Ambetter plan IDs in this comparison. Confirm the exact address, service, pharmacy type and new patient availability. A listing alone doesn’t establish dental, vision or other benefits.',
    'hint',
  );
  const tools = node('div', null, 'fields');
  const kind = node('select');
  kind.id = 'ambKind';
  kind.append(new Option('All listings', ''));
  for (const key of new Set(['Clinician', 'Practice group', 'Pharmacy', 'Hospital', ...counts.keys()])) {
    if (!counts.has(key)) continue;
    kind.append(new Option(key + ' (' + counts.get(key).toLocaleString('en-US') + ')', key));
  }
  const category = node('label', 'Location type');
  category.append(kind);
  const label = node('label', 'Name, specialty, city or ZIP');
  const search = node('input');
  search.id = 'ambSearch';
  search.type = 'search';
  search.autocomplete = 'off';
  search.placeholder = 'Search ' + county;
  label.append(search);
  tools.append(category, label);
  const availability = node('div');
  const check = node('label', null, 'check');
  const accepting = node('input');
  accepting.type = 'checkbox';
  accepting.id = 'ambAccepting';
  check.append(accepting, 'Only clinicians listed as accepting new patients');
  availability.append(check);
  const status = node('p', null, 'small');
  status.setAttribute('role', 'status');
  const list = node('ul', null, 'ambLocations');
  const more = node('button', 'Show more', 'secondary');
  const footer = node('p', null, 'hint');
  const dates = [...data.dates].sort();
  footer.append(
    'Directory updated ' +
      dates[0] +
      (dates.length > 1 ? ' to ' + dates.at(-1) : '') +
      '. Locations are grouped by ZIP. Searches stay on this device. ',
    external(
      'Check with Ambetter',
      state === 'IL'
        ? 'https://www.ambetterofillinois.com/find-a-provider.html'
        : 'https://ambetter.wellcareky.com/find-a-provider.html',
    ),
    ' · ',
    external(
      'Pharmacy resources',
      'https://www.ambetterhealth.com/en/' + state.toLowerCase() + '/resources/pharmacy-resources/',
    ),
  );
  box.replaceChildren(note, tools, availability, footer, status, list, more);
  let results;
  function append(focus) {
    const start = list.children.length;
    for (const item of results.slice(start, start + 10)) {
      const li = node('li');
      li.tabIndex = -1;
      li.append(
        node('strong', item.name),
        node('div', item.specialty || item.kind, 'small'),
        node('div', [item.address, item.city, item.zip].filter(Boolean).join(', ')),
      );
      if (item.kind === 'Clinician') {
        li.append(
          node(
            'div',
            item.accepting === 1
              ? 'Listed as accepting new patients'
              : item.accepting === -1
                ? 'Listed as not accepting new patients'
                : item.accepting === 2
                  ? 'Accepting at some locations · call this office'
                  : 'Call to check new patient availability',
            'small',
          ),
        );
      }
      if (item.phone) {
        const call = node('a', item.phone.replace(/(\d{3})(\d{3})(\d{4})/, '($1) $2-$3'));
        call.href = 'tel:+1' + item.phone;
        li.append(call, ' · ');
      }
      li.append(node('span', 'NPI ' + item.npi, 'hint'));
      list.append(li);
    }
    more.hidden = list.children.length === results.length;
    status.textContent = results.length
      ? 'Showing ' +
        list.children.length +
        ' of ' +
        results.length.toLocaleString('en-US') +
        ' Ambetter listings in ' +
        county +
        '.'
      : 'Network data not available for this state with these search terms. Participation is unknown.';
    if (focus) list.children[start]?.focus();
  }
  function refresh() {
    availability.hidden = kind.value !== 'Clinician';
    results = filterLocations(rows, kind.value, search.value, !availability.hidden && accepting.checked);
    list.replaceChildren();
    append(false);
  }
  search.oninput = kind.onchange = accepting.onchange = refresh;
  more.onclick = () => append(true);
  refresh();
}

export function mount(slot, fips, state, county) {
  const panel = node('details');
  panel.id = 'ambNetwork';
  const summary = node('summary', '2027 Ambetter · Find doctors, clinics and pharmacies');
  const box = node('div');
  panel.append(summary, box);
  slot.replaceChildren(panel, node('h3', '2026 plan directory'));
  let loaded = false;
  panel.ontoggle = async () => {
    if (!panel.open || loaded) return;
    loaded = true;
    box.textContent = 'Loading the 2027 Ambetter directory for ' + county + '…';
    try {
      const response = await fetch('./standards/ambetter-network/' + fips + '.json');
      if (!response.ok) throw new Error();
      display(box, await response.json(), state, county);
    } catch {
      loaded = false;
      box.textContent = 'Network data not available for this state. Close and reopen to retry.';
    }
  };
  return panel;
}
