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
    const leaked = [], requests = [], keys = [];
    for (const context of [profile,isolated]) {
      context.on('request', req => {
        if (!req.url().startsWith('http')) return;
        if (/cookie1\.|cookie-worker\.js\/probe|Example|#/.test(req.url()) || req.method() !== 'GET') leaked.push(req.method());
        requests.push(req.allHeaders().then(headers => JSON.stringify([req.url(),headers])));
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
      await source.locator('#result').filter({hasNotText:'Checking'}).waitFor();
      assert.ok(await source.isVisible('#steps'),await source.innerText('#result'));
      const manifest = await cdp.send('Page.getAppManifest');
      assert.deepEqual(manifest.errors,[]);
      const {start_url, name} = JSON.parse(manifest.data);
      assert.equal(manifest.manifest.startUrl,start_url);
      assert.match(manifest.manifest.display,/^k?standalone$/i);
      assert.equal(manifest.manifest.scope,root);
      assert.ok(await source.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      assert.ok(start_url.startsWith(root + '?launch#cookie1.'));
      assert.equal(name.replace('BP ','Test '),await source.innerText('#result'));
      assert.ok(!start_url.includes('Example'));
      const cookies = await profile.cookies();
      assert.equal(cookies.length,1);
      const [cookie] = cookies;
      assert.ok(cookie.secure && cookie.sameSite==='Strict');
      assert.equal(cookie.path,new URL(root).pathname+'cookie-worker.js/probe/'+name.slice(3)+'/');
      assert.ok(cookie.expires > Date.now()/1000 && cookie.expires <= Date.now()/1000+601);
      keys.push(cookie.value);
      assert.ok(!manifest.data.includes(cookie.value));
      assert.equal(await source.evaluate(() => document.cookie),'');
      await check(separate,start_url,'Fragment intact · Cookie missing');
      // Model the installation copy explicitly. Only a real phone can test
      // whether WebKit includes a cookie scoped to another path.
      await isolated.addCookies(cookies);
      await check(separate,start_url.slice(0,-10),'Fragment incomplete');
      await check(separate,start_url,'Cookie handoff succeeded');
      assert.equal((await isolated.cookies()).length,0);
      await check(separate,start_url,'Fragment intact · Cookie missing');
      assert.equal((await profile.cookies()).length,1);
      await source.click('#clear');
      assert.equal((await profile.cookies()).length,0);
      console.log(format, size, 'bytes passed');
    }
    await check(shared,root + '?launch','Fragment missing');
    await check(shared,root,'Install page reopened');
    for (const request of await Promise.all(requests)) {
      assert.ok(!request.includes('bp_probe') && !keys.some(key => request.includes(key)), 'Test cookie exposed in network request');
    }
    assert.deepEqual(leaked,[]);
    assert.deepEqual(await profile.cookies(),[]);
  } finally { await browser.close(); }
})();
