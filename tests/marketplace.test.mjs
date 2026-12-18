import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { qualitySummary, qualityPanel, coverageExamples } from "../site/wa/king/marketplace.js";

const load = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const data = load("marketplace");
const books = load("plans");

test("CMS reporting units stay separate from specific plans and survey years", () => {
  const p = {id: "87718WA2170004"};
  assert.match(qualitySummary(data,p,2027), /Shared EPO rating · 4\/5/);
  assert.match(qualityPanel(data,p,2027), /2026 member survey/);
  assert.match(qualityPanel(data,p,2027), /136 completed surveys/);
  assert.match(qualityPanel(data,p,2026), /2025 member survey/);
  assert.match(qualitySummary(data,{id:"62650WA0020017"},2027), /Issuer only/);
  assert.match(qualitySummary(data,{id:"18581WA0140001"},2026), /Unrated/);
  assert.match(qualitySummary(data,{id:"12435WA0010001"},2027), /No matching/);
  assert.match(qualityPanel(null,p,2027), /could not load/);
});

test("official examples are gated by year, variant and published anomalies", () => {
  const silver = {id:"49831WA1940004",metal:"Silver"};
  assert.match(coverageExamples(data,silver,2026,"94"), /Simple fracture · \$810/);
  assert.match(coverageExamples(data,silver,2026,"94"), /\$10 above/);
  assert.doesNotMatch(coverageExamples(data,silver,2026), /\$10 above/);
  for (const p of books[2026].plans) assert.match(coverageExamples(data,p,2026), /Managing type 2 diabetes/);
  for (const p of books[2027].plans) assert.equal(coverageExamples(data,p,2027), "");
});

test("all 705 filed examples respect modeled caps or carry an explicit discrepancy", async () => {
  // Replay reported covered totals against the engine's cap. A synthetic
  // full-share rule isolates the cap without inventing individual service prices.
  const { claim, designFor, newYear } = await import("../site/wa/king/engine.js");
  const { plans, designs } = books[2026];
  const observed = {};
  let count = 0;
  for (const [id, entry] of Object.entries(data.examples)) {
    const [base, variant] = id.split("-");
    const plan = plans.find(p => p.id === base);
    const csr = { "04": "73", "05": "87", "06": "94" }[variant];
    const design = designFor(plan, designs, csr);
    const terms = variant === "02" ? { ...design, oop_max: 0 } : design;
    assert.equal(terms.oop_max, entry.limits.oop[0], id);
    for (const [name, [deductible, copay, coinsurance]] of Object.entries(entry.cases)) {
      const balance = newYear(terms);
      const covered = deductible + copay + coinsurance;
      const result = claim({ ...terms, first: [] }, balance, "specialist", covered, {rule: {ded: false, coins: 1}});
      assert.equal(result.owe, Math.min(covered, terms.oop_max), id);
      if (covered > result.owe) observed[id + "/" + name] = covered - result.owe;
      count++;
    }
  }
  assert.equal(count, 705);
  assert.deepEqual(observed, data.audit.aboveLimit);
});
