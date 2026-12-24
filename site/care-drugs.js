import { fillPrice, poolStrengths, washingtonCatalogURL } from './us/fill-price.mjs?v=1cdfdaae39';

const words = text => text.toLowerCase().match(/[a-z]+|\d+(?:\.\d+)?/g) || [];

export async function loadDrugs() {
  const response = await fetch(washingtonCatalogURL(), {
    credentials:'omit', referrerPolicy:'no-referrer', redirect:'error',
  });
  if (!response.ok) throw Error('Drug prices unavailable');
  const {exact, families, date} = poolStrengths(await response.json());
  const rows = Object.entries(exact).map(([id, product]) => ({
    product, family:families.get(id), tokens:words(product[0]),
  }));
  return query => {
    const terms = words(query);
    if (!terms.some(term => /^[a-z]{3}/.test(term))) return [];
    const matches = rows.filter(({tokens}) => terms.every(term =>
      /^\d/.test(term) ? tokens.includes(term) : tokens.some(word => word.startsWith(term))));
    // Prefer generic name matches, then brand or other ingredient matches.
    const rank = row => Number(!row.tokens[0].startsWith(terms[0])) * 2 + Number(row.product[0].includes('['));
    matches.sort((a,b) => rank(a) - rank(b));
    const seen = new Set(), results = [];
    for (const {product, family} of matches) {
      if (family && !seen.has(family)) {
        seen.add(family);
        results.push([family.label, family.median, product[2], family.ids.length]);
      }
      if (!family || family.separate) results.push(product);
      if (results.length >= 8) break;
    }
    return results.map(product => ({name:product[0], prescription:{product,date}}));
  };
}

export function showDrug(panel, prescription) {
  const {product, date} = prescription;
  const [name, , unit, count] = product;
  const volume = unit === 'ML' || unit === 'GM';
  const heading = document.createElement('strong');
  heading.textContent = name;
  const label = document.createElement('label');
  label.textContent = ({tablet:'Tablets', capsule:'Capsules', ML:'Total mL', GM:'Total grams'})[unit] + ' per fill ';
  const quantity = document.createElement('input');
  quantity.type = 'number';
  quantity.min = quantity.step = volume ? '0.001' : '1';
  quantity.max = '9999';
  quantity.value = prescription.quantity ?? (volume ? '' : '30');
  label.append(quantity);
  const price = document.createElement('b');
  const note = document.createElement('p');
  note.textContent = (count ? 'Median across ' + count + ' strengths. ' : '') +
    'National estimate from the CMS pharmacy cost survey (' + date + ') plus an assumed $10 dispensing fee. Pharmacy prices may vary.';
  quantity.oninput = () => {
    prescription.quantity = quantity.value;
    const amount = quantity.validity.valid && fillPrice(product, quantity.valueAsNumber);
    price.textContent = amount ? '$' + amount + ' before insurance' :
      volume ? 'Enter the total amount per fill' : 'Enter 1 to 9,999 whole pills';
  };
  quantity.oninput();
  panel.replaceChildren(heading, label, price, note);
  panel.hidden = false;
}
