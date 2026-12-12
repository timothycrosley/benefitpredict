import { listed, localStores, searchStores, storeKey } from "../site/pharmacies.js";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import * as E from "../site/engine.js";
import { breastBenefit, pharmacyLeads, pharmacyRoutes, planHighlights, preventiveBenefits } from "../site/coverage.js";

const data = name => JSON.parse(readFileSync(new URL(`../site/data/${name}.json`, import.meta.url)));
const books = data("plans");
const pharmacies = data("chpw-pharmacies");
const directory = data("pharmacies");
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
  const rows = directory.rows.filter(s => s.page);
  assert.equal(rows.length, pharmacies.length);
  for (const [name, street, city, zip, page, ninety] of pharmacies) {
    assert.ok(rows.some(s => s.name === name && s.street === street && s.city === city &&
      s.zip === zip && s.page === page && s.ninety === ninety));
  }
  const extended = localStores(directory, null, 2027, true);
  assert.equal(searchStores(extended, "98103 45th street clinic").length, 1);
  assert.ok(searchStores(extended, "walgreens auburn").length);
  assert.equal(searchStores(rows, "nonexistent").length, 0);
});

test("pharmacy listings require the exact marketplace plan and year", () => {
  const [store] = searchStores(directory.rows, "walgreens burien 14656");
  assert.ok(store.ninety);
  assert.equal(store.npi, "1902811979");
  for (const year of [2026, 2027]) {
    const plans = books[year].plans;
    const matches = plans.filter(p => listed(directory, store, p, year));
    assert.equal(matches.length, year === 2027 ? 12 : 13);
    assert.deepEqual(new Set(matches.map(p => p.carrier)), new Set(["ambetter", "chpw"]));
    for (const p of matches) assert.equal(listed(directory, store, p, year === 2026 ? 2027 : 2026), false);
    const ambetter = plans.find(p => p.carrier === "ambetter");
    assert.equal(listed(directory, store, { ...ambetter, id: "different" }, year), false);
    assert.equal(localStores(directory, ambetter, year, true).length, 0);
    const kp = plans.find(p => p.carrier === "kaiser");
    const locations = localStores(directory, kp, year, false);
    assert.equal(locations.length, 10);
    assert.ok(locations.every(s => s.kaiser && !listed(directory, s, kp, year)));
  }
});

test("store keys distinguish branches and aliases resolve to a single location", () => {
  const { rows, networks } = directory;
  assert.equal(new Set(rows.map(storeKey)).size, rows.length);
  assert.ok(searchStores(rows, "Walgreens").length > 10);
  assert.deepEqual(searchStores(rows, "#03840"), searchStores(rows, "14656 ambaum"));
  const [cvs] = searchStores(rows, "CVS 11668");
  assert.equal(cvs.zip, "98058");
  assert.ok(!cvs.page && networks[cvs.network].length);
  assert.ok(!localStores(directory, null, 2027, true).includes(cvs));
  for (const group of networks) {
    for (const key of group) {
      const [year, id] = key.split(":");
      assert.ok(books[year].plans.some(p => p.carrier === "ambetter" && p.id === id));
    }
  }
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
  assert.equal(breastBenefit(bronze(2027)).noCharge, true);
  assert.match(breastBenefit(bronze(2027)).source, /2027.*#page=79/);
  const unverified = books[2027].plans.find(p => p.hsa && p.carrier === "ambetter");
  assert.equal(breastBenefit(unverified).noCharge, false);
});

test("pharmacy examples stay separate from local matches and respect the plan year", () => {
  assert.deepEqual(pharmacyLeads(books[2027].plans, "Walgreens"), ["uhc"]);
  assert.ok(pharmacyLeads(books[2026].plans, "Walgreens Specialty").includes("lifewise"));
  assert.deepEqual(pharmacyLeads(books[2027].plans, "Walgreens Specialty"), []);
  assert.deepEqual(pharmacyLeads(books[2026].plans, "98103"), []);
});

test("drug comparisons cover every plan exactly once and retain separate lists by year and product", () => {
  const lists = data("services").lists;
  for (const [year, book] of Object.entries(books)) {
    const groups = E.formularyGroups(book.plans, drug);
    assert.deepEqual(groups.flatMap(g => g.plans.map(p => p.id)).sort(), book.plans.map(p => p.id).sort());
    for (const { plans, rule } of groups) {
      assert.equal(new Set(plans.map(p => p.drugs)).size, 1);
      assert.equal(new Set(plans.map(p => p.carrier)).size, 1);
      assert.ok(plans[0].drugs.endsWith("@" + year));
      assert.match(lists[plans[0].drugs], /^https:/);
      assert.deepEqual(rule, E.coverage(plans[0], drug));
    }
    assert.equal(groups.filter(g => g.plans[0].carrier === "ambetter").length, 2);
  }
});

test("drug comparisons preserve missing evidence and do not substitute a listed twin", () => {
  const plans = [{ drugs: "a" }, { drugs: "b" }];
  const selected = { on: { a: "-" }, twinItem: { on: { a: "2p" } } };
  assert.deepEqual(E.formularyGroups(plans, selected).map(g => g.rule), [{ out: true }, null]);
});

test("all seven 2026 LifeWise plans and six 2027 Premera plans show $0 travel vaccines with location limits", () => {
  for (const [year, carrier, count, page] of [[2026, "lifewise", 7, 71], [2027, "premera", 6, 80]]) {
    const plans = books[year].plans.filter(p => p.carrier === carrier);
    assert.equal(plans.length, count);
    for (const plan of plans) {
      const [travel] = planHighlights(plan, year);
      assert.equal(travel.label, "$0 travel vaccines");
      assert.match(travel.detail, /travel clinic or county health department/);
      assert.equal(travel.source, plan.source + "#page=" + page);
      assert.deepEqual(planHighlights(plan, year === 2026 ? 2027 : 2026), []);
    }
  }
});

test("no cost, pharmacy coverage and expanded vaccine coinsurance remain distinct", () => {
  const notes = id => planHighlights(books[2027].plans.find(p => p.id === id), 2027);
  assert.match(notes("87718WA2170004")[0].label, /10% after deductible/);
  assert.match(notes("87718WA2170028")[0].label, /50% after deductible/);
  assert.equal(notes("87718WA2170015").length, 0);
  assert.equal(notes("18581WA0140002")[0].label, "Travel vaccines at pharmacies");
  assert.equal(notes("61836WA0050008")[0].label, "$3 preferred generics");
});

test("every highlight is sourced and confined to the selected year", () => {
  for (const [year, book] of Object.entries(books)) {
    for (const p of book.plans) {
      for (const h of planHighlights(p, Number(year))) {
        assert.ok(h.label && h.detail && new URL(h.source).protocol === "https:");
        assert.ok(!h.source.includes(year === "2026" ? "2027" : "2026"));
      }
    }
  }
});
