import { estimateCare, hasIntroVisits, possibleTiers, tierDirectory } from './compare.mjs';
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

// A drug keeps its tier across fills. Replay the entire basket for each
// combination because deductibles, video savings and family limits interact.
export function annualComparison(plan, items, members, offers) {
  const choices = new Map();
  let combinations = 1;
  for (const item of items) {
    if (!item.rules || choices.has(item.service)) continue;
    const key = tierDirectory(plan, item.rules.get(plan.id));
    if (!key || item.ncTiers?.[key] != null) continue;
    const tiers = possibleTiers(plan, key);
    combinations *= tiers.length;
    // Bound work per plan on phones. Never price a subset of the possibilities.
    if (combinations > 64 || combinations * items.length > 12000) return { result: null, needsTier: true };
    choices.set(item.service, { key, tiers });
  }
  if (!choices.size) return videoComparison(plan, items, members, offers);
  let low = Infinity,
    high = -Infinity,
    first;
  let sameParts = true,
    sameVideo = true;
  for (let i = 0; i < combinations; i++) {
    let n = i;
    const selected = new Map();
    for (const [name, { key, tiers }] of choices) {
      selected.set(name, { [key]: tiers[n % tiers.length] });
      n = Math.floor(n / tiers.length);
    }
    const fills = items.map((item) =>
      item.rules && selected.has(item.service) ? { ...item, ncTiers: selected.get(item.service) } : item,
    );
    const quote = videoComparison(plan, fills, members, offers);
    if (!quote.result) return { result: null };
    first ??= quote;
    low = Math.min(low, quote.result.owe);
    high = Math.max(high, quote.result.owe);
    if (quote.videoSavings !== first.videoSavings) sameVideo = false;
    if (quote.result.parts.some((part, j) => part.owe !== first.result.parts[j].owe)) sameParts = false;
  }
  if (low !== high) return { result: null, careRange: [low, high] };
  return {
    result: { owe: low, parts: sameParts ? first.result.parts : null },
    tierIndependent: true,
    videoSavings: sameVideo ? first.videoSavings : undefined,
    videoServices: sameVideo ? first.videoServices : undefined,
  };
}
