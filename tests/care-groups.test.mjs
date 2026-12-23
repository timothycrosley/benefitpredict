import test from 'node:test';
import assert from 'node:assert/strict';
import { priceType, selectRanges } from '../site/care-groups.js';

test('classify each service in a mixed schedule and exclude unsupported sources', () => {
  const mixed = {related:{99213:[1],99214:[2]},feeCodes:['99213']};
  assert.equal(priceType(mixed,'99213'),'fee');
  assert.equal(priceType(mixed,'99214'),'negotiated');
  assert.equal(priceType({...mixed,benchmarkOnly:true},'99213'),null);
  assert.equal(priceType({...mixed,facilityOnly:true},'99214'),null);
  assert.equal(priceType({...mixed,facilityOnly:true,inpatientVerified:true},'99214'),'facility');
  assert.equal(priceType({...mixed,derived:true},'99214'),'derived');
  assert.equal(priceType(mixed,'85025'),null);
});

test('choose one type per geography and never substitute when explicitly filtered', () => {
  const tables = {
    fee:{US:{count:9},MA:{count:8},ME:{count:1}},
    negotiated:{US:{count:7}},
    facility:{US:{count:3},MA:{count:3}},
  };
  const auto = selectRanges(tables,'');
  assert.deepEqual(auto.US,{kind:'negotiated',count:7});
  assert.deepEqual(auto.MA,{kind:'fee',count:8});
  const facility = selectRanges(tables,'facility');
  assert.deepEqual(facility.MA,{kind:'facility',count:3});
  assert.equal(facility.ME,undefined);
  assert.deepEqual(selectRanges(tables,'derived'),{});
});
