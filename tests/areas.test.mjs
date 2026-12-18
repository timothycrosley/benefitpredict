import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { areaInfo, areaLeads, areaResults, matchesArea, travelDestinations, matchesTravel, travelStates } from "../site/wa/king/areas.js";

const load = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const data = load("areas"), books = load("plans");
const info = (id, year = 2027) => areaInfo(data, books[year].plans.find(p => p.carrier === id), year);

test("every plan has a same-year filing and unique Washington enrollment counties", () => {
  for (const [year, book] of Object.entries(books)) {
    assert.equal(book.plans.length, Object.keys(data.years[year].plans).length);
    for (const p of book.plans) {
      const a = areaInfo(data, p, year);
      assert.equal(new URL(a.filing).host, "www.insurance.wa.gov");
      assert.ok(a.sold.includes("King") && a.sold.length <= 39);
      assert.equal(a.sold.length, new Set(a.sold).size);
      if (year === "2026") assert.ok(a.cms.name);
    }
  }
});

test("regional networks are scoped by year and never become enrollment locations", () => {
  assert.ok(matchesArea(info("regence"), "North Dakota", false));
  assert.ok(!matchesArea(info("regence", 2026), "ND", false));
  assert.ok(!matchesArea(info("regence"), "Oregon", true));
  assert.ok(matchesArea(info("kaiser"), "Hawaii", false));
  assert.ok(matchesArea(info("chpw"), "Moscow", false));
  assert.ok(matchesArea(info("premera"), "Adams County", false));
  assert.ok(!matchesArea(info("premera"), "Douglas", false));
  assert.ok(!matchesArea(info("wellpoint"), "King", false));
  assert.ok(matchesArea(info("wellpoint"), "King", true));
  assert.equal(areaInfo(null, {}, 2027), null);
});

test("state abbreviations do not include cities with the same prefix", () => {
  const places = { counties: [], outside: [], cities: { WA: ["Oroville"] } };
  assert.equal(matchesArea(places, "OR", false), false);
  assert.equal(matchesArea(places, "Oroville", false), true);
  assert.equal(matchesArea(places, "WA", false), true);
});

test("possible locations are shown separately without counting them as network matches", () => {
  const provider = name => ({ name, find: "https://example.org/" });
  const candidates = [{ id: "1", carrier: "ambetter", name: "Example" }];
  const plan = { sold: ["King"], cities: { WA: ["Seattle"], AZ: ["Phoenix"] } };
  const snapshot = { years: { 2027: { plans: { 1: plan }, networks: {} } } };
  const check = q => areaResults(snapshot, 2027, candidates, provider, q, false, String);
  assert.equal(check("Seattle").count, 1);
  assert.equal(check("Arizona").count, 0);
  assert.match(check("AZ").html, /Unverified out-of-state addresses/);
  assert.match(check("Phoenix").html, /Phoenix/);
  assert.doesNotMatch(check("Seattle").html, /Phoenix/);
  const leads = areaLeads(load("area-leads"), books[2027].plans, provider, "Seattle", String);
  assert.match(leads, /Unverified cities/);
  assert.match(leads, /Seattle/);
});

test("travel requires documented care in every destination, scoped to the plan year", () => {
  const destinations = travelDestinations(data, books[2027].plans, 2027);
  const codes = destinations.map(([code]) => code);
  assert.ok(codes.includes("CA") && codes.includes("ND"));
  assert.ok(!codes.includes("WA") && !codes.includes("AZ"));
  assert.ok(!travelDestinations(data, books[2026].plans, 2026).some(([code]) => code === "ND"));
  assert.deepEqual(travelDestinations(null, books[2027].plans, 2027), []);
  assert.deepEqual(travelDestinations(data, books[2027].plans.filter(p => p.carrier === "ambetter"), 2027), []);
  assert.deepEqual(travelStates(["UT", "UT", "WA", "AZ", "ZZ", "OR", null], destinations), ["UT", "OR"]);
  assert.deepEqual(travelStates("CA", destinations), []);
  const find = id => books[2027].plans.find(p => p.carrier === id);
  assert.ok(matchesTravel(data, find("regence"), 2027, ["UT", "ND"]));
  assert.ok(!matchesTravel(data, find("regence"), 2027, ["UT", "CA"]));
  assert.ok(matchesTravel(data, find("kaiser"), 2027, ["CA", "OR"]));
  assert.ok(matchesTravel(data, find("chpw"), 2027, ["OR", "ID"]));
  assert.ok(!matchesTravel(data, find("ambetter"), 2027, ["OR"]));
  assert.ok(matchesTravel(null, find("kaiser"), 2027, []));
  assert.ok(!matchesTravel(null, find("kaiser"), 2027, ["CA"]));
});

test("Ambetter clinic listings exist for each plan and year", () => {
  for (const [year, book] of Object.entries(books)) {
    for (const plan of book.plans.filter(p => p.carrier === "ambetter")) {
      const places = areaInfo(data, plan, year);
      assert.ok(places.cities.WA.includes("Seattle"));
      assert.deepEqual(places.outside, []);
      assert.ok(matchesArea(places, "Seattle", false));
    }
  }
});
