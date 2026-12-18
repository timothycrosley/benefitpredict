import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import { appealDocument, appealLetter, appealRoute, documentAccess } from "../site/wa/king/appeals.js";
import { annualReward, rewardProgram } from "../site/wa/king/rewards.js";
import { regencePage } from "../site/wa/king/regence.js";
import { regenceLocation, finderMatch, listed, localStores, searchStores, storeKey } from "../site/wa/king/pharmacies.js";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import * as E from "../site/wa/king/engine.js";
import { breastBenefit, pharmacyLeads, pharmacyRoutes, planHighlights, preventiveBenefits } from "../site/wa/king/coverage.js";

const data = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const books = data("plans");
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
  for (const value of [directory.updated, directory.chpwUpdated[2026], directory.chpwUpdated[2027]]) {
    assert.match(value, /^\d{4}-\d{2}-\d{2}$/);
  }
  const rows = directory.rows.filter(s => s.page);
  assert.ok(rows.length > 0);
  for (const s of rows) {
    assert.ok(s.name && s.street && s.city);
    assert.match(s.zip, /^98\d{3}$/);
    assert.ok(Number.isInteger(s.page) && s.page > 0);
    assert.equal(typeof s.ninety, "boolean");
  }
  const extended = localStores(directory, null, 2027, true);
  assert.ok(extended.length && extended.every(s => s.page && s.ninety));
  assert.equal(searchStores(rows, "nonexistent").length, 0);
});

test("pharmacy listings require the exact marketplace plan and year", () => {
  const store = directory.rows.find(s => s.page && s.npi);
  assert.ok(store);
  for (const year of [2026, 2027]) {
    const plans = books[year].plans;
    const matches = plans.filter(p => listed(directory, store, p, year));
    assert.equal(matches.length, plans.filter(p => p.carrier === "chpw" || directory.networks[store.network].includes(year + ":" + p.id)).length);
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
  const example = [{ name: "WALGREENS", alias: "WALGREENS #03840", street: "14656 AMBAUM", zip: "98166" }];
  assert.deepEqual(searchStores(example, "#03840"), example);
  const cvs = rows.find(s => s.name.startsWith("CVS") && !s.page);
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

test("Regence highlights Empower instead of travel vaccine coinsurance", () => {
  for (const year of [2026, 2027]) {
    const plans = books[year].plans.filter(p => p.carrier === "regence");
    assert.equal(plans.length, 6);
    for (const plan of plans) {
      const notes = planHighlights(plan, year);
      assert.match(notes[0].label, /Empower.*\$100/);
      if (year === 2027) assert.match(notes[0].detail, /Well-Being Program/);
      assert.ok(!notes.some(n => n.topic === "vaccine"));
      assert.equal(rewardProgram(plan, year + 1), null);
    }
  }
  const notes = id => planHighlights(books[2027].plans.find(p => p.id === id), 2027);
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

test("finder hits are separate from plan listings and 90-day evidence", () => {
  const data = dataWithFinders();
  for (const id of ["regence", "uhc", "bridgespan", "wellpoint"]) {
    const plan = books[2027].plans.find(p => p.carrier === id);
    const results = localStores(data, plan, 2027, false);
    assert.ok(results.length > 0);
    assert.ok(results.every(s => finderMatch(s, id) && !listed(data, s, plan, 2027)));
    assert.equal(localStores(data, plan, 2027, true).length, 0);
  }
  const regence = books[2027].plans.find(p => p.carrier === "regence");
  for (const chain of ["CVS", "Walgreens"]) {
    assert.ok(searchStores(localStores(data, regence, 2027, false), chain).length);
  }
  assert.equal(finderMatch({ finders: { uhc: true } }, "regence"), false);
});

function dataWithFinders() {
  const { matches, checked, wellpointPublished } = data("pharmacy-finders");
  assert.ok(checked >= wellpointPublished);
  return { ...directory, rows: directory.rows.map(s => ({ ...s, finders: matches[storeKey(s)] })) };
}

test("rewards adjust annual rankings only when selected", () => {
  const rank = options => E.rankPlans(books[2027], [], { ages: [40], income: null, size: 1 }, options).rows;
  const original = rank();
  const adjusted = rank({ rewards: true });
  const expected = { regence: 100, chpw: 125, molina: 100, uhc: 275, ambetter: 500 };
  for (const [i, row] of adjusted.entries()) {
    const before = original.find(r => r.plan.id === row.plan.id);
    assert.equal(before.reward, 0);
    assert.equal(row.reward, expected[row.plan.carrier] ?? 0);
    assert.equal(row.monthly, before.monthly);
    assert.equal(row.care, before.care);
    for (const key of ["best", "total", "worst"]) {
      assert.equal(before[key], row.gross[key]);
      assert.equal(Math.round((before[key] - row[key]) * 100), row.reward * 100);
    }
    if (i) assert.ok(adjusted[i - 1].total <= row.total);
  }
});

test("reward estimates respect ages, member roles and documented programs", () => {
  const program = carrier => rewardProgram(books[2027].plans.find(p => p.carrier === carrier), 2027);
  assert.equal(annualReward(program("regence"), [12, 13, 20, 42, 45]), 250);
  assert.equal(annualReward(program("chpw"), [20, 21, 39, 40]), 225);
  assert.equal(annualReward(program("ambetter"), [17, 18]), 500);
  assert.equal(annualReward({ minAge: 18 }, [17, 18]), 100);
  assert.equal(annualReward(null, [40]), 0);
  const { rows } = E.rankPlans(books[2027], [], { ages: [40, 38, 14], income: 60000, size: 3 }, { rewards: true });
  assert.equal(rows.find(r => r.plan.carrier === "regence").reward, 200);
});

test("rewards cannot reduce a subsidized annual cost below zero", () => {
  const { rows } = E.rankPlans(books[2027], [], { ages: [40], income: 30000, size: 1 }, { rewards: true });
  const row = rows.find(r => r.gross.total > 0 && r.gross.total < r.reward);
  assert.equal(row.total, 0);
  assert.equal(row.best, 0);
  assert.ok(row.worst > 0);
});

test("all marketplace plans have a member appeal route with year-specific Regence instructions", () => {
  for (const year of [2026, 2027]) {
    for (const plan of books[year].plans) {
      const route = appealRoute(plan, year);
      assert.ok(route?.label, plan.id);
      assert.equal(new URL(route.url).protocol, "https:");
      if (plan.carrier === "regence") {
        assert.equal(route.deadlineDays, 180);
        assert.equal(route.booklet.split("#")[0], rewardProgram(plan, year).source.split("#")[0]);
        assert.match(route.booklet, /#page=\d+$/);
      } else assert.equal(route.deadlineDays, undefined);
    }
  }
  const bronze = books[2026].plans.find(p => p.id === "87718WA2170015");
  assert.match(appealRoute(bronze, 2026).booklet, /WMW30933.*#page=70$/);
  assert.match(appealRoute(bronze, 2027).booklet, /WMW30970.*#page=68$/);
  assert.equal(appealRoute(bronze, 2028).deadlineDays, undefined);
  assert.equal(appealRoute({ carrier: "unknown" }, 2027), null);
});

test("Regence store evidence stays tied to the location and separate from plan listings", () => {
  const network = dataWithFinders();
  const store = network.rows.find(s => s.street === "859 NE NORTHGATE WAY" && s.zip === "98125");
  const record = regenceLocation(store);
  assert.equal(record.npi, "1407863301");
  assert.match(record.name, /WALGREENS #0*4157/);
  assert.equal(finderMatch({...store, npi:"9999999999"}, "regence"), false);
  assert.equal(regenceLocation({...store, finders:{regence:true}}), null);
  for (const year of [2026,2027]) {
    for (const plan of books[year].plans.filter(p => p.carrier === "regence")) {
      assert.match(regencePage(plan,year,"pharmacy"), /WMW\d+.*#page=\d+$/);
      assert.ok(!listed(network,store,plan,year));
    }
  }
});

test("appeal documents use the correct issuer and policy year", () => {
  const marketplace = data("marketplace");
  for (const year of [2026,2027]) {
    for (const plan of books[year].plans) {
      const design = books[year].designs[plan.design];
      const doc = appealDocument(plan,year,design,marketplace);
      assert.ok((doc?.url || documentAccess[plan.carrier]?.[1])?.startsWith("https://"));
      if (plan.carrier === "regence") assert.match(doc.url,/docType\/OM\/pdf/);
      if (plan.carrier !== "chpw" && doc) assert.doesNotMatch(doc.url,/chpw\.org/);
      assert.equal(appealDocument(plan,year === 2026 ? 2027 : 2026,design,marketplace), null);
    }
  }
  assert.match(appealLetter("Example","medical"), /WAC 284-43-3070/);
  assert.match(appealLetter("Example","surprise"), /RCW 48.49.020/);
  assert.doesNotMatch(appealLetter("Example","cost"), /RCW|WAC|Surprises/);
});
