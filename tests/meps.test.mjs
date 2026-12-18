import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";
import { installScenarios, groups, examples, surveySamples, surveyGroup, CareExamples, restoreExamples } from "../site/wa/king/examples.js";

test("survey scenarios use weighted counts, switch within a condition and support edits", () => {
  installScenarios(null);
  assert.ok(!groups[surveyGroup]);
  const snapshot = JSON.parse(readFileSync(new URL("king/data/meps.json", WA_DATA_URL)));
  installScenarios(snapshot);
  assert.ok(surveySamples.size >= 5);
  for (const [name, { n }] of surveySamples) {
    assert.ok(n >= 100);
    assert.equal(examples[name], groups[surveyGroup][name]);
  }
  const [median, high] = [...surveySamples.keys()].filter(name => name.startsWith("Type 2 diabetes"));
  const basket = new CareExamples({});
  assert.deepEqual(basket.toggle(median), { pcp: 2 });
  assert.deepEqual(basket.toggle(high), { pcp: 3 });
  assert.equal(basket.active.size, 1);
  assert.deepEqual(restoreExamples({pcp: 3}, basket.snapshot()).quantities(), {pcp: 3});
  basket.edit("pcp", 6);
  assert.deepEqual(basket.quantities(), { pcp: 6 });
});
