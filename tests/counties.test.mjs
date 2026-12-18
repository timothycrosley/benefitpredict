import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { compareCounty, insurers, services } from "../site/wa/compare.js";
import { fullPremium } from "../site/wa/king/engine.js";

import { WA_DATA_URL } from "./wa-data-root.mjs";

const read = name => JSON.parse(readFileSync(new URL("data/"+name+".json", WA_DATA_URL)));
const filings = read("filings"), benefits = read("benefits"), drugs = read("drugs"), places = read("places");
const household = {ages:[27],size:1,income:null};
const quote = id => ({item:{id,benefit:id,price:500},qty:1});

test("all 39 markets use their own age rates, issuer identities and statewide benefits",()=>{
  for (const [county,plans] of Object.entries(filings.counties)) {
    assert.ok(places.counties[county].length, county);
    const {rows} = compareCounty(filings,benefits,county,household,Object.keys(services).map(quote));
    assert.equal(rows.length,plans.length,county);
    for (const row of rows) {
      assert.ok(insurers[row.plan.carrier]);
      assert.equal(row.monthly,row.plan.premiums[13]);
      assert.ok(Number.isFinite(row.total) && row.total >= row.monthly*12-0.01,row.plan.id);
      assert.ok(row.run.owe<=row.design.oop_max, row.plan.id);
      assert.ok(drugs.plans[row.plan.id] || drugs.directories[row.plan.carrier]);
    }
  }
  assert.throws(()=>compareCounty(filings,benefits,"Unknown",household));
});

test("Silver benchmark uses each county and families get the child premium cap",()=>{
  const family = {ages:[34,39,12,10,8,5],size:6,income:85000};
  const credits = new Set();
  for (const county of Object.keys(filings.counties)) {
    const plans = filings.counties[county];
    assert.equal(fullPremium(plans[0],family.ages),fullPremium(plans[0],family.ages.slice(0,-1)));
    const {help,rows} = compareCounty(filings,benefits,county,family);
    assert.equal(help.kids,4);
    credits.add(help.credit);
    for (const row of rows) {
      assert.ok(row.monthly>=0);
      if (row.stateSavings) assert.ok(row.plan.standard && ["Gold","Silver"].includes(row.plan.metal));
      if (row.silver && row.info.csr==="standard") assert.equal(row.design,benefits.designs["silver"+help.csr]);
    }
  }
  assert.ok(credits.size>5);
});

test("missing facility or absent cost share never yields a free surgery estimate",()=>{
  const estimate = (items,data=benefits)=>compareCounty(filings,data,"Clark",household,items)
    .rows.find(row=>row.plan.id==="23371WA1760003");
  const incomplete=estimate([quote("surgery")]);
  assert.equal(incomplete.total,null);
  assert.equal(incomplete.needsFacility,true);
  assert.equal(estimate([quote("surgery"),quote("facility")]).run.owe,350);
  assert.equal(estimate([quote("pcp")],{...benefits,plans:{}}).total,null);
});

test("no King prices or assumed drug coverage for related issuers",()=>{
  assert.equal(Object.keys(drugs.plans).length,73);
  const key = "regence_or@2027";
  assert.match(drugs.lists[key], /Metallic_CC[.]pdf$/);
  for (const [county,plans] of Object.entries(filings.counties)) {
    for (const plan of plans) {
      if (plan.carrier==="kaiser_nw") assert.equal(drugs.plans[plan.id],undefined);
      assert.equal(drugs.plans[plan.id]===key,county==="Clark" && plan.carrier==="regence_or");
    }
  }
  assert.equal(drugs.drugs.find(d=>d.id==="rx_pantoprazole_20").on[key],"1");
  assert.equal(drugs.drugs.find(d=>d.name==="Ozempic 1 mg weekly").on[key],"2pq|1 pen/28 days");
  assert.equal(drugs.drugs.find(d=>d.id==="rx_pantoprazole_20").on["lifewise@2027"],"1");
  assert.ok(drugs.drugs.every(d=>!Object.hasOwn(d,"price")));
});
