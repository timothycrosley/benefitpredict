import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { householdRates } from '../site/us/benchmarks.mjs';
import { virginiaExamples } from '../site/us/va-benchmarks.mjs';

test('Virginia labels area examples without implying local plan or subsidy eligibility', () => {
  const data = JSON.parse(readFileSync(new URL('../site/us/premiums/VA2027.json', import.meta.url)));
  const amounts = (county) => householdRates(data.curve, data.counties[county], [40]);
  assert.deepEqual(amounts('51001'), [39067, 57465]);
  assert.deepEqual(amounts('51001'), amounts('51099'));
  assert.match(virginiaExamples.heading, /rating area/);
  assert.match(virginiaExamples.note, /may be unavailable/);
  assert.deepEqual(virginiaExamples.labels, ['Bronze example', 'Silver example']);
});
