import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import * as E from "../site/engine.js";
import { breastBenefit, pharmacyLeads, pharmacyMatches, pharmacyRoutes, preventiveBenefits } from "../site/coverage.js";

const data = name => JSON.parse(readFileSync(new URL(`../site/data/${name}.json`, import.meta.url)));
const books = data("plans");
const pharmacies = data("chpw-pharmacies");
const { drugs, services } = data("services");
const drug = drugs.find(d => d.id === "rx_ozempic");

test("formulary flags distinguish preapproval from step therapy and unlisted drugs", () => {
  const selected = carrier => books[2027].plans.find(p => p.carrier === carrier);
  const run = { lines: [{ item: { ...drug, tierSet: true } }] };
  assert.equal(E.preapprovals({ plan: selected("regence"), run }).length, 1);
  for (const id of ["chpw", "wellpoint"]) assert.deepEqual(E.preapprovals({ plan: selected(id), run }), []);
});

test("check the replacement medicine for preapproval", () => {
  const plan = { drugs: "test" };
  const original = { on: { test: "-" }, twinItem: { name: "replacement", on: { test: "2p" } } };
  const item = E.asListed(plan, original, true);
  const [result] = E.preapprovals({ plan, run: { lines: [{ item }] } });
  assert.equal(result.name, "replacement");
  assert.equal(result.insteadOf, original);
});

test("all plans have a pharmacy lookup, with no booklet carryover", () => {
  for (const book of Object.values(books)) {
    for (const p of book.plans) assert.match(pharmacyRoutes[p.carrier][0], /^https:/);
  }
  const premera = books[2026].plans.find(p => p.id === "49831WA1940006");
  assert.match(preventiveBenefits(premera, 2026).colonUrl, /2026.pdf/);
  assert.equal(preventiveBenefits(premera, 2027), null);
  for (const year of [2026, 2027]) {
    const plan = books[year].plans.find(p => p.carrier === "chpw");
    assert.ok(preventiveBenefits(plan, year).travelUrl.includes(year));
  }
});

test("directory preserves location, page and extended-supply flags", () => {
  assert.equal(pharmacies.length, 226);
  assert.equal(new Set(pharmacies.map(row => row.slice(0, 4).join("|"))).size, pharmacies.length);
  for (const [name, address, city, zip, page, extended] of pharmacies) {
    assert.ok(name && address && city);
    assert.match(zip, /^98\d{3}$/);
    assert.ok(page >= 24 && page <= 37);
    assert.equal(typeof extended, "boolean");
  }
  assert.equal(pharmacyMatches(pharmacies, "98103 45th street clinic", true).length, 1);
  assert.ok(pharmacyMatches(pharmacies, "walgreens auburn", true).length);
  assert.equal(pharmacyMatches(pharmacies, "nonexistent", false).length, 0);
});

test("qualifying diagnostic breast exams use state rules without changing screening classifications", () => {
  const exam = services.find(s => s.id === "mammo_dx");
  const silver = books[2027].plans.find(p => p.metal === "Silver" && !p.hsa);
  const design = books[2027].designs[silver.design];
  const year = E.newYear(design);
  const [c] = E.visit(design, year, E.asListed(silver, exam), 200, 0, 100);
  assert.deepEqual([c.owe, c.planPays, c.why, year.deductible], [0, 300, "breastExam", 0]);
  assert.equal(E.simulate(silver, design, [{ item: exam, qty: 1 }]).owe, 0);
  const bronze = y => books[y].plans.find(p => p.id === "49831WA1940007");
  assert.equal(breastBenefit(bronze(2026)).noCharge, true);
  assert.equal(breastBenefit(bronze(2027)).noCharge, false);
});

test("pharmacy examples stay separate from local matches and respect the plan year", () => {
  assert.deepEqual(pharmacyLeads(books[2027].plans, "Walgreens"), ["uhc"]);
  assert.ok(pharmacyLeads(books[2026].plans, "Walgreens Specialty").includes("lifewise"));
  assert.deepEqual(pharmacyLeads(books[2027].plans, "Walgreens Specialty"), []);
  assert.deepEqual(pharmacyLeads(books[2026].plans, "98103"), []);
});
