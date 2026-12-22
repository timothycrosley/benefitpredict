import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import {
  cashExample,
  cashChoice,
  savedCash,
  chosenCash,
  cashControl,
  workplaceWithCash,
} from "../site/wa/king/cash-alternatives.js";
import { cleanCashCare } from "../site/wa/king/cash-care.js";
import { medicareYear } from "../site/medicare.js";
import { extraServices } from "../site/wa/king/examples.js";

const item = (id, props = {}) => {
  const it = { id, name: id, ...props };
  return { ...it, cashExample: cashExample(it) };
};
const person = (coverage, scenario = {}) => ({ coverage, scenario });
test("Controls are scoped to a person, service, network and policy without storing prices", () => {
  const q = item("rx_a", { group: "rx", price: 10 });
  const p = person("medicare");
  assert.match(cashControl(p, q, {}), /Part D is separate/);
  const choice = cashChoice(p, q);
  p.cashCare = cleanCashCare([{ ...choice, low: 1 }, choice, { ...choice, year: 2026 }]);
  assert.deepEqual(p.cashCare, [choice]);
  assert.equal(chosenCash(p, q, 2).total, 20);
  p.scenario.supplement = "G";
  assert.ok(!savedCash(p, q));
  assert.ok(!savedCash(person("medicare"), q));
  for (const coverage of ["market", "none"]) assert.equal(cashControl(person(coverage), q, {}), "");
  assert.equal(cashControl(p, item("cpap_kit"), {}), "");
});
test("Medical rates require a named cash source and a complete bundle at one facility", () => {
  const it = item("example", { price: 99, codes: ["11111", "11112×2"] });
  assert.equal(it.cashExample, null);
  const a = { name: "A", source: "https://example.org/a", cash: { 11111: [3000, 3100] } };
  const b = { name: "B", source: "https://example.org/b", cash: { 11112: 5000 } };
  const cash = { hospitals: { king: [a, b] } };
  assert.equal(cashExample(it, "king", null, cash), null);
  a.cash["11112"] = 500;
  const q = cashExample(it, "king", null, cash);
  assert.deepEqual([q.low, q.high, q.component, q.source], [40, 41, true, a.source]);
  const p = person("medicare");
  p.cashCare = [cashChoice(p, it)];
  assert.equal(chosenCash(p, it).total, undefined);
  assert.match(cashControl(p, it, {}), /Unavailable/);
  assert.equal(item("cpap_kit").cashExample, null);
});

test("Retail prescription offers take priority over pharmacy estimates", () => {
  const drug = { group: "rx", price: 850 };
  const fallback = item("rx_unknown", drug).cashExample;
  assert.equal(fallback.estimated, true);
  assert.equal(fallback.low, 850);
  assert.match(fallback.source, /nadac/);
  const direct = item("rx_name", {
    ...drug,
    cash: 24,
    cash_url: "https://www.costplusdrugs.com/medications/",
  }).cashExample;
  assert.equal(direct.low, 24);
  assert.match(direct.label, /Cost Plus/);
});

test("Cash uses only remaining units and stays outside deductibles and caps", () => {
  const it = item("rx_p", { group: "rx", price: 10 });
  const p = { ...person("medicare", { partBPremium: "0" }), care: { rx_p: 3 } };
  p.cashCare = [cashChoice(p, it)];
  const done = { rx_p: { items: [{ paid: 12, cash: true }] } };
  const y = medicareYear(p, new Map([[it.id, it]]), {}, done, chosenCash);
  assert.equal(y.total, 32);
  const employee = {
    ...person("workplace"),
    workplace: { payer: "a" },
    workplaceBenefits: { deductible: 20, coinsurance: 20, oopMax: 200 },
  };
  employee.cashCare = [cashChoice(employee, it)];
  const year = workplaceWithCash(employee, [{ item: it, qty: 2 }], { paid: 200 }, 50);
  assert.equal(year.total, 70);
  employee.workplace.payer = "b";
  assert.ok(!savedCash(employee, it));
});

const root = "build/wa-site-r2/WA";
const data = (path) => JSON.parse(readFileSync(root + "/" + path + ".json", "utf8"));
test(
  "Every WA county uses only automatic cash sources and keeps missing bills unknown",
  { skip: !existsSync(root + "/data/cash-prices.json") },
  () => {
    const cash = data("data/cash-prices");
    const counties = readdirSync(root).filter((c) => existsSync(root + "/" + c + "/data/services.json"));
    assert.equal(counties.length, 39);
    for (const c of counties) {
      const k = data(c + "/data/services"),
        h = data(c + "/data/hospital-prices");
      const all = [...k.services, ...extraServices, ...k.drugs];
      assert.ok(all.length >= 329);
      let drugs = 0,
        facilities = 0;
      for (const it of all) {
        const q = cashExample(it, c, h, cash);
        const id = c + "/" + it.id;
        if (it.group === "rx") drugs++;
        else if (!q) continue;
        else {
          assert.equal(q.component, true, id);
          facilities++;
        }
        assert.ok(q?.low > 0 && q.high >= q.low && Number.isFinite(q.high), id);
        assert.match(q.source, /^https:\/\//, id);
        if (q.component && !q.doseOnly) assert.match(q.note, /Hospital charges only/, id);
        if (q.doseOnly) assert.match(q.note, /dose cost/i, id);
        if (it.group === "rx" && q.estimated) assert.match(q.note, /No retail quote/, id);
      }
      assert.equal(drugs, k.drugs.length);
      assert.ok(facilities >= 71);
    }
  },
);
