import test from "node:test";
import assert from "node:assert/strict";
import {
  billSplitBar,
  checklistProgressBar,
  costCompositionBar,
  fplThermometer,
  spendingJourney,
} from "../site/wa/king/visuals.js";

const usd0 = (n) => `$${Math.round(n).toLocaleString("en-US")}`;
const usd = (n) => `$${Number(n).toFixed(2)}`;

test("fplThermometer renders WA thresholds and highlights active eligibility status", () => {
  assert.equal(fplThermometer({ fpl: null }), "");
  const mixed = fplThermometer({ fpl: 205, hasKids: true, hasPregnant: true });
  assert.match(mixed, /205% FPL/);
  assert.match(mixed, /Kids: Apple Health/);
  assert.match(mixed, /Pregnancy: Apple Health/);
  assert.match(mixed, /215%/);
  assert.match(mixed, /317%/);

  const high = fplThermometer({ fpl: 460, hasKids: false, hasPregnant: false });
  assert.match(high, /460% FPL/);
  assert.match(high, /Full marketplace prices/);
});

test("costCompositionBar renders proportional segments and legend", () => {
  const html = costCompositionBar({ premium: 6000, paid: 500, remaining: 1500, reward: 100, usd0 });
  assert.match(html, /seg-prem/);
  assert.match(html, /seg-paid/);
  assert.match(html, /seg-rem/);
  assert.match(html, /Premiums/);
  assert.match(html, /−\$100/);
});

test("spendingJourney renders deductible milestone, paid, and projected remaining care", () => {
  const html = spendingJourney({
    label: "Family spending journey",
    deductible: 4000,
    oopMax: 16000,
    paid: 5000,
    deductibleMet: 4000,
    projectedRemaining: 2000,
    usd0,
  });
  assert.match(html, /Family spending journey/);
  assert.match(html, /\$5,000/);
  assert.match(html, /\$16,000/);
  assert.match(html, /Deductible \$4,000\/\$4,000 ✓/);
  assert.match(html, /viz-journey-proj/);
});

test("billSplitBar and checklistProgressBar render accurate percentages", () => {
  const split = billSplitBar({ allowed: 1000, owe: 250, planPays: 750, usd });
  assert.match(split, /Plan pays <b>\$750\.00<\/b> \(75%\)/);
  assert.match(split, /You owe <b>\$250\.00<\/b> \(25%\)/);

  const cl = checklistProgressBar({ done: 3, total: 6, paid: 185, usd0 });
  assert.match(cl, /50%/);
  assert.match(cl, /\$185/);
});
