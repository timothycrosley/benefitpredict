import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { chromium } from 'playwright';
import { createOverlay } from './server.mjs';

const axe = createRequire(import.meta.url).resolve('axe-core/axe.min.js');
const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
const servers = [];
async function open(enabled, path, fail = false) {
  const server = createOverlay(enabled);
  servers.push(server);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const page = await browser.newPage({ viewport: { width: 360, height: 800 }, serviceWorkers: 'block' });
  await page.clock.setFixedTime(new Date('2026-12-12T20:00:00Z'));
  page.setDefaultTimeout(10000);
  const errors = [], requests = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    requests.push(url);
    if (url.origin !== origin || (fail && url.pathname.endsWith('.wasm'))) return route.abort();
    return route.continue();
  });
  await page.goto(origin + path);
  await page.waitForSelector(path.startsWith('/wa/') ? '.best h2' : '#results article');
  assert.deepEqual(errors, []);
  assert.equal(requests.some(u => u.pathname.startsWith('/candidate/')), false);
  const panel = page.locator('#bp-candidate');
  if (enabled) await panel.locator('summary').click();
  else assert.equal(await panel.count(), 0);
  return { page, panel, requests, errors };
}
async function audit(page) {
  await page.addScriptTag({ path: axe });
  const result = await page.evaluate(async () => ({
    overflow: document.documentElement.scrollWidth - innerWidth,
    problems: (await window.axe.run('#bp-candidate', { runOnly: {
      type: 'tag', values: ['wcag2a','wcag2aa','wcag21aa'],
    }})).violations.map(v => [v.id, v.nodes[0].target]),
  }));
  assert.deepEqual(result, { overflow: 0, problems: [] });
}
try {
  const home = createOverlay(true);
  servers.push(home);
  await new Promise(resolve => home.listen(0, '127.0.0.1', resolve));
  const pageHome = await browser.newPage({ viewport: { width: 360, height: 800 } });
  await pageHome.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await pageHome.goto('http://127.0.0.1:' + home.address().port + '/');
  await pageHome.waitForSelector('#pricing-sdk');
  assert.equal(await pageHome.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
  await pageHome.close();
  for (const path of ['/wa/king/', '/us/#AR/05007']) {
    const legacy = await open(false, path);
    await legacy.page.close();
    const { page, panel, requests, errors } = await open(true, path);
    const start = requests.length;
    await panel.getByRole('button').click();
    await page.waitForSelector('#bp-candidate:is([data-engine=wasm],[data-engine=failed])');
    const status = await panel.getByRole('status').innerText();
    console.log(path, status);
    assert.equal(await panel.getAttribute('data-engine'), 'wasm');
    assert.match(status, /\. 0 gross premium differences/);
    assert.equal(await panel.locator('li').count(), 5);
    assert(requests.slice(start).some(url => url.pathname.endsWith('.wasm')));
    assert(requests.slice(start).filter(url => url.pathname.startsWith('/candidate/')).every(u => !u.search && !u.hash));
    await audit(page);
    await page.setViewportSize({ width: 1260, height: 840 });
    // WA deliberately enters care-only mode on the offline event. Exercise
    // cached calculations with every new request blocked, then test that mode.
    await page.route('**/*', route => route.abort());
    if (!await panel.evaluate(el => el.open)) await panel.locator('summary').click();
    if (path.startsWith('/wa/')) await panel.getByRole('checkbox').check();
    await panel.getByRole('button').click();
    await page.waitForSelector('#bp-candidate[data-engine=wasm]');
    await audit(page);
    console.log(path, 'network blocked', await panel.getByRole('status').innerText());
    if (path.startsWith('/wa/')) {
      assert.match(await panel.getByRole('status').innerText(), /[1-9]\d* complete/);
      await page.context().setOffline(true);
      await panel.waitFor({ state: 'hidden' });
    }
    assert.deepEqual(errors, []);
    await page.close();
  }
  for (const path of ['/us/#VT/50001', '/us/#NY/36081']) {
    const {page, panel, errors} = await open(true, path);
    for (const tier of ['0','1','2','3','4','5','6','7']) {
      await page.locator('#tier').selectOption(tier);
      if (!await panel.evaluate(el => el.open)) await panel.locator('summary').click();
      await panel.getByRole('button').click();
      await page.waitForSelector('#bp-candidate[data-engine=wasm]');
      const text = await panel.getByRole('status').innerText();
      assert.match(text, / 0 gross premium differences/);
      assert.match(text, /[1-9]\d* complete/);
      console.log(path, tier, text);
    }
    assert.deepEqual(errors, []);
    await page.close();
  }
  const broken = await open(true, '/wa/king/', true);
  await broken.panel.getByRole('button').click();
  await broken.page.waitForSelector('#bp-candidate[data-engine=failed]');
  assert.match(await broken.panel.getByRole('status').innerText(), /JavaScript calculator is still active/);
  assert.equal(await broken.panel.locator('li').count(), 0);
  assert(await broken.page.locator('.best h2').isVisible());
  console.log('Blocked WASM surfaced explicitly with working legacy results');
} finally {
  await browser.close();
  for (const server of servers) server.close();
}
