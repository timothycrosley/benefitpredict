// Check generated coverage summaries after deep links and in-place state changes.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

async function checkText(locator, expected, state) {
  await locator.waitFor({ state: 'visible' });
  const text = (await locator.innerText()).trim();
  assert.equal(text, expected, state);
  assert.doesNotMatch(text, /undefined|NaN|null/);
  assert.ok(await locator.evaluate(el => el.scrollWidth <= el.clientWidth + 1), state + ' coverage overflow');
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    for (const width of [360, 1280]) {
      const page = await browser.newPage({ viewport: { width, height: 850 } });
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.setDefaultTimeout(10000);
      await page.goto(origin + '/il/');
      const counts = JSON.parse(await page.locator('#coverageCounts').textContent());
      const rows = require('../scripts/combined_coverage.json').states;
      for (const code of ['IL', 'PA', 'ME']) {
        if (rows[code].plans) {
          assert.ok(counts[code].includes(rows[code].listings.toLocaleString('en-US') + ' county listings'));
        } else assert.match(counts[code], /reference/);
      }
      async function checkState(code) {
        await page.locator('#countyDirectory a[href*="/' + code.toLowerCase() + '/"]').first().waitFor();
        assert.equal(await page.inputValue('#state'), code);
        await checkText(page.locator('#stateCoverage'), counts[code], code);
      }
      await checkState('IL');
      for (const code of ['PA', 'ME', 'IL']) {
        await page.selectOption('#state', code);
        await checkState(code);
      }
      for (const code of ['PA', 'ME']) {
        await page.goto(origin + '/' + code.toLowerCase() + '/');
        await checkState(code);
      }
      await page.locator('#countyDirectory a').first().click();
      await page.locator('#stateCoverage').waitFor({ state: 'hidden' });
      await page.goto(origin + '/dc/');
      await checkText(page.locator('#stateCoverage'), counts.DC, 'DC');
      await page.goto(origin + '/wa/');
      await page.locator('[data-wa-counties] a').first().waitFor();
      const wa = page.locator('xpath=//comment()[normalize-space(.)="combined-coverage"]/following-sibling::p[1]');
      await checkText(wa, counts.WA, 'WA');
      assert.deepEqual(errors, []);
      await page.close();
      console.log('State coverage and navigation passed', width);
    }
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
