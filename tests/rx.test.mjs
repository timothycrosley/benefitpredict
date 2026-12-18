import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { asListed, coverage, simulate } from "../site/wa/king/engine.js";

const load = file => JSON.parse(readFileSync(new URL("king/data/" + file + ".json", WA_DATA_URL)));
const { drugs, lists, listDates } = load("services");
const plans = load("plans");
const item = id => drugs.find(d => d.id === "rx_" + id);
const plan = { drugs: "uhc@2027" };

test("every plan references a versioned list and every exact drug has a parseable coverage code", () => {
  for (const book of Object.values(plans)) for (const p of book.plans) {
    assert.ok(lists[p.drugs] && listDates[p.drugs]);
    for (const drug of drugs.filter(d => d.on)) {
      const f = coverage(p, drug);
      assert.ok(f && (f.medical || f.unsure || f.other || f.out || [0,1,2,3,4].includes(f.tier)), p.drugs + drug.id);
    }
  }
  assert.notEqual(lists["molina@2027"], lists["molina@2026"]);
  assert.ok(listDates["molina@2027"].includes("2027"));
  assert.equal(item("qulipta").on["molina@2027"], "3pq|1 EA per 1 day");
});

test("conditional prevention uses the assigned person's age and keeps ordinary pricing for unconfirmed clinical criteria", () => {
  for (const drug of [item("rosuvastatin"), item("pravastatin")]) {
    for (const age of [undefined, 39, 40, 75, 76]) {
      const used = asListed(plan, drug, false, { age });
      assert.equal(used.preventive, age === 40 || age === 75);
      assert.equal(used.benefit, "rx1");
    }
  }
  const used = asListed(plan, item("prep"), false, { age: 50 });
  assert.equal(used.preventive, false);
  assert.match(used.found.conditional, /PrEP/);
  assert.equal(asListed(plan, item("atorvastatin")).preventive, true);
});

test("a denied or uncertain fill uses the lower cash estimate outside both balances", () => {
  for (const code of ["?", "o", "m", "1p", "1s", "1a", undefined]) {
    const drug = { ...item("sertraline"), price: 120, cash: 45, on: { [plan.drugs]: code } };
    const run = simulate(plan, plans[2027].designs.silver, [{ item: drug, qty: 2 }], { denied: true });
    assert.equal(run.lines[0].item.found.risk, true);
    assert.deepEqual([run.owe, run.uncovered, run.year.oop, run.year.deductible], [90,90,0,0]);
  }
});

test("switching to a covered twin preserves its own approval requirements", () => {
  const drug = { ...item("atorvastatin_brand"), on: { [plan.drugs]: "-" },
    twinItem: { ...item("atorvastatin"), on: { [plan.drugs]: "1p" } } };
  assert.equal(asListed(plan, drug, false).uncovered, true);
  const alt = asListed(plan, drug, true, { denied: true });
  assert.equal(alt.insteadOf, drug);
  assert.ok(alt.uncovered && alt.found.pa);
});

test("household members receive independent age-based drug pricing", () => {
  const care = [0, 1].map(person => ({ item: item("pravastatin"), qty: 1, person }));
  const { lines } = simulate(plan, plans[2027].designs.silver, care, { ages: [39, 42] });
  assert.ok(lines[0].owe > 0);
  assert.equal(lines[1].owe, 0);
});
