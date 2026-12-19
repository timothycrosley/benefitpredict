import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import * as E from "../site/wa/king/engine.js";
import { cleanFamily, distribute, enrollmentDate, familyStanding } from "../site/wa/king/family.js";

const { 2026: old, 2027: book } = JSON.parse(readFileSync(new URL("king/data/plans.json", WA_DATA_URL)));
const plan = book.plans.find(p => p.id === "87718WA2170015");
const { bronze, silver } = book.designs;
const service = (benefit, price, person = 0, qty = 1) => ({ item: { benefit, price }, person, qty });

test("visible split preserves totals, equal ages stay distinct, stale values are ignored", () => {
  const lines = distribute({ benefit: "pcp", price: 180 }, 5, "split", 2);
  assert.deepEqual(lines.map(l => l.qty), [3, 2]);
  const run = E.simulate(plan, silver, lines, { ages: [40, 40] });
  assert.deepEqual(run.people.map(p => p.owe), [22, 2]);
  assert.equal(run.owe, 24);
  assert.deepEqual(cleanFamily({ assigned: { pcp: 1, x: -1, y: "bad", z: 2 }, months: -1 }, { pcp: 2, x: 1, y: 3 }),
    { assigned: { pcp: 1 }, months: 12, hospital: false, roster: "" });
});

test("embedded family deductible and maximum stop claims for the third member", () => {
  const ages = [40, 39, 9];
  const lines = ages.map((_, i) => service("imaging", 7000, i));
  const run = E.simulate(plan, bronze, lines, { ages });
  assert.deepEqual(run.people.map(p => p.owe), [7000, 7000, 2800]);
  assert.equal(run.year.deductible, 14000);
  const capped = E.simulate(plan, bronze, ages.map((_, i) => service("imaging", 60000, i)), { ages });
  assert.deepEqual(capped.people.map(p => p.owe), [11800, 11800, 0]);
  assert.equal(capped.year.oop, 23600);
});

test("Kaiser HSA uses the aggregate family deductible only on family coverage", () => {
  const design = book.designs["80473WA1000013"];
  const care = [service("imaging", 4000)];
  assert.equal(E.simulate(plan, design, care, { ages: [40] }).owe, 2480);
  assert.equal(E.simulate(plan, design, care, { ages: [40, 39] }).owe, 4000);
  assert.equal(E.simulate(plan, design, [...care, service("imaging", 1200, 1)], { ages: [40, 39] }).owe, 4400);
});

test("combined therapy cap is per person and excess visits stay outside spending limits", () => {
  const care = [service("pt", 150, 0, 26), service("pt", 150, 1, 1)];
  const run = E.simulate(plan, silver, care, { ages: [40, 38] });
  assert.deepEqual(run.lines.map(l => l.beyondLimit), [1, 0]);
  assert.equal(run.uncovered, 150);
  assert.equal(run.year.oop, 26 * 40);
  const year = E.newYear(silver, { paid: silver.oop_max, visits: { chiro: 10 } });
  assert.equal(E.visit(silver, year, { benefit: "chiro" }, 89)[0].owe, 89);
  assert.equal(year.oop, silver.oop_max);
});

test("bill progress accepts already used visits and separate drug spending", () => {
  const year = E.newYear(silver, { firstVisits: [2] });
  assert.equal(E.claim(silver, year, "pcp", 180).owe, 20);
  assert.equal(E.claim(silver, year, "mental", 180).owe, 1);
  const uhc = book.designs["62650WA0020017"];
  const rx = E.newYear(uhc, { paid: 3200, rxDeductible: 3200 });
  assert.equal(E.claim(uhc, rx, "rx2", 574.01).owe, 85);
  assert.equal(rx.oop, 3285);
});

test("2026 nonstandard Silver variants use published limits and flag unverified copays", () => {
  const plans = old.plans.filter(p => p.csr === "limits");
  assert.equal(plans.length, 5);
  for (const p of plans) {
    for (const level of ["73", "87", "94"]) {
      const design = E.designFor(p, old.designs, level);
      assert.equal(design.partial_csr, true);
      assert.ok(design.oop_max < old.designs[p.design].oop_max);
      assert.equal(design.family.oop, design.oop_max * 2);
    }
  }
  assert.equal(E.designFor(plans.find(p => p.id === "62650WA0020017"), old.designs, "87").rx_deductible, 1500);
  assert.ok(old.plans.every(p => p.premiums.length === 51));
});

test("facility fees follow price scenarios and optional hospital settings", () => {
  const fees = { er: { low: 100, typical: 200, high: 300 } };
  const care = [{ item: { benefit: "er", facility: "er", price: 100 }, qty: 1 }];
  assert.deepEqual(["low", "mid", "high"].map(level => E.simulate(plan, bronze, care, { fees, level }).owe), [200, 300, 400]);
  const scan = [{ item: { benefit: "imaging", price: 200, hospital: fees.er }, qty: 1 }];
  assert.equal(E.simulate(plan, bronze, scan).owe, 200);
  assert.equal(E.simulate(plan, bronze, scan, { hospital: true }).owe, 400);
});

test("partial year changes premiums only, respects reward cap and family exposure", () => {
  const care = [service("imaging", 1000), service("chiro", 150, 1, 11)];
  const { rows } = E.rankPlans(book, care, { ages: [42, 35], size: 2, income: null }, { months: 7, rewards: true, rewardCaps: { regence: 20 } });
  const result = rows.find(r => r.plan.id === plan.id);
  assert.equal(result.reward, 20);
  assert.equal(result.premium, Number((result.monthly * 7).toFixed(2)));
  assert.equal(result.worst, Number((result.premium + 23600 + 150 - 20).toFixed(2)));
  assert.ok(rows.every(r => r.best <= r.total && r.total <= r.worst));
});

test("check Medicare, employer coverage, Apple Health boundary and Pacific enrollment dates", () => {
  const help = extra => E.financialHelp(book.plans, { ages: [70], income: 33000, size: 1, ...extra });
  assert.equal(help({}).medicareCheck, true);
  assert.equal(help({}).credit, 0);
  assert.ok(help({ medicareClear: true }).credit > 0);
  const employer = help({ ages: [39], employer: true, noFederal: true });
  assert.deepEqual([employer.credit, employer.stateAid, employer.csr], [0, 0, null]);
  assert.equal(help({ ages: [39], income: E.povertyLine(1) * 1.38 }).medicaid, true);
  assert.match(enrollmentDate(new Date("2027-01-01T07:59Z")), /Dec 31/);
  assert.match(enrollmentDate(new Date("2027-01-01T08:00Z")), /^Pick a plan by Jan 15/);
  assert.match(enrollmentDate(new Date("2027-01-16T08:00Z")), /ended/);
});

test("Ambetter Secure Care 5 follows the plan year’s own SBC spending limits", () => {
  const id = "61836WA0050008";
  assert.equal(old.designs[id].oop_max, 7500);
  assert.equal(book.designs[id].oop_max, 9500);
  assert.equal(book.designs[id].family.oop, 19000);
});

test("hero shows only the active Washington enrollment deadline in Pacific time", () => {
  const badge = iso => enrollmentDate(new Date(iso), true);
  assert.equal(badge("2026-11-01T06:59Z"), "");
  assert.equal(badge("2026-11-01T07:00Z"), "Enroll by Dec 31 for Jan 1 coverage");
  assert.equal(badge("2027-01-01T07:59Z"), "Enroll by Dec 31 for Jan 1 coverage");
  assert.equal(badge("2027-01-01T08:00Z"), "Enroll by Jan 15 for Feb 1 coverage");
  assert.equal(badge("2027-01-16T07:59Z"), "Enroll by Jan 15 for Feb 1 coverage");
  assert.equal(badge("2027-01-16T08:00Z"), "");
  assert.equal(badge("2027-12-01T08:00Z"), "");
});

test("familyStanding combines member spending toward the shared family out-of-pocket max", () => {
  const design = book.designs["61836WA0050008"]; // ind OOP 9500, family OOP 19000
  const st = familyStanding(design, [{ paid: 9500 }, { paid: 9000 }, { paid: 0 }], 2, E);
  assert.equal(st.count, 3);
  assert.equal(st.family.oop, 19000);
  assert.equal(st.totals.oop, 18500);
  // Third member only has $500 left before hitting the shared $19,000 family OOP max
  assert.equal(st.effectiveDesign.oop_max, 500);
  const c = E.claim(st.effectiveDesign, E.newYear(st.effectiveDesign, { paid: 0 }), "er", 5000);
  assert.equal(c.owe, 500);
  assert.equal(c.why, "limit");
});
