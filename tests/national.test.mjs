import assert from 'node:assert/strict';
import test from 'node:test';
import { localPlans, price, sortBy } from '../site/us/compare.mjs';

const plan = {
  id: 'one',
  rates: { 1: [50025], 2: Array.from({ length: 47 }, (_, i) => 40000 + i) },
  examples: [2000, null, 500],
  ded: [1200, 300],
  max: [5000, 1000],
};

test('Uses exact monthly cents, adds one care example and combines separate spending limits', () => {
  const row = price(plan, '1', 40, 0);
  assert.equal(row.total, 800300);
  assert.equal(row.max, 6000);
  assert.equal(row.ded, 1200);
  assert.equal(price(plan, '2', 18, -1).premium, 40000);
  assert.equal(price(plan, '2', 82, -1).premium, 40046);
});

test('Does not substitute another area or treat missing examples as free', () => {
  const noRate = price(plan, '3', 40, 0);
  const noExample = price(plan, '1', 40, 1);
  assert.equal(noRate.total, null);
  assert.equal(noExample.total, null);
  assert.equal([noRate, noExample, price(plan, '1', 40, 2)].sort(sortBy('total'))[0].total, 650300);
});

test('ZIP prefixes select prices and complete ZIPs restrict partial county plans', () => {
  const partial = { ...plan, zips: ['90012'] };
  const find = (zip) => localPlans([plan, partial], { 900: '1', 910: '2' }, zip, 40, -1);
  assert.equal(find('90012').length, 2);
  assert.equal(find('90013').length, 1);
  assert.equal(find('91001')[0].premium, 40022);
  assert.deepEqual(find('900'), []);
  assert.deepEqual(find('98101'), []);
});

import { premiumFor, federal2027, applySavings, estimateCare, estimateVisit } from '../site/us/compare.mjs';

test('2027 age bands charge the oldest three under 21 and all adults 21+', () => {
  const rates = Array.from({ length: 51 }, (_, i) => 1000 + i);
  assert.equal(premiumFor(rates, [0, 3, 17, 20, 37, 68]), 1000 + 1003 + 1006 + 1023 + 1050);
  assert.equal(premiumFor(rates, [14]), 1000);
  assert.equal(premiumFor([null, ...rates.slice(1)], [35, 12]), null);
  assert.equal(premiumFor(undefined, [31]), null);
});

test('Credit uses the local EHB benchmark and only the correct Silver design', () => {
  const silver = {
    ...plan,
    metal: 'Silver',
    ehb: 0.9,
    links: {},
    variants: { '05': { examples: [100, 200, 300], ded: [100], max: [2000], summary: 'summary' } },
  };
  const rows = [50000, 60000, 80000].map((premium) => ({ plan: silver, premium }));
  const aid = federal2027(rows, 'TX', 1, 31920);
  assert.equal(aid.variant, '05');
  assert.equal(aid.credit, Math.round(54000 - (31920 * 6.78) / 12));
  const reduced = applySavings(rows[0], { ...aid, credit: 50000 }, 0);
  assert.equal(reduced.ded, 100);
  assert.equal(reduced.premium, 5000);
  assert.equal(reduced.total, 70000);
  assert.equal(reduced.plan.links['Summary of benefits'], 'summary');
  const cat = applySavings({ plan: { ...plan, metal: 'Catastrophic' }, premium: 10000 }, aid, -1);
  assert.equal(cat.discount, 0);
  assert.equal(federal2027(rows, 'TX', 1, 63841), null);
  assert.equal(federal2027(rows, 'HI', 2, 24890).percent, 100);
  assert.equal(federal2027(rows, 'AK', 2, 27050).percent, 100);
  assert.equal(federal2027(rows.slice(0, 1), 'TX', 1, 35000), null);
});

test('Bill engine caps visits, accounts for prior balances, and leaves unclear rules unpriced', () => {
  assert.equal(estimateVisit('No Charge after deductible', 300, 100, 500).owe, 100);
  assert.equal(estimateVisit('$30.00 Copay after deductible', 150, 100, 500).owe, 130);
  assert.equal(estimateVisit('20.00% Coinsurance after deductible', 150, 100, 500).owe, 110);
  assert.equal(estimateVisit('$20.00', 12, 100, 500).owe, 12);
  assert.equal(estimateVisit('50.00%', 150, 100, 500).owe, 75);
  assert.equal(estimateVisit('150%', 150, 100, 500), null);
  assert.equal(estimateVisit('Not covered', 250, 0, 0), null);
  assert.equal(estimateVisit('$30 + 20% Coinsurance', 250, 100, 500), null);
  assert.equal(estimateVisit('$1,500.00', 3500, 100, 5000).owe, 1500);
  assert.equal(estimateVisit('$1,50.00', 3500, 100, 5000), null);
  assert.equal(estimateVisit('No Charge + No Charge', 150, 100, 500).owe, 0);
  assert.deepEqual(
    estimateVisit('No Charge after deductible + 20.00% Coinsurance after deductible', 150, 100, 500),
    {
      deductible: 100,
      owe: 110,
    },
  );
  assert.equal(estimateVisit('$30.00 + No Charge after deductible', 250, 100, 500), null);
  assert.equal(estimateVisit('$1,500.00 Copay per Day', 3500, 100, 5000), null);
  const p = {
    ded: [100, 25],
    max: [120, 50],
    benefits: { Imaging: '20% Coinsurance after deductible', 'Generic drugs': 'No Charge after deductible' },
  };
  const items = [
    { service: 'Imaging', allowed: 200 },
    { service: 'Imaging', allowed: 200 },
    { service: 'Generic drugs', allowed: 100 },
  ];
  assert.equal(estimateCare(p, items).owe, 145);
  assert.equal(estimateCare(p, items, 100, 100).owe, 45);
  assert.equal(estimateCare(p, [{ service: 'Emergency room', allowed: 500 }]), null);
});

test('family tiers use published prices even for multiple dependents', () => {
  const tiers = [78451, 156901, 133366, 133366, 133366, 223584, 223584, 223584];
  assert.equal(premiumFor(tiers, [35], 0), 78451);
  assert.equal(premiumFor(tiers, [35], 4), 133366);
  assert.equal(premiumFor(tiers, [35], 7), 223584);
  assert.equal(premiumFor(tiers, [35], 8), null);
});

test('named prescription tiers use the drug balances and leave uncertain tiers unpriced', () => {
  const plan = {
    id: 'a',
    ded: [500, 40],
    max: [900, 55],
    benefits: {
      'Generic drugs': '$10',
      'Preferred brand drugs': '25% Coinsurance after deductible',
      'Specialty drugs': '$100',
      Imaging: 'No Charge after deductible',
    },
  };
  const fill = (...tiers) => ({
    service: 'example',
    rules: new Map([['a', tiers.map((t) => [t, '000'])]]),
    allowed: 80,
  });
  assert.equal(estimateCare(plan, [fill('PREFERRED-BRAND')]).owe, 50);
  assert.equal(estimateCare(plan, [fill('PREFERRED-BRAND'), fill('GENERIC')]).owe, 55);
  assert.equal(estimateCare(plan, [fill('GENERIC'), { service: 'Imaging', allowed: 500 }]).owe, 510);
  assert.equal(estimateCare(plan, [fill('SPECIALTY-DRUGS')]).owe, 55);
  assert.equal(estimateCare(plan, [fill('NON-PREFERRED-GENERIC')]), null);
  assert.equal(estimateCare(plan, [fill('TIER-ONE')]), null);
  assert.equal(estimateCare(plan, [fill('GENERIC', 'SPECIALTY')]), null);
  assert.equal(estimateCare({ ...plan, id: 'b' }, [fill('GENERIC')]), null);
});

test('California matches the full ZIP and applies state help to eligible plans only', () => {
  const silver = { ...plan, metal: 'Silver', ehb: 1, zips: ['90134'] };
  const rows = localPlans([silver, { ...silver, id: 'two' }], { 90134: '1' }, '90134', 40, -1);
  assert.equal(rows.length, 2);
  const low = federal2027(rows, 'CA', 1, 23940);
  assert.equal(low.variant, '06');
  assert.equal(applySavings(rows[0], low, -1).premium, 0);
  const edge = federal2027(rows, 'CA', 1, 31920);
  assert.equal(edge.variant, '05');
  assert.equal(applySavings(rows[0], edge, -1).premium, Math.round((31920 * 5.28) / 12));
  assert.equal(federal2027(rows, 'CA', 1, 31921).stateCredit, undefined);
  assert.equal(applySavings({ ...rows[0], plan: { ...silver, metal: 'Catastrophic' } }, low, -1).discount, 0);
});
test('California capped drug shares and combined early visits', () => {
  assert.deepEqual(estimateVisit('15% up to $150 after deductible', 2000, 50, 500), {
    deductible: 50,
    owe: 200,
  });
  assert.equal(estimateVisit('40% up to $500 after deductible', 2000, 450, 800).owe, 800);
  const bronze = { ...plan, design: 'Bronze', benefits: { 'Primary care': '$60', Specialist: '$100' } };
  const items = ['Primary care', 'Specialist', 'Primary care', 'Specialist'].map((service) => ({
    service,
    allowed: 200,
  }));
  assert.equal(estimateCare(bronze, items).owe, 420);
});

test('Expected care uses plan-matched rates without mutating shared or quoted prices', () => {
  const base = { ...plan, benefits: { Imaging: '20% after deductible' } };
  const example = { service: 'Imaging', allowed: 300, localRates: new Map([['one', { amount: 200 }]]) };
  assert.equal(estimateCare(base, [example, example]).owe, 400);
  assert.equal(estimateCare({ ...base, id: 'two' }, [example]).owe, 300);
  assert.equal(estimateCare(base, [example], 1200).owe, 40);
  assert.equal(example.allowed, 300);
});

import { familyRow } from '../site/us/compare.mjs';

test('Household care applies both caps, tracks separate balances and respects variant terms', () => {
  const p = {
    ...plan,
    benefits: { Imaging: '20% after deductible', 'Generic drugs': '$15 after deductible' },
    family: {
      ded: [
        [100, 150],
        [20, 40],
      ],
      max: [
        [150, 260],
        [40, 65],
      ],
    },
  };
  const visit = (member) => ({ member, service: 'Imaging', allowed: 500 });
  const fill = (member) => ({ member, service: 'Generic drugs', allowed: 80 });
  const items = [visit(0), visit(0), visit(1), visit(2), fill(0), fill(1), fill(2)];
  const family = estimateCare(p, items, 0, 0, 3);
  assert.deepEqual(
    family.parts.map((part) => part.owe),
    [150, 0, 110, 0, 35, 30, 0],
  );
  assert.deepEqual(
    family.parts.map((part) => part.deductible),
    [100, 0, 50, 0, 20, 20, 0],
  );
  assert.equal(family.owe, 325);
  assert.equal(estimateCare(p, items, 0, 0, 2), null);
  assert.equal(estimateCare(p, [visit(0)], 90, 140, 2).owe, 10);
  assert.equal(estimateCare({ ...p, family: undefined }, items, 0, 0, 3), null);
  const row = familyRow({ plan: p });
  assert.equal(row.ded, 150);
  assert.equal(row.max, 325);
  const variant = {
    ...p,
    family: {
      ded: [
        [0, 0],
        [0, 0],
      ],
      max: [
        [10, 20],
        [5, 10],
      ],
    },
  };
  const adjusted = familyRow(
    applySavings({ plan: { ...p, variants: { '06': variant } }, premium: null }, { variant: '06' }, -1),
  );
  assert.equal(adjusted.max, 30);
  assert.equal(estimateCare(adjusted.plan, items, 0, 0, 3).owe, 30);
});

test('Family early visits and integrated limits follow the person receiving care', () => {
  const p = {
    ...plan,
    design: 'Bronze',
    ded: [300],
    max: [500],
    family: { ded: [[300, 600]], max: [[500, 1000]] },
    benefits: { 'Primary care': '$60', 'Generic drugs': 'No Charge after deductible' },
  };
  const visit = { service: 'Primary care', allowed: 200 };
  const fill = { service: 'Generic drugs', allowed: 200 };
  const result = estimateCare(p, [visit, visit, visit, { ...visit, member: 1 }, visit, fill, fill], 0, 0, 2);
  assert.deepEqual(
    result.parts.map((part) => part.owe),
    [60, 60, 60, 60, 200, 100, 0],
  );
  assert.equal(estimateCare(p, [visit, visit, visit, visit], 0, 0, 2).owe, 380);
});

test('A missing drug deductible only blocks services that use it', () => {
  const p = {
    ...plan,
    ded: [100, null],
    max: [1000],
    family: {
      ded: [
        [100, 200],
        [null, null],
      ],
      max: [[1000, 2000]],
    },
    benefits: { 'Generic drugs': '$10.00', 'Specialty drugs': '50% after deductible' },
  };
  const generic = { service: 'Generic drugs', allowed: 30 };
  const specialty = { service: 'Specialty drugs', allowed: 1000 };
  for (const members of [1, 2]) {
    assert.equal(estimateCare(p, [generic], 0, 0, members).owe, 10);
    assert.equal(estimateCare(p, [generic, specialty], 0, 0, members), null);
  }
});

import { shortlist, parseShortlist, snapshot, decode } from '../site/us/saved.mjs';
test('A shortlist only accepts canonical year, location and matching plan IDs', () => {
  const ids = ['70525AR0070264', '13262AR0230002'];
  const hash = shortlist('AR', '05007', 2027, ids);
  assert.equal(hash, '#AR/05007/2027/70525AR0070264,13262AR0230002');
  assert.deepEqual(parseShortlist(hash), { state: 'AR', county: '05007', year: 2027, picks: ids });
  for (const bad of [
    hash + '/123',
    hash + '?income=100',
    hash.replace('2027', '2028'),
    hash.replace('70525AR', '70525CA'),
    hash.replace('05007', '05007%23'),
    hash + ',',
    hash + ',' + ids[0],
  ]) {
    assert.equal(parseShortlist(bad), null);
  }
});
test('Explicit saves omit unused income, cached rules, prices by plan and search terms', () => {
  const item = {
    service: 'Generic',
    qty: 4,
    allowed: 3.55,
    rules: new Map([['secret', 'denied']]),
    member: 1,
  };
  const data = snapshot(
    {
      state: 'AR',
      county: '05007',
      year: 2027,
      selected: new Set(),
      onlySelected: false,
      medicines: new Map([['Generic', item.rules]]),
      providers: new Map([['Example', false]]),
      basket: [item, { service: 'Imaging', qty: 1, allowed: 300, localRates: new Map([['secret', 123]]) }],
    },
    (key) => ({ value: key === 'income' ? '123456' : key, checked: false, hidden: false }),
  );
  const raw = JSON.stringify(data);
  assert.doesNotMatch(raw, /secret|denied|localRates|123456|income|allowedPrice|drugChoices/);
  assert.equal(decode(raw).basket[0].member, 1);
  const savedFill = (units, pricingUnit, rxCode) =>
    JSON.stringify({ ...data, basket: [{ ...data.basket[0], benchmark: true, units, pricingUnit, rxCode }] });
  assert.equal(decode(savedFill(1.25, 'ML', '1234')).basket[0].units, 1.25);
  assert.equal(decode(savedFill(30)).basket[0].units, 30);
  for (const bad of [
    savedFill(1.5, 'tablet', '1234'),
    savedFill(0, 'ML', '2'),
    savedFill(1.0031, 'GM', '3'),
    savedFill(1.3),
    savedFill(3, 'GM'),
  ])
    assert.throws(() => decode(bad));
  assert.throws(() => decode(raw.replace('"qty":4', '"qty":9999999')));
  assert.throws(() => decode(raw.replace('"medicines":["Generic"]', '"medicines":[]')));
});

import { limitNote } from '../site/us/compare.mjs';

test('Visit limits follow the person and service across multiple expected care entries', () => {
  const p = {
    ...plan,
    benefits: { 'Chiropractic care': '$20', 'Generic drugs': '$5', Acupuncture: '$30' },
    limits: {
      'Chiropractic care': { quantity: 2, unit: 'Visit(s) per Year' },
      'Generic drugs': { quantity: 1, unit: 'Item(s) per Month' },
      Acupuncture: { excluded: true },
    },
    family: { ded: [[100, 200]], max: [[1000, 2000]] },
  };
  const visit = { service: 'Chiropractic care', allowed: 100 };
  const fill = { service: 'Generic drugs', allowed: 30 };
  assert.equal(limitNote(p.limits[visit.service]), 'Limit of 2 visits per year');
  assert.equal(estimateCare(p, [visit, fill, visit, fill]).owe, 50);
  assert.equal(estimateCare(p, [visit, fill, visit, visit]), null);
  assert.equal(estimateCare(p, [visit, visit, { ...visit, member: 1 }], 0, 0, 2).owe, 60);
  assert.equal(estimateCare(p, [{ service: 'Acupuncture', allowed: 120 }]), null);
  p.limits['Chiropractic care'].unit = 'Visit(s) per Benefit Period';
  assert.equal(estimateCare(p, [visit, visit, visit]), null);
});

test('Oregon standard first visits are per person and combine only documented services', () => {
  const medical = {
    ...plan,
    benefits: { 'Primary care': '$40', 'Outpatient mental health': '$40', 'Urgent care': '$70' },
    family: {
      ded: [
        [100, 200],
        [0, 0],
      ],
      max: [
        [1000, 2000],
        [100, 200],
      ],
    },
    introVisits: ['Primary care', 'Outpatient mental health'],
  };
  const visit = { service: 'Primary care', allowed: 120 };
  const mental = { service: 'Outpatient mental health', allowed: 150 };
  assert.deepEqual(
    estimateCare(
      medical,
      [visit, mental, { service: 'Urgent care', allowed: 200 }, visit, mental, { ...visit, member: 1 }],
      0,
      0,
      2,
    ).parts.map((v) => v.owe),
    [5, 5, 70, 5, 40, 5],
  );
  assert.equal(estimateCare(medical, [visit, visit], 0, 0, 1, 2).owe, 45);
  assert.equal(estimateCare({ ...medical, introVisits: ['Primary care'] }, [mental, visit]).owe, 45);
  assert.equal(estimateCare({ ...medical, introVisits: undefined }, [visit]).owe, 40);
});

test('California Kaiser coverage example and document switch with Silver savings', () => {
  const base = {
    ...plan,
    metal: 'Silver',
    design: 'Silver',
    ehb: 1,
    links: { 'Summary of benefits': 'base' },
    variants: { '05': { ...plan, examples: [2850, 780, 500], summary: 'standard', sbc: 'silver87' } },
  };
  const row = applySavings({ plan: base, premium: 40000 }, { credit: 0, variant: '05' }, 1);
  assert.equal(row.care, 780);
  assert.equal(row.plan.links['Standard benefits'], 'standard');
  assert.equal(row.plan.links['Summary of benefits'], 'silver87');
});

test('RI shares sick visits between primary settings and tracks behavioral care separately', () => {
  const medical = 'Primary care at a patient-centered medical home';
  const health = 'Outpatient mental health';
  const p = {
    ded: [100],
    max: [900],
    benefits: { 'Primary care': '$40', [medical]: '$20', [health]: '$30' },
    freeVisits: { 'Primary care': 1, [medical]: 1, [health]: 2 },
  };
  const items = ['Primary care', medical, health, health, health].map((service) => ({
    service,
    allowed: 100,
  }));
  assert.deepEqual(
    estimateCare(p, items).parts.map((v) => v.owe),
    [0, 20, 0, 0, 30],
  );
  assert.equal(estimateCare(p, [items[0]], 0, 0, 1, 1).owe, 40);
  assert.equal(shortlist('RI', '44007', 2027, ['RI27-13']), '#RI/44007/2027/RI27-13');
  assert.equal(shortlist('RI', '44007', 2026, ['RI27-13']), null);
  assert.equal(shortlist('CT', '09001', 2027, ['RI27-13']), null);
});

import { readFileSync } from 'node:fs';
test('RIMAP contributions and the gap in state aid match the 2027 affordability table', () => {
  const rows = [100000, 120000].map((premium) => ({ plan: { metal: 'Silver', ehb: 1 }, premium }));
  const aid = (income) => federal2027(rows, 'RI', 1, income);
  assert.equal(aid(15959), null);
  const low = aid(23940);
  assert.equal(low.credit + low.stateCredit, 120000);
  const partial = aid(27930);
  assert.equal(partial.credit + partial.stateCredit, Math.round(120000 - 27930 / 12));
  for (const income of [31920, 63840]) assert.equal(aid(income).stateCredit, undefined);
  assert.equal(aid(65000).credit, 0);
  assert.equal(aid(65000).stateCredit, 22500);
  assert.equal(aid(90000).stateCredit, 0);
  assert.equal(aid(65000).variant, null);
});
test('HealthSource RI page 2 single-person examples stay within $4 of rounded monthly assistance', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/RI27/44007.json', import.meta.url)));
  for (const [income, ...published] of [
    [25000, 485, 622, 1327],
    [30000, 453, 589, 1294],
    [35000, 272, 408, 1113],
    [45000, 129, 265, 970],
    [55000, 22, 159, 864],
    [65000, 0, 0, 357],
  ]) {
    for (const [i, age] of [21, 40, 60].entries()) {
      const rows = localPlans(plans, '1', '', age, -1);
      const aid = federal2027(rows, 'RI', 1, income);
      assert.ok(Math.abs((aid.credit + (aid.stateCredit || 0)) / 100 - published[i]) < 4);
    }
  }
});

test('NJ cap includes the deductible, and unverified Silver designs cannot use standard benefits', () => {
  assert.deepEqual(estimateVisit('40% after deductible with $150 total cap', 500, 400, 500), {
    owe: 150,
    deductible: 150,
  });
  assert.deepEqual(estimateVisit('40% after deductible with $150 total cap', 500, 50, 500), {
    owe: 150,
    deductible: 50,
  });
  const p = {
    ...plan,
    id: 'NJ27-50697',
    metal: 'Silver',
    unverifiedCSR: true,
    examples: [8000, 1200, 400],
    ehb: 1,
    benefits: { 'Primary care': '$50' },
  };
  const row = applySavings({ plan: p, premium: 50000 }, { credit: 10000, variant: '06' }, -1);
  assert.equal(row.premium, 40000);
  assert.equal(applySavings({ plan: p, premium: 50000 }, { credit: 10000, variant: '06' }, 0).total, null);
  assert.equal(estimateCare(row.plan, [{ service: 'Primary care', allowed: 100 }]), null);
  assert.equal(shortlist('NJ', '34001', 2027, [p.id]), '#NJ/34001/2027/NJ27-50697');
  assert.equal(shortlist('NJ', '34001', 2026, [p.id]), null);
});

import { applies, buildExamples, buildServices } from '../site/us/examples.mjs';
test('County rates win over samples, and samples never become plan matches', () => {
  const p = { id: 'id', ded: [5000], max: [7500], benefits: { 'Primary care': '30% after deductible' } };
  const codes = { 99213: ['Primary care', 'Established visit'] };
  const sample = { 99213: [120, 6, 'states', 100, 130] };
  const file = {
    products: ['id'],
    carrier: 'Local',
    prices: { 99213: [80, 4] },
    related: { 99213: [70, 3] },
  };
  const example = (files, samples = sample) => buildExamples([p], files, samples, codes)[0]?.[1][0];
  const single = buildServices([p], [file], sample, codes)[0][1][0];
  assert.equal(single.qty, 1);
  assert.equal(single.localRates.get('id').amount, 70);
  const sparse = { ...file, prices: { 99213: [80, 2] } };
  assert.deepEqual(buildServices([p], [sparse], {}, codes), []);
  const fallback = buildServices([p], [sparse], sample, codes)[0][1][0];
  assert.equal(fallback.allowed, 120);
  assert.ok(fallback.nonlocal);
  assert.equal(fallback.localRates.size, 0);
  assert.deepEqual(buildServices([{ ...p, benefits: {} }], [], sample, codes), []);
  const local = example([file]);
  assert.equal(local.qty, 2);
  assert.equal(local.nonlocal, false);
  assert.equal(local.localRates.get('id').amount, 70);
  const pooled = example([{ ...file, benchmarkOnly: true, carrier: 'Sanford county benchmark' }]);
  assert.equal(pooled.nonlocal, false);
  assert.equal(pooled.allowed, 70);
  assert.equal(pooled.localRates.size, 0);
  assert.match(pooled.reference, /Sanford county benchmark/);
  const borrowed = example([]);
  assert.equal(borrowed.nonlocal, true);
  assert.equal(borrowed.localRates.size, 0);
  assert.match(borrowed.reference, /Multi-state sample/);
  assert.equal(estimateCare(p, [borrowed, borrowed]).owe, 240);
  assert.equal(example([{ ...file, prices: { 99213: [50, 1] } }]).allowed, 120);
  assert.equal(example([], {}), undefined);
  assert.deepEqual(buildExamples([{ ...p, benefits: {} }], [], sample, codes), []);
  const capped = { ...p, limits: { 'Primary care': { unit: 'Visit(s) per Year', quantity: 1 } } };
  assert.deepEqual(buildExamples([capped], [], sample, codes), []);
  assert.equal(buildExamples([capped], [], sample, codes, true)[0][1][0].allowed, 120);
});

test('Vermont marketplace premiums, Silver assistance and individual visit allowances', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/VT27/50007.json', import.meta.url)));
  const rows = localPlans(plans, '1', '', [39], -1);
  const p = rows.find((row) => row.plan.id === 'VT27-22');
  assert.equal(p.premium, 129913);
  assert.equal(price(p.plan, '1', 64, -1, 7).premium, 365056);
  assert.equal(shortlist('VT', '50007', 2027, ['VT27-22']), '#VT/50007/2027/VT27-22');
  assert.equal(shortlist('VT', '50007', 2026, ['VT27-22']), null);
  const aid = federal2027(rows, 'VT', 1, 28000);
  assert.equal(aid.stateCredit, 3500);
  assert.equal(aid.variant, '05');
  assert.equal(federal2027(rows, 'VT', 1, 47880).stateCredit, 5985);
  assert.equal(federal2027(rows, 'VT', 1, 47881).stateCredit, 0);
  const silver = applySavings(p, aid, -1);
  assert.equal(silver.ded, 1350);
  const rx = { rules: new Map([[silver.plan.id, [['Tier 1', '001']]]]), allowed: 80 };
  assert.equal(estimateCare(silver.plan, [rx]).owe, 10);
  assert.equal(drugService(silver.plan, [['Tier 2', '000']]), null);
  assert.equal(drugService(silver.plan, [['Tier 1 · Check benefit', '000']]), null);
  assert.equal(drugService({ ...silver.plan, missingReduction: true }, [['Tier 1', '000']]), null);
  assert.equal(silver.plan.benefits['Primary care'], '$10');
  assert.equal(applySavings(p, aid, 0).care, null);
  const primary = { service: 'Primary care', allowed: 120 };
  const mh = { service: 'Outpatient mental health', allowed: 140 };
  assert.equal(estimateCare(silver.plan, [primary, mh, primary, mh]).owe, 10);
  assert.equal(estimateCare(silver.plan, [primary, mh, primary, { ...mh, member: 1 }], 0, 0, 2).owe, 0);
  const preferred = plans.find((p) => p.name.endsWith('Preferred Gold'));
  const familyVisits = [0, 1, 2, 3].flatMap((member) =>
    [primary, mh, primary, mh].map((item) => ({ ...item, member })),
  );
  assert.equal(estimateCare(preferred, familyVisits, 0, 0, 4).owe, 520);
  assert.equal(estimateCare(preferred, familyVisits, 3100, 3100, 4).owe, 80);
  const med = { service: 'Generic drugs', allowed: 4000 };
  const imaging = { service: 'Imaging', allowed: 20000 };
  const cdhp = plans.find((p) => p.id === 'VT27-12');
  assert.equal(estimateCare(cdhp, [med]).owe, 1750);
  assert.equal(estimateCare(cdhp, [med, imaging, imaging]).owe, 7500);
  assert.equal(estimateCare(cdhp, [med], 0, 1600).owe, 150);
});

test('New York household premiums and shared visit copays before the deductible', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/NY27/36061.json', import.meta.url)));
  const bronze = plans.find((p) => p.id === '11177NY0010001');
  const silver = plans.find((p) => p.id === '11177NY0040001');
  assert.equal(price(bronze, '4', 40, -1, 7).premium, 228502);
  const primary = { service: 'Primary care', allowed: 130 };
  const spec = { service: 'Specialist', allowed: 200 };
  const urgent = { service: 'Urgent care', allowed: 150 };
  assert.equal(estimateCare(bronze, [primary, spec, primary, spec]).owe, 375);
  assert.equal(estimateCare(bronze, [urgent, primary]).owe, 200);
  assert.equal(estimateCare(bronze, [primary, spec, primary, { ...spec, member: 1 }], 0, 0, 2).owe, 250);
  assert.equal(estimateCare(silver, [spec, primary]).owe, 195);
  assert.equal(estimateCare(silver, [primary], 0, 0, 1, 1).owe, 130);
  assert.equal(estimateCare(silver, [primary], 3750, 3750, 1, 1).owe, 30);
});

test('New York carrier rules stay separate from standard visit allowances', () => {
  const county = (fips) =>
    JSON.parse(readFileSync(new URL('../site/us/data/NY27/' + fips + '.json', import.meta.url))).plans;
  const nyc = county('36061');
  const primary = { service: 'Primary care', allowed: 120 };
  const specialist = { service: 'Specialist', allowed: 180 };
  const fidelis = nyc.find((p) => p.id === '25303NY0020001');
  const credited = estimateCare(fidelis, [primary, primary], 3710, 3710);
  assert.equal(credited.parts[0].deductible, 30);
  assert.equal(credited.owe, 70);
  const plus = nyc.find((p) => p.id === '91237NY0020078');
  assert.equal(estimateCare(plus, [specialist, primary, primary]).owe, 210);
  assert.equal(plus.ded[0], 2450);
  const bronzeLeaf = nyc.find((p) => p.id === '91237NY0020052');
  assert.equal(estimateCare(bronzeLeaf, [primary]).owe, 35);
  assert.equal(bronzeLeaf.max[0], 12000);
  assert.equal(estimateCare(bronzeLeaf, [{ service: 'Tier 3 drugs', allowed: 150 }], 4500, 4500).owe, 75);
  const mvp = county('36001').find((p) => p.id === '56184NY0150108');
  assert.equal(estimateCare(mvp, Array(4).fill(primary)).owe, 120);
  for (const plan of nyc) {
    for (const service of Object.keys(plan.benefits))
      assert.ok(estimateCare(plan, [{ service, allowed: 125 }]), plan.id + ' ' + service);
  }
});

test('Idaho uses carrier rates and per-member shared visit allowances', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/ID27/16001.json', import.meta.url)));
  const luke = plans.find((p) => p.id === '92170ID0170001');
  assert.equal(price(luke, '3', [40, 15, 0], -1).premium, 39888 + 25999 + 23877);
  const cat = plans.find((p) => p.earlyCopay);
  const primary = { service: 'Primary care', allowed: 130 };
  const urgent = { service: 'Urgent care', allowed: 150 };
  assert.equal(estimateCare(cat, [primary, urgent, primary, urgent]).owe, 240);
  assert.equal(estimateCare(cat, [primary, urgent, primary, { ...urgent, member: 1 }], 0, 0, 2).owe, 120);
  const reduced = plans.find((p) => p.id === '92170ID0170003');
  const row = applySavings(price(reduced, '3', 40, -1), { credit: 100, variant: '05' }, -1);
  assert.equal(row.ded, 1000);
  assert.equal(estimateCare(row.plan, [{ service: 'Specialist', allowed: 150 }]).owe, 30);
  const local = plans.find((p) => p.localId);
  assert.ok(shortlist('ID', '16001', 2027, [local.id, luke.id]));
  assert.equal(shortlist('ID', '16001', 2026, [local.id]), null);
  assert.equal(shortlist('PA', '42001', 2027, [local.id]), null);
  const missing = plans.find((p) => p.unverifiedCSR);
  const unavailable = applySavings(price(missing, '3', 40, -1), { credit: 100, variant: '05' }, -1);
  assert.equal(unavailable.plan.missingReduction, true);
  assert.equal(estimateCare(unavailable.plan, [primary]), null);
});

test('DC separates rate examples from premiums, shared visits and aggregate deductibles', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/DC27/11001.json', import.meta.url)));
  const find = (id) => plans.find((p) => p.id === id);
  const virtual = find('94506DC0390016');
  const mental = { service: 'Outpatient mental health', allowed: 180 };
  const visit = { service: 'Primary care', allowed: 150 };
  const base = price(virtual, '1', 40, -1);
  assert.equal(base.premium, null);
  assert.equal(base.total, null);
  assert.equal(estimateCare(virtual, [visit, mental]).owe, 180);
  const reduced = applySavings(base, { credit: 0, variant: '06' }, -1);
  assert.equal(estimateCare(reduced.plan, [mental, visit]).owe, 15);
  assert.equal(reduced.total, null);
  assert.equal(estimateCare(find('94506DC0390013'), [visit], 1800, 1800, 2).owe, 150);
  assert.equal(estimateCare(find('94506DC0390013'), [visit], 1800, 1800, 1).owe, 25);
  const silver = find('DC27-CF05');
  assert.equal(price(silver, '1', [40, 18, 12, 8, 4], -1).premium, 67777 + 3 * 45463);
  assert.equal(
    applySavings(price(silver, '1', 40, -1), { credit: 0, variant: '05' }, -1).plan.missingReduction,
    true,
  );
  assert.ok(shortlist('DC', '11001', 2027, [silver.id, virtual.id]));
  assert.equal(shortlist('DC', '11001', 2026, [silver.id]), null);
});

test('Maryland limits partial counties and applies state savings and Silver benefits', () => {
  const load = (fips) =>
    JSON.parse(readFileSync(new URL('../site/us/data/MD27/' + fips + '.json', import.meta.url))).plans;
  const wellpoint = load('24003').filter(p => p.id.startsWith('72545'));
  assert.equal(wellpoint.length, 10);
  for (const p of wellpoint) {
    assert.match(p.links['Summary of benefits'], /^https:\/\/sbc\.wellpoint\.com\//);
    assert.equal(p.referral, 'No');
    assert.ok(p.examples.every(Number.isInteger));
  }
  for (const [id, office, imaging] of [
    [1,'40% after deductible','40%'],[2,'$35','40%'],[4,'No Charge after deductible','No Charge'],
    [5,'$25','35%'],[6,'No Charge','30%'],[9,'$25','20%'],[10,'$20','40%'],
  ]) {
    const p = wellpoint.find(p => p.id === '72545MD001' + String(id).padStart(4,'0'));
    assert.equal(p.benefits['Primary care'],office);
    assert.equal(p.benefits['Outpatient mental health'],office);
    assert.equal(p.benefits.Imaging,imaging+' after deductible');
    if (id === 4) assert.ok(p.sharedVisits && p.freeVisits['Primary care'] === 3);
    if (id >= 9) assert.ok(p.unverifiedCSR);
  }
  const calvert = load('24009');
  assert.equal(localPlans(calvert, '2', '20610', 40, -1).length, 43);
  assert.equal(localPlans(calvert, '2', '21701', 40, -1).length, 33);
  const rows = localPlans(load('24510'), '1', '', 40, -1);
  const aid = federal2027(rows, 'MD', 1, 39900, [40]);
  assert.equal(aid.credit, Math.round(48981 - (39900 * 8.66) / 12));
  assert.equal(aid.variant, '04');
  assert.equal(aid.stateCredit, 7747);
  const young = localPlans(load('24510'), '1', '', 30, -1);
  assert.equal(federal2027(young, 'MD', 1, 39900, [30]).stateCredit, 16059);
  assert.equal(federal2027(rows, 'MD', 1, 63841, [40]), null);
  const plan = applySavings(
    rows.find((row) => row.plan.id === '90296MD0610018'),
    federal2027(rows, 'MD', 1, 31000, [40]),
    -1,
  ).plan;
  assert.deepEqual(plan.ded, [1125, 200]);
  assert.deepEqual(plan.max, [3300, 700]);
  assert.equal(plan.benefits['Primary care'], '$10');
});

import { checkLine, hsaProjection } from '../site/us/checks.mjs';

test('HSA room counts employer funds but not balances, with year and enrollment-specific limits', () => {
  const inputs = { deposit: 500000, employer: 100000, balance: 200000, rate: 2200 };
  assert.deepEqual(hsaProjection(2027, 1, inputs), {
    limit: 450000,
    room: 350000,
    eligible: 350000,
    excess: 150000,
    available: 650000,
    savings: 77000,
  });
  assert.equal(hsaProjection(2026, 1, inputs).limit, 440000);
  assert.equal(hsaProjection(2026, 2, inputs).limit, 875000);
  assert.equal(hsaProjection(2027, 4, inputs).limit, 900000);
  assert.equal(hsaProjection(2027, 1, { ...inputs, rate: null }).savings, null);
  assert.equal(hsaProjection(2027, 1, { ...inputs, deposit: -1 }), null);
  assert.equal(hsaProjection(2027, 1, { ...inputs, rate: 10001 }), null);
  assert.equal(hsaProjection(2027, 1, { ...inputs, employer: 450000 }).savings, 0);
  assert.equal(hsaProjection(2028, 1, inputs), null);
});

test('A single EOB line distinguishes plan pricing, billing and credits without assuming missing figures', () => {
  const line = {
    allowed: 10201,
    planPaid: 8000,
    share: 2201,
    deductible: 1000,
    balance: 1201,
    paid: 1000,
    code: '99213',
  };
  const ref = { estimate: 2201, quoted: 10201, expectedCode: '99213' };
  assert.deepEqual(checkLine(line, ref), { remaining: 1201, notes: [] });
  assert.deepEqual(checkLine({ ...line, share: null }, ref), { remaining: null, notes: [] });
  assert.equal(checkLine({ ...line, planPaid: null, balance: null }, ref).notes.length, 0);
  assert.equal(checkLine({ ...line, planPaid: 0 }, ref).notes.length, 1);
  const excess = checkLine({ ...line, paid: 2301, balance: 0 }, ref);
  assert.equal(excess.remaining, 0);
  assert.match(excess.notes[0], /credit or refund/);
  const bad = checkLine(
    { ...line, code: '99214', planPaid: 7900, deductible: 2301, balance: 1202 },
    { ...ref, quoted: 10800, estimate: 2200 },
  );
  assert.equal(bad.notes.length, 6);
  assert.match(bad.notes.join(' '), /\$0.01 above the remaining share/);
});

test('Same-day scopes use one professional benefit and only pair rates from a matching schedule', () => {
  const service = 'Outpatient surgery professional fee';
  const p = { id: 'plan', ded: [0], max: [9000], benefits: { [service]: '$60' } };
  const codes = { 45380: [service, 'Lower scope'], 43239: [service, 'Upper scope'] };
  const sample = { 45380: [215, 10, 'states'], 43239: [130, 9, 'states'] };
  const file = { products: ['plan'], carrier: 'Local', prices: { 45380: [190.1, 3], 43239: [120.2, 3] } };
  const scopes = (files, prices = sample) =>
    buildExamples([p], files, prices, codes).find(([name]) => name.includes('and upper endoscopy'))?.[1];
  const items = scopes([file]);
  assert.equal(items.length, 1);
  assert.equal(items[0].qty, 1);
  assert.equal(items[0].allowed, 310.3);
  assert.equal(items[0].localRates.get('plan').amount, 310.3);
  assert.equal(estimateCare(p, items).owe, 60);
  assert.equal(scopes([], {}), undefined);
  const mixed = scopes([{ ...file, prices: { 45380: [200, 3] } }])[0];
  assert.equal(mixed.allowed, 330);
  assert.equal(mixed.nonlocal, true);
  assert.equal(mixed.localRates.size, 0);
  assert.match(mixed.reference, /45380\+43239$/);
});

test('Connecticut standard designs price covered services separately from historical plan premiums', () => {
  const { plans, counties } = JSON.parse(
    readFileSync(new URL('../site/us/standards/CT2027.json', import.meta.url)),
  );
  const ct = JSON.parse(readFileSync(new URL('../site/us/data/CT.json', import.meta.url)));
  assert.deepEqual(Object.keys(counties), Object.keys(ct).sort());
  assert.equal(plans.length, 8);
  for (const p of plans) {
    assert.equal(Object.keys(p.benefits).length, 17);
    assert.ok(p.source.startsWith('https://agency.accesshealthct.com/'));
    for (const service of Object.keys(p.benefits)) {
      const result = estimateCare(p, [{ service, allowed: 400 }]);
      assert.ok(result && result.owe >= 0 && result.owe <= 400);
    }
  }
  assert.deepEqual(counties['09001'].ranges.Silver, [991, 1218]);
  assert.equal(counties['09015'].silver21, 779.51);
  const visits = Array.from({ length: 3 }, () => ({ service: 'Diagnostic X-ray', allowed: 1000 }));
  assert.equal(estimateCare(plans[0], visits).owe, 2040);
  assert.equal(estimateCare(plans[4], visits).owe, 75);
  assert.equal(
    estimateCare(
      plans[7],
      Array.from({ length: 20 }, () => visits[0]),
    ).owe,
    8500,
  );
});

import { program, withRewards } from '../site/us/rewards.mjs';

test('Rewards apply after care and savings without changing bills or pricing unknown plans', () => {
  const plan = { id: '70525AR0070264', issuer: 'Ambetter from Arkansas Health & Wellness' };
  const row = { plan, total: 150025, care: 1200.25, premium: 2500 };
  const run = (enabled, total = row.total) =>
    withRewards({ ...row, total }, 'AR', 2027, [17, 18, 47], enabled);
  assert.equal(run(false).total, row.total);
  assert.equal(run(true).reward.potential, 1000);
  assert.equal(run(true).total, 50025);
  assert.equal(run(true).care, row.care);
  assert.equal(run(true).premium, row.premium);
  assert.equal(run(true, 10000).total, 0);
  assert.equal(run(true, 10000).reward.credit, 10000);
  assert.equal(run(true, null).total, null);
  assert.equal(run(true, null).reward.credit, 0);
  const ca = program(
    { id: '67138CA0520029', issuer: 'Health Net HMO', name: 'Bronze 60 Ambetter HMO' },
    'CA',
    2027,
  );
  assert.equal(ca.value, 100);
  assert.equal(ca.estimated, true);
  assert.equal(program(plan, 'AR', 2026), null);
  assert.equal(program(plan, 'AL', 2027), null);
  assert.equal(program({ ...plan, id: '99999AR0000001' }, 'AR', 2027), null);
  assert.equal(program({ id: '23818NJ0010002', issuer: 'Oscar' }, 'NJ', 2027).value, 375);
});

test('Health Perks excludes unavailable activities by state and network', () => {
  const uhc = {
    issuer: 'UnitedHealthcare',
    id: '40220TX0080032',
    name: 'UHC Kelsey Seybold Bronze Copay Focus',
  };
  assert.equal(program(uhc, 'TX', 2027).value, 225);
  assert.equal(program({ ...uhc, name: 'UHC Other Copay Focus' }, 'TX', 2027).value, 275);
  assert.equal(program({ ...uhc, id: 'NJ27-60358' }, 'NJ', 2027).value, 225);
  assert.equal(program({ ...uhc, id: '54235NY0010001' }, 'NY', 2027), null);
  assert.equal(program({ ...uhc, issuer: 'Unrelated' }, 'TX', 2027), null);
});

import { videoVisits, videoComparison, annualComparison } from '../site/us/video.mjs';

test('Virtual care is matched to the exact service and Silver variant, and the yearly deductible is replayed', () => {
  const p = {
    id: 'example',
    ded: [100],
    max: [1000],
    benefits: { 'Primary care': '$20 after deductible', Specialist: '$50 after deductible' },
  };
  const terms = { plans: { 'example-01': { 'Primary care': 'Designated clinic' } } };
  const offers = videoVisits(terms, p);
  assert.deepEqual(offers, { 'Primary care': 'Designated clinic' });
  assert.equal(videoVisits(terms, { ...p, suffix: '04' }), null);
  assert.equal(videoVisits(terms, { ...p, missingReduction: true }), null);
  assert.equal(videoVisits(terms, { ...p, metal: 'Catastrophic' }), null);
  const visits = [
    { service: 'Primary care', allowed: 140 },
    { service: 'Specialist', allowed: 180 },
  ];
  const normal = videoComparison(p, visits, 1, null);
  const adjusted = videoComparison(p, visits, 1, offers);
  assert.equal(normal.result.owe, 170);
  assert.equal(adjusted.result.owe, 150);
  assert.equal(adjusted.videoSavings, 20);
  assert.deepEqual(adjusted.videoServices, ['Primary care']);
  assert.equal(p.benefits['Primary care'], '$20 after deductible');
  assert.equal(
    videoComparison(p, [...visits, { service: 'Lab tests', allowed: 99 }], 1, offers).result,
    null,
  );
  assert.equal(videoComparison(p, [visits[1]], 1, offers).videoSavings, undefined);
});

import { travelTerms } from '../site/us/travel.mjs';
test('Travel rules require the selected cost-sharing variant and never infer access from PPO status', () => {
  const file = {
    plans: { 'one-01': 0, 'one-04': 1 },
    terms: [
      ['Emergency only', ''],
      ['Participating providers', 'PPO'],
    ],
  };
  const p = { id: 'one', type: 'PPO' };
  assert.deepEqual(travelTerms(file, p), file.terms[0]);
  assert.deepEqual(travelTerms(file, { ...p, suffix: '04' }), file.terms[1]);
  assert.equal(travelTerms(file, { ...p, suffix: '05' }), null);
  assert.equal(travelTerms(file, { ...p, missingReduction: true }), null);
  assert.equal(travelTerms(null, p), null);
});

test('California retail tiers require a matching schedule and exclude medical and conditional preventive benefits', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/CA27/06107.json', import.meta.url)));
  const p = plans.find((p) => p.id === '40513CA0380004');
  const fill = (tier) => ({ allowed: 50, rules: new Map([[p.id, [[tier, '??0']]]]) });
  assert.equal(estimateCare(p, [fill('Tier 1')]).owe, 20);
  assert.equal(estimateCare({ ...p, benefits: {} }, [fill('Tier 1')]), null);
  assert.equal(estimateCare(p, [fill('Medical benefit · Tier 2')]), null);
  assert.equal(estimateCare(p, [fill('Check preventive benefits · Tier 1')]), null);
});

test('Verified retail tiers follow the exact Silver variant and reject mismatched summaries', () => {
  const read = (path) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url)));
  const p = read('WI/' + read('WI')['55137'][2]).plans.find((p) => p.id === '79475WI0550102');
  const item = { allowed: 100, rules: new Map([[p.id, [['TIER-TWO', '000']]]]) };
  const base = price(p, Object.keys(p.rates)[0], 40, -1);
  assert.equal(estimateCare(p, [item]).owe, 60);
  const silver = applySavings(base, { credit: 0, variant: '05' }, -1).plan;
  assert.equal(estimateCare(silver, [item]).owe, 40);
  assert.equal(estimateCare({ ...silver, links: p.links }, [item]), null);
  assert.equal(estimateCare({ ...p, missingReduction: true }, [item]), null);
  assert.equal(estimateCare({ ...p, links: {} }, [item]), null);
  assert.equal(estimateCare(p, [{ ...item, rules: new Map([[p.id, [['TIER-FIVE', '000']]]]) }]), null);
});

import { attachRetail, planDrugRules } from '../site/us/compare.mjs';
test('Alabama and Wyoming use separate numbered schedules for each variant', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  function plan(state, county, id) {
    const data = read('data/' + state + '/' + read('data/' + state)[county][2]);
    const p = data.plans.find((p) => p.id === id);
    attachRetail(p, read('rx/retail/' + state + '2027'));
    return p;
  }
  const fill = (p, tier, allowed = 100) => ({ allowed, rules: new Map([[p.id, [['TIER-' + tier, '000']]]]) });
  const al = plan('AL', '01061', '46944AL0370001');
  assert.equal(estimateCare(al, [fill(al, 'TWO')]).owe, 25);
  assert.equal(estimateCare(al, [fill(al, 'THREE')]).owe, 55);
  assert.equal(estimateCare(al, [fill(al, 'SIX')]).owe, 20);
  const wy = plan('WY', '56001', '11269WY0070014');
  assert.equal(estimateCare(wy, [fill(wy, 'ONE')]).owe, 8);
  assert.equal(estimateCare(wy, [fill(wy, 'FOUR')]).owe, 100);
  assert.equal(estimateCare(wy, [fill(wy, 'FOUR')], 3600).owe, 40);
  assert.equal(planDrugRules(wy, [['TIER-FOUR', '001']])[0][1], '101');
  assert.equal(planDrugRules({ ...wy, retail: null }, [['TIER-FOUR', '000']])[0][1], '?00');
  const standard = plan('WY', '56001', '11269WY0170018');
  const reduced = applySavings(
    price(standard, Object.keys(standard.rates)[0], 40, -1),
    { credit: 0, variant: '05' },
    -1,
  ).plan;
  assert.equal(estimateCare(reduced, [fill(reduced, 'FOUR')]), null);
  assert.equal(estimateCare(reduced, [fill(reduced, 'TWO')]).owe, 20);
});

import { familyGuide } from '../site/us/eligibility.mjs';
test('Family guide separates pregnancy size, local poverty levels and child age bands', () => {
  assert.match(familyGuide('AK', 1, null, 1)[0], /2 people · about \$5,072/);
  assert.match(familyGuide('HI', 1, null, 0)[0], /\$4,712/);
  assert.match(familyGuide('NM', 2, 0, 0)[1], /Ages 6–18.*240%.*Within/);
  assert.match(familyGuide('MN', 3, null, 0)[0], /under 2.*283%/);
  assert.match(familyGuide('FL', 2, null, 0)[1], /Ages 1–18.*210%/);
  assert.match(familyGuide('TX', 1, 2673.3, 0)[0], /Within/);
  assert.match(familyGuide('TX', 1, 2673.31, 0)[0], /Close/);
  assert.match(familyGuide('TX', 1, 2800, 0)[0], /Above/);
  assert.deepEqual(familyGuide('TX', 1.5, 500, 0), []);
  assert.deepEqual(familyGuide('TX', 2, 500, -1), []);
});

test('Adult income guide distinguishes limited pathways and age exceptions', () => {
  const tx = familyGuide('TX', 3, null, 0).join(' ');
  assert.match(tx, /Parents and caretaker relatives.*11%/);
  assert.doesNotMatch(tx, /Adults 19/);
  assert.match(familyGuide('ME', 2, null, 0).join(' '), /Adults 21–64.*133%.*Ages 19–20.*300%/);
  assert.match(familyGuide('GA', 1, null, 0).join(' '), /95%.*extra eligibility/);
});

import { attachHistorical } from '../site/us/compare.mjs';
test('HCSC standard summaries attach only to the matching historical plan and thresholds', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  for (const state of ['IL', 'NM']) {
    const schedules = read('standards/' + state + '2026');
    const ids = new Set();
    for (const file of new Set(Object.values(read('data/' + state)).map((row) => row[2]))) {
      const { year, plans } = read('data/' + state + '/' + file);
      for (const plan of plans) {
        for (const change of [
          { ded: [99999] },
          { max: [99999] },
          { suffix: '05' },
          { missingReduction: true },
        ]) {
          const wrong = { ...plan, ...change };
          attachHistorical(wrong, schedules, year);
          assert.ok(!wrong.hcsc);
        }
        attachHistorical(plan, schedules, 2027);
        assert.ok(!plan.hcsc);
        attachHistorical(plan, schedules, year);
        if (!plan.id.startsWith(state === 'IL' ? '36096' : '75605')) {
          assert.ok(!plan.hcsc);
          continue;
        }
        assert.ok(plan.hcsc);
        ids.add(plan.id);
        for (const service of Object.keys(plan.benefits)) {
          assert.ok(estimateCare(plan, [{ service, allowed: 200 }]), service);
        }
        const fill = (tier) => ({ rules: new Map([[plan.id, [[tier, '000']]]]), allowed: 100 });
        assert.equal(estimateCare(plan, [fill('Tier unknown')]), null);
        if (plan.id === '36096IL0810080') {
          assert.equal(estimateCare(plan, [fill('PREFERRED-GENERIC')]).owe, 100);
          assert.equal(estimateCare(plan, [fill('PREFERRED-GENERIC')], 750).owe, 10);
          assert.equal(estimateCare(plan, [fill('NON-PREFERRED-SPECIALTY')], 750).owe, 50);
        }
        if (plan.firstPrimaryCopay) {
          const visits = Array(4).fill({ service: 'Primary care', allowed: 100 });
          assert.equal(estimateCare(plan, visits).owe, 160);
          assert.equal(estimateCare(plan, [visits[0]], 0, 0, 1, 3).owe, 100);
        }
      }
    }
    assert.equal(ids.size, state === 'IL' ? 220 : 8);
  }
});

test('Insulin caps apply to matched 30-day fills including before the deductible', () => {
  for (const [id, cap] of [
    ['36096IL0810080', 35],
    ['75605NM0390072', 25],
  ]) {
    const plan = {
      id,
      hcsc: true,
      benefits: { 'Preferred brand drugs': '30% after deductible' },
      ded: [1000],
      max: [4000],
    };
    const quote = (name, met = 0) => {
      const rules = planDrugRules(plan, [['PREFERRED-BRAND', '001']], name);
      return estimateCare(plan, [{ rules: new Map([[id, rules]]), allowed: 100 }], met);
    };
    const insulin = '3 ML insulin glargine-yfgn 100 UNT/ML Pen Injector';
    assert.equal(quote(insulin).owe, cap);
    assert.equal(quote(insulin).parts[0].deductible, cap);
    assert.equal(quote(insulin, 1000).owe, Math.min(30, cap));
    assert.equal(quote('insulin pen needle').owe, 100);
    assert.equal(quote('3 ML insulin glargine 100 UNT/ML / lixisenatide 0.033 MG/ML').owe, 100);
  }
});

test('Moda schedules require both the ID and network to match', () => {
  const id = '39424OR1660002';
  const data = { network: 'Affinity', plans: [id] };
  assert.equal(applies(data, { id, name: 'Moda Health Affinity Bronze 9000' }), true);
  assert.equal(applies(data, { id, name: 'Moda Select Oregon Bronze 9000' }), false);
  assert.equal(applies(data, { id, name: 'Moda Pathways Bronze' }), false);
  assert.equal(
    applies({ ...data, network: 'ModaSelect' }, { id: 'ID27-local', name: 'Moda Select Idaho' }),
    false,
  );
});

test('Colorado 2027 services use the right setting, deductible and network', () => {
  const plans = ['08031', '08077'].flatMap(
    (id) => JSON.parse(readFileSync(new URL('../site/us/data/CO27/' + id + '.json', import.meta.url))).plans,
  );
  const plan = plans.find((p) => p.id === '97879CO0350002');
  assert.deepEqual(plan.examples, [2860, 400, 2400]);
  assert.ok(plan.designatedNetwork);
  const cost = (service, met = 0) => estimateCare(plan, [{ service, allowed: 1000 }], met)?.owe;
  assert.equal(cost('Lab tests'), 30);
  assert.equal(cost('Lab tests (hospital)'), 80);
  assert.equal(cost('Imaging'), 1000);
  assert.equal(cost('Imaging', 5250), 300);
  assert.equal(cost('Imaging (hospital)', 5250), 350);
  assert.equal(cost('X-rays'), undefined);
  assert.equal(cost('Inpatient hospital stay'), undefined);
  const anthem = plans.find((p) => p.id === '76680CO0220074');
  assert.equal(estimateCare(anthem, [{ service: 'Outpatient mental health', allowed: 160 }]).owe, 0);
});

test('Colorado prices early visits per person and keeps county examples out of rankings', () => {
  const { plans, reference40 } = JSON.parse(
    readFileSync(new URL('../site/us/data/CO27/08031.json', import.meta.url)),
  );
  assert.deepEqual(reference40, [44821, 55057, 56486]);
  const anthem = plans.find((p) => p.id === '76680CO0220053');
  assert.equal(price(anthem, '3', 40, -1).total, null);
  const visit = { service: 'Primary care', allowed: 180 };
  assert.equal(estimateCare(anthem, Array(4).fill(visit)).owe, 330);
  assert.equal(estimateCare(anthem, [visit], 0, 0, 1, 3).owe, 180);
  assert.equal(estimateCare(anthem, [visit, visit, visit, { ...visit, member: 1 }], 0, 0, 2).owe, 200);
});

test('Maine Clear Choice keeps sample premiums separate and prices covered visits through the limit', () => {
  const data = JSON.parse(readFileSync(new URL('../site/us/standards/ME2027.json', import.meta.url)));
  assert.equal(Object.keys(data.counties).length, 16);
  assert.equal(data.silver.length, 6);
  assert.equal(data.plans.length, 7);
  for (const p of data.plans) {
    assert.equal(p.rates, undefined);
    for (const service of Object.keys(p.benefits)) {
      const item = { service, allowed: 300 };
      const first = estimateCare(p, [item]);
      assert.ok(Number.isFinite(first.owe));
      if (p.freeVisits[service]) {
        assert.equal(first.owe, 0);
        assert.equal(estimateCare(p, [item, item]).owe, Number(p.benefits[service].slice(1)));
      }
    }
    assert.equal(estimateCare(p, [{ service: 'Emergency room', allowed: 50000 }]).owe, p.max[0]);
  }
});

test('Colorado retail estimates follow the summary, tier and prescription deductible', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + name + '.json', import.meta.url)));
  const plans = new Map();
  for (const county of Object.keys(read('CO'))) {
    for (const p of read('CO27/' + county).plans) if (/^(76680|11555|97879)CO/.test(p.id)) plans.set(p.id, p);
  }
  const fill = (plan, tier, met = 0) =>
    estimateCare(plan, [{ allowed: 100, rules: new Map([[plan.id, [[tier, '000']]]]) }], met, met)?.owe;
  let verified = 0;
  for (const p of plans.values()) {
    if (!p.links['Summary of benefits']) {
      assert.equal(fill(p, 'Tier 2'), undefined);
      continue;
    }
    verified++;
    for (let i = 1; i <= 5; i++) assert.ok(Number.isFinite(fill(p, 'Tier ' + i)), p.id + ' tier ' + i);
    for (const tier of ['Not covered', 'Medical service drug', 'Tier 6'])
      assert.equal(fill(p, tier), undefined);
    for (const change of [{ links: {} }, { suffix: '05' }, { missingReduction: true }])
      assert.equal(fill({ ...p, ...change }, 'Tier 2'), undefined);
  }
  assert.equal(verified, 87);
  assert.equal(plans.size, 89);
  const rmhp = plans.get('97879CO0420051');
  assert.equal(fill(rmhp, 'Tier 2'), 25);
  assert.equal(fill(rmhp, 'Tier 3'), 100);
  assert.equal(fill(rmhp, 'Tier 3', 4500), 40);
  assert.equal(fill(plans.get('11555CO0020055'), 'Tier 2', 8000), 35);
  const anthem = plans.get('76680CO0220020');
  assert.ok(anthem.level1Pharmacy);
  assert.equal(fill(anthem, 'Tier 2'), 30);
});

test('Kaiser Colorado uses only reviewed 2027 retail terms and applies the right deductible', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/CO27/08031.json', import.meta.url)));
  const plan = plans.find((p) => p.id === '21032CO0410073');
  const fill = (tier) => ({ allowed: 100, rules: new Map([[plan.id, [[tier, '000']]]]) });
  const generic = fill('Generic (preferred generic)');
  assert.equal(estimateCare(plan, [generic]).owe, 100);
  assert.equal(estimateCare(plan, [generic], 6500, 6500).owe, 35);
  assert.equal(estimateCare(plan, [fill('MSD (medical office)')]), null);
  assert.equal(estimateCare({ ...plan, links: {} }, [generic]), null);
  assert.equal(estimateCare(plan, [{ service: 'Imaging', allowed: 500 }], 6500, 6500).owe, 175);
});

test('Ambetter only applies verified historical summaries to matching standard plans', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  for (const state of ['IL', 'KY']) {
    const schedules = read('standards/' + state + '2026');
    const found = new Set();
    for (const file of new Set(Object.values(read('data/' + state)).map((row) => row[2]))) {
      const { year, plans } = read('data/' + state + '/' + file);
      for (const plan of plans) {
        if (!schedules.ambetter[plan.id]) continue;
        found.add(plan.id);
        for (const change of [{ ded: [1] }, { max: [1] }, { suffix: '04' }, { missingReduction: true }]) {
          const wrong = { ...plan, ...change };
          attachHistorical(wrong, schedules, year);
          assert.ok(!wrong.ambetter2026);
        }
        attachHistorical(plan, schedules, 2027);
        assert.ok(!plan.ambetter2026);
        attachHistorical(plan, schedules, year);
        assert.ok(plan.ambetter2026 && !plan.hcsc);
        assert.equal(
          plan.links['Summary of benefits'],
          'https://api.centene.com/SBC/2026/' + plan.id + '-01.pdf',
        );
        for (const service of Object.keys(plan.benefits)) {
          assert.ok(estimateCare(plan, [{ service, allowed: 200 }]), service);
        }
        const fill = (tier) => ({ rules: new Map([[plan.id, [[tier, '000']]]]), allowed: 100 });
        if (plan.id === '72001KY0020003') {
          assert.equal(estimateCare(plan, [fill('PREFERREDGENERIC')]).owe, 3);
          assert.equal(estimateCare(plan, [fill('GENERIC')]).owe, 30);
        }
        if (plan.id === '27833IL0140074') {
          const item = fill('NON-PREFERREDGENERIC-NON-PREFERREDBRAND');
          assert.equal(estimateCare(plan, [item]).owe, 100);
          assert.equal(estimateCare(plan, [item], 6000, 6000).owe, 80);
        }
      }
    }
    assert.equal(found.size, state === 'KY' ? 16 : 11);
  }
});

test('Highmark regional schedules price all 120 standard and 72 reduced designs', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + name + '.json', import.meta.url)));
  const plans = new Map();
  for (const county of Object.keys(read('PA'))) {
    for (const plan of read('PA27/' + county).plans) {
      if (/^(33709|79962)PA/.test(plan.id)) plans.set(plan.id, plan);
    }
  }
  assert.equal(plans.size, 120);
  for (const plan of plans.values()) assert.match(pharmacyLink(plan)[1], /highmark.com\/member\//);
  let reduced = 0;
  for (const plan of plans.values()) {
    const designs = [plan];
    for (const variant of Object.keys(plan.variants || {})) {
      const result = applySavings(
        price(plan, Object.keys(plan.rates)[0], 40, -1),
        { credit: 0, variant },
        -1,
      );
      assert.equal(result.plan.links['Highmark plan guide'], plan.variants[variant].summary);
      assert.ok(result.max <= plan.max[0]);
      designs.push(result.plan);
      reduced++;
    }
    for (const p of designs) {
      assert.equal(Object.keys(p.benefits).length, 14);
      for (const service of Object.keys(p.benefits)) {
        const item = { service, allowed: 500 };
        for (const members of [1, 2]) {
          const estimate = estimateCare(p, [item], 0, 0, members);
          assert.ok(estimate && estimate.owe >= 0 && estimate.owe <= 500, p.id + ' ' + service);
        }
      }
    }
  }
  assert.equal(reduced, 72);
  const ne = plans.get('79962PA0270003');
  assert.equal(ne.benefits['Primary care'], '$55');
  assert.equal(ne.standardTier['Primary care'], '$65');
  assert.equal(ne.variants['04'].ded[0], 3000);
  assert.equal(ne.variants['06'].benefits['Primary care'], '$1');
  const virtual = plans.get('33709PA1630008');
  const items = [{ service: 'Specialist', allowed: 200 }];
  assert.equal(videoComparison(virtual, items, 1, videoVisits(null, virtual)).videoSavings, 35);
  assert.equal(videoVisits(null, ne), null);
});

test('Nevada Kaiser and Imperial use on-exchange records and separate Silver reductions', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/data/NV27/' + name + '.json', import.meta.url)));
  const plans = new Map();
  for (const f of ['32031', '32003'])
    for (const p of read(f).plans) if (/^(41094|43314)NV/.test(p.id)) plans.set(p.id, p);
  assert.equal(plans.size, 17);
  let count = 0;
  for (const base of plans.values()) {
    for (const variant of ['', ...Object.keys(base.variants || {})]) {
      count++;
      const plan = variant ? applySavings({ plan: base }, { variant, credit: 0 }, -1).plan : base;
      const key = plan.id + '-' + (variant || '01');
      if (key === '41094NV0030072-01') {
        assert.match(plan.links['Plan contract'], /on-silver-6500-nv-en[.]pdf$/);
        assert.deepEqual(plan.examples, [null, null, null]);
        assert.equal(videoVisits(null, plan)['Urgent care'], 'Teladoc general medical urgent care');
        assert.equal(estimateCare(plan, [{ service: 'Urgent care', allowed: 120 }]).owe, 50);
      } else {
        assert.ok(plan.links['Summary of benefits'].includes(key));
        assert.ok(plan.examples.every((x) => x > 0));
        assert.ok(plan.summaryApprovals['Outpatient facility fee']);
        assert.equal(videoVisits(null, plan), null);
      }
      for (const service of Object.keys(plan.benefits)) {
        const estimate = estimateCare(plan, [{ service, allowed: 200 }]);
        assert.ok(estimate && estimate.owe >= 0 && estimate.owe <= 200, key + ' ' + service);
      }
      assert.equal(plan.family.max[0][0], plan.max[0]);
      assert.equal(plan.family.ded[0][0], plan.ded[0]);
    }
  }
  assert.equal(count, 38);
  const imperial = plans.get('43314NV0010002');
  assert.deepEqual(
    ['04', '05', '06'].map((k) => imperial.variants[k].ded[0]),
    [6000, 1300, 300],
  );
  assert.equal(imperial.variants['04'].benefits.Specialist, '$80');
  assert.equal(plans.get('41094NV0030047').benefits['Primary care'], '$5 after deductible');
  assert.match(plans.get('41094NV0030026').summaryApprovals.Imaging, /Some procedures/);
});

test('Nevada CareSource uses the correct summary and tier for each 2027 marketplace variant', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const mapping = read('rx/2027/NV');
  const plans = read('data/NV27/32003').plans.filter((p) => p.id.startsWith('35107NV'));
  let count = 0;
  for (const base of plans) {
    const list = read('rx/2027/' + mapping[base.id]);
    assert.deepEqual(list.sources, ['https://fm.formularynavigator.com/jsonFiles/publish/62/308/drugs.json']);
    assert.ok(list.rows.length > 3400);
    const generic = list.rows.filter((row) => row[2] === '251872').map((row) => list.rules[row[1]]);
    assert.deepEqual(generic, [['GENERIC', '001']]);
    for (const variant of ['', ...Object.keys(base.variants || {})]) {
      const plan = variant ? applySavings({ plan: base }, { variant, credit: 0 }, -1).plan : base;
      count++;
      const fill = (p, entries) =>
        estimateCare(p, [{ rules: new Map([[p.id, entries]]), allowed: 500 }])?.owe;
      assert.equal(fill({ ...plan, links: {} }, generic), undefined);
      assert.equal(fill({ ...plan, missingReduction: true }, generic), undefined);
      assert.equal(fill(plan, [['GENERIC-BRAND', '000']]), undefined);
      for (const [tier, flags] of list.rules) {
        if (tier !== 'GENERIC-BRAND')
          assert.ok(Number.isFinite(fill(plan, [[tier, flags]])), plan.id + ' ' + tier);
      }
      assert.equal(plan.examples.length, 3);
      assert.equal(plan.family.max[0][1], plan.max[0] * 2);
      assert.ok(estimateCare(plan, [{ service: 'Primary care', allowed: 200 }]));
      if (plan.id === '35107NV0010004' && (!variant || variant === '06')) {
        assert.equal(fill(plan, generic), variant ? 2 : 10);
        if (!variant) {
          const rules = planDrugRules(
            plan,
            [['PREFERRED BRAND', '001']],
            'insulin glargine 100 UNT/ML Injectable Solution',
          );
          assert.equal(fill(plan, rules), 35);
          assert.equal(fill(plan, [['PREFERRED BRAND', '001']]), 500);
        }
      }
    }
  }
  assert.equal(count, 34);
});

test('Ambetter 2027 matches five retail tiers to each NV and PA benefit summary', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + name + '.json', import.meta.url)));
  const plans = new Map();
  for (const state of ['NV', 'PA']) {
    for (const county of Object.keys(read(state))) {
      for (const p of read(state + '27/' + county).plans) {
        if (/^(45142NV|15983PA)/.test(p.id)) plans.set(p.id, p);
      }
    }
  }
  assert.equal(plans.size, 26);
  let total = 0;
  for (const base of plans.values()) {
    const row = price(base, Object.keys(base.rates)[0], 40, -1);
    for (const variant of [null, ...Object.keys(base.variants || {})]) {
      const p = variant ? applySavings(row, { credit: 0, variant }, -1).plan : base;
      total++;
      assert.equal(Object.keys(p.benefits).length, 20);
      for (const service of Object.keys(p.benefits)) {
        assert.ok(estimateCare(p, [{ service, allowed: 200 }]), p.id + service);
      }
      const fill = (tier) => ({ rules: new Map([[p.id, [[tier, '000']]]]), allowed: 100 });
      for (const tier of [
        'PREFERREDGENERIC',
        'GENERIC',
        'PREFERREDBRAND',
        'NON-PREFERREDGENERIC-NON-PREFERREDBRAND',
        'SPECIALTYDRUGS',
      ]) {
        assert.ok(estimateCare(p, [fill(tier)]), p.id + tier);
        assert.equal(estimateCare({ ...p, links: {} }, [fill(tier)]), null);
      }
      if (p.id === '45142NV0010002' && !variant) {
        assert.equal(estimateCare(p, [fill('GENERIC')]).owe, 15);
        assert.equal(estimateCare(p, [fill('SPECIALTYDRUGS')]).owe, 100);
        assert.equal(estimateCare(p, [fill('SPECIALTYDRUGS')], p.ded[0], p.ded[0]).owe, 0);
      }
      if (p.id === '15983PA0010002') {
        assert.equal(estimateCare(p, [fill('PREFERREDBRAND')]).owe, 30);
        assert.equal(
          estimateCare(p, [fill('NON-PREFERREDGENERIC-NON-PREFERREDBRAND')], p.ded[0], p.ded[0]).owe,
          25,
        );
      }
    }
  }
  assert.equal(total, 56);
});

test('Louisiana Blue matches the pharmacy design, formulation and exact summary', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const data = read('data/LA/' + read('data/LA')['22001'][2]);
  const schedules = read('rx/retail/LA2027');
  const plans = data.plans;
  for (const p of plans) attachRetail(p, schedules);
  const two = plans.find((p) => p.id === '19636LA0220012');
  const three = plans.find((p) => p.id === '19636LA0220005');
  const four = plans.find((p) => p.id === '19636LA0220017');
  function cost(p, label, name, allowed = 100) {
    const rules = new Map([[p.id, planDrugRules(p, [[label, '001']], name)]]);
    return estimateCare(p, [{ allowed, rules }], p.ded.at(-1))?.owe;
  }
  const generic = 'pantoprazole 20 MG Delayed Release Oral Tablet';
  assert.equal(cost(two, 'GENERIC-SPECIALTY', generic), 40);
  assert.equal(cost(two, 'BRAND-SPECIALTY', 'apixaban 5 MG Oral Tablet [Eliquis]'), 60);
  assert.equal(cost(two, 'BRAND-SPECIALTY', 'raltegravir 400 MG Oral Tablet [Isentress]'), undefined);
  assert.equal(cost(three, 'GENERIC-BRAND', generic), 15);
  assert.equal(cost(three, 'GENERIC-BRAND', 'apixaban 5 MG Oral Tablet [Eliquis]', 3000), 500);
  assert.equal(cost(three, 'GENERIC-BRAND', generic + ' [Protonix]'), undefined);
  assert.equal(cost(three, 'GENERIC-BRAND', 'pantoprazole 40 MG Injection'), undefined);
  assert.equal(cost(four, 'GENERIC-PREFERRED-BRAND', generic), 25);
  assert.equal(cost(four, 'ZERO-COST-SHARE-PREVENTIVE', generic), undefined);
  assert.equal(cost({ ...four, links: {} }, 'GENERIC-PREFERRED-BRAND', generic), undefined);
  const silver = plans.find((p) => p.id === '97176LA0340010');
  const reduced = applySavings(
    price(silver, Object.keys(silver.rates)[0], 40, -1),
    { credit: 0, variant: '06' },
    -1,
  ).plan;
  assert.equal(cost(reduced, 'GENERIC-BRAND', generic), 7);
});

test('Kaiser retail estimates follow the regional guide and variant, keeping mixed benefits unpriced', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const plans = new Map();
  for (const state of ['GA', 'DC', 'MD']) {
    for (const county of Object.keys(read('data/' + state))) {
      for (const p of read('data/' + state + '27/' + county).plans) {
        if (/^(89942GA|90296MD|94506DC)/.test(p.id)) plans.set(p.id, p);
      }
    }
  }
  assert.equal(plans.size, 45);
  let schedules = 0;
  for (const base of plans.values()) {
    const state = base.id.slice(5, 7);
    const mapping = read('rx/2027/' + state);
    const data = read('rx/2027/' + mapping[base.id]);
    const row = price(base, Object.keys(base.rates)[0], 40, -1);
    for (const variant of [null, ...Object.keys(base.variants || {})]) {
      const p = variant ? applySavings(row, { credit: 0, variant }, -1).plan : base;
      schedules++;
      const fill = (tier) => ({ allowed: 1000, rules: new Map([[p.id, planDrugRules(p, [[tier, '000']])]]) });
      const labels = [...new Set(data.rules.map(([tier]) => tier))];
      for (const label of labels) {
        const item = fill(label);
        if (
          label.includes('/') ||
          !label.startsWith('Tier ') ||
          label.includes('preventive') ||
          (p.id === '94506DC0390010' && label.includes('specialty'))
        ) {
          assert.equal(estimateCare(p, [item]), null);
          continue;
        }
        assert.ok(estimateCare(p, [item]), p.id + label);
        assert.equal(estimateCare({ ...p, links: {} }, [item]), null);
        if (variant) assert.equal(estimateCare({ ...p, links: base.links }, [item]), null);
        if (p.id === '90296MD0610001' && label.includes('preferred brand'))
          assert.equal(estimateCare(p, [item]).owe, 55);
        if (p.id === '90296MD0610001' && label.includes('specialty'))
          assert.equal(estimateCare(p, [item]).owe, 300);
        if (state === 'GA' && label.includes('specialty'))
          assert.match(item.rules.get(p.id)[0][2], /exception process/);
      }
    }
  }
  assert.equal(schedules, 87);
});

test('Blue Cross NC lists restrictions but estimates only reviewed uniform retail tiers', () => {
  const read = (name) => JSON.parse(readFileSync(new URL('../site/us/' + name + '.json', import.meta.url)));
  const plans = new Map();
  for (const [, , key] of Object.values(read('data/NC'))) {
    for (const p of read('data/NC/' + key).plans) if (p.id.startsWith('11512NC')) plans.set(p.id, p);
  }
  assert.equal(plans.size, 166);
  const mapping = read('rx/NC');
  const lists = new Set([...plans.keys()].map((pid) => mapping[pid]));
  assert.equal(lists.size, 1);
  const list = read('rx/' + [...lists][0]);
  assert.equal(list.year, 2027);
  assert.equal(list.rows.length, 4223);
  assert.equal(list.sources.length, 2);
  assert.equal(list.rules.length, 8);
  const [, index] = list.rows.find(([, , code]) => code === '251872');
  assert.deepEqual(list.rules[index], ['GENERIC-BRAND-SPECIALTY', '000']);
  const restricted = list.rules.find(([, flags]) => flags === '111');
  let priced = 0;
  for (const p of plans.values()) {
    const rules = planDrugRules(p, [restricted]);
    assert.equal(rules[0][1], '111');
    const item = { allowed: 100, rules: new Map([[p.id, rules]]) };
    const estimate = estimateCare(p, [item]);
    if (!estimate) {
      assert.match(rules[0][2], /without a specific tier/);
      continue;
    }
    priced++;
    assert.equal(estimate.owe, 100);
    assert.equal(estimateCare(p, [item], 8680, 8680).owe, 20);
    assert.equal(estimateCare({ ...p, links: {} }, [item]), null);
    assert.equal(estimateCare({ ...p, benefits: { ...p.benefits, 'Specialty drugs': '$50' } }, [item]), null);
  }
  assert.equal(priced, 13);
});

test('UHC retail costs require the correct plan, variant and published tier', () => {
  const read = (file, id) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + file + '.json', import.meta.url))).plans.find(
      (p) => p.id === id,
    );
  const ny = read('NY27/36061', '54235NY0010001');
  const quote = (plan, tier) =>
    estimateCare(plan, [{ rules: new Map([[plan.id, [['Tier ' + tier, '000']]]]), allowed: 100 }]);
  assert.equal(quote(ny, 1).owe, 10);
  assert.equal(quote(ny, 4), null);
  assert.equal(quote({ ...ny, links: {} }, 1), null);
  const md = read('MD27/24510', '72375MD0070032');
  const variant = applySavings(price(md, '1', 40, -1), { variant: '05', credit: 0 }, -1).plan;
  assert.equal(quote(variant, 2).owe, 6);
  assert.equal(quote(variant, 3).owe, 100);
  assert.equal(quote({ ...variant, links: md.links }, 2), null);
  assert.equal(quote({ ...variant, missingReduction: true }, 2), null);
});

test('Select Health replaces Idaho chart amounts and applies the matching Silver documents', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/ID27/16001.json', import.meta.url)));
  const p = plans.find((p) => p.previousId === 'ID27-8ef1b8df71b0');
  assert.equal(p.id, '26002ID0010012');
  const reduced = applySavings(price(p, '3', 40, -1), { credit: 0, variant: '05' }, -1).plan;
  assert.deepEqual(reduced.ded, [2500, 250]);
  assert.deepEqual(reduced.max, [3500]);
  assert.equal(reduced.links['Member payment summary'], p.variants['05'].payment);
  assert.equal(reduced.links['Summary of benefits'], p.variants['05'].summary);
  const fill = { service: 'Tier 4 drugs', allowed: 150 };
  assert.equal(estimateCare(reduced, [fill]).owe, 150);
  assert.equal(estimateCare(reduced, [fill], 250).owe, 30);
  const blue = plans.find((p) => p.id.startsWith('61589') && p.ded[0] === 5500);
  assert.equal(estimateCare(blue, [{ service: 'Preferred brand drugs', allowed: 75 }], 1100).owe, 30);
  assert.equal(estimateCare(blue, [{ service: 'Preferred specialty drugs', allowed: 1000 }], 1100).owe, 300);
});

import { householdRates, quote } from '../site/us/benchmarks.mjs';
import { benchmarkSavings2027 } from '../site/us/compare.mjs';

test('2027 reference prices respect county ZIP, age bands and published family examples', () => {
  const load = (state) =>
    JSON.parse(readFileSync(new URL('../site/us/premiums/' + state + '2027.json', import.meta.url)));
  const { curve, counties } = load('MA');
  const county = counties['25003'];
  assert.equal(householdRates(curve, county, [40]), null);
  assert.equal(householdRates(curve, county, [40], '99999'), null);
  assert.deepEqual(householdRates(curve, county, [40], '01008'), [45515, 72973]);
  const il = load('IL');
  const cook = il.counties['17031'];
  assert.deepEqual(householdRates(il.curve, cook, [21]), [32260, 44470, 38804, 44008]);
  assert.deepEqual(
    householdRates(il.curve, cook, [40]),
    [32260, 44470, 38804, 44008].map((x) => Math.round((x * 1278) / 1000)),
  );
  assert.deepEqual(householdRates(il.curve, il.counties['17111'], [21, 21]), [66158, 108878, 92920]);
  const mn = load('MN');
  const rates = (ages) => householdRates(mn.curve, mn.counties['27001'], ages);
  assert.equal(rates([40])[1], 57302);
  assert.equal(rates([2, 40])[1], 99897);
  assert.deepEqual(rates([40, 12, 7, 4, 0]), rates([40, 12, 7, 4]));
  assert.equal(rates([65]), null);
  assert.equal(benchmarkSavings2027(57302, 'MN', 1, 31920).credit, 39267);
});

test('Personal quote calculations require explicit care and premium and never reapply credits', () => {
  assert.deepEqual(quote('0', '0', ''), { annual: 0, total: 0, high: null });
  assert.deepEqual(quote('100.25', '30', '500'), { annual: 120300, total: 123300, high: 170300 });
  for (const args of [
    ['', '0', ''],
    ['0', '', ''],
    ['-1', '3', ''],
    ['1', '200', '100'],
    ['2.999', '1', ''],
  ])
    assert.equal(quote(...args), null);
});

import { ncDirectory, tierDirectory, drugService } from '../site/us/compare.mjs';

test('Blue Cross NC confirmed tiers use only the matching drug list, year and schedule', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const schedules = read('rx/retail/NC2027');
  const seen = new Set();
  const entry = [['GENERIC-BRAND-SPECIALTY', '111']];
  for (const [, , hash] of Object.values(read('data/NC'))) {
    for (const plan of read('data/NC/' + hash).plans) {
      if (!plan.id.startsWith('11512NC') || seen.has(plan.id)) continue;
      attachRetail(plan, schedules);
      assert.ok(plan.retail);
      const key = ncDirectory(plan, entry);
      if (!key) continue;
      seen.add(plan.id);
      const item = { allowed: 250, rules: new Map([[plan.id, entry]]) };
      assert.equal(estimateCare(plan, [item]), null);
      const scenarios = plan.retail.charges.map(
        (_, i) => estimateCare(plan, Array(12).fill({ ...item, ncTiers: { [key]: i + 1 } })).owe,
      );
      const annual = annualComparison(plan, Array(12).fill(item), 1);
      if (new Set(scenarios).size === 1) assert.equal(annual.result.owe, scenarios[0]);
      else {
        assert.equal(annual.result, null);
        assert.deepEqual(annual.careRange, [Math.min(...scenarios), Math.max(...scenarios)]);
      }
      const other = key === 'Q' ? 'QS' : 'Q';
      assert.equal(estimateCare(plan, [{ ...item, ncTiers: { [other]: 1 } }]), null);
      assert.equal(ncDirectory({ ...plan, suffix: '05' }, entry), null);
      assert.equal(ncDirectory({ ...plan, links: {} }, entry), null);
      assert.equal(ncDirectory(plan, [...entry, ...entry]), null);
      assert.equal(ncDirectory(plan, [['Not covered', '000']]), null);
      const fill = (tier) => ({ ...item, ncTiers: { [key]: tier } });
      for (let i = 1; i <= plan.retail.charges.length; i++) {
        const price = estimateCare(plan, [fill(i)]);
        assert.ok(price.owe > 0 && price.owe <= 250);
      }
      assert.equal(estimateCare(plan, [fill(plan.retail.charges.length + 1)]), null);
      if (plan.id === '11512NC0060028') {
        assert.equal(estimateCare(plan, [fill(2), fill(2)]).owe, 250);
        assert.equal(estimateCare(plan, [fill(2)], 0, 0, 2), null);
        assert.deepEqual(annualComparison(plan, [item], 2), { result: null });
        assert.equal(estimateCare(plan, [fill(1)], 0, 0, 2).owe, 15);
      }
    }
  }
  assert.equal(seen.size, 153);
});

test('Select Health matches exact 2027 plans and preserves both possible generic tiers', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  let different = 0,
    variants = 0;
  for (const [state, count] of [
    ['CO', 22],
    ['NV', 10],
    ['ID', 37],
  ]) {
    const mapping = read('rx/2027/' + state);
    const plans = new Map();
    for (const county of Object.keys(read('data/' + state)))
      for (const plan of read('data/' + state + '27/' + county).plans)
        if (plan.issuer.startsWith('Select')) plans.set(plan.id, plan);
    assert.equal(plans.size, count);
    for (const base of plans.values()) {
      const data = read('rx/2027/' + mapping[base.id]);
      assert.equal(data.year, 2027);
      assert.deepEqual(data.sources, [
        'https://ebu.intermountainhealthcare.org/shprovider/' + state.toLowerCase() + '_exchange_drugs.json',
      ]);
      const entries = data.rows.filter((r) => r[2] === '251872').map((r) => data.rules[r[1]]);
      assert.deepEqual(entries, [['GENERIC', '000']]);
      for (const suffix of ['', ...Object.keys(base.variants || {})]) {
        const p = suffix ? applySavings({ plan: base }, { variant: suffix, credit: 0 }, -1).plan : base;
        if (suffix) variants++;
        const cost = (plan, tier) =>
          estimateCare(plan, [
            { allowed: 200, rules: new Map([[plan.id, entries]]), ncTiers: { RxCore: tier } },
          ])?.owe;
        assert.equal(cost({ ...p, links: {} }, 2), undefined);
        assert.equal(cost({ ...p, missingReduction: true }, 2), undefined);
        const n = p.benefits['Tier 6 drugs'] ? 6 : 5;
        for (const [i, tier] of [
          'ZERO-COST-SHARE-PREVENTIVE',
          'PREFERRED-BRAND',
          'NON-PREFERRED-BRAND',
          'SPECIALTY',
        ].entries()) {
          const label = 'Tier ' + (i === 0 ? 1 : n - 3 + i) + ' drugs';
          assert.equal(drugService(p, [[tier, '000']]), label);
        }
        if (n === 6 && p.benefits['Tier 2 drugs'] !== p.benefits['Tier 3 drugs']) {
          if (!suffix) different++;
          assert.equal(tierDirectory(p, entries), 'RxCore');
          assert.equal(cost(p), undefined);
          assert.equal(cost(p, 4), undefined);
          for (const t of [2, 3])
            assert.equal(
              cost(p, t),
              estimateCare(p, [{ allowed: 200, service: 'Tier ' + t + ' drugs' }]).owe,
            );
        } else {
          assert.equal(tierDirectory(p, entries), null);
          assert.ok(Number.isFinite(cost(p)));
        }
      }
    }
  }
  assert.equal(different, 55);
  assert.equal(variants, 84);
});

test('Local prescription snapshots keep confirmed tiers separate and reject invalid choices', () => {
  const data = snapshot(
    {
      state: 'NC',
      county: '37119',
      year: 2027,
      selected: [],
      onlySelected: false,
      medicines: new Map([['Example', []]]),
      providers: [],
      basket: [{ service: 'Example', rules: new Map(), qty: 12, allowed: 31.25, ncTiers: { Q: 5, QS: 2 } }],
    },
    (key) => ({ value: key, checked: false, hidden: false }),
  );
  assert.deepEqual(decode(JSON.stringify(data)).basket[0].ncTiers, { Q: 5, QS: 2 });
  const idaho = {
    ...data,
    state: 'ID',
    county: '16001',
    basket: [{ ...data.basket[0], ncTiers: { RxCore: 3 } }],
  };
  assert.deepEqual(decode(JSON.stringify(idaho)).basket[0].ncTiers, { RxCore: 3 });
  for (const tier of [1, 4, '2']) {
    idaho.basket[0].ncTiers.RxCore = tier;
    assert.throws(() => decode(JSON.stringify(idaho)));
  }
  for (const ncTiers of [{ RxCore: 2 }, { Q: 0 }, { QS: 5 }, { Q: '1' }, { other: 1 }]) {
    data.basket[0].ncTiers = ncTiers;
    assert.throws(() => decode(JSON.stringify(data)));
  }
});

test('NC Silver cost-sharing reductions select the specific variant summary for every tier', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const schedules = read('rx/retail/NC2027');
  const seen = new Set();
  const entry = [['GENERIC-BRAND-SPECIALTY', '000']];
  for (const [, , hash] of Object.values(read('data/NC'))) {
    for (const base of read('data/NC/' + hash).plans) {
      if (!base.id.startsWith('11512NC') || !base.variants) continue;
      attachRetail(base, schedules);
      for (const variant of Object.keys(base.variants)) {
        if (seen.has(base.id + variant)) continue;
        seen.add(base.id + variant);
        const { plan } = applySavings({ plan: base, premium: 10000 }, { variant, credit: 0 }, -1);
        const key = ncDirectory(plan, entry);
        assert.ok(key);
        assert.equal(plan.retail.url, base.variants[variant].summary);
        assert.equal(ncDirectory({ ...plan, retail: base.retail }, entry), null);
        for (let tier = 1; tier <= plan.retail.charges.length; tier++) {
          const item = { allowed: 500, rules: new Map([[plan.id, entry]]), ncTiers: { [key]: tier } };
          const result = estimateCare(plan, [item]);
          assert.ok(result.owe >= 0 && result.owe <= 500);
          if (plan.id === '11512NC0060002' && tier === 1)
            assert.equal(result.owe, { '04': 15, '05': 5, '06': 0 }[variant]);
        }
      }
    }
  }
  assert.equal(seen.size, 153);
});

test('Geisinger Marketplace uses all six tiers and isolates cost-sharing reductions and benefit years', () => {
  const read = (name) => JSON.parse(readFileSync(new URL('../site/us/' + name + '.json', import.meta.url)));
  const plans = new Map();
  for (const county of Object.keys(read('data/PA'))) {
    for (const p of read('data/PA27/' + county).plans) {
      if (/^(22444|75729)PA/.test(p.id)) plans.set(p.id, p);
    }
  }
  assert.equal(plans.size, 66);
  const lists = read('rx/2027/PA');
  const file = read('rx/2027/' + lists['22444PA0010035']);
  const drugs = new Map(file.rows.map(([label, rule]) => [label, file.rules[rule]]));
  const byTier = new Map(file.rules.map((entry) => [entry[0], entry]));
  for (const p of plans.values()) {
    const fill = (entry, age) => ({ allowed: 1000, memberAge: age, rules: new Map([[p.id, [entry]]]) });
    assert.equal(lists[p.id], lists['22444PA0010035']);
    for (let tier = 1; tier <= 6; tier++) {
      const item = fill(byTier.get('Tier ' + tier));
      const result = estimateCare(p, [item]);
      assert.ok(result && result.owe >= 0 && result.owe <= 1000, p.id);
      if (tier === 1) assert.equal(result.owe, 0);
      if (tier === 6 && [0, 3250].includes(p.ded[0])) assert.equal(result.owe, 150);
      assert.equal(estimateCare({ ...p, links: {} }, [item]), null);
      assert.equal(estimateCare({ ...p, suffix: '04' }, [item]), null);
      if (p.metal === 'Silver') {
        const reduced = applySavings({ plan: p, premium: 50000 }, { credit: 15000, variant: '05' }, -1);
        assert.equal(estimateCare(reduced.plan, [item]), null);
      }
    }
    if (p.ded[0] === 3250) {
      const drug = drugs.get('atorvastatin calcium 10 mg tab');
      for (const age of [39, 40, 75, 76])
        assert.equal(estimateCare(p, [fill(drug, age)]).owe, age >= 40 && age <= 75 ? 0 : 15);
      assert.equal(estimateCare(p, [fill(drugs.get('pantoprazole sodium 20 mg tab dr'), 40)]).owe, 15);
    }
    if (p.ded[0] === 8500) {
      assert.equal(estimateCare(p, [fill(byTier.get('Tier 4'))]).owe, 500);
      assert.equal(estimateCare(p, [fill(byTier.get('Tier 6'))]).owe, 1000);
    }
  }
});

import { groupRows, zipPrices } from '../site/us/group-prices.mjs';
test('Clinic map uses specialty-matched prices and keeps unmapped locations in the list', () => {
  const records = {
    rows: [
      ['Clinic A', 'City', '01500', 0],
      ['Clinic B', 'City', '01500', 1],
      ['Clinic C', 'Town', '01501', 1],
      ['*DO NOT USE* Clinic D', 'City', '01500', 0],
      ['Other specialty', 'City', '01500', 0],
    ],
    related: { Cardiology: [0, 1, 2, 3] },
    contacts: { 1: ['10 OAK AVE', '3035550101'] },
    schedules: [{ 93000: 9000 }, { 93000: 4000 }],
  };
  const codes = { 93000: ['Lab tests', 'EKG', 'Cardiology'] };
  const rows = groupRows(records, '93000', codes);
  assert.deepEqual(
    rows.map((r) => r.name),
    ['Clinic B', 'Clinic C', 'Clinic A'],
  );
  assert.equal(groupRows(records, '93000', codes, 'town').length, 1);
  const [match] = groupRows(records, '93000', codes, 'oak ave');
  assert.equal(match.name, 'Clinic B');
  assert.equal(match.phone, '3035550101');
  assert.equal(rows[1].phone, '');
  const areas = zipPrices(rows, { '01500': [40, -73] });
  assert.equal(areas.size, 1);
  assert.equal(areas.get('01500').price, 4000);
  assert.equal(areas.get('01500').count, 2);
});

import { miles, distanceLabel, nearby } from '../site/us/distance.mjs';
test('Straight-line distance across ZIP centers handles the date line and unknown sites', () => {
  assert.equal(miles([46, -122], [46, -122]), 0);
  assert.ok(Math.abs(miles([0, 179.5], [0, -179.5]) - 69.1) < 0.1);
  assert.ok(Math.abs(miles([60, 0], [60, 1]) - 34.55) < 0.1);
  assert.equal(distanceLabel(undefined), 'Distance unavailable');
  assert.equal(distanceLabel(0), 'Same ZIP area');
});

test('Distance filters keep unknown locations only at any distance and preserve price order', () => {
  const rows = ['unknown', 'other', 'close', 'here'];
  const locations = { other: [35, -119], close: [35, -120.03], here: [35, -120] };
  const filter = (max, nearest) => nearby(rows, (r) => r, locations.here, locations, max, nearest);
  assert.deepEqual(filter(Infinity, true).rows, ['here', 'close', 'other', 'unknown']);
  assert.deepEqual(filter(5, false).rows, ['close', 'here']);
  assert.deepEqual(filter(5, true).rows, ['here', 'close']);
  assert.equal(filter(Infinity, true).distances.has('unknown'), false);
  assert.deepEqual(filter(Infinity, false).rows, rows);
});

import { designCosts, sampleChoices } from '../site/us/design-costs.mjs';
test('Annual design comparison shares thresholds and allowances across ordered services', () => {
  const load = (state) =>
    JSON.parse(readFileSync(new URL('../site/us/standards/' + state + '2027.json', import.meta.url))).plans;
  const [gold] = load('CT');
  const scan = { service: 'Diagnostic X-ray', amount: 1500, count: 1 };
  const surgery = { service: 'Ambulatory surgery center', amount: 1000, count: 1 };
  assert.deepEqual(designCosts(gold, [scan, surgery]), { owe: 2300, breakdown: [1500, 800] });
  assert.deepEqual(designCosts(gold, [surgery, scan]), { owe: 2040, breakdown: [1000, 1040] });
  assert.equal(designCosts(gold, [{ ...surgery, count: 30 }, scan]).owe, 8500);
  const pcp = { service: 'Primary care', amount: 200, count: 1 };
  const therapy = { ...pcp, service: 'Behavioral health office visit' };
  assert.deepEqual(designCosts(load('ME')[0], [pcp, therapy, pcp, therapy]), {
    owe: 90,
    breakdown: [0, 0, 45, 45],
  });
  assert.equal(designCosts(gold, [pcp, therapy]), null);
  for (const count of [0, 1.5, 366, NaN]) assert.equal(designCosts(gold, [{ ...pcp, count }]), null);
  for (const plan of [...load('CT'), ...load('ME')]) {
    const lines = Object.keys(plan.benefits).map((service) => ({ service, count: 5, amount: 999.99 }));
    const cost = designCosts(plan, lines);
    assert.equal(Math.round(cost.breakdown.reduce((x, y) => x + y, 0) * 100), Math.round(cost.owe * 100));
    assert.ok(cost.owe <= plan.max[0]);
  }
});
test('Standard-design samples skip unrelated diagnostics, drugs and hospital charges', () => {
  const { codes } = JSON.parse(readFileSync(new URL('../site/us/prices/index.json', import.meta.url)));
  const samples = JSON.parse(readFileSync(new URL('../site/us/prices/benchmarks/09.json', import.meta.url)));
  const xray = sampleChoices('Diagnostic X-ray', codes, samples);
  assert.ok(xray.some((x) => x.code === '71046'));
  assert.ok(xray.every((x) => x.label.includes('X-ray')));
  for (const name of ['Tier 2 generic drugs', 'Outpatient hospital facility', 'Emergency room'])
    assert.deepEqual(sampleChoices(name, codes, samples), []);
});

test('Connecticut annual costs keep retail deductibles separate where applicable and cap copays', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/standards/CT2027.json', import.meta.url)));
  const [gold, silver, s73, s87, s94, bronze, lite, hdhp] = plans;
  const tier = (n, amount = 5000, count = 1) => ({ service: 'Tier ' + n + ' retail drugs', amount, count });
  const mri = { service: 'MRI or CT scan', amount: 2000, count: 8 };
  const pet = { ...mri, service: 'PET scan' };
  assert.deepEqual(designCosts(gold, [mri, pet, tier(4)]).breakdown, [375, 400, 150]);
  assert.deepEqual(designCosts(silver, [tier(1), tier(2), tier(4), tier(3)]).breakdown, [10, 300, 200, 75]);
  assert.equal(designCosts(s73, [tier(4)]).owe, 350);
  assert.deepEqual(designCosts(s87, [tier(2), tier(3), tier(4), mri]).breakdown, [25, 90, 60, 360]);
  assert.deepEqual(designCosts(s94, [tier(4), mri, pet]).breakdown, [60, 350, 400]);
  assert.deepEqual(designCosts(bronze, [{ ...mri, amount: 10000 }, tier(4)]).breakdown, [8375, 500]);
  assert.deepEqual(designCosts(lite, [tier(4, 9000), { ...mri, count: 1 }]).breakdown, [8200, 400]);
  assert.deepEqual(
    designCosts(hdhp, [tier(1, 6500), tier(2, 1000), tier(4), mri]).breakdown,
    [6500, 250, 500, 1250],
  );
});

test('Standard designs share family thresholds without pooling per-member allowances', () => {
  const load = (state) =>
    JSON.parse(readFileSync(new URL('../site/us/standards/' + state + '2027.json', import.meta.url))).plans;
  const me = load('ME'),
    ct = load('CT');
  const each = (service, amount, count = 1) =>
    [0, 1, 2].map((member) => ({ member, service, amount, count }));
  const costs = (plan, items) => designCosts(plan, items, 3).breakdown;
  for (const plan of [...me, ...ct]) {
    assert.deepEqual(
      plan.family.ded,
      plan.ded.map((d) => [d, d * 2]),
    );
    assert.deepEqual(
      plan.family.max,
      plan.max.map((m) => [m, m * 2]),
    );
    const lines = each('Emergency room', 100000, 365);
    assert.deepEqual(costs(plan, lines), [plan.max[0], plan.max[0], 0]);
    assert.equal(designCosts(plan, lines, 2), null);
  }
  assert.deepEqual(costs(me[0], each('Primary care', 150, 2)), [45, 45, 45]);
  assert.deepEqual(costs(me[0], each('Emergency room', 7000)), [7000, 7000, 3500]);
  assert.deepEqual(costs(ct[0], each('Tier 4 retail drugs', 5000)), [150, 150, 100]);
  assert.deepEqual(costs(ct[0], each('MRI or CT scan', 5000, 8)), [375, 375, 375]);
  assert.deepEqual(costs(ct[0], each('Ambulatory surgery center', 2500)), [2300, 2300, 300]);
});

test('Maine primary and behavioral office copays reduce the non-HSA deductible', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/standards/ME2027.json', import.meta.url)));
  const item = (service, count = 1) => ({ service, amount: 200, count });
  const line = [
    item('Primary care', 3),
    item('Behavioral health office visit', 2),
    item('Specialist'),
    { service: 'Emergency room', amount: 4500, count: 1 },
  ];
  assert.deepEqual(designCosts(plans[2], line).breakdown, [80, 40, 60, 4416]);
  assert.equal(designCosts(plans[0], [line[0], { ...line[3], amount: 7000 }]).owe, 7090);
});

test('ConnectorCare keeps medical and retail spending separate for people and households', () => {
  const { plans, examples, counties, catalog } = JSON.parse(
    readFileSync(new URL('../site/us/standards/MA2027.json', import.meta.url)),
  );
  assert.deepEqual(examples, { '2A': 0, '2B': 55, '3A': 107, '3B': 158, '3C': 242 });
  assert.equal(Object.keys(counties).length, 14);
  assert.equal(Object.values(counties).filter((c) => c.fallon).length, 3);
  assert.equal(Object.values(catalog).flat().length, 57);
  for (const [i, plan] of plans.entries()) {
    const med = i ? 1500 : 750,
      rx = i ? 750 : 500;
    const lines = [0, 1, 2].flatMap((member) =>
      ['Emergency room', 'Preferred brand drugs'].map((service) => ({
        member,
        service,
        amount: 500,
        count: 60,
      })),
    );
    assert.deepEqual(designCosts(plan, lines, 3).breakdown, [med, rx, med, rx, 0, 0]);
    assert.equal(designCosts(plan, [{ service: 'Generic drugs', amount: 4, count: 12 }]).owe, 48);
  }
});

test('BCBSNM 2027 uses issued family thresholds and separate Turquoise and pharmacy schedules', () => {
  const { plans, counties } = JSON.parse(
    readFileSync(new URL('../site/us/standards/NM2027.json', import.meta.url)),
  );
  assert.equal(Object.keys(counties).length, 33);
  assert.equal(new Set(plans.map((p) => p.id)).size, 20);
  const line = (service, amount = 100, member = 0) => ({ service, amount, count: 1, member });
  for (const plan of plans) {
    for (const service of Object.keys(plan.benefits))
      assert.ok(designCosts(plan, [line(service)]), plan.id + service);
    assert.equal(designCosts(plan, [line('Behavioral health office visit')]).owe, 0);
  }
  const byId = (id) => plans.find((p) => p.id === '75605NM039' + id);
  const gold = byId('0243-01');
  assert.deepEqual(gold.family, { ded: [[3850, 7700]], max: [[6850, 13700]] });
  assert.equal(designCosts(gold, [line('Non-preferred brand drugs', 600)]).owe, 600);
  assert.equal(designCosts(byId('0244-99'), [line('Non-preferred brand drugs', 600)]).owe, 15);
  const turq = byId('0078-95');
  assert.deepEqual(
    designCosts(turq, [line('Virtual primary care', 700), line('Virtual primary care', 700)]).breakdown,
    [500, 0],
  );
  const bronze = byId('0142-01');
  assert.equal(designCosts(bronze, [line('MRI or CT scan', 7000)]).owe, 6400);
  assert.equal(byId('0072-01').preferred['Preferred generic drugs'], 'No Charge');
});

test('Presbyterian rates follow county, age and service area for all 21 reviewed schedules', () => {
  const {
    presbyterian: { plans, areas, bands },
  } = JSON.parse(readFileSync(new URL('../site/us/standards/NM2027.json', import.meta.url)));
  assert.equal(plans.length, 21);
  assert.deepEqual(
    Object.keys(areas).filter((id) => areas[id] === 0),
    ['35001', '35043', '35057', '35061'],
  );
  assert.deepEqual(
    Object.keys(areas).filter((id) => areas[id] === 1),
    ['35049'],
  );
  assert.equal(Object.values(areas).filter((i) => i === 2).length, 28);
  assert.deepEqual(
    bands.map((area) => Object.keys(area).length),
    [8, 8, 4],
  );
  assert.deepEqual(
    bands.map((area) => premiumFor(area[0], [40])),
    [63194, 69746, null],
  );
  assert.deepEqual(
    bands.map((area) => premiumFor(area[9], [40])),
    [91204, 100659, 116586],
  );
  for (const plan of plans) {
    assert.ok(plan.source.startsWith('https://onbaseext.phs.org/'));
    assert.equal(plan.name.includes('Select'), !bands[2][plan.column]);
    for (const service of Object.keys(plan.benefits)) {
      const item = { service, count: 1, amount: 300, member: 1 };
      assert.ok(designCosts(plan, [item], 2), plan.id + service);
    }
  }
  const silver = plans.filter((p) => p.name.includes('Clear Cost Silver') && p.variant === 'Silver 73');
  const fill = { service: 'Non-preferred brand drugs', count: 1, amount: 400 };
  assert.deepEqual(
    silver.map((p) => designCosts(p, [fill]).owe),
    [400, 225],
  );
});

import { searchRows, firstFill } from '../site/us/nm-retail.mjs';
test('BCBSNM fill estimates require exact 2027 product and tier and honor pharmacy selection', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/standards/NM2027.json', import.meta.url)));
  const { drugs, rules, stores } = JSON.parse(
    readFileSync(new URL('../site/us/standards/NM2027-retail.json', import.meta.url)),
  );
  const matches = searchRows(drugs, 'pantoprazole 20mg', true);
  assert.equal(matches.length, 1);
  assert.equal(matches[0][1], '251872');
  assert.equal(searchRows(drugs, 'pantoprazole 2mg', true).length, 0);
  const entries = rules[matches[0][2]];
  assert.equal(firstFill(plans[0], entries, true, 100).cost, 0);
  assert.equal(firstFill(plans[0], entries, false, 100).cost, 10);
  assert.equal(firstFill(plans[0], entries, false, 4).cost, 4);
  const clear = plans.find((p) => p.name === 'Clear Cost Gold');
  assert.equal(firstFill(clear, entries, false, 100).cost, 20);
  assert.equal(firstFill(clear, entries, false, 100).flags, '001');
  assert.equal(firstFill(clear, rules[searchRows(drugs, 'epinastine', true)[0][2]], false, 100), null);
  assert.ok(stores.length >= 300);
  assert.ok(drugs.length >= 3500);
  assert.equal(searchRows(stores, 'Walgreens 9608')[0][1], true);
});

test('Maine reduced Silver schedules match the state thresholds and individual insurer rules', () => {
  const { silver, harvard } = JSON.parse(
    readFileSync(new URL('../site/us/standards/ME2027.json', import.meta.url)),
  );
  assert.equal(new Set(harvard.map((p) => p.source)).size, 27);
  for (const p of harvard) {
    const [ded] = p.ded,
      [max] = p.max;
    const reduced = p.variant !== 'standard';
    if (reduced)
      assert.ok(silver.some(([level, d, m]) => String(level) === p.variant && d === ded && m === max));
    assert.equal(p.plus, p.name.includes('Plus'));
    const coins = ded === 7500 ? 50 : p.variant === '94' ? 25 : 30;
    assert.deepEqual(p.family, { ded: [[ded, 2 * ded]], max: [[max, 2 * max]] });
    for (const service of Object.keys(p.benefits))
      assert.ok(Number.isFinite(estimateCare(p, [{ service, allowed: 1000 }])?.owe), service);
    assert.equal(
      estimateCare(p, [{ service: 'Hospital CT, PET or MRI', allowed: ded + 100 }]).owe,
      ded + coins,
    );
    assert.equal(
      estimateCare(p, [{ service: 'Tier 4 drugs', allowed: ded + 2000 }]).owe,
      ded === 3000
        ? 300
        : ded +
            (ded === 2000 ? 80 : ded === 6000 || (reduced && [4500, 1000, 500].includes(ded)) ? 300 : 100),
    );
    assert.equal(
      estimateCare(p, [{ service: 'Tier 2 generic drugs', allowed: 35 }]).owe,
      ded === 7500 ? 30 : 25,
    );
    assert.equal(estimateCare(p, Array(61).fill({ service: 'Physical therapy', allowed: 80 })), null);
  }
});

test('Core ME searches exact strengths, retains limitations and withholds disputed tiers', async () => {
  const { retailIndex, findMedicines } = await import('../site/us/me-retail.mjs');
  const { rows } = JSON.parse(
    readFileSync(new URL('../site/us/standards/ME2027-retail.json', import.meta.url)),
  );
  assert.equal(rows.length, 2413);
  assert.equal(rows.filter((r) => /\bPA\b/.test(r[2])).length, 411);
  assert.equal(rows.filter((r) => /\bQL\b/.test(r[2])).length, 370);
  assert.equal(rows.filter((r) => /\bST\b/.test(r[2])).length, 29);
  const index = retailIndex(rows);
  assert.equal(index.length, 2400);
  assert.equal(index.filter((r) => r[1] === null).length, 7);
  const search = (q) => findMedicines(index, q);
  assert.deepEqual(search('pantoprazole 20mg'), []);
  assert.deepEqual(search('pantoprazole 40mg'), [['pantoprazole sodium oral packet 40 mg', '3', 'PA', [75]]]);
  assert.equal(search('thyroid 120mg')[0][1], null);
  assert.ok(search('thyroid 20mg').every(([name]) => !name.includes('120 mg')));
  assert.match(search('amitriptyline 10mg')[0][2], /12 and younger/);
  assert.match(search('ozempic 2mg')[0][2], /PA; QL: 1 pen/);
  assert.match(search('trintellix')[0][2], /ST/);
  assert.ok(
    index.every(
      ([, tier, , pages]) =>
        [null, '1', '2', '3', '4', '5', 'MD', '$0'].includes(tier) && pages.every((p) => p >= 4 && p <= 120),
    ),
  );
});

test('Survey benchmarks use fill units, never a fraction of a pill or an inferred liquid quantity', async () => {
  const { fillPrice } = await import('../site/us/fill-price.mjs');
  const pill = ['example', 0.04262, 'tablet'];
  assert.equal(fillPrice(pill, 30), '11.28');
  for (const n of [null, undefined, -1, 0, 0.5, Infinity, 10000]) assert.equal(fillPrice(pill, n), '');
  assert.equal(fillPrice(null, 30), '');
  assert.equal(fillPrice(['example', 3, 'ML'], 1.5), '14.50');
  assert.equal(fillPrice(['example', 3, 'GM'], 0.5), '11.50');
});

test('New Mexico yearly prescriptions require plan-specific tiers and share the medical deductible', async () => {
  const { tierOptions, annualDrug } = await import('../site/us/nm-retail.mjs');
  const { plans, presbyterian } = JSON.parse(
    readFileSync(new URL('../site/us/standards/NM2027.json', import.meta.url)),
  );
  const { drugs, rules, pages } = JSON.parse(
    readFileSync(new URL('../site/us/standards/NM2027-retail.json', import.meta.url)),
  );
  assert.equal(pages['251872'], 45);
  assert.ok(Object.keys(pages).length >= 350);
  const entries = rules[drugs.find(([, code]) => code === '251872')[2]];
  const confirmed = new Map();
  for (const plan of plans) {
    const info = annualDrug(plan, entries, confirmed);
    assert.equal(info.service, 'Preferred generic drugs');
    assert.deepEqual(info.warnings, ['Quantity limit']);
    assert.equal(info.manual, false);
    assert.equal(tierOptions(plan).length, plan.name.startsWith('Clear Cost') ? 5 : 6);
  }
  for (const plan of presbyterian.plans) {
    assert.equal(tierOptions(plan).length, 5);
    assert.equal(annualDrug(plan, entries, confirmed).service, null);
    assert.match(plan.formulary, /^https:\/\/client.formularynavigator.com\//);
  }
  const [php, other] = presbyterian.plans;
  confirmed.set(php.id, 'Preferred brand drugs');
  assert.equal(annualDrug(php, entries, confirmed).manual, true);
  assert.equal(annualDrug(other, entries, confirmed).service, null);
  const p = plans[0];
  const brand = annualDrug(p, [['PREFERRED-BRAND', '101', [p.id.split('-')[0]]]], confirmed);
  assert.deepEqual(brand.warnings, ['Preapproval required', 'Quantity limit']);
  const fill = { service: brand.service, amount: 100, count: 2 };
  assert.equal(designCosts(p, [fill]).owe, 200);
  assert.equal(designCosts(p, [{ service: 'MRI or CT scan', amount: 750, count: 1 }, fill]).owe, 800);
});

import { pharmacyPricing, pharmacyNote } from '../site/us/compare.mjs';
test('Blue Cross retail pricing follows the exact formulary, variant and selected pharmacies', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  let switched = 0;
  for (const [state, issuer, count] of [
    ['TX', '33602TX', 551],
    ['MT', '30751MT', 60],
    ['OK', '87571OK', 72],
  ]) {
    const schedules = read('rx/retail/' + state + '2027');
    const seen = new Set(),
      mapping = read('rx/' + state),
      lists = new Map();
    for (const hash of new Set(Object.values(read('data/' + state)).map((row) => row[2]))) {
      for (const p of read('data/' + state + '/' + hash).plans) {
        if (!p.id.startsWith(issuer) || seen.has(p.id)) continue;
        seen.add(p.id);
        const file = mapping[p.id];
        if (!lists.has(file)) lists.set(file, new Set(read('rx/' + file).rules.map((r) => r[0])));
        const tiers = lists.get(file);
        attachRetail(p, schedules);
        for (const target of [p, ...Object.values(p.variants || {})]) {
          assert.equal(target.blueRetail?.length, tiers.size, p.id);
          const plan = { ...p, ...target },
            row = { plan };
          const preferred = new Map([[plan.id, 'p']]);
          const best = pharmacyPricing(row, [preferred]);
          assert.match(pharmacyNote(best.plan), state === 'MT' ? /Value/ : /Preferred/);
          for (const other of ['n', '?', undefined])
            assert.equal(pharmacyPricing(row, [preferred, new Map([[plan.id, other]])]), row);
          assert.equal(pharmacyPricing(row, []), row);
          for (const tier of tiers) {
            const fill = { allowed: 500, rules: new Map([[p.id, [[tier, '000']]]]) };
            const normal = estimateCare(plan, [fill]),
              lower = estimateCare(best.plan, [fill]);
            assert.ok(normal && lower && lower.owe <= normal.owe, p.id + ' ' + tier);
            if (lower.owe < normal.owe) switched++;
          }
          const insulin = planDrugRules(
            plan,
            [['PREFERRED-BRAND', '000']],
            '3 ML insulin glargine 100 UNT/ML Pen Injector',
          );
          assert.equal(insulin[0][3], state === 'OK' ? 30 : 25);
        }
      }
    }
    assert.equal(seen.size, count);
  }
  assert.ok(switched > 0);
});

test('Illinois 2027 uses the selected Silver schedule, pharmacy level and published family limit', () => {
  const { plans, counties } = JSON.parse(
    readFileSync(new URL('../site/us/standards/IL2027.json', import.meta.url)),
  );
  assert.equal(Object.keys(counties).length, 102);
  assert.equal(Object.values(counties).filter((c) => c.pos).length, 5);
  assert.equal(new Set(plans.map((p) => p.source)).size, 54);
  for (const [variant, count] of [
    ['Base', 30],
    ['Silver 73', 8],
    ['Silver 87', 8],
    ['Silver 94', 8],
  ]) {
    assert.equal(plans.filter((plan) => plan.variant === variant).length, count);
  }
  for (const plan of plans) {
    assert.ok(plan.source.endsWith('/sbc-' + plan.id + 'iilp-il-2027.pdf'));
    for (const service of Object.keys(plan.benefits)) {
      const lines = [0, 1].map((member) => ({ member, service, amount: 500, count: 2 }));
      const result = designCosts(plan, lines, 2);
      assert.ok(result && result.owe <= plan.family.max[0][1], plan.name + ' ' + service);
    }
  }
  const find = (id) => plans.find((p) => p.id === id);
  const silver = find('sp5a45bce');
  assert.deepEqual(silver.family.max, [[3500, 8000]]);
  const claims = [0, 1, 2].map((member) => ({ member, service: 'Emergency room', amount: 50000, count: 1 }));
  assert.deepEqual(designCosts(silver, claims, 3).breakdown, [3500, 3500, 1000]);
  const visit = { service: 'Primary care', count: 4, amount: 100 };
  assert.equal(designCosts(find('cpsh30bce'), [visit]).owe, 160);
  const fill = { service: 'Preferred generic drugs', count: 12, amount: 100 };
  const champion = find('sp5b44bce');
  assert.equal(designCosts(champion, [fill]).owe, 120);
  assert.equal(
    designCosts({ ...champion, benefits: { ...champion.benefits, ...champion.preferred } }, [fill]).owe,
    0,
  );
});

import { coverage as illinoisCoverage } from '../site/us/design-retail.mjs';
test('Illinois annual drug estimates respect formulary differences, missing entries and exceptions', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/standards/' + name + '.json', import.meta.url)));
  const { rows, urls } = read('IL2027-retail');
  const { plans } = read('IL2027');
  assert.equal(rows.length, 3830);
  assert.equal(Object.keys(urls).length, 4);
  const pantoprazole = rows.find(([name]) => name === 'pantoprazole sodium ec tab 20 mg');
  assert.equal(pantoprazole[1], '251872');
  const ozempic = rows.find(([name]) => name.startsWith('OZEMPIC '));
  for (const plan of plans) {
    const acid = illinoisCoverage(plan, pantoprazole);
    assert.ok(plan.benefits[acid.service]);
    assert.match(acid.note, /60 tablets/);
    assert.deepEqual(acid.warnings, ['Quantity limit']);
    const brand = illinoisCoverage(plan, ozempic);
    assert.equal(brand.service, 'Preferred brand drugs');
    assert.ok(brand.warnings.includes('Preapproval required'));
    assert.ok(urls[plan.drugList].includes(plan.network === 'bce' ? 'T_HIM.pdf' : 'T_HMO_POS_HIM.pdf'));
    for (const exception of ['CW', 'IC', 'AC', 'OC']) {
      const info = illinoisCoverage(plan, ['sample', null, { [plan.drugList]: [1, exception, 20] }]);
      assert.equal(info.service, null);
      assert.ok(info.reason);
    }
    assert.equal(illinoisCoverage(plan, ['sample', null, {}]).service, null);
    assert.equal(illinoisCoverage(plan, ['sample', null, { [plan.drugList]: [null, '', 20] }]).service, null);
  }
});

import { withSurgeryCenters } from '../site/us/examples.mjs';
test('Facility fees remain separate and use the correct California deductible and network design', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const { plans } = read('data/CA27/06037');
  const { codes, samples } = withSurgeryCenters(read('prices/index'));
  const doctor = 'Outpatient surgery professional fee',
    facility = 'Outpatient facility fee';
  assert.equal(codes['45380-SG'][0], facility);
  assert.equal(codes['45380'][0], doctor);
  assert.equal(codes['45385-SG'], undefined);
  const prices = { ...samples, 45380: [300, 8, 'states'] };
  for (const service of [
    'Outpatient surgery facility',
    'Ambulatory surgery center',
    'Independent outpatient surgery facility',
  ]) {
    const choices = sampleChoices(service, codes, prices);
    assert.ok(choices.some((row) => row.code === '45380-SG'));
    assert.ok(choices.every((row) => row.code.endsWith('-SG')));
  }
  assert.deepEqual(
    sampleChoices('Outpatient surgery physician', codes, prices).map((row) => row.code),
    ['45380'],
  );
  assert.deepEqual(sampleChoices('Outpatient hospital facility', codes, prices), []);
  const gold = plans.find((p) => p.design === 'Gold' && p.network === 'Copay design');
  const items = buildExamples([gold], [], { 45380: [300, 8, 'states'], ...samples }, codes).find(([name]) =>
    name.startsWith('Diagnostic colonoscopy with biopsy · doctor +'),
  )[1];
  assert.deepEqual(
    items.map((i) => i.service),
    [doctor, facility],
  );
  assert.equal(estimateCare(gold, items).owe, 225);
  assert.equal(estimateCare({ ...gold, benefits: { [doctor]: '$75' } }, items), null);
  const silver = plans.find((p) => p.design === 'Silver');
  const procedure = [
    { service: doctor, allowed: 200 },
    { service: facility, allowed: 800 },
  ];
  assert.equal(estimateCare(silver, procedure).owe, 300);
  assert.equal(estimateCare({ ...silver, ...silver.variants['06'] }, procedure).owe, 100);
  const bronze = plans.find((p) => p.design === 'Bronze');
  assert.equal(estimateCare(bronze, procedure, 5500).owe, 580);
});

test('CareFirst Virginia separates direct Silver pricing and honors per-person visit limits', () => {
  const { plans, bands } = JSON.parse(
    readFileSync(new URL('../site/us/standards/VA2027.json', import.meta.url)),
  );
  assert.equal(plans.length, 12);
  assert.deepEqual(Object.keys(bands), ['0', '1', '2', '7', '8', '9', '10', '11']);
  for (const p of plans) {
    assert.equal(p.column === undefined, p.name.includes('Silver'));
    if (p.column !== undefined) assert.equal(bands[p.column].length, 51);
    for (const service of Object.keys(p.benefits))
      assert.ok(designCosts(p, [{ service, amount: 300, count: 1 }]), p.name + ' ' + service);
  }
  assert.equal(premiumFor(bands[2], [40]), 46678);
  assert.equal(premiumFor(bands[7], [40]), 63327);
  assert.equal(premiumFor(bands[10], [40]), 115010);
  assert.equal(premiumFor(bands[11], [40]), 66236);
  const gold = plans.find((p) => p.column === 7);
  const line = (service, count = 1, member = 0) => ({ service, count, member, amount: 300 });
  assert.equal(designCosts(gold, [line('Preferred brand drugs', 2), line('Lab tests')]).owe, 550);
  assert.equal(designCosts(gold, [line('Primary care')]).owe, 0);
  assert.equal(
    designCosts(gold, [line('Preferred brand drugs', 2), line('Preferred brand drugs', 1, 1)], 2).owe,
    450,
  );
  assert.equal(plans.find((p) => p.column === 1).virtualConnect['Primary care'], 'No Charge');
  assert.equal(
    plans.find((p) => p.name.includes('HSA Silver')).virtualConnect['Primary care'],
    'No Charge after deductible',
  );
  assert.ok(plans.every((p) => !p.virtualConnect?.Specialist));
  const young = plans.find((p) => p.catastrophic);
  assert.equal(
    designCosts(
      young,
      [line('Primary care', 2), line('Outpatient mental health', 2), line('Primary care', 3, 1)],
      2,
    ).owe,
    300,
  );
});

import { ambetterCoverage as kentuckyCoverage, combineIllinois } from '../site/us/design-retail.mjs';
test('Kentucky Ambetter prices eligible drugs and services under each 2027 variant', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/standards/KY2027' + name + '.json', import.meta.url)));
  const { plans } = read('');
  const { rows } = read('-retail');
  const pantoprazole = kentuckyCoverage(rows.find((r) => r[1] === '251872'));
  assert.equal(pantoprazole.service, 'Generic drugs');
  assert.ok(pantoprazole.warnings.includes('Quantity limit'));
  const services = new Set();
  for (const row of rows) {
    const info = kentuckyCoverage(row);
    if (row[2] === 'ZEROCOSTSHAREPREVENTIVEDRUGS') assert.equal(info.service, undefined);
    else {
      assert.ok(info.service);
      services.add(info.service);
    }
    if (row[3][0] === '1') assert.ok(info.warnings.includes('Preapproval required'));
  }
  const line = (service, amount = 100, count = 1) => ({ service, amount, count });
  for (const plan of plans) {
    for (const service of services) assert.ok(plan.benefits[service]);
    for (const service of Object.keys(plan.benefits))
      assert.ok(designCosts(plan, [line(service)]), plan.id + ' ' + service);
  }
  const estimate = (id, lines) =>
    designCosts(
      plans.find((p) => p.id === '72001KY00200' + id),
      lines,
    ).owe;
  assert.equal(estimate('03-01', [line(pantoprazole.service, 100, 12)]), 360);
  assert.equal(estimate('06-01', [line(pantoprazole.service)]), 100);
  assert.equal(estimate('06-01', [line('Imaging', 8000), line(pantoprazole.service)]), 7900);
  assert.equal(estimate('05-05', [line('Primary care'), line('Imaging')]), 55);
  assert.equal(estimate('02-01', [line('Virtual 24/7 primary care')]), 0);
});

test('Illinois Ambetter coverage joins only exact drug IDs and keeps each insurer’s own tier', () => {
  const read = (suffix) =>
    JSON.parse(readFileSync(new URL('../site/us/standards/IL2027' + suffix + '.json', import.meta.url)));
  const blue = read(''),
    other = read('-ambetter');
  const primary = read('-retail'),
    additional = read('-ambetter-retail');
  const merged = combineIllinois(primary, additional);
  const matched = merged.rows.filter((r) => r[3]);
  assert.ok(matched.length > 800);
  assert.ok(matched.every((r) => r[1] && r[1] === r[2].IL[1]));
  assert.equal(merged.rows.length, primary.rows.length + additional.rows.length - matched.length);
  const pill = matched.find((row) => row[1] === '251872');
  const gold = other.plans.find((plan) => plan.id === '27833IL0140019-01');
  const champion = blue.plans.find((plan) => plan.id === 'ghsh30bav');
  assert.equal(illinoisCoverage(champion, pill).service, 'Preferred generic drugs');
  assert.equal(illinoisCoverage(gold, pill).service, 'Generic drugs');
  assert.deepEqual(illinoisCoverage(gold, pill).warnings, ['Quantity limit']);
  assert.equal(
    illinoisCoverage(
      gold,
      merged.rows.find((r) => !r[1] && !r[2].IL),
    ).service,
    null,
  );
  assert.equal(
    illinoisCoverage(
      champion,
      merged.rows.find((r) => !r[3] && r[2].IL),
    ).service,
    null,
  );
  assert.ok(!primary.rows.some((r) => r[2].IL));
  const lines = Object.keys(champion.benefits).map((service) => ({ service, amount: 250, count: 1 }));
  for (const plan of other.plans) {
    assert.ok(designCosts(plan, lines), plan.id);
    assert.equal(plan.benefits['Eligible preventive care'], 'No Charge');
    for (const row of additional.rows) {
      const { service } = kentuckyCoverage(row);
      if (service) assert.ok(plan.benefits[service]);
    }
  }
});

import { indexLocations, filterLocations } from '../site/us/ambetter-network.mjs';
import ambAreas from '../site/us/standards/ambetter-network/counties.mjs';

test('Ambetter county search handles accents and requires explicit new patient availability', () => {
  assert.equal(ambAreas.size, 154);
  for (const id of ambAreas)
    assert.ok(
      readFileSync(new URL('../site/us/standards/ambetter-network/' + id + '.json', import.meta.url)).length,
    );
  const rows = indexLocations({
    categories: [['Clinician', 'Family Medicine']],
    sites: [['Main', 'Chicago', '60601', '']],
    dates: ['2026-12-11'],
    rows: [1, 2, -1, undefined].map((status, i) => [0, 'José O’Neil', 0, String(i), 0, status]),
  });
  assert.equal(filterLocations(rows, '', 'oneil JOSE 60601 family').length, 4);
  assert.equal(filterLocations(rows, 'Pharmacy', '').length, 0);
  assert.deepEqual(filterLocations(rows, 'Clinician', 'Chicago', true), [rows[0]]);
});

import { pharmacyLink } from '../site/us/pharmacy-finders.mjs';

test('Pharmacy verification resources respect archived years, state networks and unknown plans', () => {
  const blue = { id: '70285CA7750015' };
  assert.equal(pharmacyLink(blue), undefined);
  assert.match(pharmacyLink({ ...blue, directoryId: blue.id + '@27' })[1], /rxultra\?yr=2027$/);
  assert.match(pharmacyLink({ id: '31779MA', issuer: 'UnitedHealthcare Insurance Company' })[1], /IEXNTMA/);
  assert.match(pharmacyLink({ id: '40220TX', issuer: 'UnitedHealthcare' })[1], /IEXNTWK/);
  assert.equal(pharmacyLink({ id: '99999NV', issuer: 'UnitedHealthcare' }), undefined);
  assert.equal(pharmacyLink({ id: '99999TX', issuer: 'Unknown' }), undefined);
  assert.match(pharmacyLink({ id: '70525AR' })[1], /ambetterhealth.com\/en\/ar\//);
  assert.match(pharmacyLink({ id: 'ID27-abc', issuer: 'Regence BlueShield of Idaho' })[1], /regence.com/);
});

test('Independence plans price each 2027 schedule using its own guide and shared therapy limits', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/PA27/42101.json', import.meta.url)));
  let schedules = 0;
  for (const p of plans.filter((p) => /^(31609|33871)PA/.test(p.id))) {
    for (const variant of [null, ...Object.keys(p.variants || {})]) {
      const { plan } = applySavings(price(p, Object.keys(p.rates)[0], 40, -1), { credit: 0, variant }, -1);
      if (variant) assert.equal(plan.links['Summary of benefits'], p.variants[variant].summary);
      for (const service of Object.keys(plan.benefits)) {
        for (const met of [0, plan.ded[0]]) {
          const visit = estimateCare(plan, [{ service, allowed: 900 }], met);
          assert.ok(visit && visit.owe >= 0 && visit.owe <= 900, p.id + ' ' + service);
        }
      }
      schedules++;
    }
  }
  assert.equal(schedules, 44);
  assert.equal(plans.filter((p) => travelTerms(null, p)).length, 11);
  assert.equal(plans.filter((p) => p.ibxPharmacy === 'Preferred').length, 17);
  assert.equal(plans.filter((p) => p.ibxPharmacy === 'Standard').length, 6);
  assert.ok(plans.filter((p) => p.ibxTravel).every((p) => p.referral === 'No'));
  const lite = plans.find((p) => p.id === '33871PA0040010');
  const item = (service) => ({ service, allowed: 2000 });
  assert.equal(estimateCare(lite, [item('Preferred brand drugs')]).owe, 315);
  assert.equal(estimateCare(lite, [item('Non-preferred drugs')]).owe, 725);
  assert.equal(estimateCare(lite, [item('Outpatient facility fee')], 1900).owe, 450);
  const pt = Array(30).fill(item('Rehabilitative PT and OT'));
  assert.equal(estimateCare(lite, pt).owe, 2700);
  assert.equal(estimateCare(lite, [...pt, item('Rehabilitative PT and OT (hospital)')]), null);
  const cat = plans.find((p) => p.id === '31609PA0160001');
  assert.equal(estimateCare(cat, Array(4).fill(item('Primary care'))).owe, 2150);
  const silver = plans.find((p) => p.id === '31609PA0070003');
  assert.equal(estimateCare(silver, [item('Imaging')], 3500).owe, 600);
  assert.equal(estimateCare(silver, [item('Imaging (hospital)')], 3500).owe, 1000);
  const therapy = [item('Outpatient mental health')];
  assert.equal(videoComparison(silver, therapy, 1, videoVisits(null, silver)).videoSavings, 75);
});

test('Jefferson schedules separate medical and drug balances and preserve the selected Silver version', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/PA27/42101.json', import.meta.url)));
  const jefferson = plans.filter((p) => /^(19702|93909)PA/.test(p.id));
  assert.equal(jefferson.length, 16);
  let schedules = 0;
  for (const base of jefferson) {
    for (const variant of [null, ...Object.keys(base.variants || {})]) {
      const { plan } = applySavings(
        price(base, Object.keys(base.rates)[0], 40, -1),
        { credit: 0, variant },
        -1,
      );
      assert.match(plan.links['Summary of benefits'], /jeffersonhealthplans/);
      if (variant) assert.equal(plan.links['Summary of benefits'], base.variants[variant].summary);
      for (const service of Object.keys(plan.benefits)) {
        for (const met of [0, plan.ded.at(-1), plan.ded[0]]) {
          const cost = estimateCare(plan, [{ service, allowed: 1800 }], met);
          assert.ok(cost && cost.owe >= 0 && cost.owe <= 1800, plan.id + ' ' + service);
        }
      }
      schedules++;
    }
  }
  assert.equal(schedules, 28);
  const bronze = jefferson.find((p) => p.id === '19702PA0010001');
  assert.deepEqual(bronze.ded, [0, 5000]);
  assert.equal(
    estimateCare(bronze, [
      { service: 'Imaging', allowed: 900 },
      { service: 'Preferred brand drugs', allowed: 800 },
    ]).owe,
    1400,
  );
  const hmo = jefferson.find((p) => p.id === '93909PA0010004');
  assert.deepEqual(hmo.ded, [3000, 500]);
  assert.deepEqual(hmo.family.ded, [
    [3000, 6000],
    [500, 1000],
  ]);
  const items = [
    { service: 'Preferred brand drugs', allowed: 700 },
    { service: 'Outpatient facility fee', allowed: 1400 },
  ];
  assert.equal(estimateCare(hmo, items).owe, 2000);
  const primary = [{ service: 'Primary care', allowed: 150 }];
  assert.equal(videoComparison(hmo, primary, 1, videoVisits(null, hmo)).videoSavings, 45);
  assert.equal(
    estimateCare(hmo, Array(31).fill({ service: 'Rehabilitative PT and OT', allowed: 200 })),
    null,
  );
});

test('Jefferson drug pricing uses the selected Silver summary and explicit generic tiers', () => {
  const read = (name) => JSON.parse(readFileSync(new URL('../site/us/' + name + '.json', import.meta.url)));
  const { plans } = read('data/PA27/42101');
  const p = plans.find((p) => p.id === '19702PA0010005');
  const hmo = plans.find((p) => p.id === '93909PA0010004');
  const file = read('rx/2027/' + read('rx/2027/PA')[p.id]);
  const drugs = new Map(file.rows.map(([label, i]) => [label, file.rules[i]]));
  const fill = (plan, name, age) =>
    estimateCare(plan, [{ allowed: 100, memberAge: age, rules: new Map([[plan.id, [drugs.get(name)]]]) }])
      ?.owe;
  const generic = 'pantoprazole sodium 20 mg tab dr';
  assert.equal(fill(p, generic), 25);
  assert.equal(fill(hmo, generic), 25);
  assert.equal(fill({ ...p, links: {} }, generic), undefined);
  assert.equal(fill({ ...p, suffix: '05' }, generic), undefined);
  const reduced = applySavings({ plan: p, premium: 50000 }, { credit: 15000, variant: '05' }, -1);
  assert.equal(fill(reduced.plan, generic), 10);
  assert.equal(fill(p, 'PEG-PREP', 45), 0);
  assert.equal(fill(p, 'PEG-PREP', 76), 100);
  for (const tier of ['Tier 0 · Preventive', 'Tier 4 · Non-preferred generic', 'Tier 1 · Preferred generic'])
    assert.equal(drugService(hmo, [[tier, '000']]), null);
});

test('DakotaBlue requires both the local product and the selected tiered network', () => {
  const data = { products: ['37160ND248'], requiredNetwork: 'Tiered Network- Trinity' };
  const trinity = { id: '37160ND2480018', network: data.requiredNetwork };
  assert.equal(applies(data, trinity), true);
  assert.equal(applies(data, { ...trinity, network: 'Tiered Network- Altru' }), false);
  assert.equal(applies(data, { id: trinity.id }), false);
  assert.equal(applies(data, { ...trinity, id: '37160ND2410014' }), false);
});

test('Healthfirst limits retail prices to verified Leaf tiers and leaves exceptions open', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/NY27/36061.json', import.meta.url)));
  const leaf = plans.filter((p) => p.issuer === 'Healthfirst');
  assert.equal(leaf.length, 21);
  for (const p of leaf) {
    const service = (tier, plan = p) => drugService(plan, [[tier, '000']]);
    assert.equal(service('Tier 0'), 'Preventive drugs');
    assert.equal(service('Tier 1'), 'Tier 1 drugs');
    assert.equal(service('Tier 2 · Medical benefit'), null);
    assert.equal(service('Tier 1 · Check waiver'), null);
    assert.equal(service('Tier 3', { ...p, links: {} }), null);
    assert.equal(service('Tier 3', { ...p, suffix: '04' }), null);
    assert.equal(service('Tier 3', { ...p, missingReduction: true }), null);
    assert.equal(estimateCare(p, [{ service: 'Preventive drugs', allowed: 100 }]).owe, 0);
  }
});

test('Highmark NY pharmacy finders distinguish western and northeastern products by year', () => {
  for (const [county, region] of [
    ['36001', 'blueshieldneny'],
    ['36029', 'bcbswny'],
  ]) {
    const data = JSON.parse(
      readFileSync(new URL('../site/us/data/NY27/' + county + '.json', import.meta.url)),
    );
    const plans = data.plans.filter((p) => p.id.startsWith('40064NY'));
    assert.ok(plans.length);
    for (const plan of plans) {
      assert.equal(pharmacyLink(plan), undefined);
      assert.equal(
        pharmacyLink({ ...plan, directoryId: plan.id + '@27' })[1],
        'https://www.highmark.com/member/' + region + '/find-a-pharmacy',
      );
    }
  }
});

test('Massachusetts individual filings keep cost sharing separate from ConnectorCare', () => {
  const { individual, catalog } = JSON.parse(
    readFileSync(new URL('../site/us/standards/MA2027.json', import.meta.url)),
  );
  assert.equal(new Set(individual.map((p) => p.id)).size, 40);
  assert.equal(new Set(individual.map((p) => p.issuer)).size, 7);
  for (const p of individual) {
    assert.match(p.id, /MA\d{7}-01$/);
    assert.ok(catalog[p.issuer].some(([name, metal]) => name === p.name && metal === p.metal));
    for (const service of Object.keys(p.benefits)) {
      const result = designCosts(p, [{ service, amount: 500, count: 40 }]);
      assert.ok(result && result.owe >= 0 && result.owe <= p.max[0], p.name + ' ' + service);
    }
  }
  const plan = individual.find((p) => p.id === '42690MA1290077-01');
  assert.deepEqual(plan.ded, [2000, 250]);
  assert.equal(designCosts(plan, [{ service: 'Primary care', amount: 150, count: 2 }]).owe, 60);
  const missing = individual.find((p) => !p.benefits['MRI or CT scan']);
  assert.equal(designCosts(missing, [{ service: 'MRI or CT scan', amount: 200, count: 1 }]), null);
});

test('Excellus NY uses the filed drug schedule, office allowances and exceptions', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/NY27/36055.json', import.meta.url)));
  const pick = (name) => plans.find((p) => p.name.startsWith('Excellus · ' + name + ' ·'));
  const gold = pick('Gold Select'),
    bronze = pick('Bronze Select'),
    secure = pick('Bronze Secure Plus 3');
  const visit = (service) => ({ service, allowed: 200 });
  assert.equal(
    estimateCare(gold, ['Primary care', 'Specialist', 'Primary care', 'Specialist'].map(visit)).owe,
    290,
  );
  assert.equal(estimateCare(secure, Array(4).fill(visit('Primary care'))).owe, 200);
  const fill = (p) => estimateCare(p, [{ rules: new Map([[p.id, [['Tier 2', '000']]]]), allowed: 200 }]);
  assert.equal(fill(gold).owe, 35);
  assert.equal(fill(bronze).owe, 200);
  for (const t of ['Tier 0', 'Tier 1 · Check waiver', 'Tier 2 · Preventive list', 'Tier 4'])
    assert.equal(drugService(gold, [[t, '000']]), null);
  for (const changed of [{ links: {} }, { missingReduction: true }, { suffix: '05' }])
    assert.equal(fill({ ...gold, ...changed }), null);
});

test('Every 2027 New York product links to an insurer pharmacy resource', () => {
  const readNY = (path) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url)));
  const ids = new Set();
  for (const county of Object.keys(readNY('NY'))) {
    for (const plan of readNY('NY27/' + county).plans) {
      const link = pharmacyLink({ ...plan, directoryId: plan.id + '@27' });
      assert.ok(link?.[1]?.startsWith('https://'), plan.id);
      ids.add(plan.id);
    }
  }
  assert.equal(ids.size, 236);
});

test('Medica checks the year, state and benefit variant before applying retail tiers', () => {
  const read = (path) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url)));
  const plans = read('ND/' + read('ND')['38017'][2]).plans.filter((p) => p.issuer === 'Medica');
  const base = plans.find((p) => p.variants?.['04']);
  const tier = 'Tier 2 · Preferred generic';
  const service = (p, t = tier) => drugService(p, [[t, '001']]);
  assert.equal(service(base), 'Generic drugs');
  assert.equal(service(base, 'Tier 3 · Preferred brand or non-preferred generic'), 'Preferred brand drugs');
  assert.equal(service(base, 'Tier 4 · Non-preferred brand or generic'), 'Non-preferred brand drugs');
  for (const t of ['Tier 1 · ACA preventive', 'Tier 5 · Specialty', tier + ' · Check eligibility'])
    assert.equal(service(base, t), null);
  assert.equal(service({ ...base, suffix: '04' }), null);
  assert.equal(
    service({ ...base, links: { ...base.links, 'Drug list': 'https://www.Medica.com/NEDrugList-2027' } }),
    null,
  );
  assert.equal(
    service({
      ...base,
      suffix: '04',
      links: { ...base.links, 'Summary of benefits': base.variants['04'].summary },
    }),
    'Generic drugs',
  );
});

test('FHCP uses the benefit summary for 1340 and 1211, and each variant’s preferred retail price', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const schedules = read('rx/retail/FL2027');
  const ids = new Set();
  const service = (p, tier) => drugService(p, [[tier, '000']]);
  const byId = new Map();
  for (const [, , hash] of Object.values(read('data/FL'))) {
    for (const p of read('data/FL/' + hash).plans) {
      if (!p.id.startsWith('56503FL') || byId.has(p.id)) continue;
      byId.set(p.id, p);
      attachRetail(p, schedules);
      const list = read('rx/' + read('rx/FL')[p.id]);
      assert.equal(p.links['Drug list'], list.sources[0]);
      for (const [suffix, variant] of Object.entries({ '01': p, ...p.variants })) {
        const plan =
          suffix === '01'
            ? p
            : { ...p, ...variant, suffix, links: { ...p.links, 'Summary of benefits': variant.summary } };
        ids.add(p.id + '-' + suffix);
        assert.equal(service(plan, 'Tier 1'), null);
        assert.equal(service(plan, 'Tier 3 · Check exception'), null);
        for (let n = 2; n <= plan.retail.charges.length; n++) {
          const key = service(plan, 'Tier ' + n);
          assert.equal(key, 'Tier ' + n + ' drugs');
          assert.ok(estimateCare(plan, [{ service: key, allowed: 80 }]));
        }
      }
    }
  }
  assert.equal(byId.size, 25);
  assert.equal(ids.size, 49);
  const base = byId.get('56503FL3480001');
  assert.equal(base.benefits['Tier 2 drugs'], '$3');
  assert.equal(base.benefits['Tier 3 drugs'], '$10');
  assert.equal(service({ ...base, suffix: '04' }, 'Tier 2'), null);
  assert.equal(service({ ...base, links: {} }, 'Tier 3'), null);
  assert.match(byId.get('56503FL3480008').links['Drug list'], /QHP_NS.pdf$/);
  for (const pid of ['56503FL3480011', '56503FL3490011'])
    assert.match(byId.get(pid).links['Drug list'], /QHP_Formulary.pdf$/);
  const standard = byId.get('56503FL3480014');
  assert.equal(standard.benefits['Tier 2 drugs'], '$20');
  assert.equal(standard.variants['06'].benefits['Tier 2 drugs'], 'No Charge');
  assert.equal(service(standard, 'Tier 6'), null);
});

test('Wisconsin Prime retail pricing checks the network within the shared issuer', () => {
  const read = (path) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url)));
  const base = read('WI/' + read('WI')['55061'][2]).plans.find((p) => p.id.startsWith('38345WI024'));
  const service = (p) => drugService(p, [['Tier 2 · Preferred generic', '000']]);
  assert.equal(service(base), 'Generic drugs');
  assert.equal(
    service({ ...base, links: { ...base.links, 'Drug list': 'https://www.DeanCare.com/WIDrugList-2027' } }),
    null,
  );
  assert.equal(service({ ...base, suffix: '05' }), null);
});

test('Idaho QHP drug estimates require the correct summary for each Silver variant', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/ID27/16001.json', import.meta.url)));
  const base = plans.find((p) => p.id === '61589ID2360168');
  const service = (p, tier = 'Preferred generic') => drugService(p, [[tier, '000']]);
  assert.equal(service(base), 'Preferred generic drugs');
  assert.equal(service(base, 'Non-preferred generic'), 'Non-preferred generic drugs');
  assert.equal(service(base, 'Preferred generic · Check restrictions'), null);
  assert.equal(service({ ...base, suffix: '05' }), null);
  for (const variant of ['04', '05', '06']) {
    const { plan } = applySavings({ plan: base, premium: 100 }, { variant, credit: 0 }, -1);
    assert.equal(service(plan), 'Preferred generic drugs');
  }
  assert.equal(service(plans.find((p) => p.name === 'Hometown Southwest Gold 2000')), null);
});

test('CareFirst exchange fills use the local chart and the selected Maryland Value schedule', () => {
  const read = (path) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url))).plans;
  const dc = read('DC27/11001').find((p) => p.id === 'DC27-CF01');
  const md = read('MD27/24510').find((p) => p.id === '28137MD0370019');
  const fill = (plan, tier = 'Tier 1 · Generic') =>
    estimateCare(plan, [{ rules: new Map([[plan.id, [[tier, '000']]]]), allowed: 100 }])?.owe;
  assert.equal(fill(dc), 25);
  assert.equal(fill(md), 25);
  for (const [variant, cost] of [
    ['04', 25],
    ['05', 6],
    ['06', 0],
  ]) {
    const { plan } = applySavings({ plan: md, premium: 100 }, { variant, credit: 0 }, -1);
    assert.equal(fill(plan), cost);
  }
  assert.equal(fill({ ...dc, links: md.links }), undefined);
  assert.equal(fill({ ...md, suffix: '05' }), undefined);
  assert.equal(fill(md, 'Tier 1 · Generic · Check eligibility'), undefined);
  assert.equal(fill(md, 'Medical benefit only'), undefined);
});

test('Wellmark uses only the selected year and local benefit schedule for Blue Rx Essentials', () => {
  const read = (path) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + path + '.json', import.meta.url)));
  const load = (state, fips, id) => read(state + '/' + read(state)[fips][2]).plans.find((p) => p.id === id);
  const ia = load('IA', '19153', '25896IA0370003'),
    sd = load('SD', '46005', '50305SD0310008');
  const service = (p, tier = 'Tier 1') => drugService(p, [[tier, '000']]);
  assert.equal(service(ia), 'Generic drugs');
  assert.equal(service(sd, 'Tier 3'), 'Non-preferred brand drugs');
  assert.equal(service({ ...ia, links: sd.links }), null);
  assert.equal(service({ ...ia, suffix: '05' }), null);
  assert.equal(
    service(applySavings({ plan: ia, premium: 100 }, { credit: 0, variant: '05' }, -1).plan),
    'Generic drugs',
  );
  for (const tier of [
    'Preferred specialty',
    'Specialty · Medical benefit',
    'Tier 1 · Check eligibility',
    'Not covered',
  ])
    assert.equal(service(ia, tier), null);
});

test('Minnesota Medica historical charges stay with their exact standard 2026 plans', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const schedules = read('standards/MN2026');
  const { plans } = read('data/MN/' + read('data/MN')['27053'][2]);
  const base = plans.find((p) => p.id === '31616MN0420005');
  for (const [year, change] of [
    [2027, {}],
    [2026, { suffix: '05' }],
    [2026, { ded: [0] }],
    [2026, { id: '31616MN0420011' }],
  ]) {
    const p = { ...base, ...change };
    attachHistorical(p, schedules, year);
    assert.deepEqual(p.benefits, {});
  }
  attachHistorical(base, schedules, 2026);
  assert.equal(estimateCare(base, [{ service: 'Specialist', allowed: 200 }]).owe, 150);
  assert.equal(drugService(base, [['Tier 2 · Preferred generic', '000']]), 'Generic drugs');
  assert.equal(drugService(base, [['Tier 2 · Preferred generic · Check eligibility', '001']]), null);
});

test('Annual ranges hold tiers fixed per product and replay all care before ranking', () => {
  const p = JSON.parse(readFileSync(new URL('../site/us/data/ID27/16001.json', import.meta.url))).plans.find(
    (p) => p.id === '26002ID0010068',
  );
  const rules = new Map([[p.id, [['GENERIC', '000']]]]);
  const a = { service: 'A', allowed: 100, rules };
  const b = { ...a, service: 'B' };
  const visit = { service: 'Primary care', allowed: 100 };
  const offers = { 'Primary care': 'Virtual' };
  const quote = (items) => annualComparison(p, items, 1, offers);
  assert.deepEqual(quote([a, visit, a, b]).careRange, [45, 105]);
  assert.deepEqual(quote([a, visit, a, { ...b, ncTiers: { RxCore: 3 } }]).careRange, [65, 105]);
  assert.equal(quote([a, { service: 'Unknown', allowed: 1 }]).result, null);
  assert.equal(quote([{ ...a, ncTiers: { RxCore: 4 } }]).result, null);
  assert.equal(quote([{ ...a, allowed: 5 }]).result.owe, 5);
  assert.equal(quote([{ ...a, allowed: 5 }]).tierIndependent, true);
  assert.equal(quote(Array.from({ length: 7 }, (_, i) => ({ ...a, service: String(i) }))).needsTier, true);
  assert.deepEqual(annualComparison({ ...p, max: [25] }, [a, a], 1).result.owe, 25);
});

test('UPMC prices in-network care across 56 products and 36 reduced Silver schedules', () => {
  const read = (name) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + name + '.json', import.meta.url)));
  const plans = new Map();
  let counties = 0,
    variants = 0;
  for (const county of Object.keys(read('PA'))) {
    const local = read('PA27/' + county).plans.filter((p) => p.issuer.startsWith('UPMC'));
    if (local.length) counties++;
    for (const p of local) plans.set(p.id, p);
  }
  assert.equal(plans.size, 56);
  assert.equal(counties, 40);
  for (const p of plans.values()) {
    const designs = [p];
    for (const variant of Object.keys(p.variants || {})) {
      const adjusted = applySavings({ plan: p, premium: 10000 }, { variant, credit: 0 }, -1).plan;
      assert.equal(adjusted.guidePage, variant === '04' ? 26 : 27);
      assert.ok(adjusted.max[0] < p.max[0]);
      assert.ok(!adjusted.missingReduction);
      designs.push(adjusted);
      variants++;
    }
    for (const design of designs) {
      for (const service of Object.keys(design.benefits)) {
        for (const members of [1, 2])
          assert.ok(
            estimateCare(design, [{ service, allowed: 800 }], 0, 0, members),
            design.name + ' ' + service,
          );
      }
    }
    if (p.guidePage === 24) {
      for (const service of Object.keys(p.initialCopays)) {
        const item = { service, allowed: 250 };
        const year = estimateCare(p, [item, item, { ...item, member: 1 }], 0, 0, 2);
        assert.deepEqual(
          year.parts.map((q) => q.owe),
          [0, Number(p.benefits[service].slice(1)), 0],
        );
      }
    }
    if (p.ded[0] === 2900) {
      const visit = { service: 'Specialist', allowed: 4000 };
      assert.equal(estimateCare(p, [visit]).owe, 3010);
      assert.equal(estimateCare(p, [visit], 0, 0, 2).owe, 4000);
    }
    if (p.guidePage === 25) {
      const annual = videoComparison(
        p,
        [
          { service: 'Primary care', allowed: 150 },
          { service: 'Specialist', allowed: 150 },
        ],
        1,
        videoVisits(null, p),
      );
      assert.equal(annual.videoSavings, p.metal === 'Silver' ? 35 : 50);
      assert.equal(annual.result.owe, p.metal === 'Silver' ? 50 : 80);
    }
  }
  assert.equal(variants, 36);
  assert.deepEqual(plans.get('16481PA0120038').ded, [12000]);
});

import { formularyRows } from '../site/us/compare.mjs';

test('UPMC Advantage Choice connects generic strengths to 52 base and 36 reduced schedules', () => {
  const read = (name) => JSON.parse(readFileSync(new URL('../site/us/' + name + '.json', import.meta.url)));
  const mapping = read('rx/2027/PA');
  const list = read('rx/2027/' + mapping['16481PA0050101']);
  const drugs = new Map([...formularyRows(list)].map(([name, i, id]) => [name, [list.rules[i], id]]));
  const [generic, code] = drugs.get('allopurinol oral tablet 100 mg');
  assert.equal(code, '197319');
  assert.equal(drugs.get('allopurinol oral tablet 300 mg')[1], '197320');
  assert.equal(drugs.get('pantoprazole oral tablet,delayed release (dr/ec)')[1], '');
  const [preventive] = drugs.get('atorvastatin oral tablet 10 mg');
  const [cancer] = drugs.get('abiraterone oral tablet');
  const seen = new Set();
  let priced = 0,
    reduced = 0;
  for (const fips of Object.keys(read('data/PA'))) {
    for (const p of read('data/PA27/' + fips).plans) {
      if (!p.issuer.startsWith('UPMC') || seen.has(p.id)) continue;
      seen.add(p.id);
      assert.equal(mapping[p.id], mapping['16481PA0050101']);
      assert.equal(p.links['Drug list'], list.sources[0]);
      assert.match(pharmacyLink(p)[1], /upmchealthplan/);
      assert.equal(drugService({ ...p, links: {} }, [generic]), null);
      assert.equal(drugService({ ...p, missingReduction: true }, [generic]), null);
      assert.equal(drugService(p, [preventive]), null);
      assert.equal(drugService(p, [cancer]), null);
      const fill = { rules: new Map([[p.id, [generic]]]), allowed: 100 };
      if (p.metal === 'Catastrophic') {
        assert.equal(estimateCare(p, [fill]), null);
        continue;
      }
      priced++;
      assert.ok(estimateCare(p, [fill]).owe > 0);
      for (const variant of Object.keys(p.variants || {})) {
        const plan = applySavings({ plan: p, premium: 30000 }, { variant, credit: 0 }, -1).plan;
        assert.equal(
          estimateCare(plan, [fill]).owe,
          variant === '04' ? (plan.name.includes('VirtualCare') ? 10 : 20) : 0,
        );
        reduced++;
      }
    }
  }
  assert.deepEqual([seen.size, priced, reduced], [56, 52, 36]);
});

test('IBX Value January changes price only eligible five-tier entries', () => {
  const read = (name) => JSON.parse(readFileSync(new URL('../site/us/' + name + '.json', import.meta.url)));
  const mapping = read('rx/2027/PA');
  const list = read('rx/2027/' + mapping['31609PA0070002']);
  const rules = new Map([...formularyRows(list)].map(([name, i, code]) => [name, [list.rules[i], code]]));
  const [low, code] = rules.get('allopurinol oral tablet 100 mg');
  assert.equal(code, '197319');
  let designs = 0;
  for (const p of read('data/PA27/42101').plans.filter((p) => p.ibxPharmacy)) {
    assert.equal(mapping[p.id], mapping['31609PA0070002']);
    assert.equal(drugService({ ...p, links: {} }, [low]), null);
    assert.equal(drugService({ ...p, missingReduction: true }, [low]), null);
    for (const variant of [null, ...Object.keys(p.variants || {})]) {
      const { plan } = applySavings({ plan: p, premium: 10000 }, { credit: 0, variant }, -1);
      const item = { rules: new Map([[plan.id, [low]]]), allowed: 100 };
      assert.equal(
        estimateCare(plan, [item]).owe,
        estimateCare(plan, [{ service: 'Preferred generic drugs', allowed: 100 }]).owe,
      );
      assert.equal(drugService(plan, [rules.get('Epclusa Tablet 200-50mg Oral')[0]]), 'Specialty drugs');
      assert.equal(drugService(plan, [rules.get('Epclusa Tablet 400-100mg Oral')[0]]), null);
      assert.equal(drugService(plan, [rules.get('phentermine tab 8mg, 37.5mg')[0]]), null);
      designs++;
    }
  }
  assert.equal(designs, 44);
});

test('Medical Mutual retail costs distinguish regular generics, preventive exceptions and dose limits', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const schedules = read('rx/retail/OH2027');
  const mapping = read('rx/OH');
  const seen = new Set();
  const list = read('rx/' + mapping['80627OH0250005']);
  assert.equal(list.rows.length, 3052);
  const drugs = new Map([...formularyRows(list)].map(([name, i, code]) => [code, list.rules[i]]));
  assert.deepEqual(drugs.get('251872'), ['Tier 1B · Generic', '001', 'PDF page 111']);
  assert.deepEqual(drugs.get('314200'), ['Tier 1B · Generic', '000', 'PDF page 111']);
  const aimovig = list.rows.find(([name]) => name.startsWith('AIMOVIG AUTOINJECTOR'));
  assert.equal(list.rules[aimovig[1]][1], '101');
  for (const [, , hash] of Object.values(read('data/OH'))) {
    for (const p of read('data/OH/' + hash).plans) {
      if (!p.id.startsWith('80627OH')) continue;
      assert.equal(mapping[p.id], mapping['80627OH0250005']);
      attachRetail(p, null);
      assert.equal(p.benefits['Generic drugs'], undefined);
      assert.equal(drugService(p, [drugs.get('251872')]), null);
      attachRetail(p, schedules);
      for (const [suffix, variant] of Object.entries({ '01': p, ...p.variants })) {
        const plan =
          suffix === '01'
            ? p
            : { ...p, ...variant, suffix, links: { ...p.links, 'Summary of benefits': variant.summary } };
        seen.add(p.id + '-' + suffix);
        assert.equal(drugService(plan, [drugs.get('251872')]), 'Generic drugs');
        const preventive = drugService(plan, [['Tier 1A · Standard Plus preventive generic', '000']]);
        if (Number(p.id.slice(-2)) < 15) {
          assert.equal(preventive, 'Standard Plus preventive generic drugs');
          assert.equal(estimateCare(plan, [{ service: preventive, allowed: 100 }]).owe, 0);
        } else assert.equal(preventive, null);
        assert.equal(drugService(plan, [['Tier 5 · ACA preventive', '000']]), null);
        assert.ok(estimateCare(plan, [{ service: 'Generic drugs', allowed: 100 }]));
      }
      if (p.id === '80627OH0250005') {
        assert.equal(p.benefits['Generic drugs'], '$20');
        assert.equal(p.variants['06'].benefits['Generic drugs'], '$5');
      }
    }
  }
  assert.equal(seen.size, 19);
});

test('Core NH verifies retail tiers across plan variants and distinguishes age-based approval', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const schedules = read('rx/retail/NH2027');
  const refs = read('rx/NH');
  const seen = new Set();
  for (const [, , file] of Object.values(read('data/NH'))) {
    for (const base of read('data/NH/' + file).plans) {
      if (!base.id.startsWith('59025NH') || seen.has(base.id + '-01')) continue;
      const list = read('rx/' + refs[base.id]);
      const rules = new Map([...formularyRows(list)].map(([name, r, code]) => [code, list.rules[r]]));
      const dose = rules.get('197603');
      const age = list.rows.find(([name]) => name.startsWith('amitriptyline hcl oral tablet 10 mg'));
      assert.match(list.rules[age[1]][1], /^\?/);
      assert.match(list.rules[age[1]][2], /12 and younger/);
      assert.equal(drugService(base, [dose]), null);
      attachRetail(base, schedules);
      const n = base.retail.coreNH;
      assert.equal(list.rows.length, n === 5 ? 2375 : 2370);
      assert.ok(list.sources[0].endsWith('HPHC-NH-' + n + 'T-Comprehensive.pdf'));
      assert.equal(dose[0], n === 5 ? 'Tier 2' : 'Tier 1');
      for (const [suffix, v] of Object.entries({ '01': base, ...base.variants })) {
        seen.add(base.id + '-' + suffix);
        const p =
          suffix === '01'
            ? base
            : { ...base, ...v, suffix, links: { ...base.links, 'Summary of benefits': v.summary } };
        assert.equal(p.benefits['Generic drugs'], undefined);
        for (let tier = 1; tier <= n; tier++) {
          const entries = [['Tier ' + tier, '000']];
          assert.equal(drugService(p, entries), 'Tier ' + tier + ' drugs');
          assert.ok(estimateCare(p, [{ rules: new Map([[p.id, entries]]), allowed: 100 }]));
        }
        assert.equal(drugService({ ...p, links: {} }, [dose]), null);
        assert.equal(drugService(p, [['Tier 2 · Check special pricing', '000']]), null);
        assert.equal(drugService(p, [['Medical benefit', '000']]), null);
        if (base.id.endsWith('0113'))
          assert.equal(
            estimateCare(p, [{ rules: new Map([[p.id, [dose]]]), allowed: 100 }]).owe,
            { '01': 45, '04': 35, '05': 35, '06': 10 }[suffix],
          );
      }
    }
  }
  assert.equal(seen.size, 18);
});

test('WellSense Clarity keeps medical and conditional drugs separate and recovers compressed PDF columns', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const refs = read('rx/NH');
  const list = read('rx/' + refs['13219NH0010001']);
  assert.equal(list.rows.length, 2433);
  const rules = new Map([...formularyRows(list)].map(([name, r, code]) => [code, list.rules[r]]));
  const drug = (prefix) => list.rules[list.rows.find(([name]) => name.startsWith(prefix))[1]];
  assert.deepEqual(rules.get('251872'), ['Tier 2', '001', '1 per 1 day · PDF page 94']);
  assert.deepEqual(rules.get('197319'), ['Tier 1', '001', '8 per 1 day · PDF page 101']);
  assert.equal(drug('ACTIMMUNE SUBCUTANEOUS')[1], '100');
  assert.equal(drug('OMNITROPE SUBCUTANEOUS CARTRIDGE')[1], '101');
  assert.equal(drug('ERTACZO TOPICAL')[1], '011');
  const plans = read('data/NH/' + read('data/NH')['33001'][2]).plans.filter((p) =>
    p.id.startsWith('13219NH'),
  );
  assert.equal(plans.length, 7);
  let checked = 0;
  for (const base of plans) {
    for (const [suffix, v] of Object.entries({ '01': base, ...base.variants })) {
      const p =
        suffix === '01'
          ? base
          : { ...base, ...v, suffix, links: { ...base.links, 'Summary of benefits': v.summary } };
      const entries = [rules.get('251872')];
      assert.equal(drugService(p, entries), 'Preferred brand drugs');
      assert.equal(drugService({ ...p, links: {} }, entries), null);
      assert.equal(drugService(p, [drug('VANCOMYCIN IN 0.9')]), null);
      assert.equal(drugService(p, [drug('CAYA CONTOURED')]), null);
      const price = estimateCare(p, [{ rules: new Map([[p.id, entries]]), allowed: 100 }]);
      assert.ok(price);
      if (base.id === '13219NH0010001') assert.equal(price.owe, 30);
      checked++;
    }
  }
  assert.equal(checked, 16);
});

test('2027 CO-OP and University of Utah prescriptions use verified tiers on standard and Silver variants', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  for (const [state, prefix, count] of [
    ['ID', '38128ID', 11],
    ['MT', '32225MT', 13],
    ['UT', '42261UT', 12],
  ]) {
    const folder = state === 'ID' ? 'rx/2027/' : 'rx/';
    const mapping = read(folder + state);
    const plans = new Map();
    for (const [county, [, , hash]] of Object.entries(read('data/' + state))) {
      const items = read(state === 'ID' ? 'data/ID27/' + county : 'data/' + state + '/' + hash);
      for (const p of items.plans) if (p.id.startsWith(prefix)) plans.set(p.id, p);
    }
    assert.equal(plans.size, count);
    for (const base of plans.values()) {
      const data = read(folder + mapping[base.id]);
      const rules = new Map(data.rows.map(([, i, id]) => [id, data.rules[i]]));
      assert.equal(data.year, 2027);
      assert.equal(rules.get('251872')[1], '001');
      if (state !== 'UT') {
        assert.match(rules.get('251872')[2], /PDF page 165/);
        assert.equal(rules.get('1364447')[0], 'PREFERRED-BRAND');
        assert.match(rules.get('1364447')[2], /PDF page 22/);
      }
      for (const [suffix, v] of Object.entries({ '01': base, ...base.variants })) {
        const p =
          suffix === '01'
            ? base
            : { ...base, ...v, suffix, links: { ...base.links, 'Summary of benefits': v.summary } };
        const cost = (id) => estimateCare(p, [{ rules: new Map([[p.id, [rules.get(id)]]]), allowed: 100 }]);
        assert.ok(cost('251872'));
        assert.equal(drugService(p, [rules.get('197541')]), 'Preferred brand drugs');
        assert.equal(drugService({ ...p, links: {} }, [rules.get('251872')]), null);
        if (state !== 'UT') {
          assert.equal(cost('314076').owe, 0);
          assert.equal(drugService(p, [['Check brand tier', '000']]), null);
          if (p.id === '38128ID0100002') assert.equal(cost('1364447').owe, 45);
        }
      }
    }
  }
});

test('New York single-adult benchmarks stay separate from community-rated plan tiers', () => {
  const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path + '.json', import.meta.url)));
  const { counties } = read('premiums/NY2027');
  assert.deepEqual(Object.keys(counties).sort(), Object.keys(read('data/NY')).sort());
  for (const state of ['NY', 'VT']) {
    for (const [fips, [, area]] of Object.entries(read('data/' + state))) {
      const { plans } = read('data/' + state + '27/' + fips);
      for (const plan of plans) {
        const band = plan.rates[area];
        assert.equal(band.length, 8);
        band.forEach((amount, tier) => {
          assert.ok(amount > 0);
          for (const age of [21, 40, 64]) assert.equal(price(plan, area, age, -1, tier).premium, amount);
        });
      }
      if (state === 'VT') continue;
      const row = counties[fips];
      const rates = (ages) => householdRates(undefined, row, ages);
      assert.deepEqual(rates([21]), rates([64]));
      assert.equal(rates([40, 41]), null);
      assert.equal(rates([20]), null);
      const [bronze, silver] = rates([40]);
      assert.equal(
        bronze,
        Math.min(...plans.filter((p) => p.metal === 'Bronze').map((p) => p.rates[area][0])),
      );
      assert.ok(benchmarkSavings2027(silver, state, 1, 35000, [40]).credit > 0);
    }
  }
  assert.deepEqual(householdRates(undefined, counties['36005'], [40]), [71928, 105273]);
});

test('Blue Cross of Idaho office prices follow Silver variants and service limits', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/ID27/16001.json', import.meta.url)));
  const p = plans.find((row) => row.id === '61589ID2360081');
  const visit = [{ service: 'Outpatient mental health', allowed: 119.98 }];
  assert.equal(estimateCare(p, visit).owe, 25);
  assert.equal(estimateCare({ ...p, ...p.variants['05'] }, visit).owe, 20);
  assert.equal(estimateCare({ ...p, ...p.variants['06'] }, visit).owe, 0);
  assert.match(p.limits['Outpatient mental health'].note, /Office visit only/);
  assert.match(p.limits['Medical equipment'].note, /Preapproval/);
  const therapy = Array.from({ length: 21 }, () => ({ service: 'Rehabilitative PT and OT', allowed: 100 }));
  assert.equal(estimateCare(p, therapy.slice(1)).owe, 2000);
  assert.equal(estimateCare(p, therapy), null);
});

test('Fidelis medical supplies use the filing for standard and nonstandard plans', () => {
  const { plans } = JSON.parse(readFileSync(new URL('../site/us/data/NY27/36081.json', import.meta.url)));
  const rows = plans.filter((p) => p.issuer === 'Fidelis Care');
  assert.equal(rows.length, 13);
  for (const p of rows) {
    const items = [{ service: 'Medical equipment', allowed: 100 }];
    const cost = { Platinum: 10, Gold: 20, Silver: 30, Bronze: 50, Catastrophic: 0 }[p.metal];
    assert.equal(estimateCare(p, items).owe, p.ded[0] ? 100 : cost);
    assert.equal(estimateCare(p, items, p.ded[0], p.ded[0]).owe, cost);
    assert.ok(p.links['Equipment and medical supplies'].endsWith(p.nyStandard ? '#page=28' : '#page=36'));
  }
});

test('Colorado Anthem catastrophic office exception applies only to introductory primary care', () => {
  for (const [county, id] of [['08031', '76680CO0220030'], ['08001', '76680CO0220062']]) {
    const path = new URL('../site/us/data/CO27/' + county + '.json', import.meta.url);
    const p = JSON.parse(readFileSync(path)).plans.find((row) => row.id === id);
    const quote = (service) => estimateCare(p, [{ service, allowed: 120 }]).owe;
    assert.equal(quote('Primary care'), 30);
    assert.equal(quote('Medical equipment'), 120);
    assert.equal(quote('Outpatient mental health'), 120);
    assert.equal(quote('Eligible preventive care'), 0);
  }
});

test('Georgia and Maryland catastrophic office visit allowances end after three visits', () => {
  const load = (file, id) =>
    JSON.parse(readFileSync(new URL('../site/us/data/' + file + '.json', import.meta.url))).plans.find(p => p.id === id);
  const ga = load('GA27/13003', '49046GA0700001');
  const md = load('MD27/24003', '72545MD0010004');
  const office = { service: 'Primary care', allowed: 100 };
  const mental = { service: 'Outpatient mental health', allowed: 90 };
  assert.equal(estimateCare(ga, [office, office, office, office]).owe, 220);
  assert.equal(estimateCare(ga, [office], 0, 0, 1, 3).owe, 100);
  assert.equal(estimateCare(md, [office, mental, office, mental]).owe, 90);
});

test('Local comparisons retain age-rated households and example choices independently of savings', () => {
  const save = (state, county) => snapshot(
    {
      state, county, year: 2027, selected: [], onlySelected: false,
      medicines: new Map(), providers: [],
      basket: [{ service: 'Primary care', qty: 2, allowed: 80, localRates: new Map(), example: 'Routine care' }],
    },
    key => ({ value: key === 'ages' ? '36, 8' : '', checked: false, hidden: key === 'household' }),
  );
  const restored = decode(JSON.stringify(save('CO', '08031')));
  assert.equal(restored.inputs.ages, '36, 8');
  assert.equal(restored.basket[0].example, 'Routine care');
  assert.equal(save('NY', '36061').inputs.ages, undefined);
  assert.equal(save('VT', '50007').inputs.ages, undefined);
});
