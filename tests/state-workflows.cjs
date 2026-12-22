// Exercise an actual county route in each market using the national calculator.
// Washington's separate calculator runs in browser.cjs.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const states = require('../site/us/data/states.json');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  const failures = [];
  try {
    for (const code of Object.keys(states).filter((code) => code !== 'WA')) {
      const page = await browser.newPage();
      page.setDefaultTimeout(8000);
      page.on('pageerror', (error) => failures.push([code, error.message]));
      try {
        await page.goto(origin + '/' + code.toLowerCase() + '/');
        await page.waitForSelector('#countyDirectory a, #zip:visible, #workspace:visible, #historicalGate:visible');
        if (await page.isVisible('#countyDirectory a'))
          await page.locator('#countyDirectory a').first().click();
        await page.waitForSelector('#zip:visible, #workspace:visible, #historicalGate:visible');
        if (await page.isVisible('#zip')) {
          await page.locator('#zipList button').first().click();
          await page.waitForSelector('#workspace:visible, #historicalGate:visible');
        }
        if (await page.isVisible('#historicalGate')) {
          await page.waitForSelector('#standardDesigns[open], #currentPremiums[open]');
          await page.click('#toggleHistorical');
        }
        await page.waitForSelector('#results');
        for (const mode of ['results', 'estimate', 'directory', 'medicines', 'guide']) {
          await page.click('[data-mode="' + mode + '"]');
          await page.waitForSelector('#' + mode);
          if (mode === 'directory')
            await page.waitForFunction(() =>
              /Showing|No provider/.test(document.querySelector('#clinicNotice').textContent),
            );
          for (const width of [360, 1360]) {
            await page.setViewportSize({ width, height: 850 });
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
