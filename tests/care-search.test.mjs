import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { cleanCodeGroupLabel, editDistance, looksLikeCodeQuery, searchServices } from "../site/wa/king/care-search.js";
import { waDataPath } from "./wa-data-root.mjs";

const SAMPLE_ITEMS = [
  { id: "physical", name: "Annual physical", group: "doctor", words: "checkup wellness" },
  { id: "pcp", name: "Primary care visit", group: "doctor", words: "doctor office", codes: ["99213"] },
  { id: "pcp_new", name: "Primary care visit, new patient", group: "doctor", words: "doctor office", codes: ["99203"] },
  { id: "specialist", name: "Specialist follow-up", group: "doctor", words: "", codes: ["99214"] },
  { id: "pt", name: "Physical therapy visit", group: "rehab", words: "rehab" },
  { id: "pt_new", name: "Physical therapy evaluation", group: "rehab", words: "rehab" },
  { id: "chiro", name: "Chiropractor visit", group: "rehab", words: "" },
  { id: "colonoscopy", name: "Screening colonoscopy", group: "procedure", words: "gi scope" },
  { id: "mri_back", name: "Lower back MRI", group: "imaging", words: "lumbar spine" },
  { id: "xray_back", name: "Lower back X-ray", group: "imaging", words: "lumbar spine" },
  { id: "mri_knee", name: "Knee MRI", group: "imaging", words: "" },
  { id: "urgent", name: "Urgent care visit", group: "doctor", words: "", codes: ["99203"] },
  { id: "urine", name: "Urine test", group: "lab", words: "" },
  { id: "rx_fluoxetine", name: "Fluoxetine (Prozac)", group: "rx", words: "ssri antidepressant" },
];

const GROUP_NAMES = { doctor: "Doctor visits", rehab: "Rehab", procedure: "Procedures", imaging: "Imaging", lab: "Labs", rx: "Medicines" };

test("editDistance handles insertions, deletions, substitutions and transpositions", () => {
  assert.equal(editDistance("colonoscopy", "colonscopy", 2), 1);
  assert.equal(editDistance("colonoscopy", "colonsocopy", 2), 1);
  assert.equal(editDistance("colonoscopy", "colonoscop", 2), 1);
  assert.ok(editDistance("colonoscopy", "completelydifferent", 2) > 2);
});

test("searchServices tolerates 1-letter typos like misspelled colonoscopy", () => {
  const hits = searchServices("colonscopy", "", SAMPLE_ITEMS, GROUP_NAMES);
  assert.equal(hits[0]?.id, "colonoscopy");
  const hits2 = searchServices("colonsocopy", "", SAMPLE_ITEMS, GROUP_NAMES);
  assert.equal(hits2[0]?.id, "colonoscopy");
});

test("searchServices matches symptom phrases like back pain to lower back imaging and rehab", () => {
  const hits = searchServices("back pain", "", SAMPLE_ITEMS, GROUP_NAMES);
  const ids = hits.map((h) => h.id);
  assert.ok(ids.includes("mri_back"), "expected Lower back MRI");
  assert.ok(ids.includes("xray_back"), "expected Lower back X-ray");
  assert.ok(ids.includes("pt"), "expected Physical therapy visit");
});

test("searchServices never fuzzy-matches different billing codes", () => {
  const hits = searchServices("99213", "", SAMPLE_ITEMS, GROUP_NAMES);
  assert.deepEqual(hits.map((h) => h.id), ["pcp"]);
});

test("symptom synonyms require word boundaries and do not match substrings inside words", () => {
  const fluoxetineHits = searchServices("fluoxetine", "", SAMPLE_ITEMS, GROUP_NAMES).map((h) => h.id);
  assert.deepEqual(fluoxetineHits, ["rx_fluoxetine"]);

  const imagingHits = searchServices("imaging", "", SAMPLE_ITEMS, GROUP_NAMES).map((h) => h.id);
  assert.ok(!imagingHits.includes("colonoscopy"), "imaging must not match gi synonym");
  assert.ok(!imagingHits.includes("pcp"), "imaging must not match pcp via gi synonym");
});

test("real King County service catalog search regression checks", () => {
  const catalog = JSON.parse(fs.readFileSync(waDataPath("king/data/services.json"), "utf8"));
  const allItems = [...catalog.services, ...(catalog.drugs || [])];
  const groups = catalog.groups || {};

  // Exact billing code 99213 should only return services tagged with 99213
  const codeHits = searchServices("99213", "", allItems, groups);
  assert.ok(codeHits.length > 0, "expected 99213 hits");
  for (const hit of codeHits) {
    assert.ok((hit.codes || []).includes("99213"), `unexpected non-99213 hit: ${hit.id} (${hit.codes})`);
  }

  // fluoxetine must not return urgent care, virtual visit, or urine test
  const fluHits = searchServices("fluoxetine", "", allItems, groups).map((h) => h.id);
  assert.ok(!fluHits.includes("urgent"), "fluoxetine matched urgent via flu substring");
  assert.ok(!fluHits.includes("virtual"), "fluoxetine matched virtual via flu substring");
  assert.ok(!fluHits.includes("urine"), "fluoxetine matched urine via flu substring");

  // imaging must not return colonoscopy or pcp via "gi" substring
  const imgHits = searchServices("imaging", "", allItems, groups).map((h) => h.id);
  assert.ok(!imgHits.includes("colonoscopy"), "imaging matched colonoscopy via gi substring");
  assert.ok(!imgHits.includes("pcp"), "imaging matched pcp via gi substring");

  // misspelled colonoscopy and back pain still work on real catalog
  assert.equal(searchServices("colonscopy", "", allItems, groups)[0]?.id, "colonoscopy");
  const backHits = searchServices("back pain", "", allItems, groups).map((h) => h.id);
  assert.ok(backHits.includes("mri_back") && backHits.includes("xray_back"));
});

test("looksLikeCodeQuery distinguishes billing codes from plain English", () => {
  assert.equal(looksLikeCodeQuery("97001"), true);
  assert.equal(looksLikeCodeQuery("992"), true);
  assert.equal(looksLikeCodeQuery("E0601"), true);
  assert.equal(looksLikeCodeQuery("physical"), false);
  assert.equal(looksLikeCodeQuery("back pain"), false);
});

test("cleanCodeGroupLabel strips internal single-letter bucket suffixes", () => {
  assert.equal(cleanCodeGroupLabel("Physical rehab · E"), "Physical rehab");
  assert.equal(cleanCodeGroupLabel("Spine care · A"), "Spine care");
  assert.equal(cleanCodeGroupLabel("Office visits"), "Office visits");
});
