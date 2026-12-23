// Exercise a split build in Chromium. All requests stay on this machine.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve('build/us-static', process.argv[2] || 'review');
const origin = 'http://127.0.0.1:8123';
const r2 = 'https://data.benefitpredict.org';

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  const seen = [], errors = [];
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    page.setDefaultTimeout(7500);
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const key = url.pathname;
      if (url.origin === r2) {
        seen.push(key);
        if (!/^\/releases\/us-static-[a-f0-9]{64}\/us\/(places|basemaps|rx)\/[\w/-]+\.json$/.test(key)
            || url.search || request.headers().referer || request.headers().cookie) {
          errors.push('Unexpected release request');
          return route.abort();
        }
        return route.fulfill({ path: path.join(root, 'r2', key), headers: { 'Access-Control-Allow-Origin': origin } });
      }
      if (url.origin !== origin || /^\/us\/(places|basemaps|rx)\/.*\.json$/.test(key)) {
        errors.push('Unexpected origin or bundled data request');
        return route.abort();
      }
      const file = key.endsWith('/WA/king/data/meps.json')
        ? 'build/wa-site-r2/WA/king/data/meps.json'
        : path.join(root, 'pages', key, key.endsWith('/') ? 'index.html' : '');
      if (!fs.existsSync(file)) return route.fulfill({ status: 404 });
      return route.fulfill({ path: file });
    });
    await page.goto(origin + '/ca/los-angeles/#90012');
    await page.click('#cards article:first-child .plan > summary');
    await page.click('#cards article:first-child button[aria-label^="Find care for"]');
    await page.click('#directoryNote button');
    await page.waitForSelector('#countyMap .roads');
    await page.fill('#directoryOrigin', '90024');
    await page.waitForSelector('#directoryMiles:enabled');
    await page.goto(origin + '/ri/providence/#02903');
    await page.waitForSelector('#cards article');
    await page.click('[data-mode="medicines"]');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.waitForSelector('#drugChoices button');
    assert.match(await page.textContent('#drugChoices'), /pantoprazole/i);
    for (const category of ['places/centers', 'basemaps', 'rx']) {
      assert.ok(seen.some(key => key.includes('/us/' + category + '/')), category);
    }
    assert.ok(seen.every(key => !/90024|90012|02903|pantoprazole/i.test(key)));
    assert.deepEqual(errors, []);
    console.log('Candidate browser checks passed with', seen.length, 'local R2 responses');
  } finally {
    await browser.close();
  }
})();
