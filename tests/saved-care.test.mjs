import {test} from 'node:test';
import assert from 'node:assert/strict';
import {clinicWatch,codeWatch,cleanWatches,watchKey} from '../site/wa/king/saved-care.js';
import {reviewDownload} from '../site/wa/king/coverage-changes.js';

const plan={id:'P',carrier:'C',net:'N',name:'Plan'};
const service={id:'S',name:'Example visit',codes:['12345'],per:'visit'};
const watch=clinicWatch(plan,2027,service,'Group',{price:100});
function data(price) {
  return {
    plans:{2027:{plans:[plan]}},extra:{},meta:{carriers:[{id:'N'},{id:'B'}]},
    clinics:[{n:'Group'},{n:'Other'}],services:{services:[service],drugs:[]},
    clinicPrices:async()=>({S:[[0,price,99,155],[1,888,888,0]]})
  };
}
const person={id:'a',coverage:'market',selectedPlan:{kind:'market',id:'P',year:2027},savedCare:[watch]};
const review=(after,p=person,only=null)=>reviewDownload(data(100),after,[p],'King',only);
test('strict threshold in cents, with no cross-person or cross-plan alerts',async()=>{
  for(const price of [65,100,119.99,120]) assert.deepEqual((await review(data(price))).changes,[]);
  const result=await review(data(120.01));
  assert.equal(result.changes[0].kind,'price');
  assert.equal(result.changes[0].prior,10000);
  assert.equal(result.changes[0].current,12001);
  assert.deepEqual((await review(data(130),person,'b')).changes,[]);
  for(const patch of [{year:2026},{plan:'P2'}]) {
    assert.deepEqual((await review(data(130),{...person,savedCare:[{...watch,...patch}]})).changes,[]);
  }
  assert.deepEqual((await review(data(130),{...person,coverage:'workplace'})).changes,[]);
});
test('row and network reordering, missing prices and fallback estimates',async()=>{
  const next=data(100);
  next.meta.carriers.reverse();
  next.clinics.reverse();
  next.clinicPrices=async()=>({S:[[0,900,900,0],[1,700,100,0]]});
  assert.deepEqual((await review(next)).changes,[]);
  assert.equal((await review(data(0))).changes[0].kind,'missing-price');
  assert.deepEqual((await reviewDownload(data(0),data(500),[person],'King')).changes,[]);
  assert.equal(clinicWatch(plan,2027,service,'Group',{est:{},price:100}),null);
  assert.equal(clinicWatch(plan,2027,service,'Group',{blueCard:true,price:100}),null);
});
test('a different billing period or bundle cannot produce a price spike',async()=>{
  for(const patch of [{per:'month'},{codes:['54321']},{quantity:3}]) {
    const next=data(300);
    next.services.services=[{...service,...patch}];
    assert.equal((await review(next)).changes[0].kind,'missing-price');
  }
  assert.deepEqual(cleanWatches([{},null,{...watch,price:-10}]),[]);
  assert.equal(watchKey(cleanWatches([watch])[0]),watchKey(watch));
});
test('billing codes compare the same city, role, mode, network and negotiated basis',async()=>{
  const row={pid:9,name:'Group',city:'Seattle',network:'commercial',basis:'negotiated',role:'professional',mode:'office',minPrice:100};
  const w=codeWatch(plan,2027,'12345',row);
  const snapshot=r=>({...data(99),codes:{lookup:async()=>({found:true,network:'commercial',rows:[r]})}});
  const check=async patch=>(await reviewDownload(snapshot(row),snapshot({...row,pid:1,minPrice:150,...patch}),[{...person,savedCare:[w]}],'King')).changes[0].kind;
  assert.equal(await check({}),'price');
  for (const patch of [{city:'Renton'},{mode:'other'},{basis:'derived'},{role:'facility'},{network:'other'}]) {
    assert.equal(await check(patch),'missing-price');
  }
});
