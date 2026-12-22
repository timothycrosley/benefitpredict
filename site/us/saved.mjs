// One explicit local snapshot. Never persist plan documents, coverage decisions,
// eligibility results, provider matches or calculated totals.
export const storageKey = 'benefitpredict.us.comparison.v1';
const fields = [
  'publicSize',
  'publicIncome',
  'pregnant',
  'babies',
  'age',
  'dcSilver',
  'zip',
  'ages',
  'size',
  'income',
  'aid',
  'tier',
  'dependents',
  'scenario',
  'rewards',
  'video',
  'company',
  'metal',
  'type',
  'hsa',
  'cat',
  'includes',
  'travel',
  'drugFilter',
  'sort',
];
const localIds = {
  DC: /^DC27-CF(0[1-9]|1[0-3])$/,
  ID: /^ID27-[0-9a-f]{12}$/,
  VT: /^VT27-(0[1-9]|1[0-9]|2[0-6])$/,
  NJ: /^NJ27-\d{5,6}$/,
  RI: /^RI27-(0[1-9]|1[0-8])$/,
};
function validId(id, state, year) {
  if (typeof id !== 'string') return false;
  if (year === 2027 && Object.hasOwn(localIds, state)) {
    if (localIds[state].test(id)) return true;
    if (state === 'VT' || state === 'RI') return false;
  }
  return /^\d{5}[A-Z]{2}\d{7}$/.test(id) && id.slice(5, 7) === state;
}
const place = (state, county, year) =>
  /^[A-Z]{2}$/.test(state) && /^\d{5}$/.test(county) && [2026, 2027].includes(year);

// Construct from an allowlist, never by editing the current URL.
export function shortlist(state, county, year, picks) {
  const ids = [...new Set(picks)];
  if (
    !place(state, county, year) ||
    !ids.length ||
    ids.length > 100 ||
    !ids.every((id) => validId(id, state, year))
  )
    return null;
  return '#' + [state, county, year, ids.join(',')].join('/');
}

export function parseShortlist(hash) {
  const [state, county, year, ids] = hash.slice(1).split('/');
  if (!ids || hash.length > 1600) return null;
  const picks = ids.split(',');
  return shortlist(state, county, Number(year), picks) === hash
    ? { state, county, year: Number(year), picks }
    : null;
}

export function snapshot({ state, county, year, selected, onlySelected, customSize, rewardModel, members, basket, medicines, providers }, get) {
  const inputs = {};
  for (const key of fields) {
    if (key === 'dcSilver' && (!['DC', 'CO'].includes(state) || year !== 2027)) continue;
    if (key === 'babies' && !get('pregnant').checked) continue;
    const field = get(key);
    if (
      ['income', 'size'].includes(key) &&
      (!get('aid').checked || get('household').hidden || get('aid').closest('label').hidden)
    )
      continue;
    // Leave automatic size unset so it continues to follow the ages on reopen.
    if (key === 'size' && customSize === false) continue;
    if (key === 'ages' && !members && ['NY', 'VT'].includes(state)) continue;
    inputs[key] = field.type === 'checkbox' ? field.checked : field.value;
  }
  return {
    state,
    county,
    year,
    inputs,
    ...(members ? { members } : {}),
    ...(rewardModel?.customRewards ? { rewardModel } : {}),
    selected: [...selected],
    onlySelected,
    medicines: [...medicines.keys()],
    providers: [...providers],
    basket: basket.map(
      ({
        service,
        qty,
        member,
        allowed,
        reference,
        example,
        rules,
        localRates,
        siteQuote,
        rateCode,
        benchmark,
        units,
        pricingUnit,
        rxCode,
        ncTiers,
      }) => ({
        service,
        qty,
        member,
        allowed,
        reference,
        example,
        medicine: !!rules,
        siteQuote,
        rateCode,
        preset: !!localRates && !siteQuote && !rateCode,
        benchmark,
        units,
        pricingUnit,
        rxCode,
        ncTiers,
      }),
    ),
  };
}

function validFill(item) {
  const { units, pricingUnit, rxCode } = item;
  if (!item.medicine || !Number.isFinite(units) || units <= 0 || units > 9999) return false;
  if (pricingUnit == null && rxCode == null) return Number.isInteger(units);
  if (typeof rxCode !== 'string' || !/^\d+$/.test(rxCode)) return false;
  return ['ML', 'GM'].includes(pricingUnit)
    ? Number(units.toFixed(3)) === units
    : ['tablet', 'capsule'].includes(pricingUnit) && Number.isInteger(units);
}

export function decode(raw) {
  const s = JSON.parse(raw);
  const label = (v) => typeof v === 'string' && v.length > 0 && v.length <= 2048;
  const list = (a) => Array.isArray(a) && a.length <= 1000;
  if (
    !s ||
    !place(s.state, s.county, s.year) ||
    !s.inputs ||
    (s.rewardModel != null && (s.rewardModel.customRewards !== true ||
      !s.rewardModel.caps || typeof s.rewardModel.caps !== 'object' || Array.isArray(s.rewardModel.caps) ||
      !Object.entries(s.rewardModel.caps).every(([key, value]) =>
        /^[A-Za-z0-9-]{1,7}$/.test(key) && Number.isFinite(value) && value >= 0))) ||
    !list(s.selected) ||
    !s.selected.every((id) => validId(id, s.state, s.year)) ||
    !list(s.medicines) ||
    !s.medicines.every(label) ||
    !list(s.providers) ||
    !s.providers.every(
      (pair) =>
        Array.isArray(pair) &&
        label(pair[0]) &&
        (typeof pair[1] === 'boolean' ||
          pair[1] === 'group' ||
          pair[1] === 'facility' ||
          pair[1] === 'preferred'),
    ) ||
    !list(s.basket) ||
    !s.basket.every(
      (item) =>
        item &&
        label(item.service) &&
        Number.isInteger(item.qty) &&
        item.qty > 0 &&
        item.qty <= 365 &&
        (item.member == null || (Number.isInteger(item.member) && item.member >= 0)) &&
        Number.isFinite(item.allowed) &&
        item.allowed >= 0 &&
        (!item.medicine || s.medicines.includes(item.service)) &&
        (!item.benchmark || validFill(item)) &&
        (item.ncTiers === undefined ||
          (item.medicine &&
            ['NC', 'CO', 'ID', 'NV'].includes(s.state) &&
            s.year === 2027 &&
            item.ncTiers &&
            typeof item.ncTiers === 'object' &&
            !Array.isArray(item.ncTiers) &&
            Object.entries(item.ncTiers).every(([key, tier]) =>
              s.state !== 'NC'
                ? key === 'RxCore' && [2, 3].includes(tier)
                : ['Q', 'QS'].includes(key) &&
                  Number.isInteger(tier) &&
                  tier >= 1 &&
                  tier <= (key === 'Q' ? 5 : 4),
            ))) &&
        (item.example === undefined || (item.preset && label(item.example))) &&
        (item.reference == null || label(item.reference)) &&
        (item.rateCode === undefined ||
          (label(item.rateCode) && !item.preset && !item.medicine && !item.benchmark && !item.siteQuote)) &&
        (item.siteQuote === undefined ||
          (!item.preset && !item.medicine && !item.benchmark && item.siteQuote &&
            ['name', 'city', 'postal', 'code', 'schedule'].every(key => label(item.siteQuote[key])))) &&
        !(item.preset && item.medicine),
    )
  )
    throw new Error('Invalid saved comparison');
  return s;
}

export function restoreFields(inputs, get) {
  for (const key of fields) {
    const el = get(key);
    const value = inputs[key];
    if (el.type === 'checkbox') el.checked = value === true;
    else if (el.options) {
      if ([...el.options].some((o) => o.value === value && !o.disabled)) el.value = value;
    } else el.value = typeof value === 'string' ? value : '';
  }
}
