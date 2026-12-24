import test from "node:test";
import assert from "node:assert/strict";
import { networkArea, rankNetworks } from "../site/us/workplace/locality.js";
import { areas, washington } from "../site/us/workplace/network-areas.js";

test("county evidence outranks state evidence, then networks without local rates", () => {
  const row = (local,statewide,exact=false)=>({area:{local,statewide},exact});
  const rows = [row(0,0,true),row(0,200),row(1,1),row(3,4),row(2,2,true),row(0,1)];
  assert.deepEqual(rows.sort(rankNetworks),[
    row(2,2,true),row(3,4),row(1,1),row(0,200),row(0,1),row(0,0,true)
  ]);
});

test("the directory resolves all states, WA slugs, county codes and state fallbacks",async()=>{
  assert.equal(Object.keys(areas).length,51);
  assert.equal(Object.keys(washington).length,39);
  for(const state of Object.keys(areas)) {
    const statewide = await networkArea(state);
    assert.ok(statewide,state);
    assert.equal(statewide("aetna",0).local,0);
  }
  const king = await networkArea("WA","king");
  const byID = await networkArea("WA","53033");
  const state = await networkArea("WA");
  assert.deepEqual(king("bcbs",2062),byID("bcbs",2062));
  assert.equal(king("bcbs",2062).local,5701);
  assert.equal(state("bcbs",2062).statewide,12108);
  assert.equal(await networkArea(""),null);
  assert.equal(await networkArea("XX"),null);
});
