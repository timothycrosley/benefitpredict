'use strict';

// Local anonymous practice evidence only. No external resources are allowed.
const {chromium} = require('playwright');
const {pathToFileURL} = require('node:url');
const assert = require('node:assert/strict');
const file = pathToFileURL(process.argv[2]).href;
const states = 'AL AR AZ IA IN KS LA MI MO MS NC NE OH OK SC TN'.split(' ');
const widths = [1280, 360];

(async () => {
  const browser = await chromium.launch({headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 850}, serviceWorkers: 'block'});
    const blocked = [], errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.route('**/*', route => {
      if (route.request().url() === file && route.request().isNavigationRequest()) return route.continue();
      blocked.push(route.request().url());
      return route.abort();
    });
    await page.context().setOffline(true);
    await page.goto(file);
    await page.waitForSelector('#comparison', {timeout: 10000});
    await page.addScriptTag({path: require.resolve('axe-core/axe.min.js')});
    const values = id => page.locator('#' + id + ' option').evaluateAll(os => os.map(o => o.value));
    const prices = () => page.locator('#results .price').evaluateAll(os =>
      os.map(o => Math.round(100 * Number(o.textContent.replace(/[$,]/g, '')))).sort((a, b) => a - b));
    const load = async state => {
      await page.selectOption('#state', state);
      await page.waitForFunction(s => typeof active !== 'undefined' && active?.state === s &&
        !document.querySelector('#comparison').hidden, state, {timeout: 10000});
    };
    const audit = async label => {
      for (const width of widths) {
        await page.setViewportSize({width, height: 850});
        const issues = await page.evaluate(async () => {
          const report = await window.axe.run({runOnly: {
            type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
          }});
          return {
            overflow: document.documentElement.scrollWidth - innerWidth,
            violations: report.violations.map(v => [v.id, v.nodes.map(n => n.target)])
          };
        });
        assert.deepEqual(issues, {overflow: 0, violations: []}, label + ' at ' + width + ' ' + JSON.stringify(issues));
      }
    };
    assert.deepEqual(await values('state'), states);
    const panels = new Set();
    for (const state of states) {
      await load(state);
      const ids = await values('panel');
      assert.equal(ids.length, 1);
      panels.add(ids[0]);
      assert.equal(await page.locator('#modifier').inputValue(), '');
      assert.match(await page.locator('#sha').textContent(), /^[0-9a-f]{64}$/);
      assert.equal(await page.locator('#place').textContent(), '11');
      assert.ok((await prices()).length > 0);
      assert.ok((await prices()).every(p => Number.isSafeInteger(p) && p > 0));
      await audit(state);
    }
    assert.equal(panels.size, 16);
    await load('OH');
    await page.selectOption('#county', '39021');
    await page.selectOption('#plan', '41047OH0010025');
    for (const [code, plain, modified] of [['98940', 2188, 1930], ['98942', 4097, 4820]]) {
      await page.selectOption('#code', code);
      assert.equal(await page.locator('#modifier').inputValue(), '');
      assert.deepEqual(await prices(), [plain]);
      assert.ok(await page.isVisible('#anchor'));
      await page.selectOption('#modifier', 'AT');
      assert.deepEqual(await prices(), [modified]);
      assert.ok(await page.isHidden('#anchor'));
      assert.match(await page.locator('#results').innerText(), /Modifier required/i);
      await audit(code + ' AT');
      await page.selectOption('#modifier', '*');
      // A different biller for the same clinician must not leak into this scope.
      assert.deepEqual(await prices(), [plain, modified].sort((a, b) => a - b));
    }
    await page.locator('#source summary').click();
    assert.equal(await page.locator('#source a').count(), 0);
    await audit('OH source and all terms');
    await page.click('#reset');
    await page.waitForFunction(() => active?.state === 'AL');
    assert.equal(await page.locator('#modifier').inputValue(), '');
    assert.deepEqual(blocked, []);
    assert.deepEqual(errors, []);
    console.log({panels: panels.size, states: states.length, widths, blocked, errors});
  } finally {
    await browser.close();
  }
})().catch(e => {
  console.error(e);
  process.exitCode = 1;
});
