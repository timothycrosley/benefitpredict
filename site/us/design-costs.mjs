import { estimateCare } from './compare.mjs';

// Standard designs have their own service names. Only suggest benchmark codes
// for matching office or freestanding services. Never price hospital bundles
// or drug tiers with a professional fee.
const categories = {
  'Outpatient surgery facility': 'Outpatient facility fee',
  'Outpatient surgery physician': 'Outpatient surgery professional fee',
  'Ambulatory surgery center': 'Outpatient facility fee',
  'Independent outpatient surgery facility': 'Outpatient facility fee',
  'Primary care': 'Primary care',
  Specialist: 'Specialist',
  'Outpatient mental health': 'Outpatient mental health',
  'X-rays': 'X-rays',
  Imaging: 'Imaging',
  'Mental health office visit': 'Outpatient mental health',
  'Behavioral health office visit': 'Outpatient mental health',
  'Lab tests': 'Lab tests',
  'Diagnostic X-ray': 'X-rays',
  'MRI or CT scan': 'Imaging',
  'Medical equipment': 'Medical equipment',
  'Physical therapy': 'Rehabilitative PT and OT',
  'Chiropractic care': 'Chiropractic care',
};

export function sampleChoices(service, codes, samples) {
  return Object.entries(codes).flatMap(([code, [category, label]]) => {
    if (category !== categories[service] || !(samples[code]?.[0] > 0)) return [];
    if (category === 'Outpatient facility fee' && !code.endsWith('-SG')) return [];
    if (service === 'MRI or CT scan' && !/\b(MRI|CT)\b/.test(label)) return [];
    if (service === 'Diagnostic X-ray' && !label.includes('X-ray')) return [];
    if (category === 'Outpatient mental health' && !['90791', '90832', '90834', '90837'].includes(code))
      return [];
    if (service === 'Physical therapy' && code !== '97161') return [];
    return [{ code, label, amount: samples[code][0] }];
  });
}

export function designCosts(plan, lines, members = 1) {
  if (
    !Number.isInteger(members) ||
    members < 1 ||
    (members > 1 && !plan.family) ||
    !lines.length ||
    lines.some(
      ({ service, amount, count }) =>
        !plan.benefits[service] ||
        !Number.isFinite(amount) ||
        amount < 0 ||
        !Number.isInteger(count) ||
        count < 1 ||
        count > 365,
    )
  )
    return null;
  // A single run shares remaining deductible, visit allowances and spending
  // limit across repeated services, even when a service appears in two rows.
  const visits = lines.flatMap(({ service, amount, count, member = 0 }) =>
    Array(count).fill({ service, allowed: amount, member }),
  );
  // With a per-person-only drug deductible, nobody can satisfy another
  // member's share. The shared ceiling can never bind before all members pay.
  if (members > 1 && plan.perPersonDrugDeductible) {
    const rx = plan.ded[1];
    plan = { ...plan, family: { ...plan.family, ded: [plan.family.ded[0], [rx, members * rx]] } };
  }
  const estimate = estimateCare(plan, visits, 0, 0, members);
  if (!estimate) return null;
  let offset = 0;
  const breakdown = lines.map(({ count }) => {
    const start = offset;
    offset += count;
    return (
      estimate.parts.slice(start, offset).reduce((sum, part) => sum + Math.round(part.owe * 100), 0) / 100
    );
  });
  return { owe: estimate.owe, breakdown };
}
