import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { complaintGuide, complaintSummary } from "../site/wa/king/complaints.js";

const data = JSON.parse(readFileSync(new URL("king/data/complaints.json", WA_DATA_URL)));

test("complaint history never attributes a brand count to an ambiguous insurer", () => {
  assert.match(complaintSummary(null, {carrier: "kaiser"}), /could not load/);
  assert.match(complaintSummary(data, {carrier: "bridgespan"}), /No verified/);
  for (const carrier of ["uhc", "molina", "wellpoint"]) {
    assert.equal(complaintSummary(data, {carrier}), "Brand data only");
  }
  assert.equal(complaintSummary(data, {carrier: "ambetter"}), complaintSummary(data, {carrier: "ambetter-select"}));
  const fixture = {years: [2025], businesses: {chpw: {counts: [null]}}};
  assert.match(complaintSummary(fixture, {carrier: "chpw"}), /No matching/);
});

test("state data explains scope, service counts, independent review and missing results", () => {
  const html = complaintGuide(data, {carrier: "regence"});
  for (const word of ["Regence Blue Shield", "Washington Attorney General", "complaint", "independent review",
    "commercial individual and group", "no matching", "insurer names", "deny claims"]) {
    assert.ok(html.includes(word), word);
  }
  assert.equal(data.years.length, 3);
  for (const {counts} of Object.values(data.businesses)) {
    assert.equal(counts.length, 3);
    assert.ok(counts.every(n => n == null || (Number.isInteger(n) && n > 0)));
  }
  for (const row of data.approval.examples) {
    assert.ok(row.approvedPercent >= 0 && row.approvedPercent <= 100);
    assert.ok(row.requests >= row.carriers && row.carriers >= 2);
  }
  assert.match(complaintGuide(data), /Complaint history/);
  assert.match(complaintGuide(null), /could not load/);
  const unsafe = structuredClone(data);
  unsafe.businesses.regence.name = "<script>";
  assert.ok(!complaintGuide(unsafe, {carrier: "regence"}).includes("<script>"));
});
