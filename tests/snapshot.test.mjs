import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { storeKey } from "../site/wa/king/pharmacies.js";

const read = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const meta = read("meta"), services = read("services");

test("bundle references valid clinics and matches reported counts by carrier", () => {
  const clinics = read("clinics");
  assert.equal(clinics.length, meta.clinics);
  const carriers = [...meta.carriers.map(c => c.id), "bluecard"];
  const counts = Object.fromEntries(carriers.map(id => [id, 0]));
  for (const [id, rows] of Object.entries(read("clinic-prices"))) {
    assert.ok(services.services.some(s => s.id === id), id);
    assert.equal(new Set(rows.map(r => r[0])).size, rows.length, id);
    assert.ok(rows.length, id);
    for (const [clinic, ...prices] of rows) {
      assert.ok(Number.isInteger(clinic) && clinics[clinic], id);
      assert.equal(prices.length, carriers.length, id);
      prices.forEach((price, index) => {
        assert.ok(Number.isFinite(price) && price >= 0, id);
        if (price) counts[carriers[index]]++;
      });
    }
  }
  assert.deepEqual(counts, meta.prices_by_carrier);
  assert.equal(Object.values(counts).reduce((sum,n) => sum + n, 0) - counts.bluecard, meta.prices);
});

test("every doctor has a unique identifier and valid location and network bits", () => {
  const {doctors, places} = read("doctors");
  assert.equal(doctors.length, meta.doctors);
  assert.equal(new Set(doctors.map(d => d[0])).size, doctors.length);
  for (const [npi, name, place, bits] of doctors) {
    assert.match(npi, /^\d{10}$/);
    assert.ok(name && places[place], npi);
    assert.ok(Number.isInteger(bits) && bits > 0 && bits < 2 ** (meta.carriers.length + 2), npi);
  }
});

test("directory keys, finders and formularies agree across snapshots", () => {
  const stores = new Set(read("pharmacies").rows.map(storeKey));
  for (const key of Object.keys(read("pharmacy-finders").matches)) assert.ok(stores.has(key), key);
  for (const [year, book] of Object.entries(read("plans"))) {
    assert.equal(new Set(book.plans.map(p => p.id)).size, book.plans.length);
    for (const plan of book.plans) {
      assert.ok(plan.drugs.endsWith("@" + year) && services.lists[plan.drugs], plan.id);
      assert.ok(book.designs[plan.design], plan.id);
    }
  }
});
