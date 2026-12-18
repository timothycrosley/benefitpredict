import assert from "node:assert/strict";
import test from "node:test";
import { gzipSync } from "node:zlib";
import { createCodeReader, guessBenefitRow, parseCodeQuery, renderCodeClinics, renderCodeEob, searchIndex } from "../site/wa/king/code-lookup.js";
import * as E from "../site/wa/king/engine.js";

test("parseCodeQuery recognizes CPT, HCPCS and MS-DRG codes and excludes CDT", () => {
  assert.equal(parseCodeQuery("99214"), "99214");
  assert.equal(parseCodeQuery(" j1745 "), "J1745");
  assert.equal(parseCodeQuery("0001u"), "0001U");
  assert.equal(parseCodeQuery("470"), "MS-DRG-470");
  assert.equal(parseCodeQuery("ms-drg-470"), "MS-DRG-470");
  assert.equal(parseCodeQuery("D0120"), ""); // CDT excluded
  assert.equal(parseCodeQuery("knee mri"), "");
});

test("guessBenefitRow maps code ranges to sensible benefit categories", () => {
  assert.equal(guessBenefitRow("99214"), "pcp");
  assert.equal(guessBenefitRow("99284"), "er");
  assert.equal(guessBenefitRow("70551"), "imaging");
  assert.equal(guessBenefitRow("71046"), "xray");
  assert.equal(guessBenefitRow("80053"), "lab");
  assert.equal(guessBenefitRow("69210"), "surgery");
  assert.equal(guessBenefitRow("90837"), "mental");
  assert.equal(guessBenefitRow("97110"), "pt");
  assert.equal(guessBenefitRow("E0601"), "dme");
  assert.equal(guessBenefitRow("MS-DRG-470"), "inpatient");
});

test("createCodeReader decodes gzipped R2 files and looks up plan and county prices", async () => {
  const payloads = {
    "index.json.gz": {
      codes: { "99214": "office" },
      groups: { office: { name: "Office visits", codes: ["99214"], part: "p1" } },
      networks: { regence: { date: "2026-12-01", link: "verified" } },
    },
    "king/plans.json.gz": {
      2027: { plans: [{ id: "PLAN1", carrier: "regence", name: "Cascade Gold", metal: "Gold", network: "regence" }] },
      providers: [["Seattle Clinic", "Seattle", 3], ["Bellevue Care", "Bellevue", 1]],
      referrals: { 1: ["regence"] },
    },
    "king/p1.json.gz": {
      "99214": [
        [0, "regence", "negotiated", "professional", "", [18500, 26000]],
        [1, "regence", "negotiated", "professional", "", [14000]],
        [0, "other", "negotiated", "professional", "", [99900]],
      ],
    },
  };
  const fetchImpl = async (url) => {
    const key = Object.keys(payloads).find(k => url.endsWith(k));
    if (!key) return new Response("not found", { status: 404 });
    return new Response(gzipSync(Buffer.from(JSON.stringify(payloads[key]))), { status: 200 });
  };
  const reader = createCodeReader({ fetchImpl, local: false });

  const planRes = await reader.lookup("King", "PLAN1", 2027, "99214");
  assert.equal(planRes.found, true);
  assert.equal(planRes.rows.length, 2);
  assert.equal(planRes.rows[0].name, "Bellevue Care");
  assert.equal(planRes.rows[0].minPrice, 140);
  assert.equal(planRes.rows[0].referral, true);
  assert.equal(planRes.rows[1].spread, true);
  assert.equal(planRes.low, 140);
  assert.equal(planRes.high, 185);

  const countyRes = await reader.lookupCounty("King", "99214");
  assert.equal(countyRes.found, true);
  assert.equal(countyRes.count, 3);
  assert.equal(countyRes.typical, 185);

  const missing = await reader.lookup("King", "PLAN1", 2027, "99999");
  assert.equal(missing.found, false);
  assert.equal(missing.reason, "unknown-code");

  const design = {
    deductible: 1000, oop_max: 5000,
    rules: { pcp: { copay: 15, ded: false }, specialist: { copay: 40, ded: false } },
  };
  const usd = n => "$" + n.toFixed(2);
  const usd0 = n => "$" + Math.round(n);
  const eob = renderCodeEob({
    code: "99214",
    state: { loading: false, error: "", result: planRes, pid: 1, benefitRow: "pcp" },
    localLabel: "King County", planName: "Regence Cascade Gold", year: 2027,
    design, progress: { paid: 0, met: 0 }, rowNames: { pcp: "primary care visit", specialist: "specialist visit" },
    E, explain: () => "Flat copay.", claimTable: () => "<table></table>", usd, usd0,
  });
  assert.match(eob, /Billing code 99214/);
  assert.match(eob, /Bellevue Care/);
  assert.match(eob, /\$15\.00/);
  assert.match(eob, /CPT is a registered trademark/);

  const list = renderCodeClinics({
    code: "99214", state: { loading: false, error: "", result: planRes, pid: 1, query: "", more: 0 },
    localLabel: "King County", usd,
  });
  assert.match(list, /Bellevue Care/);
  assert.match(list, /Seattle Clinic/);
  assert.match(list, /30%\+ spread/);
});

test("searchIndex matches by billing code and by safe generic description", () => {
  const index = {
    codes: { "99214": "g1", "22612": "g2", "70551": "g3" },
    groups: {
      g1: { name: "Extended return office visit", codes: ["99214"], part: "p1" },
      g2: { name: "Spine care · A", codes: ["22612"], part: "p2" },
      g3: { name: "Head and neck imaging · A", codes: ["70551"], part: "p3" },
    },
  };
  assert.equal(searchIndex(index, "99214")[0].code, "99214");
  assert.equal(searchIndex(index, "spine care")[0].code, "22612");
  assert.equal(searchIndex(index, "extended return")[0].name, "Extended return office visit");
  assert.equal(searchIndex(index, "spine", { excludeCodes: new Set(["22612"]) }).length, 0);
});
