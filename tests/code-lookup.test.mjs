import assert from "node:assert/strict";
import test from "node:test";
import { gzipSync } from "node:zlib";
import { createCodeReader, getProcedureInfo, guessBenefitRow, isQuantityUnitCode, parseCodeQuery, renderCodeClinics, renderCodeEob, searchIndex } from "../site/wa/king/code-lookup.js";
import { PROCEDURE_VOCAB } from "../site/wa/king/procedure-vocab.js";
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

test("searchIndex progressive ranking passes positive and negative checks across full vocabulary", () => {
  // Build a representative full index containing every concept in PROCEDURE_VOCAB plus generic codes.
  const codes = { "22612": "g_spine", "87999": "g_micro" };
  const groups = {
    g_spine: { name: "Spine care · A", codes: ["22612"], part: "p_spine" },
    g_micro: { name: "Microbiology tests · E", codes: ["87880", "87651", "87070", "87999"], part: "p_micro" },
    g_misc: { name: "General care · A", codes: [], part: "p_misc" },
  };
  for (const item of PROCEDURE_VOCAB) {
    for (const c of item.codes) {
      if (["87880", "87651", "87070"].includes(c)) {
        codes[c] = "g_micro";
      } else {
        codes[c] = "g_misc";
        groups.g_misc.codes.push(c);
      }
    }
  }
  const index = { codes, groups };

  assert.equal(searchIndex(index, "99214")[0].code, "99214");
  assert.equal(searchIndex(index, "spine care")[0].code, "22612");
  assert.ok(!searchIndex(index, "spine", { excludeCodes: new Set(["22612"]) }).some(h => h.code === "22612"));

  const codesFor = (q, opts) => searchIndex(index, q, opts).map(h => h.code);

  // Strep: finds rapid strep, molecular strep, throat culture; NEVER returns CPAP straps.
  const strepHits = searchIndex(index, "strep");
  const strepCodes = strepHits.map(h => h.code);
  assert.ok(strepCodes.includes("87880"));
  assert.ok(strepCodes.includes("87651"));
  assert.ok(strepCodes.includes("87070"));
  assert.ok(!strepCodes.includes("A7035"), "strep must not fuzzy-match CPAP headgear strap");
  assert.ok(!strepCodes.includes("A7036"), "strep must not fuzzy-match CPAP chinstrap");
  assert.equal(searchIndex(index, "rapid strep")[0].code, "87880");
  assert.equal(searchIndex(index, "87880")[0].name, "Rapid strep A test");
  assert.ok(codesFor("throat swab").includes("87880"));
  // Related results are flagged separately from direct matches.
  assert.equal(strepHits.find(h => h.code === "87880")?.related, false);
  assert.equal(strepHits.find(h => h.code === "87070")?.related, true);

  // Flu: finds flu swab & flu shot; NEVER returns IV fluid hydration or pregnancy ultrasound.
  const fluCodes = codesFor("flu");
  assert.ok(fluCodes.includes("87804"));
  assert.ok(fluCodes.includes("90686"));
  assert.ok(!fluCodes.includes("96360"), "flu must not prefix-match IV fluid hydration");
  assert.ok(!fluCodes.includes("76816"), "flu must not match pregnancy ultrasound");

  // Wart: distinguishes benign wart freezing (17110) from premalignant lesion freezing (17000).
  const wartCodes = codesFor("wart");
  assert.ok(wartCodes.includes("17110"));
  assert.ok(!wartCodes.includes("17000"), "wart must not return premalignant spot freeze 17000");

  // Typo fallback still works when direct matches are absent.
  assert.ok(codesFor("colonsocopy").includes("45378"));
  assert.ok(codesFor("mamogram").includes("77067"));

  // Natural-language lab & imaging contrast queries + primary service priority.
  assert.ok(codesFor("vitamin d test").includes("82306"), "vitamin d test should match 82306");
  assert.ok(codesFor("knee mri without contrast").includes("73721"), "knee mri without contrast should match 73721");
  assert.ok(codesFor("mri knee no contrast").includes("73721"), "mri knee no contrast should match 73721");
  assert.ok(codesFor("brain mri with contrast").includes("70553"), "brain mri with contrast should preserve contrast distinction");
  assert.equal(codesFor("cpap")[0], "E0601", "cpap should prioritize CPAP machine ahead of accessories");

  // Negative contrast compatibility assertions: "with contrast" must NEVER return "without contrast" codes.
  assert.ok(!codesFor("knee mri with contrast").includes("73721"), "knee mri with contrast must not return without-contrast 73721");
  assert.ok(!codesFor("chest ct with contrast").includes("71250"), "chest ct with contrast must not return without-contrast 71250");
  assert.ok(codesFor("chest ct with contrast").includes("71260"), "chest ct with contrast should return 71260");
  assert.ok(!codesFor("brain mri with contrast").includes("70551"), "brain mri with contrast must not return without-contrast 70551");
  assert.ok(!codesFor("brain mri without contrast").includes("70553"), "brain mri without contrast must not return with-and-without 70553");
  assert.ok(codesFor("brain mri without contrast").includes("70551"), "brain mri without contrast should return 70551");
  assert.ok(codesFor("brain mri with and without contrast").includes("70553"), "combined contrast should match 70553");
  assert.ok(codesFor("Brain MRI (with & without contrast)").includes("70553"), "display name with & should match 70553");

  // Every active vocabulary concept must rank #1 when searching its own display name.
  for (const item of PROCEDURE_VOCAB) {
    const hits = searchIndex(index, item.name);
    assert.ok(
      hits.length > 0 && item.codes.includes(hits[0].code),
      `Concept ${item.id} (${item.name}) did not rank #1 when searching its own display name (got ${hits[0]?.code}: ${hits[0]?.name})`,
    );
  }

  // Quantity/unit-billed codes are flagged so annual comparisons don't simulate 60 separate visits.
  assert.equal(isQuantityUnitCode(getProcedureInfo("J0897")), true);
  assert.equal(isQuantityUnitCode(getProcedureInfo("97110")), true);
  assert.equal(isQuantityUnitCode(getProcedureInfo("E0601")), false); // monthly rental is 1/month
  assert.equal(isQuantityUnitCode(getProcedureInfo("87880")), false);

  // Static vocabulary remains searchable even when the R2 pricing index is unavailable or omits a code.
  assert.equal(searchIndex(null, "strep").length, 0);
  const offlineStrep = searchIndex(null, "strep", { allowWithoutIndex: true }).map(h => h.code);
  assert.ok(offlineStrep.includes("87880"));
  assert.ok(offlineStrep.includes("87651"));
  assert.equal(searchIndex(null, "45378", { allowWithoutIndex: true })[0].code, "45378");

  // Loaded index lacking a known code (e.g. 99406) still returns it marked not-published.
  const partialIdx = {
    codes: { "17000": "g_legacy_wart", "17110": "g_skin" },
    groups: {
      g_legacy_wart: { name: "Wart or skin spot freeze", codes: ["17000"], part: "p1" },
      g_skin: { name: "Skin procedure · A", codes: ["17110"], part: "p1" },
    },
  };
  const quitHits = searchIndex(partialIdx, "quit-smoking counseling", { allowWithoutIndex: true });
  assert.equal(quitHits[0]?.code, "99406");
  assert.equal(quitHits[0]?.priceStatus, "not-published");

  // Legacy pricing-group wording ("Wart or skin spot freeze" on 17000) must NOT override authoritative vocab.
  const wartWithLegacy = searchIndex(partialIdx, "wart", { allowWithoutIndex: true }).map(h => h.code);
  assert.ok(wartWithLegacy.includes("17110"));
  assert.ok(!wartWithLegacy.includes("17000"), "legacy pricing-group wording on 17000 must not match wart");
  assert.equal(searchIndex(partialIdx, "17000", { allowWithoutIndex: true })[0]?.code, "17000");

  // includeGeneric: false suppresses noisy generic bucket hits while keeping authored vocab hits.
  assert.equal(searchIndex(index, "microbiology", { includeGeneric: false }).length, 0);
  assert.ok(searchIndex(index, "microbiology", { includeGeneric: true }).length > 0);

  // Everyday consumer search regression checks (top 3 across full 284-concept vocabulary).
  const expectedTop3 = [
    ["blood sugar", "83036"],
    ["cholesterol", "80061"],
    ["thyroid", "84443"],
    ["iron levels", "82728"],
    ["pregnancy test", "81025"],
    ["uti", "81001"],
    ["broken wrist", "73110"],
    ["knee mri", "73721"],
    ["heart ultrasound", "93306"],
    ["sleep study", "95810"],
    ["allergy shots", "95115"],
    ["physical therapy", "97161"],
    ["skin biopsy", "11102"],
    ["knee replacement", "MS-DRG-470"],
  ];
  for (const [query, expectedCode] of expectedTop3) {
    const top3 = codesFor(query).slice(0, 3);
    assert.ok(top3.includes(expectedCode), `expected "${query}" top 3 to include ${expectedCode}, got ${top3.join(", ")}`);
  }

  // Billing-unit caution is surfaced in renderCodeEob for unit-billed drugs like J0897.
  const eob = renderCodeEob({
    code: "J0897",
    state: {
      loading: false,
      error: "",
      pid: null,
      benefitRow: "specialist",
      result: {
        found: true,
        service: "Denosumab (Prolia) bone-strength drug (per 1 mg)",
        group: "Medication administered by a provider",
        network: "regence",
        meta: { date: "2026-12-01" },
        rows: [{ pid: 1, name: "Clinic", city: "Seattle", prices: [33.56], minPrice: 33.56, maxPrice: 33.56 }],
        typical: 33.56,
        low: 33.56,
        high: 33.56,
      },
    },
    localLabel: "King County",
    planName: "Test Plan",
    year: 2027,
    design: { deductible: 1000, oop_max: 5000, rules: { specialist: { copay: 40, ded: false } } },
    progress: { paid: 0, met: 0 },
    rowNames: { specialist: "specialist visit" },
    E,
    explain: () => "Flat copay.",
    claimTable: () => "<table></table>",
    usd: n => "$" + n.toFixed(2),
    usd0: n => "$" + Math.round(n),
  });
  assert.match(eob, /per 1 mg/);
  assert.match(eob, /60 mg/);
});
