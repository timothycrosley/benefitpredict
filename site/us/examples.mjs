import { estimateCare } from './compare.mjs';
// Mixed files use one source type per procedure in a county.
export function isFeeSchedule(data, code) {
  return Boolean(data.feeSchedule || data.feeCodes?.includes(code));
}
export function rateSource(data, code) {
  return data.carrier + (data.feeCodes?.includes(code) ? ' · Fee schedule' : '');
}
export function benchmark(data, code) {
  const related = data.related?.[code];
  return related?.[1] >= 3 ? related : data.prices[code];
}
export function applies(data, p) {
  if (data.benchmarkOnly) return false;
  // DakotaBlue Altru and Trinity share a HIOS product ID.
  if (data.requiredNetwork && p.network !== data.requiredNetwork) return false;
  if (data.planNetworks && data.planNetworks[p.id] !== p.network) return false;
  // A shared HIOS product may also appear under a different plan family.
  if (data.requiredNamePrefix && !p.name?.startsWith(data.requiredNamePrefix)) return false;
  // Oregon reuses some Affinity IDs for Select and Pathways plans.
  if (data.network === 'Affinity' && !/\bAffinity\b/i.test(p.name)) return false;
  if (data.network === 'ModaSelect' && !/\bModa Select\b/i.test(p.name)) return false;
  return data.plans ? data.plans.includes(p.id) : data.products.includes(p.id.slice(0, 10));
}

export const scopesLabel = 'Colonoscopy and upper endoscopy with biopsies · doctor fees only';
// SG identifies a facility claim. Never substitute an unmodified doctor's
// price, and never apply the two components as one professional copay.
export function withSurgeryCenters(index) {
  const codes = { ...index.codes };
  const samples = {};
  for (const [code, { sample }] of Object.entries(index.surgeryCenters || {})) {
    const entry = codes[code];
    if (entry?.[0] !== 'Outpatient surgery professional fee' || sample[1] < 5) continue;
    const key = code + '-SG';
    const procedure = entry[1].split(', doctor only')[0];
    codes[key] = ['Outpatient facility fee', procedure + ', surgery center only · ' + key];
    samples[key] = sample;
  }
  return { codes, samples };
}
const examples = [
  [
    'Routine care',
    [
      ['99213', 2],
      ['80053', 1],
      ['80061', 1],
    ],
  ],
  ['Two primary care visits', [['99213', 2]]],
  [
    'New specialist and follow-up',
    [
      ['99204', 1],
      ['99214', 1],
    ],
  ],
  ['Weekly therapy', [['90834', 44]]],
  ['Monthly therapy', [['90834', 12]]],
  ['Family therapy', [['90847', 8]]],
  [
    'Knee injury with MRI',
    [
      ['99213', 1],
      ['99204', 1],
      ['73721', 1],
      ['99214', 1],
    ],
  ],
  [
    'Shoulder injury with MRI',
    [
      ['99213', 1],
      ['73221', 1],
      ['99214', 1],
    ],
  ],
  [
    'Digestive follow-up · no procedure',
    [
      ['99214', 2],
      ['85025', 1],
      ['80053', 1],
    ],
  ],
  [
    'Abdominal pain with CT',
    [
      ['99213', 1],
      ['74177', 1],
      ['99214', 1],
    ],
  ],
  ['Chiropractic visits', [['98941', 6]]],
  [
    'Chest X-ray and office visit',
    [
      ['99213', 1],
      ['71046', 1],
    ],
  ],
  [
    'Foot injury and X-ray',
    [
      ['99213', 1],
      ['73630', 1],
    ],
  ],
  [
    'Iron follow-up',
    [
      ['99213', 1],
      ['85025', 1],
      ['82728', 1],
    ],
  ],
  [
    'Mental health intake and follow-ups',
    [
      ['90792', 1],
      ['90834', 6],
    ],
  ],
  ['Physical therapy evaluation', [['97161', 1]]],
  [
    'Back pain with MRI',
    [
      ['99213', 1],
      ['99204', 1],
      ['72148', 1],
      ['99214', 1],
    ],
  ],
  [
    'Diabetes follow-up',
    [
      ['99213', 4],
      ['83036', 2],
      ['80061', 1],
    ],
  ],
  [
    'Heart care follow-up',
    [
      ['99214', 3],
      ['80053', 1],
      ['80061', 1],
    ],
  ],
  [
    'Thyroid follow-up',
    [
      ['99213', 2],
      ['84443', 2],
    ],
  ],
  [
    'Heart care with ECG and echo',
    [
      ['99214', 2],
      ['93000', 1],
      ['93306', 1],
    ],
  ],
  ['Exercise stress test', [['93015', 1]]],
  [
    'Abdominal ultrasound and follow-up',
    [
      ['76700', 1],
      ['99214', 1],
    ],
  ],
  [
    'Diagnostic colonoscopy with biopsy · doctor + surgery center',
    [
      ['45380', 1],
      ['45380-SG', 1],
    ],
  ],
  [
    'Upper endoscopy with biopsy · doctor + surgery center',
    [
      ['43239', 1],
      ['43239-SG', 1],
    ],
  ],
  [
    'Upper endoscopy without biopsy · doctor + surgery center',
    [
      ['43235', 1],
      ['43235-SG', 1],
    ],
  ],
  ['Diagnostic colonoscopy with biopsy · doctor only', [['45380', 1]]],
  ['Upper endoscopy with biopsy · doctor only', [['43239', 1]]],
  [
    scopesLabel,
    [
      ['45380', 1],
      ['43239', 1],
    ],
  ],
  [
    'Sleep apnea evaluation with home test',
    [
      ['99204', 1],
      ['95806', 1],
    ],
  ],
  ['CPAP rental · 12 months', [['E0601', 12]]],
  [
    'CPAP supplies · mask, tubing and two filters',
    [
      ['A7034', 1],
      ['A7037', 1],
      ['A7038', 2],
    ],
  ],
  [
    'Kidney tests',
    [
      ['80048', 1],
      ['82043', 1],
      ['82570', 1],
    ],
  ],
  [
    'Liver panel and follow-up',
    [
      ['80076', 1],
      ['99213', 1],
    ],
  ],
  [
    'Thyroid tests and ultrasound',
    [
      ['84443', 1],
      ['84439', 1],
      ['76536', 1],
    ],
  ],
  ['Short therapy visits · monthly', [['90832', 12]]],
];

// A same-day professional benefit is applied once to the sum of two
// unmodified allowances. Never infer a package discount or a facility price.
function combineScopes([lower, upper]) {
  const localRates = new Map();
  const sum = (a, b) => Math.round((a + b) * 100) / 100;
  for (const [id, a] of lower.localRates) {
    const b = upper.localRates.get(id);
    if (b && a.carrier === b.carrier)
      localRates.set(id, { amount: sum(a.amount, b.amount), carrier: a.carrier });
  }
  const nonlocal = lower.nonlocal || upper.nonlocal;
  return {
    service: lower.service,
    qty: 1,
    label: scopesLabel,
    nonlocal,
    localRates,
    allowed: sum(lower.allowed, upper.allowed),
    reference: [lower.reference, upper.reference].join(' + ') + ' · 45380+43239',
  };
}

export function buildExamples(plans, files, sample, codes, restoring = false, only = null) {
  return buildChoices(examples, plans, files, sample, codes, restoring, only);
}

export function buildServices(plans, files, sample, codes, restoring = false) {
  // Local institutional rates apply only to the selected plan in the bill estimator.
  const services = Object.entries(codes).filter(([code]) => !/-(ASC|HOSP)$/.test(code)).map(([code, [, label]]) => [label, [[code, 1]]]);
  return buildChoices(services, plans, files, sample, codes, restoring);
}

function buildChoices(choices, plans, files, sample, codes, restoring, only) {
  return choices.flatMap(([label, items]) => {
    if (only && label !== only) return [];
    const base = files.find((d) => items.every(([code]) => d.prices[code]?.[1] >= 3));
    const entries = [];
    for (const [code, qty] of items) {
      const local = base || files.find((d) => d.prices[code]?.[1] >= 3);
      if (!codes[code] || (!local && !sample[code])) return [];
      const localRates = new Map();
      for (const plan of plans) {
        const match = files.find((d) => applies(d, plan) && d.prices[code]?.[1] >= 3);
        if (match) localRates.set(plan.id, { amount: benchmark(match, code)[0], carrier: rateSource(match, code) });
      }
      entries.push({
        reference: (local ? rateSource(local, code) : sampleLabel(sample[code])) + ' · ' + code,
        qty,
        allowed: local ? benchmark(local, code)[0] : sample[code][0],
        nonlocal: !local,
        localRates,
        service: codes[code][0],
        label: codes[code][1],
      });
    }
    if (label === scopesLabel) entries.splice(0, 2, combineScopes(entries));
    // Saved quantities may differ from the template and still fit visit limits.
    if (!restoring) {
      const visits = entries.flatMap((item) => Array(item.qty).fill(item));
      if (!plans.some((p) => estimateCare(p, visits))) return [];
    }
    return [[label, entries]];
  });
}

export function sampleLabel([, n, unit]) {
  return (unit === 'states' ? 'Multi-state sample' : 'In-state sample') + ' · ' + n + ' ' + unit;
}
