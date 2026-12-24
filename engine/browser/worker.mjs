import { BenefitPredict, createEngine, fromNational, fromWashington, localPlans } from './index.mjs';

async function revisionFor(book) {
  const bytes = new TextEncoder().encode(JSON.stringify(book));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return 'site-' + Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
}

// NY and VT select a filing tier directly. The page has no ages for
// the additional dependents. Never invent them to obtain an inferred tier.
function tierPremiums(engine, market, location, ages, tier) {
  const { plans } = localPlans(market, location);
  const rows = plans.map(plan => {
    const rates = plan.premiums_cents;
    const input = { premiums_cents: rates, ages, tier };
    if (rates != null && rates.length !== 8) throw Error('Expected a household tier');
    const monthly = rates?.[tier] == null ? null : engine.run('premium_for', input).monthly_cents;
    const annual = monthly == null ? null : engine.run('annual_total', {
      monthly_cents: monthly, months: 12, care_cents: 0,
    }).total_cents;
    return {
      id: plan.id, name: plan.name, gross_monthly_cents: monthly, monthly_premium_cents: monthly,
      annual_cost_cents: annual, status: annual == null ? 'incomplete' : 'complete',
      issues: annual == null ? [{ message: 'Missing tier premium' }] : [],
    };
  });
  return rows.sort((a,b) => (a.annual_cost_cents ?? Infinity) - (b.annual_cost_cents ?? Infinity)
    || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

let ready;
self.onmessage = async ({ data: { id, input, visits } }) => {
  try {
    ready ??= createEngine();
    const engine = await ready;
    const { state, county, year, ages, tier, zip, book, services, revision } = input;
    const market = state === 'WA'
      ? fromWashington({ county, book, services, revision })
      : fromNational({ book, revision: await revisionFor(book) });
    const api = new BenefitPredict(engine, market);
    const care = visits ? { primaryCare: 4, specialist: 2 } : [];
    const quotes = tier === undefined ? api.rankPlans({ county, year, ages, zip, care })
      : tierPremiums(engine, market, { county, year, zip }, ages, tier);
    self.postMessage({ id, quotes });
  } catch {
    ready = undefined;
    self.postMessage({ id, failed: true });
  }
};
