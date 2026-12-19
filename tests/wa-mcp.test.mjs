import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import zlib from "node:zlib";

import { WA_DATA } from "./wa-data-root.mjs";
import { createWaDataStore } from "../mcp/wa-data.mjs";
import { createWaTools } from "../mcp/wa-tools.mjs";
import { handleHttpRequest, handleJsonRpcMessage } from "../mcp/protocol.mjs";
import { createNodeHttpServer } from "../mcp/wa-server.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

function makeStoreWithMockCodeRelease() {
  const mockIndex = {
    codes: { "73721": "mri-knee", "99214": "office-visit" },
    groups: {
      "mri-knee": { name: "Knee MRI", part: "part-0" },
      "office-visit": { name: "Office visit", part: "part-0" },
    },
    networks: {
      "premera-ind": { date: "2026-12-01", link: "https://example.com" },
    },
  };
  const mockCountyPlans = {
    providers: [
      ["Seattle Imaging Center", "Seattle"],
      ["Eastside Radiology", "Bellevue"],
    ],
    "2027": {
      plans: [{ id: "12435WA0010001", network: "premera-ind" }],
    },
  };
  const mockPart = {
    "73721": [
      [0, "premera-ind", "negotiated", "professional", "", [42500]],
      [1, "premera-ind", "negotiated", "professional", "", [61000]],
    ],
  };

  const mockFetch = async (url) => {
    const u = String(url);
    let payload = null;
    if (u.endsWith("/index.json.gz")) payload = mockIndex;
    else if (u.endsWith("/king/plans.json.gz")) payload = mockCountyPlans;
    else if (u.endsWith("/king/part-0.json.gz")) payload = mockPart;
    if (!payload) return new Response("not found", { status: 404 });
    return new Response(zlib.gzipSync(Buffer.from(JSON.stringify(payload))), { status: 200 });
  };

  return createWaDataStore({
    dataDir: WA_DATA,
    fetchImpl: mockFetch,
  });
}

test("list_wa_counties returns all 39 WA counties and resolves ZIP 98101 to King", async () => {
  const store = makeStoreWithMockCodeRelease();
  const toolset = createWaTools(store);

  const all = await toolset.call("list_wa_counties", {});
  assert.equal(all.state, "WA");
  assert.equal(all.count, 39);
  assert.ok(all.counties.some((c) => c.county === "King" && c.slug === "king"));

  const zip = await toolset.call("list_wa_counties", { zip: "98101" });
  assert.equal(zip.found, true);
  assert.equal(zip.primary_county, "King");
});

test("plan picking tools: check_financial_help, list_wa_plans, rank_wa_plans, get_plan_details", async () => {
  const store = makeStoreWithMockCodeRelease();
  const toolset = createWaTools(store);

  const help = await toolset.call("check_financial_help", {
    county: "King",
    ages: [35],
    income: 40000,
    year: 2027,
  });
  assert.equal(help.county, "King");
  assert.equal(help.year, 2027);
  assert.ok(help.fpl_percent > 200 && help.fpl_percent < 300);
  assert.ok(help.benchmark_silver_monthly_premium > 0);
  assert.ok(help.monthly_federal_tax_credit >= 0);

  const listed = await toolset.call("list_wa_plans", {
    county: "King",
    ages: [35],
    income: 40000,
    metal: "Silver",
    limit: 5,
  });
  assert.ok(listed.plans.length > 0);
  assert.ok(listed.plans.every((p) => p.metal === "Silver"));

  const ranked = await toolset.call("rank_wa_plans", {
    county: "King",
    ages: [35],
    income: 45000,
    care: [
      { id: "pcp", qty: 2 },
      { id: "therapy", qty: 10 },
      { id: "rx_generic", qty: 12 },
    ],
    limit: 5,
  });
  assert.equal(ranked.top_plans.length, 5);
  assert.ok(ranked.top_plans[0].total_estimated_yearly_cost <= ranked.top_plans[1].total_estimated_yearly_cost);
  assert.equal(ranked.top_plans[0].care_breakdown.length, 3);

  const details = await toolset.call("get_plan_details", {
    county: "King",
    plan_id: ranked.top_plans[0].plan_id,
    ages: [35],
  });
  assert.equal(details.plan_id, ranked.top_plans[0].plan_id);
  assert.ok(details.cost_sharing_rules.pcp);
  assert.ok(details.monthly_full_premium > 0);
});

test("drug coverage and Apple Health comparison tools work on WA data", async () => {
  const store = makeStoreWithMockCodeRelease();
  const toolset = createWaTools(store);

  const drug = await toolset.call("check_drug_coverage", {
    county: "King",
    drug: "metformin",
  });
  assert.equal(drug.found, true);
  assert.ok(drug.formulary_groups.length > 0);

  const ah = await toolset.call("compare_apple_health", {
    county: "King",
    service: "office",
    drug: "metformin",
  });
  assert.equal(ah.county, "King");
  assert.ok(ah.plans.length > 0);
  assert.ok(ah.prior_authorization.office);
  assert.ok(Array.isArray(ah.pdl_matches));
});

test("cost estimation tools: search, estimate_care_cost, lookup_billing_code, find_clinic_prices, compare_hospital_prices", async () => {
  const store = makeStoreWithMockCodeRelease();
  const toolset = createWaTools(store);

  const search = await toolset.call("search_care_and_drugs", {
    county: "King",
    query: "MRI",
  });
  assert.ok(search.services.length > 0);
  assert.ok(search.billing_codes.some((c) => c.code === "73721"));

  const listed = await toolset.call("list_wa_plans", { county: "King", limit: 1 });
  const planId = listed.plans[0].plan_id;

  const est = await toolset.call("estimate_care_cost", {
    county: "King",
    plan_id: planId,
    items: [{ id: "mri_knee", qty: 1 }],
    paid_so_far: 500,
    setting: "office",
  });
  assert.equal(est.items.length, 1);
  assert.ok(est.total_estimated_oop >= 0);

  const codeLookup = await toolset.call("lookup_billing_code", {
    county: "King",
    code: "73721",
    plan_id: "12435WA0010001",
    paid_so_far: 0,
  });
  assert.equal(codeLookup.found, true);
  assert.equal(codeLookup.networks[0].median, 517.5);
  assert.ok(codeLookup.plan_oop_estimate);
  assert.match(codeLookup.trademark_notice, /American Medical Association/);

  // CDT dental D-codes must be rejected
  await assert.rejects(
    () => toolset.call("lookup_billing_code", { county: "King", code: "D0120" }),
    /CDT dental codes/,
  );

  const clinics = await toolset.call("find_clinic_prices", {
    county: "King",
    service_id: "pcp",
    city: "Seattle",
    limit: 5,
  });
  assert.ok(clinics.clinics.length > 0);
  assert.ok(clinics.clinics[0].median_across_carriers <= clinics.clinics.at(-1).median_across_carriers);

  const hospitals = await toolset.call("compare_hospital_prices", {
    county: "King",
    limit: 5,
  });
  assert.ok(hospitals.hospitals_in_county.length > 0);
  assert.ok(hospitals.rows.length > 0);
});

test("MCP JSON-RPC 2.0 and RateCommons-style HTTP API (/mcp, /api/tools, /api/tool/:name)", async () => {
  const store = makeStoreWithMockCodeRelease();
  const toolset = createWaTools(store);

  // JSON-RPC initialize
  const initRes = await handleJsonRpcMessage(
    { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-03-26" } },
    toolset,
  );
  assert.equal(initRes.result.serverInfo.name, "benefitpredict-wa");

  // Notification returns null
  const notif = await handleJsonRpcMessage({ jsonrpc: "2.0", method: "notifications/initialized" }, toolset);
  assert.equal(notif, null);

  // tools/list returns all 12 tools
  const listRes = await handleJsonRpcMessage({ jsonrpc: "2.0", id: 2, method: "tools/list" }, toolset);
  assert.equal(listRes.result.tools.length, 12);

  // HTTP /api/tools
  const apiToolsRes = await handleHttpRequest(new Request("http://localhost/api/tools"), toolset, store);
  assert.equal(apiToolsRes.status, 200);
  const apiToolsJson = await apiToolsRes.json();
  assert.equal(apiToolsJson.ok, true);
  assert.equal(apiToolsJson.count, 12);

  // HTTP POST /api/tool/list_wa_counties
  const callRes = await handleHttpRequest(
    new Request("http://localhost/api/tool/list_wa_counties", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ zip: "98101" }),
    }),
    toolset,
    store,
  );
  assert.equal(callRes.status, 200);
  const callJson = await callRes.json();
  assert.equal(callJson.ok, true);
  assert.equal(callJson.result.primary_county, "King");

  // HTTP POST /mcp Streamable HTTP
  const mcpRes = await handleHttpRequest(
    new Request("http://localhost/mcp", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: 3,
        method: "tools/call",
        params: { name: "list_wa_counties", arguments: { zip: "98101" } },
      }),
    }),
    toolset,
    store,
  );
  assert.equal(mcpRes.status, 200);
  const mcpJson = await mcpRes.json();
  assert.equal(mcpJson.result.isError, false);
  assert.equal(mcpJson.result.structuredContent.primary_county, "King");
});

test("Node HTTP server and stdio subprocess work end-to-end", async () => {
  const store = makeStoreWithMockCodeRelease();
  const toolset = createWaTools(store);

  // Live local HTTP roundtrip
  const server = createNodeHttpServer(toolset, store);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  try {
    const res = await fetch(`http://127.0.0.1:${port}/health`);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.ok, true);
    assert.equal(body.state, "WA");
    assert.equal(body.tools, 12);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }

  // Live stdio roundtrip
  const child = spawn(
    process.execPath,
    [path.join(ROOT, "mcp/wa-server.mjs"), "--stdio", "--offline", "--data-dir", WA_DATA],
    { stdio: ["pipe", "pipe", "pipe"] },
  );
  const reply = await new Promise((resolve, reject) => {
    let out = "";
    child.stdout.on("data", (d) => {
      out += d.toString("utf8");
      if (out.includes("\n")) {
        child.kill();
        resolve(JSON.parse(out.trim().split("\n")[0]));
      }
    });
    child.on("error", reject);
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id: 99, method: "tools/list" }) + "\n");
  });
  assert.equal(reply.id, 99);
  assert.equal(reply.result.tools.length, 12);
});
