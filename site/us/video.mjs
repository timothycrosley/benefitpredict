import { estimateCare, hasIntroVisits } from './compare.mjs';
import markets from './video/markets.mjs';

export async function videoFile(state, year) {
  const key = state + year;
  if (!markets.includes(key)) return null;
  try {
    const response = await fetch('./video/' + key + '.json');
    if (response.ok) return await response.json();
  } catch {
    /* The office estimate remains usable without this optional file. */
  }
  return { unavailable: true };
}

export function videoVisits(file, plan) {
  if (!plan || plan.missingReduction || plan.metal === 'Catastrophic') return null;
  const terms = plan.virtualCare || file?.plans?.[plan.id + '-' + (plan.suffix || '01')];
  if (!terms) return null;
  const offers = Object.entries(terms).filter(
    ([service]) =>
      plan.benefits[service] &&
      plan.benefits[service] !== 'Not covered' &&
      !plan.freeVisits?.[service] &&
      !hasIntroVisits(plan, service),
  );
  return offers.length ? Object.fromEntries(offers) : null;
}

export function videoComparison(plan, items, members, offers) {
  const office = estimateCare(plan, items, 0, 0, members);
  if (!office || !offers) return { result: office };
  const services = [
    ...new Set(
      items.filter((item) => !item.rules && Object.hasOwn(offers, item.service)).map((item) => item.service),
    ),
  ];
  if (!services.length) return { result: office };
  // Recompute the entire year because later visits can incur more deductible.
  const benefits = { ...plan.benefits };
  for (const service of services) benefits[service] = 'No Charge';
  const remote = estimateCare({ ...plan, benefits }, items, 0, 0, members);
  if (!remote || remote.owe >= office.owe) return { result: office };
  return {
    result: remote,
    videoSavings: Math.round((office.owe - remote.owe) * 100) / 100,
    videoServices: services,
  };
}
