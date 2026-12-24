// Walk the shared calculator on a real county route in all 51 markets.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const checkPrices = require('./price-bars.cjs');
const states = require('../site/us/data/states.json');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  const failures = [];
  try {
    assert.equal(Object.keys(states).length, 51);
    for (const code of Object.keys(states)) {
      const page = await browser.newPage();
      page.setDefaultTimeout(8000);
      page.on('pageerror', (error) => failures.push([code, error.message]));
      try {
        await page.goto(origin + '/' + code.toLowerCase() + '/');
        await page.waitForSelector('.directory a, #zip:visible, #workspace:visible, #historicalGate:visible');
        if (await page.isVisible('.directory a')) {
          await page.waitForSelector('#state option[value="WA"]', {state: 'attached'});
          assert.equal(await page.inputValue('#state'), code);
          await page.locator('.directory a').first().click();
        }
        await page.waitForSelector('#zip:visible, #workspace:visible, #historicalGate:visible');
        if (await page.isVisible('#zip')) {
          await page.locator('#zipList button').first().click();
          await page.waitForSelector('#workspace:visible, #historicalGate:visible');
        }
        if (await page.isVisible('#historicalGate')) {
          await page.waitForSelector('#standardDesigns[open], #currentPremiums[open]');
          await page.click('#toggleHistorical');
        }
        await page.waitForSelector('#results:visible, #choose:visible');
        await page.waitForSelector('#person-name:enabled');
        // Every county, including those with limited pricing, uses the
        // same controls. Capability-specific panels may add fields.
        assert.equal(await page.innerText('#calculator-title'), 'What could care cost?');
        for (const selector of [
          '.top .brand', '#household-bar #income', '#member-editor #person-age',
          '#workspace > .mode-toolbar', '.shopping-editor #care-h', '.shopping-editor #keep-h',
          '.shopping-results .plan-controls', '.estimate .have-plan-summary',
          '#my-plan .selected-banner', '#my-plan #plan', '.care-directory .map-fields',
          '.care-directory .map-grid .location-list',
        ]) assert.equal(await page.locator(selector).count(), 1, code + ' ' + selector);
        const buttons = page.locator('.modes [data-mode]');
        assert.equal(await buttons.count(), 3);
        await buttons.first().focus();
        await page.keyboard.press('ArrowRight');
        assert.ok(await buttons.nth(1).evaluate(button => document.activeElement === button));
        await page.keyboard.press('Home');
        assert.ok(await buttons.first().evaluate(button => document.activeElement === button));
        const modes = await page.locator('.modes [data-mode], #extraModes [data-mode]')
          .evaluateAll(items => items.map(item => item.dataset.mode));
        assert.deepEqual(modes.slice(0, 3), code === 'WA' ? ['choose', 'have', 'find'] :
          ['results', 'estimate', 'directory']);
        assert.deepEqual(modes.slice(3), ['medicines', 'guide']);
        assert.equal(await page.locator('#coverage-tools, #publicGuide, #publicIncome').count(), 0);
        for (const mode of modes) {
          await page.click('[data-mode="' + mode + '"]');
          await page.waitForSelector('#' + mode);
          // The selector is populated lazily when entering Estimate costs.
          if (mode === 'have' || mode === 'estimate')
            await page.waitForSelector('.estimate .have-plan-select');
          if (mode === 'guide')
            await page.waitForSelector('#guide .toolControls #guidePlan');
          if (mode === 'medicines')
            await page.waitForSelector('#medicines .toolControls #drug');
          if (mode === 'directory')
            await page.waitForFunction(() =>
              /Showing|No provider/.test(document.querySelector('#clinicNotice').textContent),
            );
          for (const width of [360, 768, 1360]) {
            await page.setViewportSize({ width, height: 850 });
            if (mode === modes[0]) {
              const prices = await checkPrices(page);
              if (await page.isVisible('.best')) assert.ok(prices.count, code + ' featured plan has no price bar');
              // Four reference catalogs have premiums and limits but no visit rules.
              if (['CT', 'MA', 'ME', 'VA'].includes(code)) {
                assert.ok(prices.count && !prices.complete && await page.isHidden('#presets'));
                assert.match(await page.innerText('.best .rl-est'), /Care excluded/);
              } else if (code === 'CO') {
                assert.ok(prices.complete && await page.isHidden('.best'));
                assert.match(await page.locator('.range-note').first().innerText(), /Care costs only/);
              } else {
                assert.ok(prices.complete, code + ' missing care projection');
              }
            }
            const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
            assert.ok(overflow <= 1, mode + ' overflow ' + overflow + 'px at ' + width);
          }
        }
        console.log(code, 'passed');
      } catch (error) {
        failures.push([code, page.url(), error.message]);
      } finally {
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
  assert.deepEqual(failures, []);
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
