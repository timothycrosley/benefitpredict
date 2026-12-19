import test from "node:test";
import assert from "node:assert/strict";
import {
  activePerson,
  activePregnancies,
  cleanPeople,
  createPerson,
  hasSelectedCoverage,
  isAppleHealthEligible,
  marketplacePeople,
  migrateLegacyHousehold,
  personCompletedForYear,
  personProgressForYear,
  personStatusBadge,
} from "../site/wa/king/people.js";
import { simulate } from "../site/wa/king/engine.js";

test("createPerson suppresses pregnancy for under-19 and normalizes coverage", () => {
  const teen = createPerson({ age: 18, pregnant: "now" });
  assert.equal(teen.pregnant, "none");

  const adult = createPerson({ age: 19, pregnant: "now", coverage: "market" });
  assert.equal(adult.pregnant, "now");
  assert.equal(hasSelectedCoverage(adult), false);
});

test("cleanPeople migrates legacy comma-separated ages and pregnancy", () => {
  const list = cleanPeople(null, "34, 32, 5", { age: 32, ended: false });
  assert.equal(list.length, 3);
  assert.deepEqual(list.map((p) => p.age), [34, 32, 5]);
  assert.deepEqual(list.map((p) => p.pregnant), ["none", "now", "none"]);
});

test("marketplacePeople and activePregnancies exclude workplace and uninsured members", () => {
  const people = [
    createPerson({ id: "p1", age: 35, coverage: "workplace", workplace: { payer: "aetna", payerName: "Aetna", product: "POS II" } }),
    createPerson({ id: "p2", age: 33, coverage: "market", pregnant: "now" }),
    createPerson({ id: "p3", age: 29, coverage: "market", pregnant: "ended" }),
    createPerson({ id: "p4", age: 25, coverage: "none" }),
  ];
  assert.deepEqual(marketplacePeople(people).map((p) => p.id), ["p2", "p3"]);
  assert.deepEqual(activePregnancies(people), [
    { age: 33, ended: false },
    { age: 29, ended: true },
  ]);
  assert.equal(hasSelectedCoverage(people[0]), true);
  assert.equal(hasSelectedCoverage(people[1]), false);
  assert.equal(hasSelectedCoverage(people[3]), true);
  assert.equal(personStatusBadge(people[0]), "Aetna");
  assert.equal(personStatusBadge(people[3]), "No insurance");
  assert.equal(activePerson(people, "missing").id, "p1");
});

test("isAppleHealthEligible distinguishes kids (317%), pregnant adults (215%), adults (138%), and ineligible", () => {
  const dad = createPerson({ id: "p1", age: 40 });
  const mom = createPerson({ id: "p2", age: 35, pregnant: "now" });
  const kid = createPerson({ id: "p3", age: 6 });
  const family = [dad, mom, kid];

  // Blank income -> false for all
  assert.equal(isAppleHealthEligible(kid, family, "", 3), false);

  // $55,000 for family of 3 (FPL = $27,320 -> ~201% FPL; with unborn = 4 -> $33,000 -> ~167% FPL)
  // Dad (40): > 138% -> Marketplace (false)
  // Mom (35, pregnant): <= 215% -> Apple Health (true)
  // Kid (6): <= 317% -> Apple Health (true)
  assert.equal(isAppleHealthEligible(dad, family, 55000, 3), false);
  assert.equal(isAppleHealthEligible(mom, family, 55000, 3), true);
  assert.equal(isAppleHealthEligible(kid, family, 55000, 3), true);

  // $35,000 for family of 3 (~128% FPL) -> all three eligible
  assert.equal(isAppleHealthEligible(dad, family, 35000, 3), true);

  // $100,000 for family of 3 (~366% FPL) -> none eligible
  assert.equal(isAppleHealthEligible(kid, family, 100000, 3), false);
  assert.equal(isAppleHealthEligible(mom, family, 100000, 3), false);
});

test("createPerson preserves per-person care, careGrouping, and keep lists", () => {
  const p = createPerson({
    id: "p1",
    age: 40,
    care: { physical: 1, therapy: 12 },
    careGrouping: { active: [["Weekly therapy", { therapy: 12 }]] },
    keep: [{ npi: "1234567890", name: "Dr. Test", in: 7 }],
  });
  assert.deepEqual(p.care, { physical: 1, therapy: 12 });
  assert.equal(p.keep.length, 1);
  assert.equal(p.keep[0].npi, "1234567890");

  const withDone = createPerson({
    id: "p2",
    age: 38,
    completed: { urgent: { items: [{ paid: 145 }] }, pcp: { done: 2, paid: 50 }, invalid: { done: 0, paid: 50 } },
  });
  assert.deepEqual(withDone.completed, {
    urgent: { items: [{ paid: 145 }] },
    pcp: { items: [{ paid: 25 }, { paid: 25 }] },
  });
});

test("migrateLegacyHousehold preserves saved spending, plan selection, and avoids adding default care to 2nd person", () => {
  // Single-person legacy save with $1,750 paid and $1,200 deductible met
  const one = cleanPeople(null, "40", null);
  migrateLegacyHousehold({
    people: one,
    care: { physical: 1 },
    keep: [{ clinic: "UW Medicine" }],
    mine: { 2027: { plan: "87718WA2170004", csr: "", paid: 1750, met: 1200, rxDeductible: 0, firstVisits: [1] } },
    year: 2027,
    mode: "have",
  });
  assert.equal(one[0].progress.paid, 1750);
  assert.equal(one[0].progress.met, 1200);
  assert.deepEqual(one[0].progress.firstVisits, [1]);
  assert.equal(one[0].selectedPlan?.kind, "market");
  assert.equal(one[0].selectedPlan?.id, "87718WA2170004");
  assert.equal(one[0].selectedPlan?.enrolled, true);
  assert.deepEqual(one[0].care, { physical: 1 });

  // Two-person legacy save with only 1 physical selected -> Person 2 gets empty care {}, not default basket
  const two = cleanPeople(null, "40, 38", null);
  migrateLegacyHousehold({
    people: two,
    care: { physical: 1 },
    keep: [],
    mine: {},
    year: 2027,
    mode: "choose",
  });
  assert.deepEqual(two[0].care, { physical: 1 });
  assert.deepEqual(two[1].care, {});

  // Legacy family.assigned ("split" and index 1) migrates accurately via distribute()
  const assignedTwo = cleanPeople(null, "40, 38", null);
  migrateLegacyHousehold({
    people: assignedTwo,
    care: { pcp: 4, physical: 1 },
    keep: [],
    mine: {},
    year: 2027,
    mode: "choose",
    family: { assigned: { pcp: "split", physical: 1 } },
  });
  assert.deepEqual(assignedTwo[0].care, { pcp: 2 });
  assert.deepEqual(assignedTwo[1].care, { pcp: 2, physical: 1 });

  // Cross-year isolation: 2026 spending ($1,750) never leaks into 2027 progress
  const crossYear = cleanPeople(null, "40", null);
  migrateLegacyHousehold({
    people: crossYear,
    care: { physical: 1 },
    keep: [],
    mine: { 2026: { plan: "87718WA2170004", csr: "", paid: 1750, met: 1200 } },
    year: 2026,
    mode: "have",
  });
  assert.equal(personProgressForYear(crossYear[0], 2026).paid, 1750);
  assert.equal(personProgressForYear(crossYear[0], 2026).met, 1200);
  assert.equal(personProgressForYear(crossYear[0], 2027).paid, 0);
  assert.equal(personProgressForYear(crossYear[0], 2027).met, null);

  // Cross-year completed checklist isolation: 2026 completed MRI stays in 2026, not 2027
  const p2026 = createPerson({
    id: "p26",
    age: 40,
    selectedPlan: { kind: "market", id: "87718WA2170004", year: 2026 },
    completedByYear: { 2026: { mri_knee: { items: [{ paid: 392.24 }] } }, 2027: {} },
  });
  assert.equal(personCompletedForYear(p2026, 2026).mri_knee.items.length, 1);
  assert.deepEqual(personCompletedForYear(p2026, 2027), {});
});

test("simulate honors per-member starting family deductibles and preserves uncovered costs above OOP max", () => {
  const plan = { id: "test", carrier: "regence", net: "regence" };
  const design = {
    deductible: 2000,
    oop_max: 5000,
    family: { deductible: 4000, oop: 10000 },
    rules: {
      specialist: { coins: 0.2, ded: true },
      rx1: { copay: 10, ded: false },
    },
  };
  const visitItem = { id: "spec", name: "Specialist", benefit: "specialist", price: { regence: { mid: 500 } } };
  const uncoveredItem = { id: "uncov", name: "Uncovered drug", group: "rx", benefit: "rx4", uncovered: true, cash: 300, price: { regence: { mid: 300 } } };

  // Family deductible already fully met ($2,000 + $2,000 = $4,000): should only pay 20% coinsurance ($100), not deductible again
  const metRun = simulate(plan, design, [{ item: visitItem, qty: 1, person: 0 }, { item: visitItem, qty: 1, person: 1 }], {
    ages: [40, 38],
    start: [{ paid: 2000, met: 2000 }, { paid: 2000, met: 2000 }],
  });
  assert.equal(metRun.owe, 200);

  // Family OOP already fully met ($5,000 + $5,000 = $10,000): covered visit owes $0, but uncovered cash drug ($300) is preserved
  const oopMetRun = simulate(plan, design, [{ item: visitItem, qty: 1, person: 0 }, { item: uncoveredItem, qty: 1, person: 1 }], {
    ages: [40, 38],
    start: [{ paid: 5000, met: 2000 }, { paid: 5000, met: 2000 }],
  });
  assert.equal(oopMetRun.owe, 300);
  assert.equal(oopMetRun.uncovered, 300);
});
