import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { examples, extraServices, groups, quick, CareExamples, restoreExamples, searchExamples } from "../site/wa/king/examples.js";
import { rankPlans } from "../site/wa/king/engine.js";

const load = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const { services, drugs, facility } = load("services");
const items = new Map([...services, ...extraServices, ...drugs].map(item => [item.id, item]));
const book = load("plans")[2027];

test("every example uses available services and produces finite yearly costs", () => {
  assert.equal(Object.keys(examples).length, Object.keys(quick).length + Object.values(groups).flatMap(Object.keys).length);
  for (const [name, lines] of Object.entries(examples)) {
    const basket = Object.entries(lines).map(([id, qty]) => {
      assert.ok(items.has(id) && Number.isInteger(qty) && qty > 0, name);
      return { item: items.get(id), qty };
    });
    const { rows } = rankPlans(book, basket, { ages: [40], size: 1, income: null }, { fees: facility, level: "mid" });
    assert.ok(rows.length && rows.every(r => Number.isFinite(r.total)), name);
  }
});

test("search finds diagnoses and procedure names and respects category", () => {
  const find = (q, category) => searchExamples(q, items, category).flatMap(([, names]) => names);
  assert.ok(find("cardiologist").includes("Heart condition follow-ups"));
  assert.ok(find("Crohn").includes("Inflammatory bowel disease follow-ups"));
  assert.ok(find("colonoscopy").includes("Repeat colonoscopies and upper endoscopies"));
  assert.deepEqual(find("colonoscopy", "Heart and circulation"), []);
  assert.deepEqual(examples["Screening colonoscopy"], { colonoscopy: 1 });
});

test("removing an example preserves other examples, manual care and edits across reload", () => {
  const cart = new CareExamples({ specialist: 1, urgent: 2 });
  cart.toggle("Heart condition follow-ups");
  const care = cart.toggle("Repeat colonoscopies and upper endoscopies");
  assert.equal(care.specialist, 4);
  assert.equal(care.endoscopy, 2);
  cart.edit("echo", 0);
  cart.edit("ekg", 3);
  const restored = restoreExamples(cart.quantities(), JSON.parse(JSON.stringify(cart.snapshot())));
  assert.deepEqual(restored.toggle("Heart condition follow-ups"), { specialist: 4, urgent: 2, ekg: 3, colonoscopy_dx: 2, endoscopy: 2 });
  assert.deepEqual(restored.toggle("Repeat colonoscopies and upper endoscopies"), { specialist: 1, urgent: 2, ekg: 3 });
});

test("a single matching service never selects an unrelated example", () => {
  const cart = restoreExamples({ therapy: 4 });
  assert.equal(cart.active.size, 0);
  assert.equal(cart.toggle("Monthly counseling").therapy, 12);
  assert.equal(cart.toggle("Monthly counseling").therapy, 4);
});

test("Barrett’s surveillance uses upper endoscopy only in a procedure year", () => {
  const find = q => searchExamples(q, items).flatMap(([, names]) => names);
  const names = find("Barrett's esophagus");
  assert.equal(names.length, 2);
  assert.deepEqual(find("Barrett’s"), names);
  assert.deepEqual(find("barretts"), names);
  const cart = new CareExamples({ colonoscopy: 1 });
  const [procedure, maintenance] = names;
  assert.deepEqual(cart.toggle(procedure), { specialist: 1, endoscopy: 1, colonoscopy: 1 });
  assert.deepEqual(cart.toggle(maintenance), { specialist: 1, colonoscopy: 1 });
  assert.deepEqual([...cart.active.keys()], [maintenance]);
  assert.deepEqual(cart.toggle(procedure), { specialist: 1, endoscopy: 1, colonoscopy: 1 });
});

test("GI year switches retain lab work and custom visits while dropping the example's scopes", () => {
  const cart = new CareExamples({});
  cart.toggle("Inflammatory bowel disease follow-ups");
  cart.edit("specialist", 2);
  const care = cart.toggle("Inflammatory bowel disease · Maintenance year");
  assert.deepEqual(care, { specialist: 2, cbc: 3, cmp: 3 });
  const restored = restoreExamples(care, JSON.parse(JSON.stringify(cart.snapshot())));
  assert.deepEqual(restored.toggle("Inflammatory bowel disease follow-ups"), { ...care, colonoscopy_dx: 1 });
  for (const [name, lines] of Object.entries(examples)) {
    if (name.endsWith("Maintenance year")) assert.ok(!lines.endoscopy && !lines.colonoscopy && !lines.colonoscopy_dx);
  }
});
