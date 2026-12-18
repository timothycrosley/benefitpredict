import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { cashComparison, collectLocalCash } from "../site/wa/king/hospital-prices.js";
import { cashPart, createCodeReader } from "../site/wa/king/code-lookup.js";

const sampleHospitalRates = {
  hospitals: {
    overlake: {
      hospital: "Overlake Medical Center & Clinics",
      updated: "2026-12-11",
      index: "https://www.overlakehospital.org/cms-hpt.txt",
      rows: {
        "73721": [{ kind: "cash", setting: "both", cents: [142300] }],
      },
    },
  },
};

const sampleExtraCash = {
  hospitals: {
    king: [
      { id: "valleymed", name: "UW Medicine Valley Medical Center", updated: "2026-10-01", source: "https://www.valleymed.org/mrf.csv", cash: { "73721": 95000 } },
    ],
  },
};

test("cash-prices.json uses exact package pricing for Cost Plus Drugs non-pill items", () => {
  const data = JSON.parse(fs.readFileSync(waDataPath("data/cash-prices.json"), "utf8"));
  assert.equal(data.drugs.rx_tretinoin.cash, 27.07);
  assert.match(data.drugs.rx_tretinoin.url, /45g/);
  assert.equal(data.drugs.rx_estradiol_patch.cash, 39.72);
  assert.equal(data.drugs.rx_ticagrelor.cash, 14.9);
  assert.equal(data.drugs.rx_alendronate.cash, 10.46);
  assert.equal(data.drugs.rx_azithromycin.cash, 10.73);
  assert.equal(data.drugs.rx_warfarin.cash, 11.08);
});

test("collectLocalCash merges hospitalRates, extraCash, and r2Cash sorted lowest-first", () => {
  const r2Cash = { counties: { king: [{ id: "vm", name: "Virginia Mason Medical Center", cents: [120000, 150000] }] } };
  const list = collectLocalCash(sampleHospitalRates, sampleExtraCash, "king", "73721", r2Cash);
  assert.equal(list.length, 3);
  assert.equal(list[0].name, "UW Medicine Valley Medical Center");
  assert.equal(list[0].min, 95000);
  assert.equal(list[1].name, "Virginia Mason Medical Center");
  assert.equal(list[1].min, 120000);
  assert.equal(list[1].max, 150000);
  assert.equal(list[2].name, "Overlake Medical Center & Clinics");
});

test("cashComparison never claims facility-only cash saves money over a multi-part visit", () => {
  const html = cashComparison({
    hospitalRates: sampleHospitalRates,
    extraCash: sampleExtraCash,
    countySlug: "king",
    code: "73721",
    owe: 1350,
    multiPart: true,
  });
  assert.match(html, /Hospital facility cash prices \(code 73721\)/);
  assert.match(html, /not comparable to the combined estimate above/i);
  assert.doesNotMatch(html, /less than your estimated insurance share/i);
  assert.match(html, /deductible or out-of-pocket limit/i);
  assert.match(html, /2 hospitals/);
});

test("cashComparison notes when estimated plan share is lower than hospital facility cash", () => {
  const html = cashComparison({
    hospitalRates: sampleHospitalRates,
    extraCash: sampleExtraCash,
    countySlug: "king",
    code: "73721",
    owe: 250,
  });
  assert.match(html, /Your estimated plan share \(\$250\.00\) is lower than the lowest published hospital facility cash price \(\$950\.00/);
});

test("collectLocalCash merges duplicate hospital names without discarding higher max prices", () => {
  const r2Cash = { counties: { king: [{ id: "overlake", name: "Overlake Medical Center & Clinics", cents: [110000, 195000] }] } };
  const list = collectLocalCash(sampleHospitalRates, sampleExtraCash, "king", "73721", r2Cash);
  const overlake = list.find(e => e.name === "Overlake Medical Center & Clinics");
  assert.equal(overlake.min, 110000);
  assert.equal(overlake.max, 195000);
  assert.equal(overlake.updated, "2026-12-11");
});

test("cash-prices.json preserves [min, max] ranges for hospitals with multiple cash prices (e.g. King 12001)", () => {
  const data = JSON.parse(fs.readFileSync(waDataPath("data/cash-prices.json"), "utf8"));
  const kingHospitals = data.hospitals.king || [];
  const allVals = kingHospitals.flatMap(h => {
    const v = h.cash?.["12001"];
    return v == null ? [] : Array.isArray(v) ? v : [v];
  });
  assert.ok(Math.max(...allVals) >= 90730, `expected King 12001 max >= 90730, got ${Math.max(...allVals)}`);
});

test("cashComparison computes the true maximum across all hospitals, not just the last sorted entry", () => {
  const rates = {
    hospitals: {
      swedish: {
        hospital: "Swedish Health Services",
        updated: "2026-12-11",
        index: "https://www.providence.org/cms-hpt.txt",
        rows: { "77067": [{ kind: "cash", setting: "both", cents: [17424, 53376] }] },
      },
      overlake: {
        hospital: "Overlake Medical Center",
        updated: "2026-12-11",
        index: "https://www.overlakehospital.org/cms-hpt.txt",
        rows: { "77067": [{ kind: "cash", setting: "both", cents: [31329] }] },
      },
    },
  };
  const html = cashComparison({ hospitalRates: rates, extraCash: null, countySlug: "king", code: "77067", owe: 0 });
  assert.match(html, /\$174\.24–\$533\.76 across 2 hospitals/);
});

test("cashComparison returns empty string when no local cash price exists", () => {
  const html = cashComparison({
    hospitalRates: { hospitals: {} },
    extraCash: sampleExtraCash,
    countySlug: "spokane",
    code: "73721",
    owe: 500,
  });
  assert.equal(html, "");
});

test("createCodeReader.lookupCash fetches a 16-way privacy shard without transmitting the billing code in the URL", async () => {
  const seenUrls = [];
  const shard = { "69210": { king: [{ id: "vm", name: "Virginia Mason", cents: [9167] }] } };
  const okReader = createCodeReader({
    fetchImpl: async (url) => {
      seenUrls.push(url);
      return new Response(JSON.stringify(shard), { status: 200 });
    },
  });
  const res = await okReader.lookupCash("69210");
  assert.deepEqual(res, { code: "69210", counties: shard["69210"] });
  assert.equal(seenUrls.length, 1);
  assert.ok(seenUrls[0].includes(`/cash/${cashPart("69210")}.json.gz`), seenUrls[0]);
  assert.ok(!seenUrls[0].includes("69210"), "URL must never contain the billing code");

  const missingReader = createCodeReader({
    fetchImpl: async () => new Response("not found", { status: 404 }),
  });
  assert.equal(await missingReader.lookupCash("69210"), null);
});
