// Run against the local preview. CDP supplies Chrome's parsed manifest.
// Opening its start URL exercises the receiver, not the OS install UI.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const root = (process.env.TEST_ORIGIN || 'http://127.0.0.1:8123') + '/install-test/';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const profile = await browser.newContext({viewport:{width:390,height:810}});
    const isolated = await browser.newContext();
    const leaked = [];
    for (const context of [profile,isolated]) {
      context.on('request', req => {
        if (req.url().startsWith('http') && (/probe\.|Example|#/.test(req.url()) || req.method() !== 'GET')) leaked.push(req.method());
      });
    }
    // Household and preference storage must remain untouched by the test.
    for (const context of [profile,isolated]) {
      await context.addInitScript(() => {
        for (const key of ['localStorage','sessionStorage']) {
          Object.defineProperty(window, key, {get() { throw Error('Unexpected storage access'); }});
        }
      });
    }
    const source = await profile.newPage();
    source.setDefaultTimeout(5000);
    const cdp = await profile.newCDPSession(source);
    const shared = await profile.newPage();
    const separate = await isolated.newPage();
    for (const page of [shared,separate]) {
      await page.addInitScript(() => Object.defineProperty(navigator,'standalone',{value:true}));
    }
    async function check(page, url, result) {
      await page.goto('about:blank');
      await page.goto(url);
      await page.locator('#result').filter({hasNotText:'Checking'}).waitFor({timeout:5000});
      assert.equal(await page.innerText('#result'),result);
      assert.equal(new URL(page.url()).hash,'');
    }
    for (const format of ['blob','data']) for (const size of [512,4096,16384]) {
      await source.goto(root + '?size=' + size + '&format=' + format);
      await source.waitForSelector('#steps');
      const manifest = await cdp.send('Page.getAppManifest');
      assert.deepEqual(manifest.errors,[]);
      const {start_url, name} = JSON.parse(manifest.data);
      assert.equal(manifest.manifest.startUrl,start_url);
      assert.match(manifest.manifest.display,/^k?standalone$/i);
      assert.equal(manifest.manifest.scope,root);
      assert.ok(await source.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      assert.ok(start_url.startsWith(root + '?launch#probe.'));
      assert.equal(name.replace('BP ','Test '),await source.innerText('#result'));
      assert.ok(!start_url.includes('Example'));
      await check(shared,start_url,'Sample restored');
      await check(separate,start_url,'Fragment intact · Key missing');
      await check(shared,start_url.slice(0,-10),'Fragment incomplete');
      console.log(format, size, 'bytes passed');
    }
    await check(shared,root + '?launch','Fragment missing');
    await check(shared,root,'Install page reopened');
    assert.deepEqual(leaked,[]);
    assert.deepEqual(await profile.cookies(),[]);
  } finally { await browser.close(); }
})();
