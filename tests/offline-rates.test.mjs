import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { offlinePrices } from '../site/us/rates.js';
import { groupRows } from '../site/us/group-prices.mjs';

const read = (path) => JSON.parse(readFileSync(new URL('../site/us/' + path, import.meta.url)));
const { codes, networks } = read('prices/index.json');
const benefits = Object.fromEntries(Object.values(codes).map(([name]) => [name, '20%']));
const requests = [];
let failure;
globalThis.fetch = async (path) => {
  assert.match(path, /^\.\/prices\/[\w/-]+\.json$/);
  requests.push(path);
  if (failure && path.includes(failure)) return { ok: false };
  const value = read(path);
  if (path === './prices/index.json') {
    for (const [suffix, setting] of [['ASC', 'Ambulatory surgery center'], ['HOSP', 'Hospital']]) {
      const code = '45380-' + suffix;
      value.codes[code] ||= ['Outpatient facility fee', 'Colonoscopy, ' + setting.toLowerCase() + ' facility only · ' + code, setting];
    }
  }
  return { ok: true, json: async () => value };
};

test('offline export reproduces related billing groups in cents and restricts the network', async () => {
  const county = '17031';
  const schedule = read('prices/networks/' + county + '.json').find((d) => d.carrier === 'Oscar');
  const plan = {
    ded: [1000],
    max: [5000],
    id: schedule.products[0] + '0001',
    network: schedule.requiredNetwork,
    benefits,
  };
  const wrong = await offlinePrices(county, '', { ...plan, network: 'Different network' });
  assert.equal(wrong.groups.length, 0);
  assert.ok(!requests.some((path) => path.includes('/groups/')));
  const file = 'prices/networks/groups/' + schedule.schedule + '/' + county + '.json';
  const expected = groupRows(read(file), '99213', codes);
  assert.ok(expected.length);
  const { services, groups } = await offlinePrices(county, '', plan);
  const item = services.find((s) => s.groupSource?.includes('99213'));
  assert.deepEqual(
    item.sites.map(([i, price]) => [groups[i], Math.round(price * 100)]),
    expected.map((row) => [[row.name, row.city, row.postal].filter(Boolean).join(' · '), row.price]),
  );
  assert.deepEqual(
    requests.filter((path) => path.includes('/groups/')),
    ['./' + file],
  );
  const excluded = await offlinePrices(county, '', { ...plan, benefits: { 'Primary care': 'Not covered' } });
  assert.ok(excluded.services.length > 0);
  assert.ok(
    excluded.services.every((item) => item.service !== 'Primary care' && item.priceOnly && item.sites.length),
  );
});

test('ZIP-specific prices never leave their region, and failed downloads can retry', async () => {
  const plan = { ded: [1000], max: [5000], id: '40513CA0380001', benefits };
  failure = 'kaiser/06107';
  await assert.rejects(offlinePrices('06107', '93618', plan), /Incomplete rate/);
  failure = null;
  assert.equal((await offlinePrices('06107', '', plan)).groups.length, 0);
  assert.ok((await offlinePrices('06107', '93618', plan)).groups.length);
  assert.equal((await offlinePrices('06107', '93238', plan)).groups.length, 0);
});

test('fee schedules and derived amounts retain their provenance in offline mode', async () => {
  for (const [property, pattern] of [
    ['feeSchedule', /fee schedule/i],
    ['derived', /derived estimate/i],
  ]) {
    let checked = false;
    for (const county of networks) {
      const d = read('prices/networks/' + county + '.json').find(
        (row) => row[property] && Object.keys(row.related || {}).length,
      );
      if (!d) continue;
      const { services } = await offlinePrices(county, '', {
        ded: [1000],
        max: [5000],
        id: d.plans?.[0] || d.products[0] + '0001',
        network: d.requiredNetwork,
        name: (d.requiredNamePrefix || '') + 'Test plan',
        benefits,
      });
      const rows = services.filter((item) => item.sites);
      assert.ok(rows.length && rows.every((item) => pattern.test(item.groupSource)));
      checked = true;
      break;
    }
    assert.ok(checked);
  }
});

test('each new schedule exports the same group prices as its local comparison', async () => {
  const seen = new Set();
  for (const county of networks) {
    for (const d of read('prices/networks/' + county + '.json')) {
      if (
        !/^(BCI|MCLMI|LABLUE|CHP|WMK|EXC|BSCA|MVP|BCBSNE|UPMC|PREMERAAK|ARBLUE|ALLIANT|BCBSMI|FLBLUE|BCBSNC|BCBSTN|AVERA|UHC|WPE|ANT|HPART|HPHC|BCBSRI|FIDNY|HCSC|OSC|CIG)/.test(
          d.schedule,
        ) ||
        seen.has(d.schedule)
      )
        continue;
      const plan = {
        ded: [1000],
        max: [5000],
        id: d.plans?.[0] || d.products[0] + '0001',
        network: d.requiredNetwork,
        name: (d.requiredNamePrefix || '') + 'Test plan',
        benefits,
      };
      const { services, groups } = await offlinePrices(county, '', plan);
      const data = read('prices/networks/groups/' + d.schedule + '/' + county + '.json');
      for (const code of Object.keys(d.related)) {
        const expected = groupRows(data, code, codes);
        if (!expected.length) continue;
        const item = services.find((s) => s.groupSource?.includes(' · ' + code + ' · '));
        assert.ok(item, d.schedule + ' ' + county + ' ' + code);
        assert.deepEqual(
          item.sites.map(([i, price]) => [groups[i], Math.round(price * 100)]),
          expected.map((row) => [[row.name, row.city, row.postal].filter(Boolean).join(' · '), row.price]),
        );
        seen.add(d.schedule);
      }
    }
  }
  for (const prefix of [
    'BCI',
    'MCLMI',
    'LABLUE',
    'CHP',
    'WMK',
    'EXC',
    'BSCA',
    'BCBSNE',
    'MVP',
    'ANTMO',
    'WPETX',
    'WPEFL',
    'WPEMD',
    'BCBSMI',
    'FLBLUE',
    'BCBSNC',
    'BCBSTN',
    'AVERA',
    'PREMERAAK',
    'UPMC',
    'ARBLUE',
    'ALLIANT',
    'ANT',
    'HPART',
    'HPHC',
    'BCBSRI',
    'FIDNY',
    'HCSC',
    'OSC',
    'CIG',
  ])
    assert.ok(
      [...seen].some((s) => s.startsWith(prefix)),
      prefix,
    );
});

test('outpatient evidence, network and setting are required for facility prices', async (t) => {
  // Synthetic fixtures allow testing facility estimates even in months
  // when the issuer publishes only inpatient charges.
  const county = '48201';
  const plan = {id: '00000TX0010001', network: 'Exchange', ded: [1000], max: [5000], benefits};
  const prices = {'45380-HOSP': [900, 1, 900, 900], '45380-ASC': [410, 1, 410, 410]};
  const schedule = {
    schedule:'FIXTURE', carrier:'Test facilities', products:['00000TX001'], requiredNetwork:'Exchange',
    facilityOnly:true, outpatientVerified:true, prices, related:prices,
  };
  const groups = {
    rows:[['Hospital','Houston','77001',0],['Surgery center','Houston','77002',1]],
    schedules:[{'45380-HOSP':90000},{'45380-ASC':41000}],
    related:{Hospital:[0], 'Ambulatory surgery center':[1]},
  };
  const original = globalThis.fetch;
  t.after(() => {globalThis.fetch = original;});
  globalThis.fetch = async (path) => {
    if (path === './prices/networks/' + county + '.json')
      return {ok:true, json:async () => [{...schedule,schedule:'INPATIENT',outpatientVerified:false},schedule]};
    if (path === './prices/networks/groups/FIXTURE/' + county + '.json')
      return {ok:true,json:async () => groups};
    return original(path);
  };
  await offlinePrices('17031', '', plan);
  const {services} = await offlinePrices(county, '', plan);
  const items = services.filter((item) => item.sites);
  assert.equal(items.length, 2);
  for (const item of items) {
    assert.equal(item.service, 'Outpatient facility fee');
    assert.match(item.groupSource, /Negotiated facility charge only/);
  }
  assert.ok(items.some((item) => item.name.includes('hospital facility only') && item.sites[0][1] === 900));
  assert.ok(items.some((item) => item.name.includes('ambulatory surgery center facility only') && item.sites[0][1] === 410));
  const anchor = await offlinePrices(county, '', { ...plan, network: 'Other' });
  assert.equal(anchor.groups.length, 0);
  assert.ok(!anchor.services.some((s) => s.name.includes('-ASC')));
  const excluded = { ...plan, benefits: { 'Outpatient facility fee': 'Not covered' } };
  assert.equal((await offlinePrices(county, '', excluded)).groups.length, 0);
});

test('hospital admission charges stay with their exchange product, setting and maternity benefit', async () => {
  const county = '48201';
  const directory = read('data/TX.json');
  const {plans} = read('data/TX/' + directory[county][2] + '.json');
  const plan = plans.find(p => p.id === '40220TX0080015');
  // Clear any synthetic fixture for this county before checking the real catalog.
  await offlinePrices('17031', '', plan);
  const {services, groups} = await offlinePrices(county, '', plan);
  const delivery = services.find(item => item.name.includes('MS-DRG 807'));
  assert.equal(delivery.service, 'Delivery and inpatient maternity care');
  assert.match(delivery.groupSource, /Inpatient hospital only/);
  assert.ok(delivery.sites.some(([id, price]) => groups[id].includes('77070') && price === 4522));
  for (const other of [{...plan,network:'Other'}, {...plan,id:'00000TX0000000'}]) {
    const copy = await offlinePrices(county, '', other);
    assert.ok(!copy.services.some(item => item.name.includes('MS-DRG')));
  }
});

test('MVP keeps the negotiated office charge and fee-schedule MRI separate for one plan', async () => {
  const {plans} = read('data/NY27/36055.json');
  const plan = plans.find(p => p.id === '56184NY0140030');
  const {services} = await offlinePrices('36055', '', plan);
  const item = code => services.find(s => s.groupSource?.includes(' · ' + code + ' · '));
  assert.match(item('73721').source, /Fee schedule/);
  assert.match(item('73721').groupSource, /Published fee schedule/);
  assert.doesNotMatch(item('99213').source, /Fee schedule/);
  assert.doesNotMatch(item('99213').groupSource, /fee schedule/i);
  assert.equal(item('97161').priceOnly, true);
  assert.match(item('97161').source, /Fee schedule/);
  assert.match(item('97161').groupSource, /Published fee schedule/);
});

test('Anthem Ohio prices stay on the linked Pathway HMO plans and carry the registry contact', async () => {
  const county = '39049';
  const schedule = read('prices/networks/' + county + '.json').find((d) => d.schedule === 'ANTOHPATHWAY');
  assert.ok(schedule.plans.includes('29276OH0970001'));
  const plan = { id: '29276OH0970001', benefits, ded: [1000], max: [5000] };
  const { services, groups, contacts } = await offlinePrices(county, '', plan);
  const visit = services.find((s) => s.groupSource?.includes(' · 99213 · '));
  assert.match(visit.groupSource, /Anthem · Pathway HMO · Fee schedule/);
  const records = read('prices/networks/groups/ANTOHPATHWAY/' + county + '.json');
  const rows = groupRows(records, '99213', codes);
  const i = rows.findIndex((r) => r.street && r.phone);
  assert.ok(i >= 0);
  const [id, amount] = visit.sites[i];
  assert.ok(groups[id].includes(rows[i].name));
  assert.deepEqual(contacts[id], [rows[i].street, rows[i].phone]);
  assert.equal(Math.round(amount * 100), rows[i].price);
  if (schedule.date === '2026-12-01') {
    const unmatched = await offlinePrices(county, '', { ...plan, id: '29276OH0970003' });
    assert.deepEqual(unmatched.groups, []);
    assert.equal(unmatched.contacts, undefined);
  }
});

test('annual visits use the same registered provider across networks and skip unrelated prices', async () => {
  const {visitRates} = await import('../site/us/rates.js');
  const plans = read('data/CA27/06001.json').plans;
  const site = read('prices/networks/groups/BSCAPPO/06001.json').rows.find(([name]) => name.endsWith('1417294232'));
  const [name,city,postal] = site;
  const item = {service:'Urgent care', siteQuote:{schedule:'BSCAPPO',code:'99203-UC',name,city,postal}};
  const wrong = {...item,siteQuote:{...item.siteQuote,postal:'00000'}};
  const start = requests.length;
  await visitRates('06001',plans,[item,wrong]);
  const prices = item.visitRates('94501');
  assert.equal(prices.get('70285CA1250001').amount,140.80);
  assert.equal(prices.get('70285CA8040006').amount,160.68);
  assert.equal(wrong.visitRates('94501').size,0);
  assert.ok(plans.some(p => !prices.has(p.id)));
  assert.ok(requests.slice(start).every(path => !/1417294232|99203|94501/.test(path)));
  await assert.rejects(visitRates('06001',plans,[{...item,service:'Imaging'}]));
});

test('annual county prices follow the ZIP and leave a manual amount as fallback', async () => {
  const { visitRates } = await import('../site/us/rates.js');
  const { estimateCare } = await import('../site/us/compare.mjs');
  const plan = { id: '40513CA0380001', ded: [1000], max: [5000], benefits: { 'Lab tests': 'No Charge after deductible' } };
  const item = { service: 'Lab tests', rateCode: '36415', allowed: 45 };
  await visitRates('06107', [plan], [item]);
  const price = zip => estimateCare(plan, [{ ...item, localRates: item.visitRates(zip) }]).owe;
  assert.equal(price('93618'), 9.34);
  assert.equal(price('93238'), 45);
  assert.equal(price(''), 45);
});

test('New Hampshire urgent centers keep Anthem fee labels and exact plan boundaries offline', async () => {
  const county = '33001';
  const file = read('prices/networks/33001.json').find(d => d.schedule === 'ANTNHHXABMED0000');
  const plan = { id: file.plans[0], benefits, ded: [1000], max: [5000] };
  const { services, groups } = await offlinePrices(county, '', plan);
  const visit = services.find(s => s.groupSource?.includes('99203-UC'));
  assert.match(visit.groupSource, /Fee schedule/);
  const expected = groupRows(read('prices/networks/groups/' + file.schedule + '/33001.json'), '99203-UC', codes);
  assert.ok(expected.length);
  assert.deepEqual(
    visit.sites.map(([i, price]) => [groups[i], Math.round(price * 100)]),
    expected.map(row => [[row.name, row.city, row.postal].join(' · '), row.price]),
  );
  const other = await offlinePrices(county, '', { ...plan, id: '96751NH0159999' });
  assert.ok(!other.services.some(s => s.groupSource?.includes('Anthem')));
});

test('Florida urgent care exports select the product and network for the county', async () => {
  const county = '12001';
  const [, , key] = read('data/FL.json')[county];
  const { plans } = read('data/FL/' + key + '.json');
  const schedules = read('prices/networks/12001.json').filter(d => d.schedule.startsWith('FLBLUE'));
  assert.equal(schedules.length, 3);
  for (const file of schedules) {
    const plan = plans.find(p => file.products.includes(p.id.slice(0, 10)) && p.network === file.requiredNetwork);
    const { services, groups } = await offlinePrices(county, '', plan);
    const visit = services.find(s => s.groupSource?.includes('99203-UC'));
    assert.ok(visit.groupSource.includes(file.carrier));
    const expected = groupRows(read('prices/networks/groups/' + file.schedule + '/12001.json'), '99203-UC', codes);
    assert.ok(expected.length);
    assert.deepEqual(
      visit.sites.map(([i, price]) => [groups[i], Math.round(price * 100)]),
      expected.map(row => [[row.name, row.city, row.postal].join(' · '), row.price]),
    );
    const other = schedules.find(d => d.requiredNetwork !== file.requiredNetwork);
    const mismatch = await offlinePrices(county, '', { ...plan, network: other.requiredNetwork });
    assert.ok(!mismatch.services.some(s => s.groupSource?.includes('99203-UC')));
    for (const name of [undefined, 'Unrelated family']) {
      const renamed = await offlinePrices(county, '', { ...plan, name });
      assert.ok(!renamed.services.some(s => s.groupSource?.includes('99203-UC')));
    }
  }
});

test('Idaho separates reviewed Individual Connect plans from unverified and archived plans', async () => {
  const county = '16001';
  const { plans } = read('data/ID27/16001.json');
  const issuer = 'Regence BlueShield of Idaho';
  const checked = [];
  for (const plan of plans.filter(p => p.issuer === issuer)) {
    const { services } = await offlinePrices(county, '', plan);
    const item = services.find(s => s.groupSource?.includes('Regence Individual Connect'));
    if (item) {
      checked.push(plan.name);
      assert.match(item.groupSource, /Issuer and network match/);
      assert.ok(item.sites.length);
      const mismatch = await offlinePrices(county, '', { ...plan, network: 'PREF' });
      assert.equal(mismatch.groups.length, 0);
    }
  }
  assert.deepEqual(checked.sort(), ['ICON Bronze 8500 POS', 'ICON Gold 1500 POS', 'ICON Silver 6500 POS']);
  const key = read('data/ID.json')[county][2];
  const old = read('data/ID/' + key + '.json').plans.find(p => p.id === '44648ID1310007');
  const prior = await offlinePrices(county, '', { ...old, benefits });
  assert.ok(prior.groups.length);
  assert.equal((await offlinePrices(county, '', { ...old, benefits, network: 'ICON' })).groups.length, 0);
});
