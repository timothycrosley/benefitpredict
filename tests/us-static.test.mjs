import assert from 'node:assert/strict';
import test from 'node:test';
import { staticData, staticURL } from '../site/us/static-data.mjs';

test('national static requests stay in the pinned public release', async t => {
  const release = 'us-static-' + 'a'.repeat(64);
  const dataset = {};
  t.mock.method(globalThis, 'fetch', async (url, settings) => ({ url, settings }));
  const previous = { document: globalThis.document, location: globalThis.location };
  t.after(() => Object.assign(globalThis, previous));
  globalThis.document = { body: { dataset } };
  globalThis.location = new URL('https://benefitpredict.org/tx/harris/');
  assert.equal(staticURL('prices/index.json'), './prices/index.json');
  dataset.usRelease = release;
  assert.equal(staticURL('data/states.json'), './data/states.json');
  const signal = new AbortController().signal;
  const path = 'prices/networks/groups/sample/48201.json';
  const { url, settings } = await staticData(path, signal);
  assert.equal(url, 'https://data.benefitpredict.org/releases/' + release + '/us/' + path);
  assert.deepEqual(settings, { signal, credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error' });
  for (const name of ['prices/../foo.json', 'rx/p.json?q=123', 'rx/a#x.json', 'data/%2F.json', 'other/a.json'])
    assert.throws(() => staticURL(name));
  globalThis.location = new URL('http://127.0.0.1:8123/us/');
  assert.equal(staticURL(path), location.origin + '/releases/' + release + '/us/' + path);
  dataset.usRelease = '../invalid';
  assert.throws(() => staticURL(path));
});
