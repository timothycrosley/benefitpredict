export function price(plan, area, age, scenario) {
  const band = plan.rates[area];
  const premium = band?.[band.length === 1 ? 0 : Math.min(age,64) - 18] ?? null;
  const care = scenario === -1 ? 0 : plan.examples[scenario];
  const total = premium == null || care == null ? null : premium * 12 + care * 100;
  const max = plan.max.includes(null) ? null : plan.max.reduce((a,b) => a+b,0);
  return { plan, premium, care, total, ded: plan.ded[0], max };
}

export function localPlans(plans, area, zip, age, scenario) {
  const code = typeof area === 'string' ? area : area[zip.slice(0,3)];
  if (!code || (zip && !/^\d{5}$/.test(zip))) return [];
  return plans.filter(p => !p.zips || p.zips.includes(zip))
    .map(p => price(p, code, age, scenario));
}

export function sortBy(key) {
  return (a,b) => (a[key] ?? Infinity) - (b[key] ?? Infinity)
    || (a.premium ?? Infinity) - (b.premium ?? Infinity)
    || a.plan.id.localeCompare(b.plan.id);
}
