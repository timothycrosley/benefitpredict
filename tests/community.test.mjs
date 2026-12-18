import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {assistance, clinicEvidence, linkedHospital} from "../site/wa/king/community.js";

const load = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const data = load("community");

test("2026 charity care thresholds include the boundary in the higher discount", () => {
  for (const [tier,size,bounds] of [[1,1,[47880,55860,63840]], [2,2,[43280,54100,64920]]]) {
    assert.deepEqual(assistance(tier,size,0).bounds,bounds);
    for (const [i,value] of bounds.entries()) {
      assert.equal(assistance(tier,size,value).percent,[100,75,50][i]);
      assert.equal(assistance(tier,size,value+.01).percent,[75,50,0][i]);
    }
  }
  for (const args of [[1,0,1],[2,1.5,5],[1,13,0],[3,1,0],[1,1,-1],[1,1,NaN],[2,1,Infinity]]) {
    assert.equal(assistance(...args),null);
  }
});

test("hospital links require a reviewed identity and a matching record", () => {
  assert.equal(linkedHospital({n:"Harborview Medical Center"}),"500064");
  assert.equal(clinicEvidence(data,{n:"Swedish"}),"");
  assert.equal(clinicEvidence(null,{n:"Harborview Medical Center"}),"");
  assert.match(clinicEvidence(data,{n:"Harborview Medical Center"}),/500064/);
  const hospitals = Object.values(data.hospitals);
  assert.ok(hospitals.filter(h=>h.stars).length>=12);
  assert.ok(hospitals.filter(h=>h.fees).length>=8);
  for (const h of hospitals) {
    if (h.tier) assert.match(h.policy,/^https:\/\/doh\.wa\.gov\//);
    if (h.fees) assert.ok(h.fees.source.endsWith(`FF${String(h.license).padStart(3,"0")}-${h.fees.year}.xlsx`));
  }
  assert.ok(data.centers.some(c=>c.type==="Permanent" && c.setting==="Freestanding"));
});

test("practice hints only contain local doctor IDs, specialties and cities", () => {
  const npis = new Set(load("doctors").doctors.map(d=>String(d[0])));
  for (const [npi,entries] of Object.entries(load("practices").people)) {
    assert.ok(npis.has(npi));
    for (const entry of entries) assert.equal(entry.length,2);
  }
});
