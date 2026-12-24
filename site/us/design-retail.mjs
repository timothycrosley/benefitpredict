import { offerPrice, retailChoices, retailPrices } from './fill-price.mjs?v=ebc1c2bd29';
import { searchRows } from './nm-retail.mjs?v=94cb48c2ca';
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

// Both sources can name the same drug differently. Keep unmatched rows
// separate and join only on a specific, nonempty RxNorm product code.
export function combineIllinois(blue, ambetter) {
  const rows = blue.rows.map(([label, id, tiers]) => [label, id, { ...tiers }]);
  const byCode = new Map(rows.filter((r) => r[1]).map((r) => [r[1], r]));
  for (const entry of ambetter.rows) {
    const [name, id] = entry;
    const match = id && byCode.get(id);
    if (match) {
      match[2].IL = entry;
      match.push(name);
    } else rows.push([name, id, { IL: entry }]);
  }
  return { rows, urls: { ...blue.urls, ...ambetter.urls } };
}

export function coverage(plan, row) {
  if (plan.drugList === 'IL')
    return row[2].IL
      ? ambetterCoverage(row[2].IL)
      : {
          service: null,
          warnings: [],
          reason: 'No matching Ambetter product code. Check the exact drug and dose.',
        };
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

const ambetterTiers = {
  PREFERREDGENERIC: ['1a', 'Preferred generic drugs'],
  GENERIC: ['1b', 'Generic drugs'],
  PREFERREDBRAND: ['2', 'Preferred brand drugs'],
  'NON-PREFERREDGENERIC-NON-PREFERREDBRAND': ['3', 'Non-preferred brand or generic drugs'],
  SPECIALTYDRUGS: ['4', 'Specialty drugs'],
};
export function ambetterCoverage([, , tier, flags]) {
  const [number, service] = ambetterTiers[tier] || [];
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
  const aliases = data.urls.IL ? data.rows.filter((r) => r[3]).map((r) => [r[3], r]) : [];
  let lastLists;
  const listKey = () =>
    Array.from(new Set(visible().map((p) => p.drugList)))
      .sort()
      .join(',');
  search.oninput = () => {
    lastLists = listKey();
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
    let matches = searchRows(data.rows, query, true);
    if (data.urls.IL || data.ambetterUnavailable) {
      const included = new Set(matches);
      for (const [, row] of searchRows(aliases, query, true)) if (!included.has(row)) matches.push(row);
      const keys = new Set(visible().map((p) => p.drugList));
      for (let i = matches.length - 1; i >= 0; i--)
        if (!Object.keys(matches[i][2]).some((k) => keys.has(k))) matches.splice(i, 1);
    }
    matches = retailChoices(matches, data.rows, catalog);
    let start = 0;
    function more() {
      for (const row of matches.slice(start, start + 8)) {
        const button = el('button', row[0], 'secondary');
        button.onclick = () => {
          drug = row;
          search.value = row[0];
          status.textContent = '';
          list.replaceChildren();
          survey = offerPrice(pricing, price, retailPrices(row), catalog, draw, { el, field, number, link });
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
    const exact = (plan, row) =>
      data.ambetterUnavailable && plan.drugList === 'IL'
        ? { service: null, warnings: [], reason: 'Ambetter drug listings could not load.' }
        : ky
          ? ambetterCoverage(row)
          : coverage(plan, row);
    const resolve = plan => {
      if (!row.family) return exact(plan, row);
      const entries = row.members.map(member => exact(plan, member));
      const first = entries[0];
      if (!row.family.ids.every(id => row.members.some(member => member[1] === id)) ||
          !entries.every(entry => entry.service === first.service && entry.tier === first.tier)) {
        return { service: null, warnings: [], reason: 'Check coverage for your strength.' };
      }
      return { ...first, page: entries.every(e => e.page === first.page) ? first.page : undefined,
        note: entries.every(e => e.note === first.note) ? first.note : 'Restrictions vary by strength.',
        warnings: [...new Set(entries.flatMap(e => e.warnings))] };
    };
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
      if (!data.urls[key]) continue;
      const group = plans.filter((p) => p.drugList === key);
      const info = resolve(group[0]);
      const heading = el('p');
      heading.append(
        link(
          ky || key === 'IL'
            ? 'Ambetter ' + (ky ? 'Kentucky' : 'Illinois') + ' drug file (JSON) ↗'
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
  return () => {
    if (!drug && search.value && lastLists !== listKey()) search.oninput();
    else draw();
  };
}
