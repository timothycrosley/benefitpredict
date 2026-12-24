const assert = require('node:assert/strict');

async function checkFormulary(browser, origin) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  try {
    await page.route('**/us/rx-test', route => route.fulfill({
      contentType: 'text/html',
      body: '<input type="number" id="age" value="35"><input id="drug"><div id="drugStatus"></div><div id="drugChoices"></div><div id="drugPlans"></div>',
    }));
    await page.route('**/rx/products.json', route => route.fulfill({ json: require('../site/us/rx/products.json') }));
    await page.route('**/rx/FL.json', route => route.fulfill({ json: { test: 'fixture' } }));
    await page.route('**/rx/fixture.json', route => route.fulfill({ json: {
      year: 2027, sources: ['https://example.org/list.pdf'],
      rows: [['pantoprazole 20 mg', 0, '251872'], ['pantoprazole 40 mg', 1, '314200'],
        ['ibuprofen 600 mg', 0, '197806']],
      rules: [['GENERIC', '000', 'PDF page 41'], ['GENERIC', '001', 'PDF page 42']],
    } }));
    await page.goto(origin + '/us/rx-test');
    await page.evaluate(async () => {
      const rx = await import('./rx.js');
      const plan = { id: 'test', name: 'Test plan', issuer: 'Test', benefits: {}, links: {}, ded: [1000], max: [8000] };
      await rx.start('FL', 'fixture', 2027, [{ plan }], () => {});
    });
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.locator('#drugChoices button').first().click();
    assert.equal(await page.inputValue('#rxPrice'), '11.20');
    for (const number of [41, 42]) assert.equal(await page.locator('#drugPlans a[href$="#page=' + number + '"]').count(), 1);
    await page.selectOption('#rxStrength', { label: 'pantoprazole 40 MG Delayed Release Oral Tablet' });
    assert.equal(await page.inputValue('#rxPrice'), '11.13');
    assert.match(await page.innerText('#drugPlans'), /Quantity limit/);
    await page.fill('#drug', 'ibuprofen 600mg');
    await page.locator('#drugChoices button').first().click();
    assert.match(await page.innerText('#drugPlans'), /Choose your strength above/);
    await page.selectOption('#rxStrength', { label: 'ibuprofen 600 MG Oral Tablet' });
    assert.match(await page.innerText('#drugPlans'), /GENERIC/);
  } finally { await page.close(); }
}

async function checkOffline(browser, origin) {
  const context = await browser.newContext();
  context.setDefaultTimeout(10000);
  try {
    // Ignore unrelated fee files that are not part of the CI mirror. The
    // service worker takes over network routing while the download runs.
    await context.addInitScript(() => {
      const fetch = window.fetch.bind(window);
      window.fetch = (url, options) => {
        const path = new URL(url instanceof Request ? url.url : url, location.href).pathname;
        if (options?.cache === 'no-store' && /^\/releases\/(?:medicare-.*\/fees.json|wa-.*\.json\.gz)$/.test(path))
          return Promise.resolve(Response.json({}));
        return fetch(url, options);
      };
    });
    const page = await context.newPage();
    page.on('console', msg => { if (msg.text().includes('County download failed')) console.warn(msg.text()); });
    await page.goto(origin + '/wa/king/');
    await page.click('[data-mode=have]');
    await page.click('[data-confirm-plan]');
    await page.fill('#have-q', 'pantoprazole');
    const id = 'rx_pantoprazole_20_all';
    await page.click('#have-picker [data-item="' + id + '"]');
    await page.waitForSelector('#eob header h2:has-text("All strengths")');
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    await page.click('[data-save=one]');
    await page.waitForFunction(() => /Ready offline|Could not/.test(document.querySelector('#county-download [role=status]').textContent), null, { timeout: 30000 });
    assert.match(await page.innerText('#county-download'), /Ready offline/);
    const paths = await page.evaluate(async () => {
      const name = (await caches.keys()).find(n => n.startsWith('bp-wa-king-'));
      return (await (await caches.open(name)).keys()).map(r => new URL(r.url).pathname);
    });
    for (const path of ['/us/static-data.mjs', '/us/fill-price.mjs', '/us/rx/products.json']) {
      assert.ok(paths.some(p => p.endsWith(path)), path);
    }
    await page.close();
    await context.setOffline(true);
    const offline = await context.newPage();
    await offline.goto(origin + '/wa/king/?care');
    await offline.waitForSelector('#eob header h2:has-text("All strengths")');
  } finally { await context.close(); }
}

async function checkHomepage(browser, origin) {
  const page = await browser.newPage({viewport:{width:360,height:800}});
  page.setDefaultTimeout(8000);
  const requests = [];
  page.on('request', r => requests.push(r.url()));
  try {
    await page.goto(origin);
    const input = page.locator('#procedure');
    const panel = page.locator('#plan-visit');
    await page.waitForFunction(() => !!document.querySelector('#procedure').oninput);
    await input.fill('pantoprazole');
    await page.click('#matches button:has-text("All strengths"):has-text("Pharmacy estimate")');
    const prices = page.locator('#plot .values b');
    await page.waitForSelector('#caption:has-text("30 tablets")');
    assert.match(await page.innerText('#caption'), /All strengths.*30 tablets.*Before insurance/i);
    assert.match(await page.innerText('#sample'), /No negotiated pharmacy rates/);
    assert.equal(await page.locator('#result input:visible').count(),0);
    assert.equal(await page.innerText('#middle'),'Estimate');
    assert.deepEqual(await prices.allTextContents(), ['$11.13','$11.20','$11.28']);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth),360);
    await page.click('#plot .values button:first-child');
    assert.match(await page.innerText('#scope-note'), /40 MG/);
    await page.click('#plot .values button:last-child');
    assert.match(await page.innerText('#scope-note'), /20 MG/);
    await page.selectOption('#coverage-scope','market');
    assert.deepEqual(await prices.allTextContents(), ['$11.13','$11.20','$11.28']);
    await input.fill('pantoprazole 40mg');
    assert.equal(await page.locator('#matches button:has-text("All strengths")').count(),2);
    await page.click('#matches button:has-text("Protonix")');
    assert.deepEqual(await prices.allTextContents(), ['$436.15','$437.78','$439.40']);
    await input.fill('atorvastatin');
    await page.click('#matches button:has-text("atorvastatin 80 MG Oral Tablet")');
    assert.deepEqual(await prices.allTextContents(), Array(3).fill('$12.01'));
    assert.ok(!requests.some(url => /pantoprazole|atorvastatin|protonix/i.test(url)));
    await input.fill('Ozempic');
    await input.press('Enter');
    assert.equal(await panel.locator('input').inputValue(), '3');
    assert.match(await panel.innerText(), /Total mL/);
    await panel.locator('input').fill('1.5');
    assert.match(await panel.innerText(), /before insurance/);
    await page.click('#clear-procedure');
    assert.ok(await panel.isHidden());
    assert.equal(await page.locator('#plot .scale').evaluate(el => el.inert),false);
    await input.fill('99213');
    assert.match(await page.locator('#matches button').first().innerText(), /99213/);
    await page.evaluate(() => localStorage.setItem('benefitpredict.wa.king.v2', JSON.stringify({
      people:[{name:'Riley',selectedPlan:{kind:'market',year:2026,id:'38498WA0320010'}}],
    })));
    await page.reload();
    await page.waitForFunction(() => !!document.querySelector('#procedure').oninput);
    await input.fill('Ozempic');
    await page.click('#matches button:text("Ozempic 1 mg weekly")');
    await page.waitForSelector('#plan-visit:has-text("You pay ≈ $60")');
  } finally { await page.close(); }
}

module.exports = async (browser, origin) => {
  await checkHomepage(browser, origin);
  await checkFormulary(browser, origin);
  await checkOffline(browser, origin);
};
