// Requires the frozen marketplace release via wa_site_r2.py serve --candidate.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';
assert.match(origin, /^http:\/\/(?:127\.0\.0\.1|localhost):\d+$/);

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    for (const width of [390, 1280]) {
      const page = await browser.newPage({
        viewport: { width, height: 900 }, reducedMotion: 'reduce', serviceWorkers: 'block',
      });
      const errors = [], requests = [];
      page.on('pageerror', e => errors.push(e.message));
      page.setDefaultTimeout(12000);
      await page.clock.setFixedTime(new Date('2026-12-26T20:00:00Z'));
      await page.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.origin === origin) return route.continue();
        if (url.origin !== 'https://data.benefitpredict.org' || !url.pathname.startsWith('/releases/'))
          return route.abort();
        requests.push(url.pathname);
        const response = await page.request.get(origin + url.pathname, { maxRedirects: 0 });
        return route.fulfill({ response, headers: { 'access-control-allow-origin': origin } });
      });
      await page.goto(origin + '/us/#AZ/04013');
      await page.waitForSelector('#cards article');
      await page.click('[data-mode=estimate]');
      await page.selectOption('#billPlan', '40702AZ0060016');
      await page.click('#unit-prices summary');
      await page.waitForFunction(() => document.querySelector('#unit-status').textContent.includes('billing codes with prices'));
      await page.fill('#unit-query', '73721');
      await page.click('#unit-search');
      await page.fill('#code-clinic-q', 'Pratt Urology');
      await page.locator('[data-code-pid]').filter({ hasText: 'PEORIA' }).filter({ hasText: '$350.64' }).click();
      assert.equal(await page.inputValue('#unit-value'), '350.64');
      assert.ok(await page.isEnabled('#unit-apply'));
      const warning = /inpatient billing.*Outpatient prices may differ.*part of a stay/i;
      assert.match(await page.innerText('#unit-label'), warning);
      await page.click('#unit-apply');
      assert.equal(await page.inputValue('#allowed'), '350.64');
      const note = await page.innerText('#rateUsed');
      assert.match(note, warning);
      assert.match(note, /73721.*Practice estimate.*Pratt Urology.*participation unverified/i);
      assert.ok(requests.some(p => /\/AZ\/part-\d+\.json\.gz$/.test(p)));
      assert.deepEqual(errors, []);
      await page.close();
      console.log('Restored Maricopa 73721 transfer and setting caveat passed', width);
    }
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
