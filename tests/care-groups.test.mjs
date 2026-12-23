import test from 'node:test';
import assert from 'node:assert/strict';
import { priceType, selectRanges } from '../site/care-groups.js';

test('keep fee schedules and derived prices separate even for facility rows', () => {
  assert.equal(priceType('fee schedule','facility'),'fee');
  assert.equal(priceType('negotiated','primary'),'negotiated');
  assert.equal(priceType('negotiated','facility'),'facility');
  assert.equal(priceType('derived','facility'),'derived');
  assert.equal(priceType('unspecified','primary'),null);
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
