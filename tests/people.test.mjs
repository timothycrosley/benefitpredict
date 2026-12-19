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
  personStatusBadge,
} from "../site/wa/king/people.js";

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
