// A deliberately empty install must not inherit the browser's normal household.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const url = (process.env.TEST_ORIGIN || 'http://127.0.0.1:8123') + '/wa/king/';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const context = await browser.newContext({viewport:{width:390,height:800},userAgent:'Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36'});
    const page=await context.newPage();
    page.setDefaultTimeout(15000);
    await page.goto(url);
    await page.fill('#person-name','Avery');
    await page.click('[data-mode=have]');
    await page.click('[data-confirm-plan]');
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    await page.click('[data-transfer] summary');
    const [file]=await Promise.all([page.waitForEvent('download'),page.click('[data-backup]')]);
    const key=await page.inputValue('[data-secret]');
    await page.click('[data-empty] a');
    await page.waitForSelector('#install-instructions strong');
    assert.match(await page.innerText('#install-instructions'),/Android/);
    assert.doesNotMatch(await page.innerText('body'),/Avery/);
    const dev=await context.newCDPSession(page);
    const parsed=await dev.send('Page.getAppManifest');
    assert.deepEqual(parsed.errors,[]);
    assert.equal(parsed.manifest.startUrl,url+'?care=import');
    assert.ok(!(await context.cookies()).some(c=>c.name==='__Secure-bp_install'));
    const saved=()=>page.evaluate(()=>localStorage.getItem('benefitpredict.wa.king.v2'));
    const original=await saved();
    const launched=await context.newPage();
    await launched.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
    await launched.goto(parsed.manifest.startUrl);
    await launched.waitForSelector('[data-import] [data-file]');
    assert.doesNotMatch(await launched.innerText('body'),/Avery/);
    assert.ok(!await launched.evaluate(()=>caches.has('bp-wa-downloads')));
    await launched.setInputFiles('[data-file]',await file.path());
    await launched.fill('[data-unlock]',key);
    await launched.click('[data-restore]');
    await launched.waitForSelector('#care-person:has-text("Avery")');
    await launched.waitForSelector('#install-progress:has-text("ready offline")',{timeout:120000});
    assert.equal(await saved(),original);
    await context.setOffline(true);
    await launched.reload();
    await launched.waitForSelector('#care-person:has-text("Avery")');
    assert.ok(await launched.evaluate(() => [...document.styleSheets].some(sheet =>
      sheet.href?.includes('/app/layout.css') && sheet.cssRules.length)));
    console.log('App-only launch, Android instructions, separate household storage, import and offline relaunch passed.');
  } finally {await browser.close();}
})();
