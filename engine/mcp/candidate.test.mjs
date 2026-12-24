import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";

import { createStore } from "../../mcp/data.mjs";
import { createTools } from "../../mcp/tools.mjs";
import { createCandidate } from "./candidate.mjs";

const store = createStore({
  offlineOnly: true, dataDir: "build/wa-site-r2/WA",
  fetchImpl: () => assert.fail("Unexpected fetch"),
});
const tools = createTools(store, { candidate: await createCandidate(store) });
const area = { state: "WA", county: "King", year: 2027 };
const household = { ...area, ages: [34, 36, 5], income: 85000, limit: 2,
  care: [{ id: "pcp", allowed: 150, qty: 4 }, { id: "specialist", allowed: 240, qty: 2, person: 1 }] };

test("candidate preserves all existing WA fields and matches two real totals", async () => {
  const ordinary = createTools(store);
  assert.deepEqual(ordinary.listSchemas(), tools.listSchemas());
  const { candidate_engine: candidate, ...result } = await tools.call("rank_plans", household);
  assert.deepEqual(result, await ordinary.call("rank_plans", household));
  assert.equal(candidate.engine_version, "0.2.0");
  assert.equal(candidate.schema_version, 1);
  const expected = [["18581WA0140003", 235204], ["61836WA0050036", 257908]];
  assert.deepEqual(candidate.result.map((q) => [q.id, q.annual_cost_cents]), expected);
  assert.deepEqual(result.top_plans.map((p) => [p.plan_id, Math.round(p.total_estimated_yearly_cost * 100)]), expected);
  const filtered = await tools.call("rank_wa_plans", { ...household, carrier: "chpw" });
  assert.deepEqual(filtered.candidate_engine.result[0], candidate.result[0]);
  assert.equal(candidate.result[0].revision, store.wa.siteVersion);
});

test("estimate preserves known zero and missing evidence, unsupported options have no total", async () => {
  const input = { ...area, plan_id: "18581WA0140003", age: 34, items: [{ id: "pcp", allowed: 0 }] };
  const quote = async (extra) => (await tools.call("estimate_care_cost", { ...input, ...extra })).candidate_engine;
  assert.equal((await quote({})).result.care_cents, 0);
  const urgent = { ...input, items: [{ id: "urgent" }] };
  const direct = await quote(urgent);
  assert.equal(direct.result.breakdown[0].provenance.source, "services.json");
  assert.ok(direct.result.breakdown[0].allowed_cents > 0);
  // Urgent care now has a direct published price. Remove only this fixture's
  // evidence to exercise the original missing-price assertion on the same plan.
  const withoutPrice = { ...store, wa: { ...store.wa, countyServices: async () => ({ services: [] }) } };
  const candidate = await createCandidate(withoutPrice);
  const missing = await candidate("estimate_care_cost", { slug: "king", fips: "53033" }, urgent);
  assert.equal(missing.result.annual_cost_cents, null);
  assert.equal(missing.result.issues[0].code, "missing_price");
  assert.equal((await quote({ setting: "hospital" })).error.code, "unsupported_options");
  const prior = (await quote({ deductible_met: 100 })).result;
  assert.equal(prior.worst_case_cents, (await quote({})).result.worst_case_cents - 10000);
  assert.equal((await quote({ paid_so_far: 20 })).error.code, "missing_balance");
  assert.equal((await quote({ items: [{ id: "pcp", allowed: 1.001 }] })).error.code, "invalid_input");
});

test("real DC catalog runs with explicit amounts and no network access", async () => {
  const offline = createStore({ offlineOnly: true });
  const counties = await offline.json("data/DC");
  const catalog = await offline.json("data/DC27/11001");
  const book = { state: "DC", base_year: 2026, counties, catalogs: { "DC27/11001": catalog } };
  offline.release = () => ({ catalog: async () => book });
  const local = createTools(offline, { candidate: await createCandidate(offline) });
  const input = { state: "DC", county: "11001", year: 2027 };
  const care = [{ id: "pcp", benefit_row: "pcp", allowed: 150 }];
  const help = await local.call("check_financial_help", { ...input, ages: [34], income: 20000 });
  assert(help.public_program_guidelines.some(row => row.includes("Within the income guideline")));
  const high = await local.call("check_financial_help", { ...input, ages: [34], income: 240000 });
  assert(high.public_program_guidelines.every(row => !row.includes("Within the income guideline")));
  const drug = await local.call("estimate_care_cost", { ...input, plan_id: catalog.plans[0].id,
    age: 34, items: [{id:"rx_generic", benefit_row:"rx_generic", allowed:30}], deductible_met:50 });
  assert.equal(drug.candidate_engine.error.code, "unsupported_options");
  const rank = await local.call("rank_plans", { ...input, ages: [34], care, limit: 30 });
  const [first] = rank.candidate_engine.result;
  assert.equal(first.annual_cost_cents, 599328);
  assert.ok(rank.candidate_engine.result.some((q) => q.annual_cost_cents === null));
  const estimate = await local.call("estimate_care_cost", { ...input, plan_id: first.id, age: 34, items: care });
  assert.deepEqual(estimate.candidate_engine.result, first);
});

test("opt-in stdio forces offline mode and refuses exposed HTTP", async () => {
  await assert.rejects(createCandidate(createStore()), /offline/);
  const request = { jsonrpc: "2.0", id: 1, method: "tools/call",
    params: { name: "rank_plans", arguments: household } };
  const stdio = spawnSync(process.execPath, ["mcp/server.mjs", "--stdio", "--candidate-engine",
    "--data-dir", "build/wa-site-r2/WA"], { input: JSON.stringify(request) + "\n", encoding: "utf8" });
  assert.equal(stdio.status, 0, stdio.stderr);
  assert.equal(stdio.stderr, "");
  const result = JSON.parse(JSON.parse(stdio.stdout).result.content[0].text);
  assert.equal(result.candidate_engine.result[0].annual_cost_cents, 235204);
  const http = spawnSync(process.execPath, ["mcp/server.mjs", "--candidate-engine", "--http", "--host", "0.0.0.0"],
    { timeout: 3000, encoding: "utf8" });
  assert.equal(http.status, 1);
  assert.match(http.stderr, /loopback/);
});
