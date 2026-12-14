import { householdRates } from '../site/us/benchmarks.mjs';
import { videoVisits } from '../site/us/video.mjs';
import { program } from '../site/us/rewards.mjs';
// Measure whether a county can price at least one full example for a standard plan.
// This is before ZIP, household and user filters. Nonlocal prices never count as local.
import { readFileSync, existsSync } from 'node:fs';
import { groupRows, zipPrices } from '../site/us/group-prices.mjs';
import { applies, isFeeSchedule, buildExamples, buildServices } from '../site/us/examples.mjs';
import {
  attachHistorical,
  benchmarkSavings2027,
  estimateCare,
  federal2027,
  hasSupplement,
  hasReferencePrices,
  localPlans,
  premiumFor,
} from '../site/us/compare.mjs';
const file = (name) => new URL('../site/us/' + name + '.json', import.meta.url);
const read = (name) => JSON.parse(readFileSync(file(name)));
const { codes, counties, kaiser, sanford, moda, networks } = read('prices/index');
const rewards = new Map(),
  video = new Map();
const result = {
  referenceChecks: {},
  missingPremiums: {},
  ready: [],
  negotiated: [],
  issuerRates: {},
  groupPrices: {},
  listings: 0,
  mappedPrices: 0,
  contactCounties: 0,
  contacts: 0,
  multipleZips: 0,
  individual: 0,
  localIndividual: 0,
  historicalIndividual: 0,
  current: 0,
  priced: 0,
  local: 0,
  mixed: 0,
  withoutLocalFiles: 0,
};
// Count only price maps backed by a matching plan and a priced specialty row.
// As with annual examples, skip schedules requiring a particular ZIP.
function mappedAreas(state, county, plans, files, year) {
  const contacts = new Set();
  const matched = new Map();
  const kinds = new Map();
  const published = new Set();
  let maximum = 0;
  let geography;
  for (const d of files) {
    const eligible = plans.filter((p) => applies(d, p));
    if (!eligible.length) continue;
    const prefix = d.region ? 'kaiser/' : d.carrier === 'Moda Health' ? 'moda/' : '';
    const data = d.schedule
      ? read('prices/networks/groups/' + d.schedule + '/' + county)
      : read('prices/' + prefix + 'groups/' + county);
    const records = d.region ? data[d.region] : data;
    geography ??= read('prices/maps/' + county);
    for (const code of Object.keys(d.prices)) {
      const service = codes[code][0];
      const rows = groupRows(records, code, codes);
      if (!rows.length) continue;
      const visible = eligible.filter(p => p.benefits[service] !== 'Not covered');
      if (!visible.length) continue;
      for (const p of visible) published.add(p.id);
      const kind = d.derived ? 'derived' : isFeeSchedule(d, code) ? 'fee' : 'negotiated';
      const tally = result.groupPrices[year] ??= {negotiated: 0, fee: 0, derived: 0};
      tally[kind] += rows.length;
      if (!eligible.some((p) => p.benefits[service] && p.benefits[service] !== 'Not covered')) continue;
      if (year === 2027 && kind === 'negotiated' && !result.negotiated.includes(county)) result.negotiated.push(county);
      for (const p of eligible) {
        if (!p.benefits[service] || p.benefits[service] === 'Not covered') continue;
        if (matched.has(p.id) && matched.get(p.id) !== d)
          throw new Error('Multiple matching schedules for ' + county + ' ' + p.id);
        matched.set(p.id, d);
        if (!kinds.has(p.id) || kind === 'negotiated') kinds.set(p.id, kind);
      }
      for (const { name, street, postal, phone } of rows)
        if (phone) contacts.add(JSON.stringify([name, street, postal, phone]));
      if (maximum < 2) maximum = Math.max(maximum, zipPrices(rows, geography.points).size);
    }
  }
  for (const p of plans) {
    const key = state + ' ' + year + ' ' + (p.issuer || p.id.slice(0, 5));
    const counts = result.issuerRates[key] ??= {total:0, negotiated:0, fee:0, derived:0, priceOnly:0};
    counts.total++;
    const d = matched.get(p.id);
    if (d) counts[kinds.get(p.id)]++;
    else if (published.has(p.id)) counts.priceOnly++;
  }
  if (year !== 2027) return;
  if (contacts.size) result.contactCounties++;
  result.contacts += contacts.size;
  return maximum;
}
const counts = [];
function individualServices(plans, files, sample) {
  return buildServices(
    plans.filter((p) => p.metal !== 'Catastrophic'),
    files,
    sample,
    codes,
  );
}
for (const state of Object.keys(read('data/states'))) {
  if (state === 'WA') continue;
  const path = 'premiums/' + state + '2027';
  if (hasReferencePrices(state) !== existsSync(file(path)))
    throw Error('Check premium calculator for ' + state);
  const reference = hasReferencePrices(state) ? read(path) : null;
  if (reference) result.referenceChecks[state] = { counties: 0, passed: 0, listings: 0, priced: 0 };
  const key = 'video/' + state + '2027';
  const terms = existsSync(file(key)) ? read(key) : null;
  for (const [county, [, area, hash]] of Object.entries(read('data/' + state))) {
    const supplement = 'data/' + state + '27/' + county;
    if (hasSupplement(state) !== existsSync(file(supplement)))
      throw Error('Unexpected supplement coverage for ' + state + ' ' + county);
    const { year, plans, areas } = read(hasSupplement(state) ? supplement : 'data/' + state + '/' + hash);
    let referencePassed = false;
    if (reference) {
      const check = result.referenceChecks[state];
      check.counties++;
      const record = reference.counties[county];
      const locations = record?.zips ? Object.keys(record.zips) : [''];
      referencePassed =
        record &&
        locations.length &&
        locations.every((zip) => {
          const benchmark = householdRates(reference.curve, record, [40], zip)?.[1];
          return (
            benchmark > 0 && Number.isFinite(benchmarkSavings2027(benchmark, state, 1, 35000, [40])?.credit)
          );
        });
      if (referencePassed) check.passed++;
    }
    const files = [];
    if (counties.includes(county)) files.push({ ...read('prices/' + county), carrier: 'Ambetter' });
    if (kaiser.includes(county))
      files.push(
        ...read('prices/kaiser/' + county)
          .filter((d) => !d.zips)
          .map((d) => ({ ...d, carrier: 'Kaiser Permanente' })),
      );
    if (sanford.includes(county))
      files.push({
        ...read('prices/sanford/' + county),
        carrier: 'Sanford county benchmark',
        benchmarkOnly: true,
      });
    if (moda.includes(county)) files.push({ ...read('prices/moda/' + county), carrier: 'Moda Health' });
    if (networks.includes(county)) files.push(...read('prices/networks/' + county));
    if (year !== 2027) {
      const path = 'standards/' + state + year;
      if (existsSync(file(path))) {
        const schedules = read(path);
        for (const plan of plans) attachHistorical(plan, schedules, year);
      }
      mappedAreas(state, county, plans, files, year);
      if (individualServices(plans, [], read('prices/benchmarks/' + county.slice(0, 2))).length)
        result.historicalIndividual++;
      continue;
    }
    result.current++;
    const region = areas || area;
    const codesForCounty = typeof region === 'string' ? [region] : [...new Set(Object.values(region))];
    // Mirror the markets where the comparison page enables income-based credits.
    // Test every rating area and each distinct ZIP-restricted roster.
    const zips = new Set(plans.flatMap((p) => p.zips || []));
    if (typeof region === 'string') zips.add('');
    else for (const zip of Object.keys(region)) zips.add(zip.padEnd(5, '0'));
    if (
      zips.size &&
      [...zips].every((zip) => {
        const rows = localPlans(plans, region, zip, [40], -1);
        if (!rows.length || rows.some((r) => !(r.premium > 0))) return false;
        if (
          ['NY', 'VT'].includes(state) &&
          rows.some(({ plan }) => {
            const tiers = plan.rates[region];
            return tiers?.length !== 8 || tiers.some((amount) => !(amount > 0));
          })
        )
          return false;
        if (reference) return referencePassed;
        return Number.isFinite(federal2027(rows, state, 1, 35000, [40])?.credit);
      })
    )
      result.ready.push(county);
    result.listings += plans.length;
    for (const plan of plans) {
      const visits = videoVisits(terms, plan);
      if (visits) video.set(plan.id, Object.keys(visits));
      const offer = program(plan, state, year);
      if (offer) rewards.set(plan.id, offer.name);
      const priced = codesForCounty.some((code) => premiumFor(plan.rates[code], [40]) > 0);
      if (reference) {
        result.referenceChecks[state].listings++;
        if (priced) result.referenceChecks[state].priced++;
      }
      if (!priced) {
        result.missingPremiums[state] = (result.missingPremiums[state] || 0) + 1;
      }
    }
    const mapped = mappedAreas(state, county, plans, files, year);
    if (mapped) result.mappedPrices++;
    if (mapped > 1) result.multipleZips++;
    const sample = read('prices/benchmarks/' + county.slice(0, 2));
    const services = individualServices(plans, files, sample);
    counts.push(services.length);
    if (services.length) result.individual++;
    if (services.some(([, [item]]) => !item.nonlocal)) result.localIndividual++;
    const available = buildExamples(plans, files, sample, codes).filter(([, items]) => {
      const visits = items.flatMap((item) => Array(item.qty).fill(item));
      return plans.some(
        (plan) => plan.metal !== 'Catastrophic' && Number.isFinite(estimateCare(plan, visits)?.owe),
      );
    });
    if (available.length) {
      result.priced++;
      if (
        !counties.includes(county) &&
        !kaiser.includes(county) &&
        !sanford.includes(county) &&
        !networks.includes(county) &&
        !moda.includes(county)
      )
        result.withoutLocalFiles++;
    }
    if (available.some(([, items]) => items.every((i) => !i.nonlocal))) result.local++;
    if (available.some(([, items]) => items.some((i) => i.nonlocal))) result.mixed++;
  }
}
counts.sort((a, b) => a - b);
result.medianServices = counts[Math.floor(counts.length / 2)];
result.video = { plans: video.size };
for (const services of video.values())
  for (const service of services) result.video[service] = (result.video[service] ?? 0) + 1;
result.rewards = {};
for (const name of rewards.values()) result.rewards[name] = (result.rewards[name] ?? 0) + 1;
console.log(JSON.stringify(result));
