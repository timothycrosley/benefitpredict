import { offerPrice, retailChoices, retailPrices } from './fill-price.mjs?v=ebc1c2bd29';
import { drugService, estimateVisit } from './compare.mjs';

const normalize = (s) =>
  s
    .toLowerCase()
    .replace(/(\d)([a-z])/g, '$1 $2')
    .replace(/[^a-z0-9.]+/g, ' ')
    .trim();

export function searchRows(rows, query, drug) {
  const tokens = normalize(query).split(' ');
  return rows.filter(([label]) => {
    const text = normalize(label);
    return tokens.every((word) =>
      drug && /^\d/.test(word) ? text.split(' ').includes(word) : text.includes(word),
    );
  });
}

export function firstFill(plan, rules, preferred, amount) {
  const matches = rules.filter(([, , ids]) => ids.includes(plan.id.split('-')[0]));
  if (matches.length !== 1) return null;
  // Clear Cost combines generic drugs into one tier. Both generic
  // schedule keys have the same price in every Clear Cost variant.
  const service =
    matches[0][0] === 'GENERIC' && plan.name.startsWith('Clear Cost')
      ? 'Preferred generic drugs'
      : drugService({ ...plan, hcsc: true }, matches);
  const rule = service && (preferred ? plan.preferred : plan.benefits)[service];
  return {
    service,
    rule,
    flags: matches[0][1],
    cost: rule ? estimateVisit(rule, amount, plan.ded[0], plan.max[0])?.owe : null,
  };
}

const flags = ['Preapproval required', 'Step therapy', 'Quantity limit'];
export function tierOptions(plan) {
  const clear = plan.name.includes('Clear Cost');
  const singleSpecialty = plan.column !== undefined && !clear;
  return Object.keys(plan.benefits)
    .filter(
      (service) =>
        service.endsWith(' drugs') &&
        !(clear && service === 'Non-preferred generic drugs') &&
        !(singleSpecialty && service === 'Non-preferred specialty drugs'),
    )
    .map((service, i) => {
      const name =
        clear && i === 0 ? 'Generic drugs' : singleSpecialty && i === 4 ? 'Specialty drugs' : service;
      return [service, (clear || singleSpecialty ? 'Tier ' + (i + 1) + ' · ' : '') + name];
    });
}

export function annualDrug(plan, rules, confirmed) {
  const match = firstFill(plan, rules, false, 0);
  const manual = confirmed.get(plan.id);
  const service =
    match?.service || (manual && tierOptions(plan).some(([key]) => key === manual) ? manual : null);
  return {
    service,
    manual: !!service && !match?.service,
    tier: tierOptions(plan).find(([key]) => key === service)?.[1],
    warnings: flags.filter((_, i) => match?.flags[i] === '1'),
    unknown: !match || match.flags.includes('?'),
  };
}

function listingRules(drug, data) {
  if (!drug.family) return data.rules[drug[2]];
  const members = drug.members;
  return drug.family.ids.every(id => members.some(row => row[1] === id)) &&
    members.every(row => row[2] === members[0][2]) ? data.rules[members[0][2]] : [];
}

function yearlyEntry(data, drug, plans, variant, update, { el, field, link }) {
  const [name, code] = drug;
  const confirmed = new Map();
  const rules = listingRules(drug, data);
  const resolve = (plan) => annualDrug(plan, rules, confirmed);
  const note = el('div');
  note.append(
    el('strong', drug.family ? name : name + ' · RxNorm ' + code),
    el(
      'p',
      'This row uses the price copied from the lookup. Edit it here if your price changes. Totals assume approval. Check restrictions and drug exceptions for each plan.',
      'hint',
    ),
  );
  if (data.pages?.[code] && (!drug.family || drug.family.ids.every(id => data.pages[id] === data.pages[code])))
    note.append(
      link(
        'Clear Cost tier · page ' + data.pages[code] + ' ↗',
        data.clearSource + '#page=' + data.pages[code],
      ),
    );
  const details = el('details');
  note.append(details);
  let current;
  function refresh() {
    if (current === variant.value) return;
    current = variant.value;
    const missing = plans.filter((p) => p.variant === current && !firstFill(p, rules, false, 0)?.service);
    details.hidden = !missing.length;
    details.replaceChildren(el('summary', 'Confirm missing drug tiers for other plans'));
    details.append(
      el(
        'p',
        'Use the exact 2027 product and strength. Leave a plan blank if coverage or the tier is uncertain. Its total will be unavailable.',
        'hint',
      ),
    );
    for (const plan of missing) {
      const label = (plan.column === undefined ? 'BCBS ' : '') + plan.name;
      const select = field(details, label, el('select'));
      select.append(
        new Option('Unverified', ''),
        ...tierOptions(plan).map(([key, label]) => new Option(label, key)),
      );
      select.value = confirmed.get(plan.id) || '';
      select.onchange = () => {
        confirmed.set(plan.id, select.value);
        update();
      };
      const url =
        plan.formulary ||
        (plan.name.includes('Clear Cost') ? data.clearSource : 'https://www.bcbsnm.com/rx27/6T');
      details.append(link('Check ' + label + ' drug list ↗', url));
    }
  }
  return { note, refresh, resolve, name, code };
}

export function renderRetail(
  box,
  data,
  plans,
  variant,
  pharmacy,
  update,
  { el, link, field, number, money, catalog, localPlans, addFill },
) {
  const selected = el('p', null, 'hint');
  selected.setAttribute('role', 'status');
  const results = el('div');
  let drug, survey;
  const pricing = el('div');
  function search(title, id, rows, choose, isDrug = false) {
    const input = field(box, title, el('input'));
    input.type = 'search';
    input.autocomplete = 'off';
    input.id = id;
    const status = el('p', null, 'hint');
    status.setAttribute('role', 'status');
    const choices = el('div', null, 'nmChoices');
    box.append(status, choices);
    input.oninput = () => {
      choices.replaceChildren();
      status.textContent = '';
      if (isDrug) choose(null);
      if (normalize(input.value).length < 2) return;
      let matches = searchRows(rows, input.value, isDrug);
      if (isDrug) matches = retailChoices(matches, rows, catalog);
      let offset = 0;
      function more() {
        for (const match of matches.slice(offset, offset + 8)) {
          const [label, key] = match;
          const button = el(
            'button',
            label +
              (isDrug
                ? match.family ? '' : ' · RxNorm ' + key
                : key === null
                  ? ' · Verify conflicting tiers'
                  : key
                    ? ' · Preferred'
                    : ' · Participating'),
            'secondary',
          );
          button.onclick = () => {
            input.value = label;
            choices.replaceChildren();
            status.textContent = '';
            choose(match);
            input.focus();
          };
          choices.append(button);
        }
        offset += 8;
        status.textContent = matches.length
          ? Math.min(offset, matches.length) + ' of ' + matches.length + ' matches'
          : 'No listing found. Confirm coverage directly with BCBS.';
        if (matches.length > offset) {
          const next = el('button', 'Show more', 'secondary');
          next.onclick = () => {
            next.remove();
            more();
            choices.children[offset - 8].focus();
          };
          choices.append(next);
        }
      }
      more();
    };
  }
  box.replaceChildren(
    el(
      'p',
      'Search 2027 BCBS New Mexico listings. Confirm the exact location, dose and coverage before filling. Searches stay in this browser.',
      'hint',
    ),
  );
  search('Pharmacy name, street, city or ZIP', 'nmStore', data.stores, ([label, preferred]) => {
    if (preferred === null) {
      selected.textContent =
        label +
        ' · BCBS lists both preferred and non-preferred tiers here. Confirm the tier before relying on a price. The pharmacy level above is unchanged.';
      return;
    }
    pharmacy.value = preferred ? 'preferred' : 'other';
    selected.textContent =
      label +
      ' · ' +
      (preferred ? 'Preferred' : 'Participating, non-preferred') +
      '. BCBS prices below now use this level.';
    update();
  });
  box.append(selected);
  pharmacy.addEventListener('change', () => {
    selected.textContent = '';
    box.querySelector('#nmStore').value = '';
  });
  search(
    'Drug name and strength',
    'nmDrug',
    data.drugs,
    (row) => {
      drug = row;
      price.value = '';
      pricing.replaceChildren();
      survey = row
        ? offerPrice(pricing, price, retailPrices(row), catalog, draw, { el, link, field, number })
        : null;
      draw();
    },
    true,
  );
  box.append(pricing);
  const price = number(box, 'Price before insurance per 30-day retail fill ($)', 1000000, 0.01, false);
  price.id = 'nmFill';
  price.oninput = () => {
    survey?.manual();
    draw();
  };
  box.append(
    results,
    link('BCBS drug file ↗', data.formulary),
    document.createTextNode(' · '),
    link('BCBS pharmacy file ↗', data.directory),
  );
  function draw() {
    results.replaceChildren();
    price.parentElement.hidden = !drug;
    if (!drug) return;
    const [label, code] = drug;
    const level = pharmacy.selectedOptions[0].textContent;
    results.append(
      el('strong', drug.family ? label : label + ' · RxNorm ' + code),
      el(
        'p',
        variant.value +
          ' · ' +
          level +
          ' pharmacy. First fill with no previous spending. Add a fill below to include it in yearly care. Specialty dispensing and drug-specific exceptions may apply.',
        'hint',
      ),
    );
    const add = el('button', 'Add to yearly care', 'secondary');
    add.id = 'nmAddFill';
    add.disabled = !price.validity.valid || !Number.isFinite(price.valueAsNumber);
    add.onclick = () =>
      addFill(yearlyEntry(data, drug, localPlans, variant, update, { el, field, link }), price.value);
    results.append(add);
    if (add.disabled) results.append(el('p', 'Enter the price per fill to add this medicine.', 'hint'));
    if (data.pages?.[code] && (!drug.family || drug.family.ids.every(id => data.pages[id] === data.pages[code])))
      results.append(
        ' ',
        link(
          'Clear Cost tier · page ' + data.pages[code] + ' ↗',
          data.clearSource + '#page=' + data.pages[code],
        ),
      );
    for (const plan of plans.filter((p) => p.variant === variant.value)) {
      const match = firstFill(
        plan,
        listingRules(drug, data),
        pharmacy.value === 'preferred',
        price.validity.valid ? price.valueAsNumber : NaN,
      );
      const line = el('p');
      line.append(link(plan.name + ' ↗', plan.source));
      if (!match) line.append(' · Check formulary listing');
      else {
        for (const [i, title] of flags.entries()) {
          if (match.flags[i] === '1') line.append(el('span', title, 'flag'));
        }
        if (match.flags.includes('?')) line.append(' · Check restrictions');
        line.append(
          match.rule
            ? ' · ' +
                (tierOptions(plan).find(([key]) => key === match.service)?.[1] || match.service) +
                ' · ' +
                match.rule
            : ' · Listed without a usable tier. Confirm the price.',
        );
        if (Number.isFinite(match.cost))
          line.append(el('strong', ' · First fill ' + money.format(match.cost)));
      }
      results.append(line);
    }
  }
  draw();
  return draw;
}
