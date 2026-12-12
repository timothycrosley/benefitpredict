import assert from 'node:assert/strict';
import test from 'node:test';
import { localPlans, price, sortBy } from '../site/us/compare.mjs';

const plan = {
  id:'one', rates:{1:[50025],2:Array.from({length:47},(_,i)=>40000+i)},
  examples:[2000,null,500], ded:[1200,300], max:[5000,1000],
};

test('Uses exact monthly cents, adds one care example and combines separate spending limits',()=>{
  const row = price(plan,'1',40,0);
  assert.equal(row.total,800300);
  assert.equal(row.max,6000);
  assert.equal(row.ded,1200);
  assert.equal(price(plan,'2',18,-1).premium,40000);
  assert.equal(price(plan,'2',82,-1).premium,40046);
});

test('Does not substitute another area or treat missing examples as free',()=>{
  const noRate = price(plan,'3',40,0);
  const noExample = price(plan,'1',40,1);
  assert.equal(noRate.total,null);
  assert.equal(noExample.total,null);
  assert.equal([noRate,noExample,price(plan,'1',40,2)].sort(sortBy('total'))[0].total,650300);
});

test('ZIP prefixes select prices and complete ZIPs restrict partial county plans',()=>{
  const partial = {...plan,zips:['90012']};
  const find = zip=>localPlans([plan,partial],{'900':'1','910':'2'},zip,40,-1);
  assert.equal(find('90012').length,2);
  assert.equal(find('90013').length,1);
  assert.equal(find('91001')[0].premium,40022);
  assert.deepEqual(find('900'),[]);
  assert.deepEqual(find('98101'),[]);
});
