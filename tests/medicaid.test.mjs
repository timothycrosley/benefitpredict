import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import docs from '../site/us/medicaid-data.mjs';
import { authorizationFor, comparisonRows, extraBenefitsFor, plansFor, regionFor, serviceMatches } from '../site/us/medicaid.mjs';

test('every area with a reviewed state roster has results', () => {
  for (const [state, doc] of Object.entries(docs)) {
    const areas = JSON.parse(readFileSync(new URL('../site/us/data/' + state + '.json', import.meta.url)));
    for (const id of Object.keys(areas)) {
      const region = regionFor(doc, id);
      if (doc.regions) {
        assert.ok(region, state + id);
        assert.deepEqual(plansFor(doc, id).map(p => p.name), region.plans);
        if (!region.plans.length) assert.ok(region.note);
      } else {
        assert.equal(plansFor(doc, id).length > 0, Boolean(doc.plans), state + id);
      }
    }
  }
});

test('Texas STAR follows local charts including Goliad and regional phone numbers', () => {
  const { TX } = docs;
  assert.equal(TX.regions.length, 13);
  assert.equal(TX.regions.flatMap(r => r.counties).length, 254);
  assert.match(regionFor(TX, '48175').chart.url, /nueces-star/);
  const driscoll = county => plansFor(TX, county).find(p => p.name === 'Driscoll');
  assert.equal(driscoll('48175').phone, '877-220-6376');
  assert.equal(driscoll('48215').phone, '855-425-3247');
  assert.equal(driscoll().phone, undefined);
  assert.equal(driscoll().details['Service areas'], 'Hidalgo, Nueces');
  assert.equal(plansFor(TX, '48201').length, 5);
  assert.equal(plansFor(TX, '48113').length, 3);
});

test('program rules distinguish local choices, specialty plans and unlisted counties', () => {
  assert.equal(plansFor(docs.CO, '08031')[0].name, 'Elevate Medicaid Choice (Denver Health)');
  assert.equal(plansFor(docs.CO, '08077')[0].name, 'Rocky Mountain Health Plans PRIME');
  assert.deepEqual(plansFor(docs.CO, '08041'), []);
  assert.equal(regionFor(docs.UT, '49001').name, 'Fee-for-service option');
  assert.equal(regionFor(docs.UT, '49035').name, 'Health plan required');
  const florida = county => plansFor(docs.FL, county).map(p => p.name);
  assert.ok(florida('12086').includes('Molina Healthcare'));
  assert.ok(!florida('12011').includes('Molina Healthcare'));
  assert.ok(!florida('12011').includes('Florida Community Care'));
  assert.ok(florida('12011').some(name => name.includes('specialty only')));
});

test('county exceptions distinguish city, county and statewide entries', () => {
  assert.equal(plansFor(docs.AZ, '04019').length, 3);
  assert.equal(plansFor(docs.AZ, '04013').length, 6);
  assert.equal(plansFor(docs.MD, '24510').length, 8);
  assert.equal(plansFor(docs.MD, '24001').length, 5);
  assert.equal(plansFor(docs.NJ, '34019').length, 4);
  assert.equal(plansFor(docs.NJ, '34001').length, 5);
  assert.ok(!plansFor(docs.OR, '41039').some(plan => plan.name.startsWith('PacificSource')));
  assert.equal(plansFor(docs.HI, '15003').length, 5);
  assert.equal(plansFor(docs.HI, '15007').length, 4);
  assert.equal(plansFor(docs.NY, '36005').length, 7);
  assert.ok(plansFor(docs.NY, '36045').some(p => p.name.startsWith('UnitedHealthcare')));
  assert.deepEqual(plansFor(docs.NY, '36001').map(p => p.name), [
    'Capital District Physicians’ Health Plan', 'MVP Health Plan', 'Fidelis', 'UnitedHealthcare of New York',
  ]);
});

test('medical terms find related topics without changing the source rule', () => {
  assert.ok(serviceMatches('Advanced imaging', 'MRI scan'));
  assert.ok(serviceMatches('Diagnostic CT, MRI or PET', 'imaging'));
  assert.ok(serviceMatches('Planned hospital admission', 'inpatient'));
  assert.ok(serviceMatches('Medical equipment', 'DME'));
  assert.ok(serviceMatches('ABA therapy for autism', 'applied behavior'));
  assert.ok(serviceMatches('Chemotherapy', 'oncology'));
  assert.ok(serviceMatches('Spine surgery', 'back surgery'));
  assert.ok(serviceMatches('Enteral nutrition', 'tube feeding'));
  assert.ok(serviceMatches('Family planning', 'birth control'));
  assert.ok(!serviceMatches('Non-emergency medical transportation', 'emergency'));
  assert.ok(!serviceMatches('Advanced imaging', 'MRI therapy'));
  assert.ok(!serviceMatches('Prescriptions', 'CT'));
});

test('MassHealth uses town service areas independent of the marketplace county', () => {
  assert.equal(Object.keys(docs.MA.towns).length, 519);
  assert.equal(new Set(Object.values(docs.MA.towns)).size, 38);
  for (const town of Object.keys(docs.MA.towns)) {
    assert.ok(plansFor(docs.MA, '', town).some(p => p.name === 'WellSense Essential MCO'));
  }
  assert.equal(docs.MA.towns.Cambridge, 'Somerville');
  assert.equal(docs.MA.towns['West Tisbury'], 'Oak Bluffs');
  const hasCHA = town => plansFor(docs.MA, '25017', town).some(p => p.name === 'Tufts Health Together with CHA');
  assert.ok(hasCHA('Cambridge'));
  assert.ok(!hasCHA('Lowell'));
  assert.deepEqual(plansFor(docs.MA, '', 'Unknown'), []);
});

test('comparison chart columns stay aligned with the named plans', () => {
  const phone = name => docs.NE.plans.find(p => p.name === name).details['Mobile phone support'];
  assert.match(phone('Molina Healthcare'), /Lifeline/);
  assert.match(phone('Nebraska Total Care'), /reliable/);
  assert.match(phone('UnitedHealthcare Community Plan'), /own device/);
  const meals = docs.VA.plans.find(p => p.name === 'Humana Healthy Horizons').details;
  assert.equal(meals['Meals after a hospital stay · 2025 chart'], 'Up to 56 meals.');
});

test('every state has searchable authorization evidence at program or plan level', () => {
  for (const [state, doc] of Object.entries(docs)) {
    const plans = doc.plans || [];
    assert.ok(doc.authorization || plans.some(p => p.authorization), state);
    for (const plan of plans) {
      assert.match(plan.materials.url, /^https:\/\//);
      assert.ok(plan.materials.checked <= doc.reviewed);
      assert.ok(Object.keys(plan.authorization.services).length > 0, plan.name);
      assert.ok(authorizationFor(plan).size >= 2, plan.name);
    }
  }
});

test('each service cites the document that supports it', () => {
  const plan = docs.ND.plans[0];
  const rules = authorizationFor(plan);
  assert.equal(rules.get('Emergency care').url, plan.materials.url);
  assert.equal(rules.get('Prescriptions').url, plan.authorization.url);
  assert.equal(rules.get('Advanced imaging'), undefined);
});

test('provider directories stay with the participating plans', () => {
  for (const id of ['41019', '41039', '41043']) {
    const plan = plansFor(docs.OR, id).find(p => p.name.startsWith('Trillium'));
    assert.match(plan.providerDirectory.url, /trilliumohp\.com/);
  }
  assert.match(docs.NY.providerDirectory.url, /health\.ny\.gov/);
});

test('special programs stay distinct from general plan charts', () => {
  const special = docs.DC.plans.find(p => p.name.includes('Special Needs'));
  assert.match(special.details['Food and nutrition'], /CASSIP/);
  const vision = name => docs.IL.plans.find(p => p.name === name).details['Eyewear · March 2026'];
  assert.match(vision('CountyCare Health Plan'), /\$125/);
  assert.match(vision('YouthCare'), /isn’t in this chart/);
  assert.match(docs.MO.plans[0].details['Asthma support'], /catalog/);
  assert.match(docs.KY.plans[2].details['Pregnancy and newborn support · 2026'], /\$150/);
});

test('related comparisons preserve the scope of each rule and count each plan once', () => {
  const ct = 'Diagnostic CT, MRI or PET';
  const imaging = 'Advanced imaging';
  const a = new Map([[ct, {}], [imaging, {}]]);
  const b = new Map([[imaging, {}]]);
  const unknown = new Map();
  assert.deepEqual(comparisonRows([a, b, unknown]), [
    { title: 'Imaging and scans', labels: [imaging, ct], count: 2 },
  ]);
  assert.deepEqual(comparisonRows([b]), [{ title: imaging, labels: [imaging], count: 1 }]);
});

test('Pennsylvania includes the Northeast under one AmeriHealth entry', () => {
  const northeast = plansFor(docs.PA, '42015').filter(p => p.name.startsWith('AmeriHealth'));
  assert.equal(northeast.length, 1);
  assert.equal(northeast[0].phone, '888-991-7200');
  assert.equal(northeast[0].counties.length, 62);
  const topic = 'Physical, occupational and speech therapy';
  assert.match(authorizationFor(northeast[0]).get(topic).services[topic], /24 outpatient visits/);
});

test('Wisconsin keeps plan handbook rules separate from the state model contract', () => {
  const plan = docs.WI.plans.find(p => p.name.startsWith('Security Health'));
  const rules = authorizationFor(plan);
  assert.equal(rules.get('Emergency care').url, plan.materials.url);
  assert.match(rules.get('Family planning').title, /2025.*model contract/);
  assert.equal(rules.get('Advanced imaging').url, plan.authorization.url);
});

test('extra benefits keep each plan’s own evidence and follow the shortlist', () => {
  const plans = docs.IA.plans;
  const all = new Map(extraBenefitsFor(plans));
  const meals = all.get('Meal delivery');
  assert.equal(meals.size, 3);
  assert.match(meals.get('Iowa Total Care').source.url, /iowatotalcare\.com/);
  assert.match(meals.get('Molina Healthcare of Iowa').text, /high-risk pregnancies/);
  assert.match(meals.get('Wellpoint Iowa').source.url, /wellpoint\.com/);
  assert.equal(all.get('Asthma support').size, 1);
  const pair = new Map(extraBenefitsFor(plans.slice(0, 2)));
  assert.equal(pair.has('Asthma support'), false);
  assert.equal(pair.get('Baby supplies').size, 2);
});

test('each jurisdiction with a roster includes a benefit or member program comparison', () => {
  for (const [state, doc] of Object.entries(docs)) {
    if (!doc.plans) continue;
    assert.ok(extraBenefitsFor(doc.plans).length || Object.keys(doc.plans[0].details || {}).length, state);
  }
});

test('regional products and temporary changes remain visible in comparisons', () => {
  const florida = new Map(extraBenefitsFor(docs.FL.plans)).get('Over-the-counter supplies');
  assert.match(florida.get('Molina Healthcare').text, /\$50 per household/);
  assert.match(florida.get('Molina Children’s Medical Services · specialty only').text, /\$65 per household/);
  assert.match(florida.get('Aetna Better Health').source.also.url, /handbook/);
  const [topic, entries] = extraBenefitsFor(docs.OR.plans)[0];
  assert.match(topic, /discretionary/);
  assert.equal(entries.size, 15);
  assert.match(entries.get('Cascade Health Alliance').text, /pause.*August 10, 2026/);
});

test('Medi-Cal chart uses local dates and restores the statewide count', () => {
  const topic = 'Asthma remediation';
  const options = id => plansFor(docs.CA, id).map(p => p.details[topic]);
  assert.equal(options('06027').length, 2);
  assert.ok(options('06027').every(text => text.includes('January 1, 2027')));
  assert.ok(options('06051').every(text => text.includes('January 1, 2027')));
  assert.ok(options('06005').every(text => text.startsWith('Listed.')));
  assert.ok(options('06035').some(text => text.startsWith('Not marked')));
  assert.match(options()[2], /13 of 15 counties/);
  const local = Object.keys(JSON.parse(readFileSync(new URL('../site/us/data/CA.json', import.meta.url))))
    .flatMap(id => options(id));
  assert.equal(local.length, 113);
  assert.equal(local.filter(text => text.startsWith('Not marked')).length, 12);
  assert.equal(local.filter(text => text.includes('2027')).length, 4);
});

test('state directories and handbooks identify member contacts', () => {
  assert.equal(plansFor(docs.CA, '06001')[0].phone, '510-747-4567');
  assert.equal(docs.DE.plans[0].phone, '844-211-0966');
  assert.equal(docs.MN.plans[0].phone, '800-711-9862');
  assert.equal(docs.NC.plans[2].phone, '800-349-1855');
  assert.match(docs.OR.plans[0].phoneSource?.url || docs.OR.url, /oregon.gov/);
});
