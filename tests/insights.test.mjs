import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync, readdirSync} from "node:fs";
import {privateComparison, evidence, matches, hsaEstimate, reconcile, crossing} from "../site/wa/king/insights.js";
import {quick} from "../site/wa/king/examples.js";

test("links omit household, location, health and eligibility data without explicit opt-in", () => {
  const state = {ages:"33,34",income:"46000",size:2,care:{rx_generic:12},keep:[{npi:"123"}],travel:["OR"],listedOnly:true,
    customRewards:true,rewards:true,denied:true,swap:true,pregnancy:true,family:{months:4},mine:{},zip:"98101"};
  const blank = privateComparison(state,true,new Set(["income"]));
  assert.deepEqual(JSON.parse(JSON.stringify(blank)),{mode:"choose",ages:"40",size:1,income:"",care:{physical:1},keep:[],keepAll:true});
  const full = privateComparison(state,true,new Set(["ages","income","care","places"]));
  for (const k of ["family","pregnancy","mine","zip","rewards"]) assert.ok(!(k in full));
  for (const k of ["ages","income","care","keep","travel","denied","swap"]) assert.deepEqual(full[k],state[k]);
  assert.ok(!quick["Mostly healthy"].rx_generic);
});

test("evidence flags source substitution, sparse prices, assumed rules and drug risks separately", () => {
  const row = {plan:{carrier:"a",net:"b"}, design:{assumed:["lab"]}, kept:[{},{}], missing:1, stores:[{}], listedCount:0,
    run:{lines:[{item:{price:{b:{est:true}},name:"Test",benefit:"lab"}},{item:{price:{b:{n:4}},name:"Visit"}},
      {item:{group:"rx",found:{risk:true},name:"A"}},{item:{group:"rx",found:{tier:1},name:"B"}}]}};
  assert.deepEqual(evidence(row),{borrowed:["Test"],sparse:["Visit (4 rates)"],assumed:["Test"],risk:["A"]});
  assert.deepEqual(matches(row),{count:2,total:5});
});

test("only tax savings reduce the HSA illustration and employer deposits share the limit", () => {
  const example = {deposit:5000,employer:1000,balance:50,rate:20};
  assert.deepEqual(hsaEstimate(example,false,6000),{limit:4500,eligible:3500,savings:700,remaining:1450});
  assert.equal(hsaEstimate(example,true,6000).savings,1000);
});

test("bill review reconciles in pennies and does not double count deductible", () => {
  const bill = {charge:20000,allowed:14000,paid:8000,share:6000,deductible:5000,code:"99213"};
  assert.deepEqual(reconcile(bill,["99213"],6000),[]);
  assert.equal(reconcile({...bill,share:0},["99214"],6000).length,4);
});

test("break-even reports the first strict improvement and handles ties", () => {
  assert.equal(crossing([10,0],n=>[10,n]).n,11);
  assert.equal(crossing([0,0],()=>[1,1]),null);
});

test("the private clinic bundle covers the individual tables exactly", () => {
  const folder = new URL("king/data/", WA_DATA_URL);
  const load = f=>JSON.parse(readFileSync(new URL(f,folder)));
  const bundle = load("clinic-prices.json");
  const files = readdirSync(new URL("prices/",folder)).filter(f=>f.endsWith(".json"));
  assert.equal(Object.keys(bundle).length,files.length);
  for (const file of files) assert.deepEqual(bundle[file.slice(0,-5)],load("prices/"+file));
});

test("both plan years produce finite costs for every published service and medicine", async () => {
  const E = await import("../site/wa/king/engine.js");
  const load = file => JSON.parse(readFileSync(new URL("king/data/" + file+".json", WA_DATA_URL)));
  const {services, drugs, facility} = load("services");
  const items = new Map([...services,...drugs].map(it => [it.id,it]));
  for (const drug of drugs) if (drug.twin) drug.twinItem = items.get(drug.twin);
  for (const {plans,designs} of Object.values(load("plans"))) {
    for (const plan of plans) {
      assert.ok(Number.isFinite(E.fullPremium(plan,[27,25,5])));
      for (const item of items.values()) {
        const run = E.simulate(plan, designs[plan.design], [{item,qty:1}], {ages:[27],fees:facility,swap:false});
        assert.ok(Number.isFinite(run.owe) && run.owe >= 0, plan.id+" "+item.id);
        assert.ok(run.owe <= designs[plan.design].oop_max + run.uncovered + 0.01, plan.id+" "+item.id);
      }
    }
  }
});
