import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { coverageOrder } from "../site/coverage-options.js";
import {
  appleShopper,
  applyAgeDefault,
  chooseForPerson,
  coverageChoices,
  coverageHint,
} from "../site/wa/king/coverage-picker.js";
import { createPerson, marketplacePeople } from "../site/wa/king/people.js";
import { householdMembers, cleanMembers } from "../site/us/household.js";
import { medicareQuote, medicareYear, geography, cleanMedicare, medicareUrl } from "../site/medicare.js";
import { financialHelp } from "../site/wa/king/engine.js";

test("Both pickers expose exactly five choices at every age and keep Uninsured last", () => {
  for (const age of [0, 12, 18, 19, 30, 64, 65, 90])
    for (const income of ["", 0, 900000]) {
      const p = createPerson({ age }),
        state = { people: [p], size: 1, income };
      applyAgeDefault(p);
      assert.equal(p.coverage, age >= 65 ? "medicare" : "market");
      const order = coverageChoices(p, state);
      const options = [...order.primary, ...order.other];
      assert.deepEqual(
        options,
        age >= 65
          ? ["medicare", "workplace", "appleMember", "market", "none"]
          : income === 0
            ? ["appleMember", "market", "workplace", "medicare", "none"]
            : ["market", "workplace", "appleMember", "medicare", "none"],
      );
      for (const id of options) {
        chooseForPerson(p, id);
        assert.deepEqual(coverageChoices(p, state), { ...order, selected: id });
        assert.equal(appleShopper(p, state), id === "appleMember");
        if (age >= 65 && id === "workplace") assert.match(coverageHint(p), /pays first/);
      }
    }
  assert.deepEqual(coverageOrder(65, true).primary, ["medicare", "workplace"]);
});
test("Age corrections only undo untouched defaults, including a saved one", () => {
  const p = createPerson({ age: 65 });
  applyAgeDefault(p);
  const next = createPerson(p);
  next.age = 64;
  assert.ok(applyAgeDefault(next));
  assert.equal(next.coverage, "market");
  chooseForPerson(next, "medicare");
  assert.equal(applyAgeDefault(next), false);
  next.age = 82;
  chooseForPerson(next, "market");
  applyAgeDefault(next);
  assert.equal(next.coverage, "market");
  assert.ok(financialHelp([], { ages: [82], income: 32000, size: 1 }).medicareCheck);
  const retired = createPerson({ age: 69, coverage: "advantage", scenario: { plan: "old" } });
  assert.equal(marketplacePeople([retired]).length, 0);
  assert.equal(retired.scenario, undefined);
});
test("Mixed enrollment excludes a spouse from shopping regardless of member order", () => {
  const people = [createPerson({ age: 66 }), createPerson({ age: 62 })];
  people.forEach(applyAgeDefault);
  assert.deepEqual(
    marketplacePeople(people).map((p) => p.age),
    [62],
  );
  const m = householdMembers([66, 62, 11], [{}, {}, { choice: "medicare" }], "TX", "", 3);
  assert.deepEqual(
    m.map((p) => p.coverage),
    ["medicare", "market", "medicare"],
  );
  assert.equal(householdMembers([66], [{ choice: "workplace" }], "TX", 0, 1)[0].coverage, "workplace");
  assert.equal(householdMembers([35], [{}], "CA", 0, 1)[0].primary[0], "appleMember");
  assert.deepEqual(
    cleanMedicare({ supplement: "other", plan: "abc", deductible: 383, homeZip: "<b>", condition: "private" }),
    {},
  );
  assert.deepEqual(
    cleanMembers([{ choice: "advantage", scenario: { partBPremium: 0 }, care: { a: -1 }, total: 9000 }]),
    [{ scenario: { partBPremium: "0" }, benefits: {}, care: {} }],
  );
});
const office = { id: "pcp", name: "Primary care", codes: ["99213"] };
const rates = {
  zip: { 98101: ["WA", "0240202", "Seattle, WA"] },
  pfs: { "0240202": { 99213: [10707, 6046], 99284: [12513, 12513] } },
};
const data = { rates, zip: "98101" };
test("An annual deductible is consumed once and standard G and F apply only to covered expenses", () => {
  const items = new Map([[office.id, office]]);
  const price = (supplement) =>
    medicareYear(
      { scenario: { supplement, hospital: "61", nursing: "21", gapPremium: "100" }, care: { pcp: 4 } },
      items,
      data,
    );
  assert.equal(price("none").extra, 2442);
  assert.equal(price("none").care, 107.07 + 107.07 + 83.7 + 21.41);
  assert.equal(price("none").premiums, 2512.8);
  assert.equal(price("G").total, 4004.8);
  assert.equal(price("F").total, 3712.8);
  assert.equal(medicareQuote(office, { deductible: "0" }, data).total, 21.41);
  assert.equal(medicareQuote(office, { supplement: "G", deductible: "70" }, data).total, 70);
  assert.equal(medicareQuote({ id: "physical" }, { supplement: "F" }, data).excluded, true);
  assert.equal(
    medicareQuote({ id: "physical" }, { careTerms: { physical: { visitType: "wellness" } } }, data).total,
    0,
  );
  assert.match(medicareQuote({ id: "rx", group: "rx" }, { supplement: "F" }, data).label, /Part D is separate/);
  const er = { id: "er", name: "ER", codes: ["99284"] };
  const year = medicareYear({ care: { er: 1 }, scenario: { supplement: "G" } }, new Map([["er", er]]), data);
  assert.deepEqual(year.partial, ["ER"]);
  assert.deepEqual(year.missing, ["Medigap premium"]);
  assert.equal(year.lines[0].fee, 125.13);
  assert.equal(medicareQuote(office, {}, {}).total, undefined);
  assert.match(medicareUrl("benefitpredict.org"), /^https:\/\/data.benefitpredict.org\/releases\//);
});
const file = "build/medicare-2027.1/US/fees.json";
test(
  "Every CMS locality and equipment area in 50 states and DC can price a visit and standard equipment",
  { skip: !existsSync(file) },
  () => {
    const rates = JSON.parse(readFileSync(file));
    const states = new Set(),
      areas = new Set(),
      keys = new Set();
    let split = 0;
    const machine = { id: "cpap_machine", group: "dme", codes: ["E0601"] };
    for (const [zip, [state, key, area]] of Object.entries(rates.zip)) {
      states.add(state);
      areas.add(area);
      const equip = medicareQuote(machine, {}, { rates, zip });
      assert.ok(equip.fee > 0, zip);
      if (Array.isArray(key)) {
        split++;
        assert.equal(medicareQuote(office, {}, { rates, zip }).prompt, "Enter provider ZIP+4");
        for (const [start, end, k] of key) {
          keys.add(k);
          assert.ok(rates.pfs[k]["99213"][0] > 0);
          for (const n of [start, end])
            assert.equal(geography(rates, zip + "-" + String(n).padStart(4, "0")).locality, k);
        }
      } else {
        keys.add(key);
        assert.ok(medicareQuote(office, {}, { rates, zip }).fee > 0, zip);
      }
    }
    assert.equal(states.size, 51);
    assert.equal(split, 482);
    assert.equal(geography(rates, "00501").state, "NY");
    assert.equal(medicareQuote(machine, { homeZip: "98101", providerZip: "99201" }, { rates }).total, 59.09);
    assert.equal(medicareQuote(office, { homeZip: "98101", providerZip: "99201" }, { rates }).total, 97.11);
    assert.equal(
      medicareQuote(
        { id: "chest", codes: ["71046"] },
        { careTerms: { chest: { setting: "1" } } },
        { rates, zip: "98101" },
      ).fee,
      10.97,
    );
    console.log(states.size, "states/DC", areas.size, "active equipment areas", keys.size, "active localities");
  },
);
