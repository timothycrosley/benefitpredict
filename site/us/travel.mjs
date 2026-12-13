import markets from './travel/markets.mjs';

export async function travelFile(state, year) {
  const key = state + year;
  if (!markets.includes(key)) return null;
  try {
    const response = await fetch('./travel/' + key + '.json');
    if (response.ok) return await response.json();
  } catch {
    // Comparison still works without this optional file.
  }
  return { unavailable: true };
}

export function travelTerms(file, plan) {
  if (!plan || plan.missingReduction) return null;
  if (plan.ibxTravel)
    return [
      'Personal Choice includes the national BlueCard network. Ask the provider to verify participation for your exact plan. When using a BlueCard PPO provider, you must contact Independence Clinical Services yourself for required preapprovals.',
      'Participating BlueCard PPO providers',
    ];
  const index = file?.plans?.[plan.id + '-' + (plan.suffix || '01')];
  return file?.terms?.[index] ?? null;
}
