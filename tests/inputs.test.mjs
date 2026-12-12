import assert from "node:assert/strict";
import test from "node:test";
import { comparisonData, householdError, parseAges } from "../site/wa/king/inputs.js";

test("ages include newborns, repeated ages and whitespace-separated entries", () => {
  assert.deepEqual(parseAges(" 40, 40, 6 0 "), [40, 40, 6, 0]);
  assert.equal(parseAges(Array(12).fill(19).join(",")).length, 12);
});

test("malformed ages never produce a partial household", () => {
  for (const text of ["", "30, -1", "121, 2", "4.5", "34,,6", "25,child", Array(13).fill(30).join(",")]) {
    assert.deepEqual(parseAges(text), [], text);
    assert.ok(householdError(parseAges(text), 2, true));
  }
});

test("the tax household must include everyone covered and income must be valid", () => {
  for (const size of ["", "1", "2.1", "13"]) assert.ok(householdError([40, 6], size, true));
  assert.ok(householdError([40], 1, false));
  assert.equal(householdError([40, 6], "3", true), "");
});

test("comparison links omit spending, ZIP, eligibility answers and private browser settings", () => {
  const inputs = { ages: "40", income: "50000", size: 1, care: { pcp: 2 }, keep: [], sort: "best", metal: "", level: "mid", byVideo: true };
  const data = comparisonData({ ...inputs, zip: "98101", mine: { paid: 900 }, pregnant: true, pregnancy: { age: 40, ended: true }, noFederal: true, remember: true }, false);
  assert.deepEqual(comparisonData({ ...inputs, rewards: true }, false), { ...data, rewards: true });
  assert.deepEqual(data, { ...inputs, mode: "choose", keepAll: false });
});

test("only active travel filters are included in comparison links", () => {
  assert.deepEqual(comparisonData({ travel: ["OR", "UT"] }, true).travel, ["OR", "UT"]);
  assert.equal("travel" in comparisonData({ travel: [] }, true), false);
});

test("insurer and HSA filters survive a comparison link", () => {
  const result = comparisonData({ insurer:"regence", hsaOnly:true },true);
  assert.equal(result.insurer,"regence");
  assert.equal(result.hsaOnly,true);
});
