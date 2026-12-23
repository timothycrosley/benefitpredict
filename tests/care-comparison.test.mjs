import test from 'node:test';
import assert from 'node:assert/strict';
import {localComparison} from '../site/care-comparison.js';

const rows = [1,100,140,180,50000].map((price,pid) => ({
  pid, price, name:'Practice ' + pid, code:'73721', county:'53033',
  kind:'negotiated', network:'A', role:'imaging', modifier:'', snapshot:'2026-12',
}));

test('compare actual prices near the quartiles and ignore extreme endpoints', () => {
  const pair = localComparison([...rows].reverse());
  assert.deepEqual(pair,{low:rows[1],high:rows[3],count:5});
  assert.equal(localComparison(rows.map(r => ({...r,price:100+r.pid}))),null);
});

test('never fill a short comparison group with unrelated, ambiguous or unverified prices', () => {
  for (const change of [{county:'53035'},{code:'99213'},{network:'B'},{role:'facility'},
    {modifier:'26'},{snapshot:'2026-11'},{kind:'fee'},{kind:'derived'},{schedule:true},
    {name:'Practice 1'},{pid:null}]) {
    assert.equal(localComparison([...rows.slice(0,4),{...rows[4],...change}]),null);
  }
  assert.equal(localComparison([...rows,{...rows[1],price:125}]),null);
  assert.equal(localComparison([...rows,...rows]).count,5);
});
