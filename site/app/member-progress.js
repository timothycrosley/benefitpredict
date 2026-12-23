import { hasIntroVisits } from '../us/compare.mjs';

// Local to a county household. A plan ID can recur in several years.
// Keep prescription balances separate only where the plan splits that limit.
export function progressFor(person, year, plan, service) {
  const entry = person?.progressByYear?.[year]?.[plan.id] || {};
  const rx = service.endsWith(' drugs');
  const paidKey = rx && (plan.max?.length > 1 || plan.rxSublimit) ? 'rxPaid' : 'paid';
  const metKey = rx && plan.ded?.length > 1 ? 'rxMet' : 'met';
  const independent = (paidKey === 'rxPaid') !== (metKey === 'rxMet');
  const amount = n => Number.isFinite(n) && n >= 0 ? n : null;
  const paid = amount(entry[paidKey]);
  const met = amount(entry[metKey]);
  // Match the qualifying visit pools in estimateCare.
  const pool = !hasIntroVisits(plan, service) ? null :
    plan.initialCopays ? service : plan.freeVisits ?
      (plan.sharedVisits || service.startsWith('Primary care') ? 'primary' : 'mental') : 'early';
  const prior = pool && entry.visits?.[pool];
  return {
    paid, met, independent,
    prior: Number.isInteger(prior) && prior >= 0 && prior <= 5 ? prior : 0,
    save(paid, met, visits) {
      const years = person.progressByYear ||= {};
      const plans = years[year] ||= {};
      const updated = { ...entry, [paidKey]: paid, [metKey]: met };
      if (pool) updated.visits = { ...entry.visits, [pool]: visits };
      plans[plan.id] = updated;
    },
  };
}
