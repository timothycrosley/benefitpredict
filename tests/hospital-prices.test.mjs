import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { hospitalPrices, networkReports } from "../site/wa/king/hospital-prices.js";

const read = name => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const snapshot = read("hospital-prices");
const services = read("services").services;
const knee = services.find(s => s.id === "mri_knee");

test("hospital facility amounts are limited to reviewed single codes and published exchange labels", () => {
  for (const h of Object.values(snapshot.hospitals)) {
    assert.match(h.sha256, /^[0-9a-f]{64}$/);
    assert.match(h.index, /^https:\/\/www\.(swedish|overlakehospital)\.org\/cms-hpt\.txt$/);
    assert.ok(h.updated <= snapshot.checked);
    for (const [code,rows] of Object.entries(h.rows)) {
      const item = services.find(i => i.codes?.length === 1 && i.codes[0] === code);
      assert.ok(hospitalPrices(snapshot, item).includes(code));
      for (const r of rows) {
        assert.ok(["outpatient", "both"].includes(r.setting));
        assert.ok(r.cents.length && r.cents.every(n => n>0 && Number.isSafeInteger(n)));
        if (r.kind === "rate") assert.match(r.label, /exchange/i);
        else assert.equal(r.kind,"cash");
      }
    }
  }
});

test("hospital guide is optional and distinguishes service components and exact code", () => {
  assert.equal(hospitalPrices(null, knee),"");
  assert.equal(hospitalPrices(snapshot, {group:"lab", codes:["73721", "80053"]}),"");
  assert.equal(hospitalPrices(snapshot, {group:"rx", codes:["73721"]}),"");
  const html = hospitalPrices(snapshot,knee);
  for (const text of ["Swedish","Overlake","73721","Facility charges only","plan or year"]) assert.ok(html.includes(text));
  const unsafe = structuredClone(snapshot);
  unsafe.hospitals.swedish.hospital="<script>";
  assert.ok(!hospitalPrices(unsafe,knee).includes("<script>"));
  assert.match(networkReports(), /Company Search/);
});
