import assert from "node:assert/strict";
import { test } from "node:test";

import { readFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { createStore, marketYears, STATES } from "../mcp/data.mjs";
import { createTools } from "../mcp/tools.mjs";
import { handleHttpRequest, handleJsonRpcMessage } from "../mcp/protocol.mjs";
import stateList from "../site/us/data/states.json" with { type: "json" };
import worker from "../mcp/worker.mjs";

const unexpected = () => {
  throw Error("Unexpected fetch");
};
const offline = () =>
  createStore({ fetchImpl: unexpected, offlineOnly: true, dataDir: "build/wa-site-r2/WA" });
const callMessage = (name, args) => ({
  jsonrpc: "2.0",
  id: 1,
  method: "tools/call",
  params: { name, arguments: args },
});

test("One uniform catalog across stdio, HTTP and Worker, old WA names route to it", async () => {
  const store = offline();
  const tools = createTools(store);
  assert.equal(STATES.length, 51);
  const schemas = tools.listSchemas();
  assert.equal(schemas.length, 14);
  for (const { inputSchema: schema } of schemas) {
    assert(schema.required.includes("state"));
    assert.deepEqual(schema.properties.state.enum, STATES);
  }
  const req = new Request("http://127.0.0.1/api/tools");
  assert.deepEqual((await (await handleHttpRequest(req, tools, store)).json()).tools, schemas);
  assert.deepEqual((await (await worker.fetch(req)).json()).tools, schemas);
  const args = { state: "WA", zip: "98101" };
  assert.deepEqual(
    await tools.call("list_wa_counties", { zip: "98101" }),
    await tools.call("list_counties", args),
  );
  await assert.rejects(tools.call("list_wa_counties", { state: "TX" }), /alias/);
  const msgs = ["TX", "DC", "WA", "TX"].map((state) => callMessage("list_counties", { state }));
  const result = spawnSync(process.execPath, ["mcp/server.mjs", "--stdio", "--offline"], {
    input: msgs.map((m) => JSON.stringify(m)).join("\n") + "\n",
    encoding: "utf8",
  });
  assert.equal(result.status, 0, result.stderr);
  const replies = result.stdout
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line).result.structuredContent);
  assert.deepEqual(
    replies.map((x) => x.state),
    ["TX", "DC", "WA", "TX"],
  );
  assert.deepEqual(
    replies.map((x) => x.count),
    [254, 1, 39, 254],
  );
  const request = new Request("http://127.0.0.1/mcp", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(msgs[0]),
  });
  assert.deepEqual(
    (await (await handleHttpRequest(request, tools, store)).json()).result.structuredContent,
    replies[0],
  );
});

test("Reject unsafe requests and fail closed when offline evidence is missing", async () => {
  let requests = 0;
  const tools = createTools(
    createStore({
      offlineOnly: true,
      fetchImpl: () => {
        requests++;
        unexpected();
      },
    }),
  );
  for (const [name, input] of [
    ["list_counties", {}],
    ["list_counties", { state: "XX" }],
    ["list_counties", { state: "WA", zip: "98" }],
    ["list_plans", { state: "TX", county: "53033" }],
    ["list_plans", { state: "TX", county: "48201", year: 2026 }],
    ["lookup_billing_code", { state: "TX", county: "48201", code: "D0120" }],
    ["rank_plans", { state: "TX", county: "Harris", ages: [32], care: [{ id: "pcp", person: 1 }] }],
    ["list_counties", { state: "TX", url: "https://example.com" }],
  ]) {
    const msg = await handleJsonRpcMessage(callMessage(name, input), tools);
    assert(msg.result.isError, name);
    assert(!msg.result.structuredContent);
  }
  for (const [state, county] of [
    ["TX", "Harris"],
    ["WA", "King"],
  ]) {
    await assert.rejects(tools.call("list_plans", { state, county }), /Offline mode/);
  }
  assert.equal(requests, 0);
});

// Use the checked-in county catalogs and Medicaid guides in CI. Replace
// only transport and negotiated rows with controlled test evidence.
async function fixture(state, sample) {
  const s = offline();
  const county = await s.resolve(state, sample.county);
  const { fips } = county;
  const [year] = marketYears(state);
  const args = { state, county: fips, year };
  const code = "99213";
  const index = {
    codes: { [code]: "visit" },
    groups: { visit: { name: "Office visit", part: "part-a", codes: [code] } },
    networks: { sample: { date: "2026-12-01" } },
  };
  const prices = [[0, "sample", "fee schedule", "professional", "", [23100]]];
  if (state === "WA") {
    const plans = (await s.wa.countyPlans("king"))[year].plans;
    s.wa.codeIndex = async () => index;
    s.wa.loadCodeJson = async (path) =>
      path.endsWith("/plans")
        ? {
            [year]: { plans: plans.map((p) => ({ ...p, network: "sample" })) },
            providers: [["Practice", "City"]],
          }
        : { [code]: prices };
  } else {
    const counties = await s.json("data/" + state);
    const base_year = stateList[state][1];
    const [, area, hash] = counties[fips];
    const key = year === base_year ? state + "/" + hash : state + "27/" + fips;
    const catalog = await s.json("data/" + key);
    const region = catalog.areas || area;
    if (typeof region !== "string" || catalog.plans.some((p) => p.zips)) {
      args.zip = county.zips.find(
        (z) =>
          (typeof region === "string" || region[z] || region[z.slice(0, 3)]) &&
          catalog.plans.some((p) => !p.zips || p.zips.includes(z)),
      );
      assert(args.zip, state);
    }
    const records = catalog.plans.map((p) => ({
      year,
      county: fips,
      plan_id: p.id,
      catalog: key,
      network: "sample",
      evidence: "exact",
    }));
    const providers = [{ county: fips, provider_id: 0, city: "City", provider: "Practice" }];
    const unit = [
      "sample",
      fips,
      0,
      "fee schedule",
      "professional",
      "",
      [23100],
      "2026-12-01",
      "single network",
      ["e".repeat(64)],
    ];
    s.release = () => ({
      catalog: async () => ({ state, counties, base_year, catalogs: { [key]: catalog } }),
      index: async () => index,
      table: async (name) => (name === "plans" ? records : providers),
      rows: async () => [unit, ["unrelated", ...unit.slice(1)], [unit[0], "00000", ...unit.slice(2)]],
    });
  }
  const filings = [[1,"test.json.gz","hash","2026-10-01","Carrier"]];
  s.workplace = {
    catalog: async () => [[code],["OAP"],[filings]],
    prices: async () => ({
      providers:[["Group","City","12345"]], records:[[0,[0],1,12699]],
      links:[1n], terms:[[1,"negotiated","professional","office","","11"]], sources:filings
    }),
  };
  return { args, code, tools: createTools(s) };
}

for (const state of STATES)
  test("All 14 shared tools in " + state, async () => {
    const guide = await readFile("site/" + state.toLowerCase() + "/llms.txt", "utf8");
    const sample = JSON.parse(guide.match(/fictional shopper: (.*)/)[1]);
    assert.equal(sample.state, state);
    const { args, tools, code } = await fixture(state, sample);
    assert((await tools.call("list_plans", sample)).total_matching > 0);
    const seen = new Set();
    async function run(name, input) {
      seen.add(name);
      const result = await tools.call(name, input);
      assert.equal(result.state, state, name);
      if (name !== "list_counties" && !name.startsWith("workplace_")) assert.equal(result.fips, args.county, name);
      JSON.stringify(result);
      return result;
    }
    const { counties } = await run("list_counties", { state });
    assert(counties.some((c) => c.fips === args.county));
    const ages = [39];
    await run("check_financial_help", { ...args, ages, income: 42700 });
    const offers = await run("list_plans", { ...args, ages, limit: 3 });
    const plan_id = offers.plans[0].plan_id;
    const plan = { ...args, plan_id };
    assert.equal((await run("get_plan_details", plan)).plan_id, plan_id);
    const ranked = await run("rank_plans", { ...args, ages, limit: 3 });
    assert(Array.isArray(ranked.top_plans));
    const search = await run("search_care_and_drugs", { ...args, query: code });
    assert(search.billing_codes.some((c) => c.code === code));
    const quote = await run("estimate_care_cost", { ...plan, items: [{ id: "pcp", allowed: 231 }] });
    assert(quote.total_estimated_oop === null || quote.total_estimated_oop >= 0);
    await run("check_drug_coverage", { ...plan, drug: "metformin" });
    await run("compare_medicaid", { state, county: args.county, service: "imaging" });
    const rate = await run("lookup_billing_code", { ...plan, code });
    assert.equal(rate.total_provider_rows, 1);
    assert.equal(rate.lowest_priced_providers[0].median_price, 231);
    const missing = await run("lookup_billing_code", { ...plan, plan_id: "does-not-exist", code });
    assert.equal(missing.found, false);
    assert.equal(missing.plan_oop_estimate, null);
    const clinics = await run("find_clinic_prices", { ...plan, service_id: code });
    assert.equal(clinics.clinics[0].provider, "Practice");
    const hospital = await run("compare_hospital_prices", args);
    assert(Array.isArray(hospital.rows));
    const work = {state,payer:"cigna"};
    const {networks} = await run("workplace_networks", {...work,query:"oa"});
    assert.equal(networks[0].network,"OAP");
    const quotes = await run("workplace_prices", {...work,network:"OAP",code,provider:"Group"});
    assert.equal(quotes.prices[0].cents,12699);
    assert.equal(quotes.prices[0].filings[0].id,1);
    assert.equal((await run("workplace_prices", {...work,network:"OAP",code,file_id:2})).count,0);
    assert.equal(seen.size, tools.listSchemas().length);
  });

test("Offline release bytes must match the same pin as the site", async () => {
  const tools = createTools(createStore({ fetchImpl: async () => new Response("{}") }));
  await assert.rejects(
    tools.call("list_plans", { state: "TX", county: "Harris" }),
    /Unexpected marketplace release/,
  );
});
