import test from "node:test";
import assert from "node:assert/strict";
import * as E from "../site/wa/king/engine.js";
import {
  clearRateCache,
  estimateWorkplaceCost,
  fetchWorkplaceRate,
  findWorkplacePlans,
  renderWorkplaceEob,
  workplaceDesign,
} from "../site/wa/king/ratecommons.js";

test("findWorkplacePlans normalizes and deduplicates RateCommons rows", async () => {
  const mockFetch = async () => ({
    ok: true,
    json: async () => ({
      ok: true,
      rows: [
        {
          payer: "aetna",
          product: "Aetna Choice POS II",
          label: "Aetna Choice POS II (network 3119)",
          n_plans: 3032,
          matching_plans: ["THE BOEING COMPANY C/O AETNA Open Access"],
        },
        {
          payer: "aetna",
          product: "Aetna Choice POS II",
          label: "Aetna Choice POS II (network 3119)",
          n_plans: 3032,
          matching_plans: ["DUPLICATE"],
        },
      ],
    }),
  });
  const res = await findWorkplacePlans("Boeing", { fetchImpl: mockFetch });
  assert.equal(res.ok, true);
  assert.equal(res.plans.length, 1);
  assert.equal(res.plans[0].payerName, "Aetna");
  assert.equal(res.plans[0].networkQuery, "Aetna Choice POS II");
});

test("fetchWorkplaceRate caches results and falls back to payer-wide WA distribution", async () => {
  clearRateCache();
  let calls = 0;
  const mockFetch = async (_url, init) => {
    calls += 1;
    const body = JSON.parse(init.body);
    if (body.network) return { ok: true, json: async () => ({ ok: true, rows: [] }) };
    return {
      ok: true,
      json: async () => ({
        ok: true,
        rows: [{ payer: "aetna", code: "73721", median: 320, p25: 250, p75: 480, provider_groups: 412, medicare: 227 }],
      }),
    };
  };
  const first = await fetchWorkplaceRate("73721", { payer: "aetna", network: "Rare Net", fetchImpl: mockFetch });
  assert.equal(first.ok, true);
  assert.equal(first.rate.median, 320);
  assert.equal(first.rate.fallback, true);
  assert.equal(calls, 2);

  const cached = await fetchWorkplaceRate("73721", { payer: "aetna", network: "Rare Net", fetchImpl: mockFetch });
  assert.equal(cached.rate.median, 320);
  assert.equal(calls, 2);
});

test("workplaceDesign and estimateWorkplaceCost compute deductible and coinsurance accurately", () => {
  assert.equal(workplaceDesign({}), null);
  assert.equal(workplaceDesign({ deductible: 200 }), null);
  assert.equal(workplaceDesign({ coinsurance: 20 }), null);
  assert.equal(workplaceDesign({ oopMax: 2000 }), null);
  assert.equal(workplaceDesign({ copay: 30 }).oop_max, Infinity);
  assert.equal(estimateWorkplaceCost(100, {copay:20}, {}, E).claim.owe,20);
  assert.equal(estimateWorkplaceCost(100, {deductible:0,coinsurance:25}, {}, E).claim.owe,25);
  const est = estimateWorkplaceCost(
    500,
    { deductible: 1000, coinsurance: 20, oopMax: 5000 },
    { paid: 800, met: 800 },
    E,
  );
  // $200 left on deductible + 20% of remaining $300 = $260
  assert.equal(est.claim.deductible, 200);
  assert.equal(est.claim.coinsurance, 60);
  assert.equal(est.claim.owe, 260);
  assert.equal(est.claim.planPays, 240);
});

test("renderWorkplaceEob renders both raw negotiated rate and benefit-adjusted estimate", () => {
  const usd = (n) => `$${n.toFixed(2)}`;
  const usd0 = (n) => `$${Math.round(n)}`;
  const plan = { payer: "aetna", payerName: "Aetna", product: "Aetna Choice POS II", label: "Aetna Choice POS II", matchingPlans: ["Boeing"] };
  const rateState = { loading: false, error: "", rate: { median: 400, p25: 300, p75: 550, providerGroups: 250, medicare: 220 } };
  const rawHtml = renderWorkplaceEob({ plan, item: { name: "Knee MRI" }, code: "73721", rateState, benefits: {}, progress: {}, E, usd, usd0 });
  assert.match(rawHtml, /Typical WA negotiated rate/);
  assert.match(rawHtml, /\$400\.00/);

  const withBenefits = renderWorkplaceEob({
    plan,
    item: { name: "Knee MRI" },
    code: "73721",
    rateState,
    benefits: { deductible: 0, coinsurance: 20, oopMax: 4000 },
    progress: { paid: 0 },
    E,
    usd,
    usd0,
  });
  assert.match(withBenefits, /You could owe/);
  assert.match(withBenefits, /\$80\.00/);
});
test("static workplace blocks combine overlapping offices only within a price and selected disclosures", async () => {
  const { decode } = await import("../site/us/workplace/blocks.js");
  const slice = [
    [[0, 2], [2, 1]],
    ["0.1", "6208.4", "0.8"],
    [0,0,7,100, 1,1,7,100, 1,2,7,100, 0,1,8,100, 0,1,7,200],
  ];
  const result = decode(slice, [[1], [6211], [5]]);
  assert.deepEqual(result.sources, [[1], [6211]]);
  const high = 1n << 6210n;
  assert.deepEqual(result.records.map(([pid,[n],fmt,cents])=>[pid,result.links[n],fmt,cents]), [
    [0,1n,7,100], [0,high,8,100], [2,1n|high,7,100], [2,high,8,100],
    [3,high,7,100], [0,high,7,200], [2,high,7,200],
  ]);
  assert.deepEqual(decode(slice, [[5]]).records, []);
});

test("group labels lead with the matching name and count distinct alternatives", async () => {
  const {providerLabel} = await import("../site/us/workplace/providers.js");
  const raw = "Clinics West; Clinics East ;clinics west;";
  assert.equal(providerLabel(raw).title, "Clinics West + 1 other · Billing group");
  const result = providerLabel(raw, "east");
  assert.equal(result.title, "Clinics East + 1 other · Billing group");
  assert.deepEqual(result.names, ["Clinics West", "Clinics East"]);
  assert.equal(providerLabel("Clinics East;Clinics East").title, "Clinics East");
});
