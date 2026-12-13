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
  const index = file?.plans?.[plan.id + '-' + (plan.suffix || '01')];
  return file?.terms?.[index] ?? null;
}
