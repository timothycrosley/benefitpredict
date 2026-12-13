// Premium amounts are cents. Benefit amounts and care examples are dollars.
export function premiumFor(band, ages, tier = 0) {
  if (!band) return null;
  if (band.length === 8) return band[tier] ?? null;
  if (band.length === 1) return ages.length === 1 ? band[0] : null;
  if (band.length === 47) return ages.length === 1 ? (band[Math.min(64, ages[0]) - 18] ?? null) : null;
  const rated = [...ages].sort((a, b) => b - a);
  let children = 0;
  return rated.reduce((sum, age) => {
    if (age < 21 && ++children > 3) return sum;
    const rate = band[Math.min(64, Math.max(14, age)) - 14];
    return sum == null || rate == null ? null : sum + rate;
  }, 0);
}

export function price(plan, area, age, scenario, tier = 0) {
  const premium = premiumFor(plan.rates[area], Array.isArray(age) ? age : [age], tier);
  const care = scenario === -1 ? 0 : plan.examples[scenario];
  const total = premium == null || care == null ? null : premium * 12 + care * 100;
  const max = plan.max.includes(null) ? null : plan.max.reduce((a, b) => a + b, 0);
  return { plan, premium, care, total, ded: plan.ded[0], max };
}

export function localPlans(plans, area, zip, age, scenario, tier = 0) {
  const code = typeof area === 'string' ? area : (area[zip] ?? area[zip.slice(0, 3)]);
  if (!code || (zip && !/^\d{5}$/.test(zip))) return [];
  return plans.filter((p) => !p.zips || p.zips.includes(zip)).map((p) => price(p, code, age, scenario, tier));
}

export function sortBy(key) {
  return (a, b) =>
    (a[key] ?? Infinity) - (b[key] ?? Infinity) ||
    (a.premium ?? Infinity) - (b.premium ?? Infinity) ||
    a.plan.id.localeCompare(b.plan.id);
}

export function federal2027(rows, state, size, income) {
  const [base, extra] = state === 'AK' ? [19950, 7100] : state === 'HI' ? [18360, 6530] : [15960, 5680];
  const percent = (income * 100) / (base + (size - 1) * extra);
  if (percent < 100 || percent > 400) return null;
  const brackets = [
    [0, 133, 2.15, 2.15],
    [133, 150, 3.23, 4.3],
    [150, 200, 4.3, 6.78],
    [200, 250, 6.78, 8.66],
    [250, 300, 8.66, 10.22],
    [300, 401, 10.22, 10.22],
  ];
  const [lo, hi, start, end] = brackets.find(([, top]) => percent < top);
  const contribution = (income * (start + ((percent - lo) / (hi - lo)) * (end - start))) / 12;
  // Use all local Silver plans before applying any display filters.
  const silver = rows
    .filter((row) => row.plan.metal === 'Silver' && row.premium != null)
    .map((row) => Math.round(row.premium * row.plan.ehb))
    .sort((a, b) => a - b);
  if (silver.length < 2) return null;
  const credit = Math.max(0, Math.round(silver[1] - contribution));
  const variant = percent <= 150 ? '06' : percent <= 200 ? '05' : percent <= 250 ? '04' : null;
  if (state === 'CA' && percent <= 200) {
    const share = percent <= 150 ? 0 : 2.8 + ((percent - 150) * (5.28 - 2.8)) / 50;
    const stateCredit = Math.max(0, Math.round(silver[1] - (income * share) / 12) - credit);
    return { credit, variant, percent, stateCredit };
  }
  return { credit, variant, percent };
}

export function applySavings(row, aid, scenario) {
  const base = row.plan;
  const change = base.variants?.[aid.variant];
  const plan = change
    ? {
        ...base,
        ...change,
        suffix: aid.variant,
        links: { ...base.links, [base.design ? 'Standard benefits' : 'Summary of benefits']: change.summary },
      }
    : base;
  const care = scenario === -1 ? 0 : plan.examples[scenario];
  const discount =
    row.premium == null || plan.metal === 'Catastrophic'
      ? 0
      : Math.min(aid.credit + (aid.stateCredit || 0), Math.round(row.premium * plan.ehb));
  const premium = row.premium == null ? null : row.premium - discount;
  return {
    plan,
    premium,
    discount,
    care,
    ded: plan.ded[0],
    max: plan.max.includes(null) ? null : plan.max.reduce((a, b) => a + b, 0),
    total: premium == null || care == null ? null : premium * 12 + care * 100,
  };
}

// Only model unambiguous first-tier rules. Decline combined or conditional terms.
export function estimateVisit(rule, allowed, remaining, room) {
  if (!rule || [allowed, remaining, room].some((n) => !Number.isFinite(n) || n < 0)) return null;
  const capped = /^(\d+)% up to \$(\d+)( after deductible)?$/.exec(rule);
  if (capped) {
    const quote = estimateVisit(capped[1] + '%' + (capped[3] || ''), allowed, remaining, room);
    if (quote) quote.owe = Math.min(quote.owe, quote.deductible + Number(capped[2]));
    return quote;
  }
  const match = /^(No Charge|\$(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)%(?: Coinsurance)?)( after deductible)?$/i.exec(
    rule.replace(/ Copay after deductible$/i, ' after deductible'),
  );
  if (!match || Number(match[3]) > 100) return null;
  const deductible = match[4] ? Math.min(allowed, remaining, room) : 0;
  const rest = allowed - deductible;
  const cost = match[2] ? Math.min(rest, Number(match[2])) : (rest * Number(match[3] || 0)) / 100;
  return { deductible, owe: Math.round(Math.min(room, deductible + cost) * 100) / 100 };
}

// A numbered tier has no consistent meaning across insurers. Use only a named
// class with a filed cost-sharing rule, and never assume that a missing drug is free.
export function drugService(plan, entries) {
  if (!entries || entries.length !== 1) return null;
  const key = entries[0][0]
    .toUpperCase()
    .replace(/[^A-Z]/g, '')
    .replace(/DRUGS?$/, '');
  const services = new Map([
    ['GENERIC', 'Generic drugs'],
    ['GENERICS', 'Generic drugs'],
    ['PREFERREDGENERIC', 'Preferred generic drugs'],
    ['NONPREFERREDGENERIC', 'Non-preferred generic drugs'],
    ['PREFERREDBRAND', 'Preferred brand drugs'],
    ['NONPREFERREDBRAND', 'Non-preferred brand drugs'],
    ['SPECIALTY', 'Specialty drugs'],
  ]);
  const label = services.get(key);
  if (label && plan.benefits[label]) return label;
  if (key === 'PREFERREDGENERIC' && plan.benefits['Generic drugs']) return 'Generic drugs';
  return null;
}

export function estimateCare(plan, items, met = 0, paid = 0) {
  const ded = plan.ded.slice(),
    limit = plan.max.slice();
  const parts = [];
  let early = 0;
  for (const item of items) {
    const service = item.rules ? drugService(plan, item.rules.get(plan.id)) : item.service;
    if (!service) return null;
    const rx = service.endsWith(' drugs');
    const d = rx ? ded.length - 1 : 0,
      m = rx ? limit.length - 1 : 0;
    if (ded[d] == null || limit[m] == null) return null;
    if (!parts.length) {
      ded[d] = Math.max(0, ded[d] - met);
      limit[m] = Math.max(0, limit[m] - paid);
    }
    let rule = plan.benefits[service];
    if (
      ['Bronze', 'Catastrophic'].includes(plan.design) &&
      ['Primary care', 'Urgent care', 'Outpatient mental health', 'Specialist'].includes(service)
    ) {
      if (plan.design === 'Bronze') {
        if (early++ >= 3) rule += ' after deductible';
      } else if (service !== 'Specialist' && early++ < 3) rule = 'No Charge';
    }
    const allowed = item.localRates?.get(plan.id)?.amount ?? item.allowed;
    const visit = estimateVisit(rule, allowed, ded[d], limit[m]);
    if (!visit) return null;
    ded[d] -= visit.deductible;
    limit[m] -= visit.owe;
    parts.push(visit);
  }
  return { parts, owe: Math.round(parts.reduce((sum, v) => sum + v.owe, 0) * 100) / 100 };
}
