import { staticData } from './static-data.mjs?v=723789dc03';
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

// Branch-only pilot. Keep the RxNorm identity intact for coverage and saved
// prescriptions. Only pool single-ingredient pills, retaining release and brand.
export function poolStrengths(catalog) {
  const products = { ...catalog.products };
  const groups = new Map();
  for (const [id, [name, cost, unit]] of Object.entries(products)) {
    if (!['tablet', 'capsule'].includes(unit) || name.includes('/') || !(cost > 0)) continue;
    const key = name.replace(/ \d+(?:\.\d+)? (MG|MCG|MEQ|UNT) /, ' * $1 ');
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
    for (const id of ids) {
      const [name, , unit] = products[id];
      products[id] = [name, median, unit, ids.length];
    }
  }
  return { ...catalog, products };
}

// Washington has its own fill quantities and prices. Only compare matching
// survey records so a source change cannot masquerade as a strength change.
export function applyWashingtonPrices(drugs, identity, source) {
  const catalog = poolStrengths(source);
  for (const drug of drugs) {
    const record = identity?.drugs?.[drug.id];
    const product = catalog.products[record?.rxcui];
    if (!product?.[3] || record.unit !== 'EA' || record.surveyDate !== catalog.date) continue;
    const original = source.products[record.rxcui];
    if (Number(fillPrice(original, record.quantity)) !== drug.price) continue;
    const price = fillPrice(product, record.quantity);
    if (!price) continue;
    drug.price = Number(price);
    drug.strengthCount = product[3];
  }
}

export async function washingtonPilot(drugs, identity) {
  if (!identity) return;
  // Resolve against this module because county pages have different base URLs.
  const response = await fetch(new URL('./rx/products.json', import.meta.url), {
    credentials: 'omit', referrerPolicy: 'no-referrer',
  });
  if (response.ok) applyWashingtonPrices(drugs, identity, await response.json());
}

export function fillPrice(product, units) {
  if (!product || !Number.isFinite(units) || units <= 0 || units > 9999) return '';
  if (!['ML', 'GM'].includes(product[2]) && !Number.isInteger(units)) return '';
  return (units * product[1] + 10).toFixed(2);
}

// An insurer product code is already specific to a strength. For a grouped
// formulary entry require an explicit choice, even if only one has a price.
export function offerPrice(box, price, choices, catalog, update, { el, field, number, link }) {
  const products = catalog?.products;
  if (!choices?.some(([, id]) => products?.[id])) return null;
  const detail = el('div');
  let select;
  if (choices.length > 1) {
    select = field(box, 'Strength for this fill', el('select'));
    select.append(new Option('Choose your strength', ''));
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
    const product = products[id];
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
          product[3] ? `Pilot estimate across ${product[3]} strengths before insurance using the ` : 'Estimated price before insurance using the ',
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
