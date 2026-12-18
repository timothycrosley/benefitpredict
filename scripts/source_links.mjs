// Resolve links assembled by the calculator, using the same plan and year checks.
import {readFileSync, readdirSync, existsSync} from 'node:fs';
import {planHighlights, breastBenefit, directory} from '../site/wa/king/coverage.js';
import {pharmacyLink} from '../site/us/pharmacy-finders.mjs';

const links = new Set();
function include(url, topic, state, label, plan, file, year) {
  if (url?.startsWith('http')) {
    links.add(JSON.stringify([url, topic, state, label, plan, file, year]));
  }
}
const waRoot = existsSync('site/wa/king/data/plans.json') ? 'site/wa' : 'build/wa-site-r2/WA';
for (const county of readdirSync(waRoot)) {
  const file = waRoot + '/' + county + '/data/plans.json';
  if (!existsSync(file)) continue;
  for (const [y, group] of Object.entries(JSON.parse(readFileSync(file)))) {
    const year = Number(y);
    const ref = 'site/wa/king/coverage.js';
    include(directory(year), 'Pharmacies', 'WA', 'CHPW pharmacy directory', '', ref, year);
    for (const plan of group.plans) {
      const title = [plan.carrier, plan.name, plan.id].join(' · ');
      const items = [...planHighlights(plan, year), breastBenefit(plan)];
      for (const item of items) {
        include(item?.source, 'Plan benefits', 'WA', item?.label || 'Benefit terms', title, ref, year);
      }
    }
  }
}
for (const dir of readdirSync('site/us/data').filter(s => /^[A-Z]{2}(27)?$/.test(s))) {
  for (const file of readdirSync('site/us/data/' + dir)) {
    if (!file.endsWith('.json')) continue;
    const record = JSON.parse(readFileSync('site/us/data/' + dir + '/' + file));
    for (const plan of record.plans || []) {
      const link = pharmacyLink(plan);
      if (link) include(link[1], 'Pharmacies', dir.slice(0,2), link[0].replace(' ↗', ''),
        [plan.issuer, plan.name, plan.id].filter(Boolean).join(' · '), 'site/us/pharmacy-finders.mjs', record.year);
    }
  }
}
console.log([...links].join('\n'));
