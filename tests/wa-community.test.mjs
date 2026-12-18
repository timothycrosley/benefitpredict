import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {centerGuide, clinicEvidence, hospitalGuide} from "../site/wa/king/community.js";

import { WA_DATA_URL } from "./wa-data-root.mjs";

const root = WA_DATA_URL;
const json = file => JSON.parse(readFileSync(new URL(file, root)));
const names = new Set(Object.values(json("data/zip-counties.json")));
const slug = name => name.toLowerCase().replaceAll(" ", "-");

test("county basemaps contain their own facilities and practice hints reference local doctors", () => {
  assert.equal(names.size, 39);
  const seen = new Set();
  for (const name of names) {
    if (name === "King") continue;
    const dir = slug(name);
    const load = key => json(`${dir}/data/${key}.json`);
    const community = load("community");
    assert.equal(community.county, name);
    const archive = readFileSync(new URL(`${dir}/map/county.pmtiles`, root));
    assert.ok(archive.length < 8_000_000);
    assert.equal(archive.subarray(0, 7).toString(), "PMTiles");
    assert.equal(archive[7], 3);
    assert.deepEqual([...archive.subarray(100, 102)], [7, 13]);
    const [w,s,e,n] = [102,106,110,114].map(i => archive.readInt32LE(i)/1e7);
    const pins = load("locations");
    const centers = new Set(community.centers.map(c => [c.name,c.address,c.zip].join("|")));
    for (const kind of ["hospitals","centers"]) {
      for (const [key,[x,y]] of Object.entries(pins[kind])) {
        assert.ok(kind === "centers" ? centers.has(key) : community.hospitals[key]);
        assert.ok(x>=w && x<=e && y>=s && y<=n, `${name} · ${key}`);
      }
    }
    for (const [id,h] of Object.entries(community.hospitals)) {
      assert.ok(!seen.has(id));
      seen.add(id);
      if (h.tier) assert.match(h.policy, /^https:\/\/doh\.wa\.gov\/sites\//);
    }
    const doctors = new Set(load("doctors").doctors.map(d => String(d[0])));
    for (const [id,entries] of Object.entries(load("practices").people)) {
      assert.ok(doctors.has(id));
      assert.ok(entries.every(entry => entry.length === 2));
    }
  }
  assert.ok(seen.size >= 75);
});

test("hospital cards require an exact facility name and one matching ZIP", () => {
  const data = {county:"Example", hospitals:{"500555":{name:"Example Hospital",zip:"98765"}}};
  const clinic = {n:"Example Hospital", h:1, z:{"98765":"Example"}};
  assert.match(clinicEvidence(data,clinic), /500555/);
  for (const change of [{h:0},{n:"Example"},{z:{"98766":"Example"}},{z:{...clinic.z,"98766":"Town"}}]) {
    assert.equal(clinicEvidence(data,{...clinic,...change}), "");
  }
});

test("counties without local hospital or center listings offer nearby searches", () => {
  const data = {county:"Example",hospitals:{},centers:[]};
  assert.match(hospitalGuide(data,(_,html)=>html), /medicare.gov\/care-compare/);
  assert.match(centerGuide(data,(_,html)=>html), /findahealthcenter.hrsa.gov/);
});
