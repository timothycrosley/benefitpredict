import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { designFor, financialHelp, fullPremium, getsStateAid, netPremium, priceFor, rankPlans } from "../site/wa/king/engine.js";
import { compareCounty } from "../site/wa/compare.js";

const off = JSON.parse(fs.readFileSync(waDataPath("data/off-exchange.json"), "utf8"));
const king = JSON.parse(fs.readFileSync(waDataPath("king/data/plans.json"), "utf8"));

test("off-exchange.json covers all 2026 and 2027 WA off-exchange filings with valid designs", () => {
  assert.equal(off["2026"].plans.length, 37);
  assert.equal(off["2027"].plans.length, 45);
  for (const year of ["2026", "2027"]) {
    const { plans, designs } = off[year];
    for (const plan of plans) {
      assert.equal(plan.offExchange, true);
      assert.ok(designs[plan.design], `${year} ${plan.id} missing design ${plan.design}`);
      const areas = Object.values(plan.areas);
      assert.ok(areas.length >= 1, `${year} ${plan.id} has no areas`);
      for (const area of areas) {
        assert.equal(area.premiums.length, 51, `${year} ${plan.id} must have 51 age bands`);
        assert.ok(area.premiums.every(p => typeof p === "number" && p > 0));
        assert.ok(area.counties.length >= 1);
      }
    }
  }
  // Verify Asuris (Eastern WA), Providence (2026 only), and UHC (2027 only) are present
  for (const [id, info] of Object.entries(off.carriers)) {
    assert.ok(info.name && info.full && /^https:\/\//.test(info.find), `carrier ${id} must have name, full, and https find URL`);
  }
  assert.ok(off["2026"].plans.some(p => p.carrier === "asuris" && Object.values(p.areas).some(a => a.counties.includes("Spokane"))));
  assert.ok(off["2027"].plans.some(p => p.carrier === "asuris" && Object.values(p.areas).some(a => a.counties.includes("Spokane"))));
  assert.ok(off["2026"].plans.some(p => p.carrier === "providence" && Object.values(p.areas).some(a => a.counties.includes("Spokane"))));
  assert.ok(off["2027"].plans.some(p => p.carrier === "uhc" && Object.values(p.areas).some(a => a.counties.includes("King"))));
});

test("off-exchange plans never receive federal APTC, CSR, or Cascade Care Savings and never skew SLCSP", () => {
  const onPlans = king["2027"].plans;
  const kingOff = off["2027"].plans
    .filter(p => Object.values(p.areas).some(a => a.counties.includes("King")))
    .map(p => ({ ...p, premiums: Object.values(p.areas).find(a => a.counties.includes("King")).premiums }));
  assert.ok(kingOff.length >= 20, "King County should have 20+ off-exchange plans in 2027");

  const household = { ages: [40], income: 30000, size: 1 };
  const helpOnOnly = financialHelp(onPlans, household);
  const helpCombined = financialHelp([...onPlans, ...kingOff], household);
  assert.equal(helpCombined.credit, helpOnOnly.credit, "Off-exchange Silver plans must not change SLCSP credit");
  assert.ok(helpCombined.credit > 0);
  assert.ok(helpCombined.stateAid > 0);
  assert.ok(helpCombined.csr);

  const designs = { ...king["2027"].designs, ...off["2027"].designs };
  for (const plan of kingOff) {
    assert.equal(getsStateAid(plan, helpCombined), false);
    assert.equal(netPremium(plan, [40], helpCombined), fullPremium(plan, [40]));
    assert.equal(designFor(plan, designs, helpCombined.csr), designs[plan.design]);
  }

  const ranked = rankPlans({ plans: [...onPlans, ...kingOff], designs }, [], household);
  for (const row of ranked.rows.filter(r => r.plan.offExchange)) {
    assert.equal(row.savings.credit, 0);
    assert.equal(row.savings.state, 0);
    assert.equal(row.monthly, row.savings.full);
  }
});

test("priceFor falls back to county median for off-exchange carriers without county clinic-price tables", () => {
  const item = { price: { regence: { low: 100, mid: 200, high: 300 }, premera: { low: 120, mid: 250, high: 350 }, kaiser: { low: 80, mid: 180, high: 280 } } };
  assert.equal(priceFor(item, "asuris", "mid"), 200);
  assert.equal(priceFor(item, "providence", "low"), 100);
  assert.equal(priceFor(item, "regence", "mid"), 200);
});

test("compareCounty handles off-exchange plans without applying subsidies or CSR", () => {
  const spokaneOff = off["2027"].plans.find(p => p.carrier === "asuris" && p.metal === "Silver");
  const area = Object.values(spokaneOff.areas).find(a => a.counties.includes("Spokane"));
  const offPlan = { ...spokaneOff, premiums: area.premiums };
  const onSilver = { ...king["2027"].plans.find(p => p.metal === "Silver" && p.standard), id: "ON_SILVER" };
  const filings = { year: 2027, counties: { Spokane: [onSilver, offPlan] } };
  const benefits = {
    year: 2027,
    plans: {
      ON_SILVER: { design: onSilver.design, csr: "standard", status: "standard" },
      [offPlan.id]: { design: offPlan.design, status: "nonstandard" },
    },
    designs: { ...king["2027"].designs, ...off["2027"].designs },
  };
  const { rows } = compareCounty(filings, benefits, "Spokane", { ages: [40], income: 30000, size: 1 });
  const offRow = rows.find(r => r.plan.id === offPlan.id);
  assert.equal(offRow.monthly, offRow.full);
  assert.equal(offRow.silver, false);
  assert.equal(offRow.stateSavings, false);
});
