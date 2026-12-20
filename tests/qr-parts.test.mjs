import {test} from 'node:test';
import assert from 'node:assert/strict';
import {frames,collector} from '../site/wa/king/qr-parts.js';

const batch = {id:'a'.repeat(43),expires:Date.now()+500000,secret:'b'.repeat(43),encoded:'xyz'.repeat(7282)};
test('a large transfer can recover missed codes and ignores duplicates, other counties and early keys',()=>{
  const [key,...data]=frames('king',batch);
  assert.equal(data.length,50);
  const read=collector('king');
  assert.equal(read(key),undefined);
  assert.equal(read(data[3].replace('king','pierce')),undefined);
  assert.equal(read(data[3]).count,1);
  assert.equal(read(data[3]),undefined);
  assert.equal(read(data[2].replace(batch.id,'c'.repeat(43))),undefined);
  assert.equal(read(key),undefined);
  for (const frame of data.slice(1).reverse()) read(frame);
  assert.equal(read(key),undefined);
  assert.equal(read(data[0]).count,50);
  assert.deepEqual(read(key),batch);
});
test('invalid and expired codes cannot start a transfer',()=>{
  const read=collector('king');
  const old=frames('king',{...batch,expires:Date.now()-1});
  for(const value of [old[1],null,'',':','BP1:king:','a'.repeat(601),'https://example.com']) assert.equal(read(value),undefined);
  const small={...batch,encoded:'x'.repeat(200)};
  const [key,data]=frames('king',small);
  assert.equal(read(data).size,1);
  assert.deepEqual(read(key),small);
});
