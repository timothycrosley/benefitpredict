// Fetch whole matched lists on demand. A query never changes the requested URLs.
const $ = (id) => document.getElementById(id);
let pin;
let version = 0,
  current,
  local,
  index,
  names,
  limit;
function node(tag, text, cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
async function read(key) {
  const r = await fetch('./rx/' + key + '.json');
  if (!r.ok) throw new Error('Unavailable');
  return r.json();
}
export function clear() {
  version++;
  document.querySelectorAll('.rxLinks').forEach((n) => n.remove());
  index = new Map();
  names = new Set();
  current = null;
  $('drug').value = '';
  $('drug').disabled = true;
  $('drugStatus').textContent = '';
  $('drugChoices').replaceChildren();
  $('drugPlans').replaceChildren();
}
const normalize = (s) =>
  s
    .toLowerCase()
    .replace(/(\d)([a-z])/g, '$1 $2')
    .replace(/[^a-z0-9.]+/g, ' ')
    .trim();
function show(name) {
  $('drugChoices').replaceChildren();
  $('drug').value = name;
  const list = $('drugPlans');
  const button = node('button', 'Show this medicine on plan cards');
  button.onclick = () => {
    const mapped = new Map();
    for (const { plan } of local) mapped.set(plan.id, index.get(plan.id)?.items.get(name));
    pin(name, mapped);
  };
  list.replaceChildren(node('h3', name), button);
  let matches = 0;
  const rows = local.map(({ plan }) => {
    const data = index.get(plan.id);
    const rules = data?.items.get(name);
    const row = node('article', '');
    row.append(node('strong', plan.name), node('p', plan.issuer + ' · ' + plan.id, 'small'));
    if (rules) {
      matches++;
      for (const [tier, flags] of rules) {
        const line = node('p', tier + ' ');
        for (const [i, label] of ['Preapproval required', 'Step therapy', 'Quantity limit'].entries()) {
          if (flags[i] === '1') line.append(node('span', label, 'flag'));
        }
        if (flags.includes('?')) line.append(node('span', 'Some rules unknown', 'flag'));
        if (flags === '000') line.append(node('span', 'No restrictions flagged', 'applied'));
        row.append(line);
      }
      if (rules.length > 1)
        row.append(node('p', 'The file contains multiple entries. Confirm the rules for your prescription.'));
    } else
      row.append(
        node(
          'p',
          data
            ? 'No exact match. Check other names or formulations.'
            : 'No matched drug file. Confirm with insurer.',
          'muted',
        ),
      );
    if (plan.links?.['Drug list']) {
      const a = node('a', 'Insurer drug list ↗');
      a.href = plan.links['Drug list'];
      row.append(a);
    }
    return { row, found: !!rules };
  });
  list.append(
    node(
      'p',
      matches +
        ' of ' +
        rows.length +
        ' local plans list this exact name. Preapproval means the insurer must agree before coverage. Confirm with your plan.',
    ),
  );
  const sources = new Set();
  for (const [id, data] of index) if (data.items.has(name)) for (const src of data.sources) sources.add(src);
  if (sources.size) {
    const evidence = node('details', '');
    evidence.append(node('summary', 'Formulary source files'));
    for (const url of sources) {
      const a = node('a', new URL(url).hostname + ' · large JSON file ↗');
      a.href = url;
      evidence.append(a);
    }
    list.append(evidence);
  }
  for (const { row } of rows.sort((a, b) => Number(b.found) - Number(a.found))) list.append(row);
}
function search() {
  $('drugPlans').replaceChildren();
  const q = normalize($('drug').value);
  const list = $('drugChoices');
  list.replaceChildren();
  if (q.length < 2) return;
  const words = q.split(' ');
  const matches = [...names]
    .filter((name) => {
      const n = normalize(name);
      return words.every((w) => (/^\d/.test(w) ? n.split(' ').includes(w) : n.includes(w)));
    })
    .sort();
  for (const name of matches.slice(0, limit)) {
    const btn = node('button', name, 'secondary');
    btn.onclick = () => show(name);
    list.append(btn);
  }
  if (!matches.length)
    list.textContent = 'No matching name in these files. Try another name or check the insurer’s drug list.';
  if (matches.length > limit) {
    const more = node('button', 'Show more matches');
    more.onclick = () => {
      limit += 20;
      search();
    };
    list.append(more);
  }
}
$('drug').oninput = () => {
  limit = 12;
  search();
};
export async function start(state, county, year, rows, add) {
  pin = add;
  const key = county + rows.map((r) => r.plan.id).join();
  local = rows;
  if (key === current) return;
  clear();
  current = key;
  const token = version;
  $('drugStatus').textContent = 'Checking drug lists for local plans…';
  const folder = state === 'OR' && year === 2027 ? '2027/' : '';
  let mapping;
  try {
    mapping = await read(folder + state);
  } catch {
    if (token === version) current = null;
    throw new Error('Drug file index unavailable');
  }
  if (version !== token) return;
  const hashes = [...new Set(rows.map((r) => mapping[r.plan.id]).filter(Boolean))];
  await Promise.allSettled(
    hashes.map(async (hash) => {
      const data = await read(folder + hash);
      if (token !== version || data.year !== year) return;
      const items = new Map();
      for (const [name, i] of data.rows) {
        names.add(name);
        if (!items.has(name)) items.set(name, []);
        items.get(name).push(data.rules[i]);
      }
      for (const { plan } of rows)
        if (mapping[plan.id] === hash) index.set(plan.id, { items, sources: data.sources });
    }),
  );
  if (token !== version) return;
  $('drugStatus').textContent = index.size
    ? year +
      ' drug lists matched for ' +
      index.size +
      ' of ' +
      rows.length +
      ' local plans. Search stays on this device.'
    : 'No matching drug files for these plans. Ask the insurer to check the medication and strength.';
  $('drug').disabled = !index.size;
  const links = node('details', '');
  links.append(node('summary', 'Insurer drug directories'));
  const seen = new Set();
  for (const { plan } of rows) {
    const url = plan.links?.['Drug list'];
    if (url && !seen.has(url)) {
      const a = node('a', plan.issuer + ' · ' + plan.name + ' ↗');
      a.href = url;
      links.append(a);
      seen.add(url);
    }
  }
  if (seen.size) $('drugStatus').after(links);
  links.className = 'rxLinks';
}
