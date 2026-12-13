// Measure whether a county can price at least one full example for a standard plan.
// This is before ZIP, household and user filters. Nonlocal prices never count as local.
import { readFileSync, existsSync } from 'node:fs';
import { buildExamples } from '../site/us/examples.mjs';
import { estimateCare } from '../site/us/compare.mjs';
const file = (name) => new URL('../site/us/' + name + '.json', import.meta.url);
const read = (name) => JSON.parse(readFileSync(file(name)));
const { codes, counties, kaiser } = read('prices/index');
const result = { current: 0, priced: 0, local: 0, mixed: 0, withoutLocalFiles: 0 };
for (const state of Object.keys(read('data/states'))) {
  if (state === 'WA') continue;
  for (const [county, [, , hash]] of Object.entries(read('data/' + state))) {
    const supplement = 'data/' + state + '27/' + county;
    const { year, plans } = read(existsSync(file(supplement)) ? supplement : 'data/' + state + '/' + hash);
    if (year !== 2027) continue;
    result.current++;
    const files = [];
    if (counties.includes(county)) files.push({ ...read('prices/' + county), carrier: 'Ambetter' });
    if (kaiser.includes(county))
      files.push(
        ...read('prices/kaiser/' + county)
          .filter((d) => !d.zips)
          .map((d) => ({ ...d, carrier: 'Kaiser Permanente' })),
      );
    const sample = read('prices/benchmarks/' + county.slice(0, 2));
    const available = buildExamples(plans, files, sample, codes).filter(([, items]) => {
      const visits = items.flatMap((item) => Array(item.qty).fill(item));
      return plans.some(
        (plan) => plan.metal !== 'Catastrophic' && Number.isFinite(estimateCare(plan, visits)?.owe),
      );
    });
    if (available.length) {
      result.priced++;
      if (!counties.includes(county) && !kaiser.includes(county)) result.withoutLocalFiles++;
    }
    if (available.some(([, items]) => items.every((i) => !i.nonlocal))) result.local++;
    if (available.some(([, items]) => items.some((i) => i.nonlocal))) result.mixed++;
  }
}
console.log(JSON.stringify(result));
