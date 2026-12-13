import { estimateCare } from './compare.mjs';
export function benchmark(data, code) {
  const related = data.related?.[code];
  return related?.[1] >= 3 ? related : data.prices[code];
}
export function applies(data, p) {
  return data.plans ? data.plans.includes(p.id) : data.products.includes(p.id.slice(0, 10));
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
];

export function buildExamples(plans, files, sample, codes, restoring = false) {
  return examples.flatMap(([label, items]) => {
    const base = files.find((d) => items.every(([code]) => d.prices[code]?.[1] >= 3));
    const entries = [];
    for (const [code, qty] of items) {
      const local = base || files.find((d) => d.prices[code]?.[1] >= 3);
      if (!local && !sample[code]) return [];
      const localRates = new Map();
      for (const plan of plans) {
        const match = files.find((d) => applies(d, plan) && d.prices[code]?.[1] >= 3);
        if (match) localRates.set(plan.id, { amount: benchmark(match, code)[0], carrier: match.carrier });
      }
      entries.push({
        reference: (local ? local.carrier : sampleLabel(sample[code])) + ' · ' + code,
        qty,
        allowed: local ? benchmark(local, code)[0] : sample[code][0],
        nonlocal: !local,
        localRates,
        service: codes[code][0],
        label: codes[code][1],
      });
    }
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
