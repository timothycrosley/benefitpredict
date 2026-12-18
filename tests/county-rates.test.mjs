import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import * as E from "../site/wa/king/engine.js";
import {appealRoute} from "../site/wa/king/appeals.js";
import {authorizationGuide} from "../site/wa/king/authorizations.js";
import {planHighlights,pharmacyRoutes} from "../site/wa/king/coverage.js";
import {areaInfo} from "../site/wa/king/areas.js";

import { WA_DATA_URL } from "./wa-data-root.mjs";

const load = path => JSON.parse(readFileSync(new URL(path + ".json", WA_DATA_URL)));
const counties = load("data/filings").counties;
const zipCounty = load("data/zip-counties"), shared = load("data/shared-zips");
const seen = new Set();
for (const [county, filings] of Object.entries(counties)) {
  if (county === "King") continue;
  const dir = county.toLowerCase().replaceAll(" ", "-");
  const read = key => load(dir + "/data/" + key);
  test(county + " has local clinic prices and consistent network assignments", () => {
    const {services} = read("services"), meta = read("meta"), clinics = read("clinics");
    const tables = read("clinic-prices"), zips = read("zips"), docs = read("doctors");
    assert.equal(meta.clinics,clinics.length);
    assert.ok(meta.prices && meta.doctors && meta.clinics);
    assert.equal(meta.doctors,docs.doctors.length);
    for (const [id,,place,bits] of docs.doctors) {
      assert.ok(!seen.has(id) && docs.places[place] && bits, id);
      seen.add(id);
    }
    for (const c of clinics) {
      assert.ok(c.in && c.n && !c.addr);
      for (const z of Object.keys(c.z)) {
        assert.ok(zips[z] && (zipCounty[z]===county || shared[z]?.includes(county)), z);
      }
    }
    let count = 0;
    for (const s of services) {
      if (!("clinics" in s)) continue;
      const rows = tables[s.id];
      assert.equal(rows.length,s.clinics);
      for (const r of rows) {
        assert.equal(r.length,meta.carriers.length+2);
        assert.ok(clinics[r[0]] && r.slice(1).some(Boolean));
      }
      for (const [i,c] of meta.carriers.entries()) {
        const values = rows.map(r=>r[i+1]).filter(Boolean);
        const rate = s.price[c.id];
        assert.equal(rate.n,values.length);
        assert.equal(Boolean(rate.est),!values.length);
        assert.equal(Boolean(rate.statewide),!rows.some(r=>r.slice(1,-1).some(Boolean)));
        count += values.length;
      }
    }
    assert.equal(count,meta.prices);
    assert.deepEqual(read("quotes")[0].counties, {[county]: filings});
  });
  test(county + " can estimate every service and drug on every plan", () => {
    const {services,drugs,facility,lists} = read("services"), books = read("plans"), areas = read("areas");
    const basket = [...services,...drugs].map(item=>({item,qty:1}));
    for (const [year,book] of Object.entries(books)) {
      for (const p of book.plans) {
        const network = p.net || p.carrier;
        assert.match(appealRoute(p,Number(year)).url,/^https:/);
        assert.ok(authorizationGuide(p,Number(year),services[0]));
        assert.match(pharmacyRoutes[p.carrier][0],/^https:/);
        assert.ok(areaInfo(areas,p,year)?.sold.includes(county));
        for (const h of planHighlights(p,Number(year))) assert.match(h.source,/^https:/);
        if (p.carrier!=="kaiser_nw" && p.drugs!=="regence_or@2026") assert.ok(lists[p.drugs],p.drugs);
        for (const {item} of basket) {
          const amount = E.priceFor(item,network);
          assert.ok(Number.isFinite(amount) && amount>=0,item.id);
          const run = E.simulate(p,book.designs[p.design],[{item,qty:1}],{fees:facility,hospital:true});
          assert.ok(Number.isFinite(run.owe) && run.owe>=0,p.id+" "+item.id);
        }
      }
      for (const income of [30000,42000,65000,115000]) {
        const {rows} = E.rankPlans(book,basket.slice(0,8),{ages:[28,27],income,size:2},{fees:facility,video:true});
        assert.equal(rows.length,book.plans.length);
        assert.ok(rows.every(r=>Number.isFinite(r.total)));
      }
    }
  });
}
