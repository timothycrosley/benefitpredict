import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { currentDoctors } from "../site/wa/king/providers.js";
import { authorizationGuide } from "../site/wa/king/authorizations.js";

test("current provider IDs override stale or shared network and name data", () => {
  const saved = [{ npi: "123", name: "Old", in: 999 }, { npi: "456", name: "Missing", in: 123 }, { pharmacy: "test" }];
  assert.deepEqual(currentDoctors(saved, { doctors: [["123", "New", 0, 2]] }), [
    { npi: "123", name: "New", in: 2 },
    { npi: "456", name: "Missing", in: 0, unverified: true },
    { pharmacy: "test" },
  ]);
  assert.ok(currentDoctors(saved, null).slice(0,2).every(k => k.in === 0 && k.unverified));
});

test("all marketplace plans have separate medical authorization directions, with example codes", () => {
  const books = JSON.parse(readFileSync(new URL("king/data/plans.json", WA_DATA_URL)));
  for (const [year, book] of Object.entries(books)) {
    for (const plan of book.plans) {
      const html = authorizationGuide(plan, year, { codes: ["97110×2", "97140", "<script>"] });
      assert.match(html, /https:\/\//);
      assert.match(html, /97110, 97140/);
      assert.ok(html.includes(year));
      assert.doesNotMatch(html, /script/);
      assert.equal(authorizationGuide(plan, year, { group: "rx" }), "");
    }
  }
});

test("CHPW authorization language is bounded by year, product and service", () => {
  const plan = { carrier: "chpw", name: "Cascade Select Bronze" };
  assert.match(authorizationGuide(plan, 2026, {id: "mri_knee"}), /pdf#page=2/);
  assert.match(authorizationGuide(plan, 2026, {id: "pt"}), /12 physical therapy visits/);
  assert.doesNotMatch(authorizationGuide(plan, 2027, {id: "mri_knee"}), /April 2026/);
  assert.doesNotMatch(authorizationGuide(plan, 2026, {id: "cpap_hose"}), /April 2026/);
  assert.doesNotMatch(authorizationGuide({...plan, name: "Other"}, 2026, {id: "sleep_home"}), /April 2026/);
});

test("pharmacy search puts sign names before aliases and never matches across fields", async () => {
  const {searchStores} = await import("../site/wa/king/pharmacies.js");
  const direct = { name:"Walgreens", street:"123 Main", zip:"98102" };
  const alias = { name:"Option Care", alias:"Walgreens Option Care", zip:"98102" };
  assert.deepEqual(searchStores([alias,direct], "Walgreens 98102"), [direct,alias]);
  assert.deepEqual(searchStores([direct], "greens123"), []);
  assert.deepEqual(searchStores([direct], "--"), []);
  assert.deepEqual(searchStores([direct], ""), [direct]);
});
