import { offerPrice } from './fill-price.mjs';
import { searchRows } from './nm-retail.mjs';
import { estimateVisit } from './compare.mjs';

const brands = ['Preferred brand drugs', 'Non-preferred brand drugs'];
const tiers = {
  4: ['Generic drugs', ...brands, 'Specialty drugs'],
  6: [
    'Preferred generic drugs',
    'Non-preferred generic drugs',
    ...brands,
    'Preferred specialty drugs',
    'Non-preferred specialty drugs',
  ],
};
const flags = {
  PA: 'Preapproval required',
  ST: 'Step therapy',
  QL: 'Quantity limit',
  LD: 'Limited distribution',
  SP: 'Specialty pharmacy',
  IC: 'Illinois cost protections may apply',
  CW: 'Check cost waiver',
  AC: 'Check preventive coverage',
  OC: 'Oral cancer drug limit',
};

export function coverage(plan, row) {
  const match = row[2][plan.drugList];
  const [number, note = '', page] = match || [];
  const service = tiers[plan.drugList?.at(-2)]?.[number - 1];
  const warnings = Object.entries(flags)
    .filter(([key]) => new RegExp('\\b' + key + '\\b').test(note))
    .map(([, title]) => title);
  const exception = /\b(IC|CW|AC|OC)\b/.test(note);
  const reason = !match
    ? 'No matching entry in this list'
    : !service
      ? 'Conflicting entries'
      : exception
        ? 'Confirm special pricing with the insurer'
        : '';
  return {
    service: reason ? null : service,
    tier: service ? 'Tier ' + number + ' · ' + service : '',
    warnings,
    page,
    note,
    reason,
  };
}

const kentuckyTiers = {
  PREFERREDGENERIC: ['1a', 'Preferred generic drugs'],
  GENERIC: ['1b', 'Generic drugs'],
  PREFERREDBRAND: ['2', 'Preferred brand drugs'],
  'NON-PREFERREDGENERIC-NON-PREFERREDBRAND': ['3', 'Non-preferred brand or generic drugs'],
  SPECIALTYDRUGS: ['4', 'Specialty drugs'],
};
export function kentuckyCoverage([, , tier, flags]) {
  const [number, service] = kentuckyTiers[tier] || [];
  const warnings = ['Preapproval required', 'Step therapy', 'Quantity limit'].filter(
    (_, i) => flags[i] === '1',
  );
  if (flags.includes('?')) warnings.push('Check restrictions');
  const reason =
    tier === 'ZEROCOSTSHAREPREVENTIVEDRUGS'
      ? 'Check eligibility for preventive coverage before pricing this fill.'
      : !service
        ? 'Confirm this drug tier'
        : '';
  return { service, tier: service ? 'Tier ' + number + ' · ' + service : '', warnings, reason };
}
export function renderRetail(
  state,
  box,
  data,
  visible,
  pharmacy,
  { el, field, number, link, catalog, money, addFill },
) {
  const ky = state === 'KY';
  const prefix = state.toLowerCase();
  const search = field(box, 'Medicine and strength', el('input'));
  search.type = 'search';
  search.autocomplete = 'off';
  search.id = prefix + 'Drug';
  search.placeholder = 'Try pantoprazole 20 mg';
  const status = el('p', null, 'hint');
  status.setAttribute('role', 'status');
  const list = el('div', null, 'nmChoices'),
    pricing = el('div'),
    results = el('div');
  box.append(status, list, pricing);
  const price = number(box, 'Price before insurance per 30-day fill ($)', 1000000, 0.01, false);
  price.id = prefix + 'Fill';
  box.append(results);
  let drug, survey;
  price.oninput = () => {
    survey?.manual();
    draw();
  };
  search.oninput = () => {
    drug = survey = null;
    price.value = '';
    pricing.replaceChildren();
    list.replaceChildren();
    draw();
    const query = search.value.trim();
    if (query.length < 2) {
      status.textContent = '';
      return;
    }
    const matches = searchRows(data.rows, query, true);
    let start = 0;
    function more() {
      for (const row of matches.slice(start, start + 8)) {
        const button = el('button', row[0], 'secondary');
        button.onclick = () => {
          drug = row;
          search.value = row[0];
          status.textContent = '';
          list.replaceChildren();
          survey = offerPrice(pricing, price, [[row[0], row[1]]], catalog, draw, { el, field, number, link });
          draw();
          search.focus();
        };
        list.append(button);
      }
      start += 8;
      status.textContent = matches.length
        ? Math.min(start, matches.length) + ' of ' + matches.length + ' listings'
        : 'No match. Try the generic name or check the insurer’s list.';
      if (start < matches.length) {
        const next = el('button', 'Show more', 'secondary');
        next.onclick = () => {
          next.remove();
          more();
          list.children[start - 8].focus();
        };
        list.append(next);
      }
    }
    more();
  };
  function draw() {
    price.parentElement.hidden = !drug;
    results.replaceChildren();
    if (!drug) return;
    const row = drug;
    const resolve = (plan) => (ky ? kentuckyCoverage(row) : coverage(plan, row));
    const plans = visible();
    const add = el('button', 'Add to yearly care', 'secondary');
    add.id = prefix + 'AddFill';
    const valid = price.validity.valid && Number.isFinite(price.valueAsNumber);
    const supported = plans.some((p) => resolve(p).service);
    add.disabled = !valid || !supported;
    add.onclick = () => {
      const note = el(
        'p',
        row[0] + ' · Assumes any required approvals. Edit the price here if your quote changes.',
        'hint',
      );
      addFill({ name: row[0], note, resolve, refresh() {} }, price.value);
    };
    results.append(
      add,
      el(
        'p',
        !supported
          ? 'No selected plan has a standard price for this listing.'
          : !valid
            ? 'Enter a price to estimate a fill.'
            : 'First fill with no previous spending. Confirm your exact product, dose and pharmacy.',
        'hint',
      ),
    );
    for (const key of new Set(plans.map((p) => p.drugList))) {
      const group = plans.filter((p) => p.drugList === key);
      const info = resolve(group[0]);
      const heading = el('p');
      heading.append(
        link(
          ky
            ? 'Ambetter Kentucky drug file (JSON) ↗'
            : (key.includes('h-') ? 'HMO and POS' : 'PPO') +
                ' · ' +
                key.at(-2) +
                ' tiers' +
                (info.page ? ' · PDF page ' + info.page : '') +
                ' ↗',
          data.urls[key] + (info.page ? '#page=' + info.page : ''),
        ),
      );
      for (const warning of info.warnings) heading.append(el('span', warning, 'flag'));
      if (info.tier) heading.append(' · ' + info.tier);
      if (info.note) heading.append(' · ' + info.note);
      if (info.reason) heading.append(' · ' + info.reason);
      results.append(heading);
      for (const plan of group) {
        const rule =
          (pharmacy.value === 'preferred' && plan.preferred?.[info.service]) || plan.benefits[info.service];
        const cost =
          valid && rule ? estimateVisit(rule, price.valueAsNumber, plan.ded[0], plan.max[0])?.owe : null;
        const line = el('p', plan.name + (rule ? ' · ' + rule : ''), 'small');
        if (Number.isFinite(cost)) line.append(el('strong', ' · First fill ' + money.format(cost)));
        results.append(line);
      }
    }
  }
  draw();
  return draw;
}
