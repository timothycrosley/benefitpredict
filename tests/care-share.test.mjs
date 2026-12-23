import test from 'node:test';
import assert from 'node:assert/strict';
import {memberTerms, planShare} from '../site/care-share.js';

const wa = {design:'base', designs:{base:{
  deductible:1000, oop_max:2500, rules:{imaging:{coins:.2,ded:true}, pcp:{copay:30}},
  first:[{rows:['pcp'],count:1,copay:0}],
}}};
const plan = {kind:'market',year:2027,id:'A'};
const person = (paid, selectedPlan=plan) => ({selectedPlan,progressByYear:{2027:{paid}}});

test('prices are independent alternatives using saved balances for this member and year', () => {
  const p = person(950);
  p.progressByYear[2026] = {paid:2500};
  const share = planShare(wa,memberTerms(p,plan,[p],true));
  assert.deepEqual(share.estimate('73721',300),{owe:100,deductible:50,service:'Advanced imaging'});
  assert.equal(share.estimate('73721',300).owe,100);
  assert.equal(share.estimate('99213',90).owe,0);
  assert.equal(share.estimate('99213',90).owe,0);
  assert.equal(share.estimate('J3391',9000),null);
  assert.equal(share.estimate('85025',100),null);
});

test('family cap counts only the same marketplace plan and year', () => {
  const p = person(0);
  const others = [person(2500,{...plan,year:2026}),person(2500,{...plan,id:'B'}),
    {...person(2500),coverage:'workplace'}];
  const estimate = people => planShare(wa,memberTerms(p,plan,[p,...people],true)).estimate('73721',300).owe;
  assert.equal(estimate(others),300);
  assert.equal(estimate([...others,person(2500),person(2500)]),0);
});

test('national plan variants, exclusions and missing rules', () => {
  const base = {benefits:{'Primary care':'$25',Imaging:'Not covered'},ded:[500],max:[3000],
    variants:{'05':{benefits:{'Primary care':'$5'}}}};
  assert.equal(planShare(base).estimate('99213',150).owe,25);
  assert.equal(planShare(base,{variant:'05'}).estimate('99213',150).owe,5);
  assert.equal(planShare(base,{variant:'unknown'}).estimate('99213',150),null);
  assert.equal(planShare(base).estimate('73721',350).owe,350);
  assert.equal(planShare(base).estimate('85025',150),null);
});

test('use explicit benefit mappings before code ranges and allow plan-specific corrections', () => {
  const design = {...wa.designs.base,rules:{xray:{copay:30},specialist:{copay:55},pt:{copay:20}},visits:{pt:5}};
  const plan = {...wa,designs:{base:design}};
  const share = planShare(plan,{balances:[{visits:{pt:5}}]});
  assert.equal(share.estimate('95806',216.79).owe,30);
  assert.equal(share.estimate('95810',500).owe,30);
  assert.equal(share.estimate('95806',216.79,'specialist').owe,55);
  assert.equal(share.estimate('99395',150).owe,0);
  assert.equal(share.estimate('97110',110).limit,true);
  assert.equal(share.estimate('97110',110).owe,110);
  assert.equal(share.estimate('J3391',9000),null);
});

test('price the visit and facility together without changing the single-code estimate', () => {
  const design = {...wa.designs.base,rules:{surgery:{copay:50},facility:{copay:100}}};
  const share = planShare({...wa,designs:{base:design}});
  const item = {id:'example',benefit:'surgery',facility:'clinic',price:300};
  const result = share.visit(item,{clinic:{typical:500}});
  assert.equal(result.allowed,800);
  assert.equal(result.owe,150);
  assert.equal(share.estimate('10000',300,'surgery').owe,50);
});
