import test from 'node:test';
import assert from 'node:assert/strict';
import { zipSuggestions } from '../site/us/zip-picker.mjs';

test('ZIP suggestions respect both exact plan and rating lists', () => {
  const data = zipSuggestions(
    [{ zips: ['94110', '94102'] }, { zips: ['94102', '10001'] }],
    { 94102: '4', 94110: '4', 94111: '4' },
    { 94122: [] },
  );
  assert.deepEqual(data.codes, ['94102', '94110']);
  assert.equal(data.needCenters, false);
});

test('countywide pricing can suggest Census areas, preserving leading zeroes and crossing ZIPs', () => {
  const data = zipSuggestions(
    [{ zips: null }, { zips: ['01003'] }],
    { '010': '1' },
    { '01001': [], '01002': [], '02101': [] },
  );
  assert.deepEqual(data.codes, ['01001', '01002', '01003']);
  assert.equal(data.listed.has('01001'), false);
  assert.equal(data.listed.has('01003'), true);
});

test('countywide plans with exact rating areas use those five-digit ZIPs', () => {
  const data = zipSuggestions([{}], { 99501: '1', 99502: '1' });
  assert.deepEqual(data.codes, ['99501', '99502']);
  assert.equal(data.needCenters, false);
});
