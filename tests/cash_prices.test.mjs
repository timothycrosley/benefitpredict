import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { cashComparison, collectLocalCash } from "../site/wa/king/hospital-prices.js";
import { cashPart, createCodeReader } from "../site/wa/king/code-lookup.js";
import { cashExample, uninsuredFallback, uninsuredSummary } from "../site/wa/king/cash-alternatives.js";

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

test("cashExample preserves published hospital cash for vaccines and uses partial CDC dose fallback only when absent", () => {
  const cash = {
    hospitals: {
      king: [
        {
          id: "valleymed",
          name: "UW Medicine Valley Medical Center",
          updated: "2026-12-11",
          source: "https://www.valleymed.org/mrf.csv",
          cash: { "90686": 1540 },
        },
      ],
    },
    vaccines: {
      flu_shot: {
        code: "90686",
        low: 20.49,
        high: 21.08,
        source: "CDC Adult Vaccine Price List (private-sector dose cost; pharmacy/clinic administration fee may be extra)",
        url: "https://www.cdc.gov/vaccines-for-children/php/awardees-grantees-clients/vaccine-price-list.html",
      },
      covid_shot: {
        code: "91320",
        low: 141.8,
        high: 202.11,
        source: "CDC Adult Vaccine Price List (private-sector dose cost; pharmacy/clinic administration fee may be extra)",
        url: "https://www.cdc.gov/vaccines-for-children/php/awardees-grantees-clients/vaccine-price-list.html",
      },
    },
  };
  // Published hospital cash price must NOT be displaced by CDC dose estimate.
  const flu = cashExample({ id: "flu_shot", group: "doctor", codes: ["90686"] }, "king", null, cash);
  assert.equal(flu.label, "UW Medicine Valley Medical Center");
  assert.equal(flu.low, 15.4);
  assert.equal(flu.component, true);
  assert.equal(flu.doseOnly, undefined);

  // When no hospital cash price exists for 91320, CDC dose-only benchmark applies and is marked partial/doseOnly.
  const covid = cashExample({ id: "covid_shot", group: "doctor", codes: ["91320"] }, "adams", null, cash);
  assert.equal(covid.label, "CDC Vaccine Price List");
  assert.equal(covid.low, 141.8);
  assert.equal(covid.high, 202.11);
  assert.equal(covid.component, true);
  assert.equal(covid.doseOnly, true);
  assert.equal(covid.estimated, true);
});

test("uninsuredFallback distinguishes observed local 90th-pct insurer benchmarks from modeled statewide estimates", () => {
  const observedSvc = {
    id: "therapy",
    group: "mental",
    codes: ["90834"],
    price: {
      premera: { low: 110, mid: 145, high: 195, n: 12 },
      regence: { low: 120, mid: 160, high: 240.5, n: 8 },
      molina: { low: 300, mid: 300, high: 300, n: 0, est: true, statewide: true },
    },
  };
  assert.equal(cashExample(observedSvc, "king", null, { hospitals: {} }), null);
  const localFb = uninsuredFallback(observedSvc);
  assert.equal(localFb.low, 240.5);
  assert.equal(localFb.high, 240.5);
  assert.equal(localFb.fallback, true);
  assert.equal(localFb.modeled, false);
  assert.equal(localFb.label, "Local insurer benchmark (90th pct)");

  // Exclusively modeled/statewide entries (n: 0, est: true, statewide: true) must be clearly flagged as modeled.
  const modeledSvc = {
    id: "sti",
    group: "lab",
    codes: ["87491"],
    price: {
      premera: { low: 63.16, mid: 63.16, high: 63.16, n: 0, est: true, statewide: true },
      regence: { low: 55.0, mid: 55.0, high: 55.0, n: 0, est: true, statewide: true },
    },
  };
  const modeledFb = uninsuredFallback(modeledSvc);
  assert.equal(modeledFb.low, 63.16);
  assert.equal(modeledFb.fallback, true);
  assert.equal(modeledFb.modeled, true);
  assert.equal(modeledFb.label, "Modeled WA insurer estimate");

  // Drugs already have Cost Plus / NADAC fallback in cashExample; uninsuredFallback must return null for rx.
  assert.equal(uninsuredFallback({ id: "rx_test", group: "rx", price: 25 }), null);
  assert.equal(uninsuredFallback({ id: "none", group: "doctor" }), null);
});

test("uninsuredSummary discloses insurer benchmarks and modeled WA rates accurately in annual totals", () => {
  const modeledOnly = uninsuredSummary({
    hasFallback: true,
    hasModeled: true,
    lines: [{ item: { name: "STI screening" }, qty: 1, owe: 63.16, fallback: true, modeled: true }],
  });
  assert.equal(modeledOnly.modeledTotal, 63.16);
  assert.equal(modeledOnly.observedTotal, 0);
  assert.match(modeledOnly.explanation, /modeled Washington insurer rates/i);
  assert.doesNotMatch(modeledOnly.explanation, /local clinic prices/i);
  assert.match(modeledOnly.breakdown, /\$63\.16 of this estimate comes from insurer benchmarks/);

  const mixed = uninsuredSummary({
    hasFallback: true,
    hasModeled: true,
    lines: [
      { item: { name: "Hospital MRI" }, qty: 1, owe: 320, component: true },
      { item: { name: "Therapy" }, qty: 1, owe: 145, fallback: true, modeled: false },
      { item: { name: "STI screening" }, qty: 1, owe: 63.16, fallback: true, modeled: true },
    ],
  });
  assert.equal(mixed.cashTotal, 320);
  assert.equal(mixed.observedTotal, 145);
  assert.equal(mixed.modeledTotal, 63.16);
  assert.equal(mixed.benchmarkTotal, 208.16);
  assert.match(mixed.breakdown, /\$208\.16 of this estimate comes from insurer benchmarks/);
  assert.match(mixed.breakdown, /\$145\.00 from local insurer benchmarks and \$63\.16 from modeled WA insurer estimates/);

  const pureCash = uninsuredSummary({
    hasFallback: false,
    hasModeled: false,
    lines: [{ item: { name: "Generic drug" }, qty: 1, owe: 12 }],
  });
  assert.equal(pureCash.benchmarkTotal, 0);
  assert.equal(pureCash.breakdown, "");
  assert.match(pureCash.explanation, /published cash prices/i);
});
