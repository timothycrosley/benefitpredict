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
        results.push({
          product:[family.label, family.median, product[2]],
          strengths:family.ids.map(id => exact[id]),
        });
      }
      if (!family || family.separate) results.push({product});
      if (results.length >= 8) break;
    }
    return results.map(result => ({name:result.product[0], prescription:{...result,date}}));
  };
}

// Use the exact survey costs for the endpoints, even when search pools
// strengths. Round only after pricing the entire fill.
export function pillRange({product, strengths = [product]}) {
  const rows = strengths.map(entry => ({name:entry[0], price:Number(fillPrice(entry,30))}))
    .sort((a,b) => a.price - b.price);
  return {
    min:rows[0].price, median:Number(fillPrice(product,30)), max:rows.at(-1).price, rows,
    quantity:'30 ' + product[2] + 's',
  };
}

export function showVolume(panel, prescription) {
  const {product, date} = prescription;
  const [name, , unit] = product;
  const heading = document.createElement('strong');
  heading.textContent = name;
  const label = document.createElement('label');
  label.textContent = ({ML:'Total mL', GM:'Total grams'})[unit] + ' per fill ';
  const quantity = document.createElement('input');
  quantity.type = 'number';
  quantity.min = quantity.step = '0.001';
  quantity.max = '9999';
  const packageSize = name.match(/^(\d+(?:\.\d+)?) (ML|GM)\b/i);
  quantity.value = prescription.quantity ?? (packageSize?.[2].toUpperCase() === unit ? packageSize[1] : '');
  label.append(quantity);
  const price = document.createElement('b');
  const note = document.createElement('p');
  note.textContent = 'National estimate from the CMS pharmacy cost survey (' + date + ') plus an assumed $10 dispensing fee. Pharmacy prices may vary.';
  quantity.oninput = () => {
    prescription.quantity = quantity.value;
    const amount = quantity.validity.valid && fillPrice(product, quantity.valueAsNumber);
    price.textContent = amount ? '$' + amount + ' before insurance' :
      'Enter the total amount per fill';
  };
  quantity.oninput();
  panel.replaceChildren(heading, label, price, note);
  panel.hidden = false;
}
