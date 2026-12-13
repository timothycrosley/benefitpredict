import { offerPrice } from './fill-price.mjs';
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
  const service = drugService({ ...plan, hcsc: true }, matches);
  const rule = service && (preferred ? plan.preferred : plan.benefits)[service];
  return {
    service,
    rule,
    flags: matches[0][1],
    cost: rule ? estimateVisit(rule, amount, plan.ded[0], plan.max[0])?.owe : null,
  };
}

export function renderRetail(
  box,
  data,
  plans,
  variant,
  pharmacy,
  update,
  { el, link, field, number, money, catalog },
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
      const matches = searchRows(rows, input.value, isDrug);
      let offset = 0;
      function more() {
        for (const match of matches.slice(offset, offset + 8)) {
          const [label, key] = match;
          const button = el(
            'button',
            label +
              (isDrug
                ? ' · RxNorm ' + key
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
        ? offerPrice(pricing, price, [[row[0], row[1]]], catalog, draw, { el, link, field, number })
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
    const [label, code, index] = drug;
    const level = pharmacy.selectedOptions[0].textContent;
    results.append(
      el('strong', label + ' · RxNorm ' + code),
      el(
        'p',
        variant.value +
          ' · ' +
          level +
          ' pharmacy. First fill with no previous spending. This check does not add the medicine to annual costs. Specialty dispensing and drug-specific exceptions may apply.',
        'hint',
      ),
    );
    for (const plan of plans.filter((p) => p.variant === variant.value)) {
      const match = firstFill(
        plan,
        data.rules[index],
        pharmacy.value === 'preferred',
        price.validity.valid ? price.valueAsNumber : NaN,
      );
      const line = el('p');
      line.append(link(plan.name + ' ↗', plan.source));
      if (!match) line.append(' · Check formulary listing');
      else {
        for (const [i, title] of ['Preapproval required', 'Step therapy', 'Quantity limit'].entries()) {
          if (match.flags[i] === '1') line.append(el('span', title, 'flag'));
        }
        if (match.flags.includes('?')) line.append(' · Check restrictions');
        line.append(
          match.rule
            ? ' · ' + match.service + ' · ' + match.rule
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
