import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { asOf, cite, contacts, extrasTable, matchServices, plansFor, priorAuthTable, regionFor, regionNote }
  from "../site/wa/apple-health/apple-health.js";

const data = JSON.parse(readFileSync(new URL("apple-health/plans.json", WA_DATA_URL)));

test("every county maps to an HCA region and its plans", () => {
  assert.equal(Object.keys(data.counties).length, 39);
  assert.deepEqual(plansFor(data, "King").map(p => p.id), ["cc", "chpw", "molina", "uhc", "wellpoint"]);
  for (const county of ["Spokane", "Clark", "Yakima", "Chelan"]) {
    assert.ok(!plansFor(data, county).some(p => p.id === "uhc"), county);
    assert.equal(plansFor(data, county).length, 4);
  }
  assert.equal(regionFor(data, "Kitsap").name, "Salish");
  assert.equal(plansFor(data, "Atlantis").length, 0);
  assert.match(regionNote(data, "Clark"), /UnitedHealthcare Community Plan is not offered/);
});

test("every extra and prior authorization entry cites a dated source", () => {
  for (const rows of Object.values(data.extras)) for (const row of rows) {
    assert.ok(row.sources.length);
    for (const id of row.sources) assert.match(cite(data, [id]), /https:\/\/.+(Published|Effective|Checked) \w{3} /);
  }
  for (const cells of Object.values(data.priorAuth)) for (const cell of Object.values(cells)) {
    assert.ok(data.statuses[cell.status]);
    assert.match(cite(data, [cell.source]), /href="https:\/\//);
  }
  assert.equal(asOf({date: "2025-10", kind: "published"}), "Published Oct 2025");
  assert.equal(asOf({date: "2026-11-01", kind: "effective"}), "Effective Nov 1, 2026");
});

test("tables compare only the plans offered in the county", () => {
  const plans = plansFor(data, "Spokane");
  const extras = extrasTable(data, plans);
  assert.match(extras, /Costco Gold Star membership/);
  assert.ok(!extras.includes("UnitedHealthcare"));
  const pa = priorAuthTable(data, plans, "sleep");
  assert.equal((pa.match(/<tr>/g) || []).length, 2);
  assert.match(pa, /home sleep studies/);
  assert.match(priorAuthTable(data, plans, "zzz"), /No matching service/);
  assert.equal(matchServices(data, "").length, data.services.length);
  assert.match(extrasTable(data, []), /Choose a county/);
  assert.match(contacts(data, plans), /tel:18776444613/);
});

test("rendered text is escaped", () => {
  const unsafe = structuredClone(data);
  unsafe.extras.cc[0].name = "<script>x</script>";
  unsafe.sources["cc-vab"].url = "javascript:alert(1)";
  const html = extrasTable(unsafe, plansFor(unsafe, "King"));
  assert.ok(!html.includes("<script>x"));
  assert.ok(!html.includes("javascript:"));
});

test("the comparison page leads with one line per benefit and a search, details collapsed", async () => {
  const { COMMON_SERVICES } = await import("../site/wa/apple-health/apple-health.js");
  const plans = plansFor(data, "King");
  const extras = extrasTable(data, plans);
  assert.match(extras, /Rewards and gift cards <span class="muted small">in 5 of 5 plans<\/span>/);
  assert.equal((extras.match(/<details class="more extra-cat">/g) || []).length, data.categories.length);
  assert.ok(!/<details[^>]*\sopen/.test(extras));
  const empty = priorAuthTable(data, plans, "");
  assert.equal((empty.match(/data-service=/g) || []).length, COMMON_SERVICES.length);
  assert.match(empty, /<details class="more"><summary>Show all 27 services<\/summary>/);
  assert.equal((priorAuthTable(data, plans, "sleep").match(/<tr>/g) || []).length, 2);
});

test("county plan picker offers Apple Health plans with costs, rewards, item guides and drug status", async () => {
  const { appleEstimate, appleId, appleOptions, applePanel, appleValue, appleWhere, itemGuide, paService }
    = await import("../site/wa/king/apple-plan.js");
  const pdl = JSON.parse(readFileSync(new URL("apple-health/pdl.json", WA_DATA_URL)));

  assert.equal(appleId(appleValue("molina")), "molina");
  assert.equal(appleId("87718WA2170015"), "");

  const kingOpts = appleOptions(data, "King");
  assert.match(kingOpts, /Apple Health · UnitedHealthcare Community Plan/);
  assert.ok(!appleOptions(data, "Spokane").includes("UnitedHealthcare"));

  const panel = applePanel(data, "King", "chpw");
  assert.match(panel, /No premiums, copays or deductibles/);
  assert.match(panel, /~\$275\/yr/);
  assert.match(panel, /provider search/);
  assert.match(panel, /\.\.\/apple-health\/\?county=king/);

  assert.equal(paService({ id: "mri_knee", group: "imaging", benefit: "imaging" }), "imaging");
  assert.equal(paService({ id: "breast_pump", group: "dme", benefit: "preventive" }), null);
  assert.equal(itemGuide(data, "breast_pump")?.title, "Getting a breast pump");
  assert.equal(itemGuide(data, "cpap_machine")?.title, "Getting medical equipment");

  const mri = appleEstimate(data, "King", "molina", { id: "mri_knee", name: "Knee MRI", group: "imaging", benefit: "imaging" });
  assert.match(mri, /\$0\.00/);
  assert.match(mri, /Needs approval/);

  const pump = appleEstimate(data, "King", "chpw", { id: "breast_pump", name: "Breast pump", group: "dme", benefit: "preventive" });
  assert.match(pump, /Getting a breast pump/);
  assert.match(pump, /Nurturing Expressions/);

  const coveredRx = appleEstimate(data, "King", "molina", { id: "rx_albuterol", name: "Albuterol", group: "rx" }, { pdl, fullPrice: 40 });
  assert.match(coveredRx, /Covered/);
  assert.match(coveredRx, /\$0\.00/);

  const excludedRx = appleEstimate(data, "King", "molina", { id: "rx_armour", name: "Armour Thyroid", group: "rx" }, { pdl, fullPrice: 55 });
  assert.match(excludedRx, /Not covered/);
  assert.match(excludedRx, /\$55\.00/);

  const where = appleWhere(data, "King", "molina");
  assert.match(where, /don’t apply to Apple Health/);
  assert.match(where, /Molina Healthcare provider search/);
});

test("Compare plans splits households into Marketplace and Apple Health groups", async () => {
  const { appleCompareView, coverageGroups, groupSwitcher, kidsMonthlyPremium }
    = await import("../site/wa/king/apple-plan.js");

  // Everyone eligible for Apple Health (adult <= 138% FPL)
  const all = coverageGroups({ fpl: 100, medicaid: true, nobodyLeft: false, ages: [40] }, [40]);
  assert.equal(all.allApple, true);
  assert.deepEqual(all.apple, [40]);
  assert.deepEqual(all.market, []);
  assert.equal(groupSwitcher(all, "apple"), "");

  // Mixed household: two parents on Marketplace, one child on Apple Health
  const mixed = coverageGroups({ fpl: 225, medicaid: false, nobodyLeft: false, kids: 1, ages: [40, 38] }, [40, 38, 6]);
  assert.equal(mixed.allApple, false);
  assert.deepEqual(mixed.market, [40, 38]);
  assert.deepEqual(mixed.apple, [6]);
  const sw = groupSwitcher(mixed, "market");
  assert.match(sw, /Marketplace[\s\S]*Ages 40, 38/);
  assert.match(sw, /Apple Health \(Medicaid\)[\s\S]*Age 6/);

  // Kids premium tiers
  assert.equal(kidsMonthlyPremium(data, 200, 2), 0);
  assert.equal(kidsMonthlyPremium(data, 225, 1), 20);
  assert.equal(kidsMonthlyPremium(data, 225, 3), 40);
  assert.equal(kidsMonthlyPremium(data, 280, 2), 60);

  // Apple Health comparison view shows county plans and costs
  const view = appleCompareView(data, "Spokane", { groups: mixed, help: { fpl: 225 }, careItems: [{ id: "mri_knee", name: "Knee MRI", group: "imaging", benefit: "imaging" }] });
  assert.match(view, /4 Apple Health plans in Spokane County/);
  assert.match(view, /\$240/);
  assert.match(view, /\$20\/mo for children/);
  assert.ok(!view.includes('data-use-apple="uhc"'));
  assert.match(view, /data-use-apple="molina"/);
  assert.match(view, /Costco Gold Star membership/);
});

test("estimated Apple Health perks differentiate plans using published amounts and retail estimates", async () => {
  const { estimatePerks } = await import("../site/wa/king/apple-plan.js");
  const adult = id => estimatePerks(id, { ages: [40] }).total;
  assert.equal(adult("wellpoint"), 415); // $200 + $65 Costco + $50 transit + $100 glasses
  assert.equal(adult("cc"), 400);        // $200 + $100 Harvest Bucks + $100 glasses
  assert.equal(adult("chpw"), 275);      // $200 + ~$75 glasses
  assert.equal(adult("molina"), 250);    // $200 + ~$50 Zenni glasses
  assert.equal(adult("uhc"), 250);       // $200 + $50/yr ($100/2yr) glasses

  // Child age 8 gets Wellpoint childcare ($200) and swim ($120) plus Costco ($65) & transit ($50)
  assert.ok(estimatePerks("wellpoint", { ages: [8] }).total > estimatePerks("cc", { ages: [8] }).total);
  // Pregnancy differentiates plans
  assert.ok(estimatePerks("wellpoint", { ages: [30], pregnant: true }).total > estimatePerks("molina", { ages: [30], pregnant: true }).total);
  // Acupuncture/chiro care items credit CHPW's 20 covered visits
  assert.ok(estimatePerks("chpw", { ages: [40], careCounts: { chiro: 4 } }).total === 275 + 300);
});

test("Apple Health page searches HCA drug list and filters to medications needing prior auth", async () => {
  const { COMMON_DRUGS, drugTable, matchDrugs } = await import("../site/wa/apple-health/apple-health.js");
  const pdl = JSON.parse(readFileSync(new URL("apple-health/pdl.json", WA_DATA_URL)));

  const empty = drugTable(pdl, "", { paOnly: false });
  assert.equal((empty.match(/data-drug=/g) || []).length, COMMON_DRUGS.length);

  const paAll = matchDrugs(pdl, "", { paOnly: true });
  assert.ok(paAll.total > 2000);
  assert.ok(paAll.rows.every(r => r[3] === "p"));

  const ozempic = drugTable(pdl, "Ozempic");
  assert.match(ozempic, /Ozempic/);
  assert.match(ozempic, /Prior authorization/);
  assert.match(ozempic, /HCA Preferred Drug List/);

  const none = drugTable(pdl, "zzznomatch", { paOnly: true });
  assert.match(none, /No matching medication/);

  // Plan decides rows show plan-by-plan rules for the selected county
  const abraxane = drugTable(pdl, "Abraxane", { data, plans: plansFor(data, "King") });
  assert.match(abraxane, /Plan decides/);
  assert.match(abraxane, /Compare 5 plans’ rules/);
  assert.match(abraxane, /J9000-J9999/);
  assert.match(abraxane, /J9264/);

  const spokanePump = drugTable(pdl, "Insulin Pump", { filter: "d", data, plans: plansFor(data, "Spokane") });
  assert.match(spokanePump, /Compare 4 plans’ rules/);
  assert.ok(!spokanePump.includes("UnitedHealthcare"));
});

test("failed or unmatched Apple Health drug lookup never shows $0.00", async () => {
  const { appleEstimate } = await import("../site/wa/king/apple-plan.js");
  const errHtml = appleEstimate(data, "King", "molina", { id: "rx_armour", name: "Armour Thyroid", group: "rx" }, { pdl: null, pdlState: "error", fullPrice: 43.81 });
  assert.match(errHtml, /Unknown/);
  assert.match(errHtml, /data-retry-pdl/);
  assert.ok(!errHtml.includes("$0.00"));

  const unmatchedHtml = appleEstimate(data, "King", "molina", { id: "rx_unknown_xyz", name: "Unknown Drug", group: "rx" }, { pdl: { curated: {} }, pdlState: "ready", fullPrice: 50 });
  assert.match(unmatchedHtml, /Check with plan/);
  assert.ok(!unmatchedHtml.includes("$0.00"));
});

test("King County ZoomCare Shoreline uses ZIP 98133 and exists in zips.json", () => {
  const clinics = JSON.parse(readFileSync(new URL("king/data/clinics.json", WA_DATA_URL)));
  const zips = JSON.parse(readFileSync(new URL("king/data/zips.json", WA_DATA_URL)));
  const zoom = clinics.find(c => c.n === "ZoomCare");
  assert.ok(zoom);
  assert.equal(zoom.z["98133"], "Shoreline");
  assert.equal(zoom.z["98113"], undefined);
  assert.ok(zips["98133"]);
});

test("Apple Health comparison shows WA HCA ProviderOne enrollment status for saved places", async () => {
  const { appleCompareView } = await import("../site/wa/king/apple-plan.js");
  const html = appleCompareView(data, "King", {
    groups: { apple: [30], market: [], allApple: true },
    help: { fpl: 120 },
    keptPlaces: [
      { kind: "clinic", name: "UW Physicians", accepted: true },
      { kind: "doctor", name: "Dr. Practice Only", accepted: "practice" },
      { kind: "pharmacy", name: "Local Pharmacy", accepted: false },
    ],
    providerOneMeta: { checked: "2026-12-18", source: "https://wa.fhir.mhbapp.com/pd/api/v1/" },
  });
  assert.match(html, /1\/3 confirmed in Apple Health \(ProviderOne\)/);
  assert.match(html, /Enrolled in WA Apple Health \(ProviderOne\)/);
  assert.match(html, /Practice name matches WA HCA ProviderOne \(clinician NPI not directly matched\)/);
  assert.match(html, /Not found in ProviderOne snapshot/);
});
