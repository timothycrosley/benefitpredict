import { staticData, staticURL } from './static-data.mjs?v=d024747df9';
// The same catalog request for every medicine. Never send the search or
// quantity, and allow a manual quote even if the catalog can't load.
let request;
export function priceCatalog() {
  return (request ??= staticData('rx/products.json')
    .then((response) => {
      if (!response.ok) throw new Error();
      return response.json();
    })
    .then(poolStrengths)
    .catch(() => {
      request = null;
      return null;
    }));
}

// Keep the RxNorm identity intact for coverage and saved
// prescriptions. Only pool single-ingredient pills, retaining release and brand.
export const strengthGapPercent = 10;
const localDose = / \d+(?:\.\d+)? (mg|mcg|meq|unt)\b/i;
const dose = / \d+(?:\.\d+)? (MG|MCG|MEQ|UNT) /;
export function poolStrengths(catalog) {
  const families = new Map();
  const products = { ...catalog.products };
  const groups = new Map();
  for (const [id, [name, cost, unit]] of Object.entries(products)) {
    if (!['tablet', 'capsule'].includes(unit) || name.includes('/') || !(cost > 0)) continue;
    const key = name.replace(dose, ' * $1 ');
    if (key === name) continue;
    const group = unit + ' ' + key;
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(id);
  }
  for (const ids of groups.values()) {
    if (ids.length < 2) continue;
    const costs = ids.map(id => products[id][1]).sort((a, b) => a - b);
    const mid = Math.floor(costs.length / 2);
    const median = costs.length % 2 ? costs[mid] : (costs[mid - 1] + costs[mid]) / 2;
    // Compare displayed fill prices in cents, including the exact boundary.
    const quotes = ids.map(id => Math.round(Number(fillPrice(products[id], 30)) * 100));
    const gap = Math.max(...quotes) - Math.min(...quotes);
    const separate = gap >= 1000 || gap * 100 >= Math.min(...quotes) * strengthGapPercent;
    const label = products[ids[0]][0].replace(dose, ' ') + ' · All strengths';
    const family = { label, ids, separate, median };
    for (const id of ids) {
      families.set(id, family);
      if (separate) continue;
      const [name, , unit] = products[id];
      products[id] = [name, median, unit, ids.length];
    }
  }
  return { ...catalog, products, families, exact: catalog.products };
}

// A change in quantity limits does not change the covered tier. More
// substantive conflicts (including missing coverage) need an exact selection.
function sharedRule(rules) {
  if (rules.every(rule => rule === rules[0])) return rules[0];
  if (!rules.every(rule => /^[1-4]q?(?:\|[^|]*)?$/.test(rule) && rule[0] === rules[0][0])) return '?';
  return rules[0][0] + 'q';
}

// Build the same stable local IDs even when the national catalog cannot load.
// Washington's curated entries include the supply schedule in the name.
export function applyWashingtonPrices(drugs, identity, source) {
  const catalog = source && poolStrengths(source);
  const groups = new Map();
  for (const drug of drugs) {
    if (!drug.name || !Number.isFinite(drug.price)) continue;
    const name = drug.name.replace(localDose, '');
    if (name === drug.name || drug.name.includes('/')) continue;
    const key = JSON.stringify([name, drug.kind, drug.per]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(drug);
  }
  const additions = [];
  for (const members of groups.values()) {
    if (members.length < 2) continue;
    const first = members[0];
    const records = members.map(d => identity?.drugs?.[d.id]);
    const family = catalog?.families.get(records[0]?.rxcui);
    const matched = family && records.every((record, i) =>
      record?.unit === 'EA' && record.quantity === records[0].quantity &&
      record.surveyDate === catalog.date && catalog.families.get(record.rxcui) === family &&
      Number(fillPrice(source.products[record.rxcui], record.quantity)) === members[i].price);
    // Refuse to combine known incompatible quantities, formulations or units.
    if (records.some(r => r && (r.unit !== 'EA' || r.quantity !== records.find(Boolean).quantity))) continue;
    if (catalog && records.every(r => r?.rxcui && catalog.products[r.rxcui]) &&
        (!family || records.some(r => catalog.families.get(r.rxcui) !== family))) continue;
    const costs = members.map(d => d.price).sort((a, b) => a - b);
    const middle = Math.floor(costs.length / 2);
    const fallback = costs.length % 2 ? costs[middle] : (costs[middle - 1] + costs[middle]) / 2;
    const combined = {
      id: first.id + '_all', group: 'rx', kind: first.kind, benefit: first.benefit,
      per: first.per, tier: first.tier, combined: true, memberIds: members.map(d => d.id),
      price: matched ? Number(fillPrice([family.label, family.median, catalog.products[records[0].rxcui][2]], records[0].quantity))
        : Math.round(fallback * 100) / 100,
      strengthCount: matched ? family.ids.length : members.length,
      name: first.name.replace(localDose, '') + ' · All strengths',
      words: members.map(d => d.name + ' ' + (d.words || '')).join(' '), on: {},
    };
    let separate = !matched || family.separate || members.some(d => d.cash || d.cash_url);
    for (const key of new Set(members.flatMap(d => Object.keys(d.on || {})))) {
      const rules = members.map(d => d.on?.[key]);
      combined.on[key] = sharedRule(rules);
      if (rules.some(rule => rule !== rules[0])) separate = true;
    }
    if (!separate) for (const member of members) member.groupedUnder = combined.id;
    additions.push(combined);
  }
  drugs.unshift(...additions);
}

export function washingtonCatalogURL(release) {
  return new URL(staticURL('rx/products.json', release), import.meta.url).href;
}

export async function washingtonPrices(drugs, identity) {
  let source;
  try {
    const response = await fetch(washingtonCatalogURL(), {
      credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error',
    });
    if (response.ok) source = await response.json();
  } catch {
    // The local fill prices still support existing saved combined IDs.
  }
  applyWashingtonPrices(drugs, identity, source?.products ? source : null);
}

export function fillPrice(product, units) {
  if (!product || !Number.isFinite(units) || units <= 0 || units > 9999) return '';
  if (!['ML', 'GM'].includes(product[2]) && !Number.isInteger(units)) return '';
  return (units * product[1] + 10).toFixed(2);
}

// Search exact source labels first, then collapse the matches. Always use
// the full set of rows for coverage, even when the query included a dose.
export function retailChoices(matches, rows, catalog) {
  if (!catalog?.families) return matches;
  const result = [];
  const groups = new Map();
  for (const row of matches) {
    const family = catalog.families.get(row[1]);
    if (family && !groups.has(family)) {
      const all = [family.label, family.ids[0]];
      all.family = family;
      all.members = [];
      groups.set(family, all);
      result.push(all);
    }
    result.push(row);
  }
  for (const row of rows) groups.get(catalog.families.get(row[1]))?.members.push(row);
  const separate = new Set();
  for (const [family, { members }] of groups) {
    if (family.separate || !family.ids.every(id => members.some(row => row[1] === id)) ||
        members.some(row => JSON.stringify(row.slice(2)) !== JSON.stringify(members[0].slice(2)))) {
      separate.add(family);
    }
  }
  return result.filter(row => row.family || !catalog.families.has(row[1]) ||
    separate.has(catalog.families.get(row[1])));
}

export function retailPrices(row) {
  return row.family ? row.family.ids.map(id => [row[0], id]) : [[row[0], row[1]]];
}

// A grouped insurer listing already shares coverage across the listed doses.
export function offerPrice(box, price, choices, catalog, update, { el, field, number, link }) {
  const products = catalog?.products;
  if (!choices?.some(([, id]) => products?.[id])) return null;
  const detail = el('div');
  let select;
  const family = catalog.families?.get(choices[0][1]);
  const shared = family && choices.every(([, id]) => catalog.families.get(id) === family) &&
    family.ids.every(id => choices.some(([, choice]) => choice === id));
  if (choices.length > 1 && (!shared || (family.separate && choices[0][0] !== family.label))) {
    select = field(box, 'Strength for this fill', el('select'));
    select.append(new Option(shared ? 'All strengths' : 'Choose your strength', ''));
    choices.forEach(([dose, id], i) =>
      select.append(new Option(dose + (products[id] ? '' : ' · Enter a quote'), String(i))),
    );
    select.onchange = refresh;
  }
  box.append(detail);
  function refresh() {
    detail.replaceChildren();
    detail.manual = null;
    price.value = '';
    const id = choices[select ? select.selectedIndex - 1 : 0]?.[1];
    const product = shared && choices.length > 1 && (!select || !select.selectedIndex)
      ? [family.label, family.median, products[choices[0][1]][2], family.ids.length]
      : catalog.exact?.[id] || products[id];
    if (!product) {
      update();
      return;
    }
    const [name, , measure] = product;
    const volume = ['ML', 'GM'].includes(measure);
    const labels = {
      tablet: 'Tablets',
      capsule: 'Capsules',
      ML: 'Total milliliters (mL)',
      GM: 'Total grams (g)',
    };
    detail.append(el('p', name, 'small'));
    const units = number(detail, labels[measure] + ' per fill', 9999, volume ? 0.001 : 1, false);
    units.min = String(units.step);
    units.className = 'fillUnits';
    units.value = volume ? '' : '30';
    const note = el('p', null, 'hint');
    detail.append(note);
    function explain() {
      note.replaceChildren();
      if (!units.value && price.value) {
        note.textContent = 'Using your price per fill. Enter a quantity to restore the estimate.';
      } else if (!price.value) {
        note.textContent = volume
          ? 'Enter the total amount dispensed across all containers, or enter your own price.'
          : 'Enter a whole number of tablets or capsules, or enter your own price.';
      } else {
        note.append(
          product[3] ? `Estimated price across ${product[3]} strengths before insurance using the ` : 'Estimated price before insurance using the ',
          link('CMS pharmacy cost survey ↗', 'https://www.medicaid.gov/medicaid/nadac'),
          ' (' +
            catalog.date +
            ') plus an assumed $10 fee per fill. Check the quantity or replace the price with your pharmacy quote.',
        );
      }
    }
    units.oninput = () => {
      price.value = units.validity.valid ? fillPrice(product, units.valueAsNumber) : '';
      explain();
      update();
    };
    units.oninput();
    // The price field can be reused when the selected drug changes.
    detail.manual = () => {
      units.value = '';
      explain();
    };
  }
  refresh();
  return { manual: () => detail.manual?.(), focus: select || detail.querySelector('input') };
}
