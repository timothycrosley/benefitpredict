// Run with the local WA preview and published release files accessible.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN, args:['--enable-unsafe-swiftshader']});
  try {
    const context = await browser.newContext({viewport:{width:390,height:830}});
    context.setDefaultTimeout(10000);
    const errors = [];
    context.on('page', page => page.on('pageerror', error => errors.push(error.message)));
    let lookups = 0;
    await context.route('https://www.ratecommons.org/**', route => route.abort());
    await context.route('**/releases/workplace-*/US/expanded/aetna/**', route => {
      const url = route.request().url();
      let json;
      if (url.endsWith('aetna/index.json.gz')) {
        json = [[],['Example Network'],[[[1,'file']]],[[0,'negotiated','professional','outpatient','','11']]];
      } else if (url.endsWith('WA/index.json.gz')) {
        json = {73721:1};
      } else if (url.endsWith('providers.json.gz')) {
        json = [['Example practice','Seattle','98101']];
      } else {
        lookups++;
        const block = [[[0]],['0.1'],[0,0,0,45600]];
        json = {73721:block};
      }
      return route.fulfill({json});
    });
    let page = await context.newPage();
    await page.goto(origin + '/wa/king/');
    await page.waitForSelector('.best h2',{timeout:30000});
    await page.fill('#person-name','Avery');
    assert.ok(await page.isHidden('#household-offline'));
    await page.click('[data-mode=have]');
    await page.click('[data-confirm-plan]');
    await page.click('[data-mode=plan]');
    await page.click('#my-plan #household-offline');
    assert.equal(await page.locator('[data-save]:visible').count(),1);
    assert.match(await page.innerText('[data-save=one]'), /Save for offline use/);
    await page.keyboard.press('Escape');
    await page.click('[data-mode=have]');
    await page.waitForSelector('#eob .owe strong');
    const estimate = await page.innerText('#eob .owe strong');
    const direct=page.locator('#where [data-clinic]').filter({hasNot:page.locator('.tag:has-text("Estimated"),.tag:has-text("BlueCard")')}).first();
    const provider=await direct.locator('b').evaluate(b=>b.firstChild.textContent.trim());
    await page.click('[data-mode=find]');
    await page.waitForSelector('#map-list [data-row]');
    await page.fill('#map-query',provider);
    await page.locator('#map-list [data-row]').first().click();
    await page.click('#map-list [data-save-care]');
    assert.match(await page.innerText('#map-list [data-save-care]'),/Saved · View in plan/);
    await page.click('[data-mode=have]');
    await page.click('#add-person');
    await page.fill('#person-name','Morgan');
    await page.click('[data-cov=workplace]');
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    assert.ok(await page.isDisabled('[data-save=all]'));
    await page.click('[data-missing] button');
    await page.fill('#wp-networks [role=combobox]','Example');
    await page.press('#wp-networks [role=combobox]','Enter');
    await page.click('[data-mode=have]');
    assert.ok(await page.isHidden('#workplace-bar'));
    await page.waitForSelector('#eob .owe strong');
    assert.equal(lookups,1);
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    await page.click('#county-download [data-save=all]');
    await page.waitForFunction(() => /Ready offline|Could not/.test(document.querySelector('#county-download [role=status]').textContent), null, {timeout:120000});
    assert.match(await page.innerText('#county-download'), /Ready offline/);
    assert.equal(lookups,1);
    // Exercise the install UI without accepting a system installation.
    const start = await page.evaluate(async () => {
      const event = new Event('beforeinstallprompt', {cancelable:true});
      event.prompt = async () => { window.promptShown = true; };
      window.dispatchEvent(event);
      const path = document.querySelector('link[rel=manifest]').href;
      return new URL((await (await fetch(path)).json()).start_url, path).href;
    });
    await page.click('[data-install]');
    assert.ok(await page.evaluate(() => window.promptShown));
    await page.click('[data-again]');
    // An interrupted replacement must leave the first complete download intact.
    await page.click('#county-download [data-save=all]');
    await page.click('#county-download [data-cancel]');
    await page.waitForSelector('#county-download:has-text("Download canceled")');
    await page.close();
    await context.setOffline(true);
    page = await context.newPage();
    await page.goto(start);
    await page.waitForSelector('#eob .owe strong');
    assert.equal(await page.inputValue('#person-name'),'Morgan');
    await page.click('#track-household');
    await page.fill('#track-paid','125');
    await page.fill('#track-met','100');
    await page.keyboard.press('Escape');
    await context.setOffline(false);
    await page.click('#app-update');
    await Promise.all([page.waitForEvent('load',{timeout:120000}),page.click('[data-update]')]);
    await page.waitForSelector('.update-success');
    assert.equal(await page.inputValue('#person-name'),'Morgan');
    assert.equal(lookups,1);
    await context.setOffline(true);
    await page.goto(origin + '/offline/');
    await page.click('#counties a[href="/wa/king/#household"]');
    await page.waitForSelector('#eob .owe strong');
    assert.equal(await page.inputValue('#person-name'),'Morgan');
    assert.match(await page.innerText('#eob'), /456\.00/);
    await page.click('#track-household');
    assert.equal(await page.inputValue('#track-paid'),'125');
    assert.equal(await page.inputValue('#track-met'),'100');
    await page.keyboard.press('Escape');
    await page.click('[data-mode=find]');
    assert.match(await page.innerText('#map-coverage'), /unavailable/);
    await page.locator('.person-tab').first().click();
    await page.click('[data-mode=have]');
    assert.equal(await page.inputValue('#person-name'),'Avery');
    await page.waitForSelector('#eob .owe strong');
    assert.equal(await page.innerText('#eob .owe strong'),estimate);
    await page.click('[data-mode=plan]');
    await page.waitForSelector('#my-benefits .plan-key-stats');
    await page.click('#saved-care summary');
    assert.ok((await page.innerText('.saved-rate')).includes(provider));
    for (const selector of ['#shop-different-plan','#plan','#year','[data-mode=choose]','#person-panel'])
      assert.ok(await page.isHidden(selector),selector);
    await page.click('[data-mode=find]');
    assert.ok(await page.isHidden('#map-plan'));
    await page.waitForSelector('#map-pins button');
    await page.waitForSelector('#map-list [data-row]');
    await page.click('[data-kind=pharmacies]');
    await page.waitForSelector('#map-list [data-row]');
    await page.click('[data-mode=have]');
    await page.fill('#have-q','70552');
    await page.click('#have-picker [data-r2-code="70552"]');
    await page.waitForSelector('#eob:has-text("70552") .owe strong');
    await page.click('#privacy');
    await page.uncheck('#remember');
    assert.equal(await page.evaluate(() => localStorage.getItem('benefitpredict.wa.king.workplace.v2')),null);
    await page.keyboard.press('Escape');
    assert.equal(lookups,1);
    await page.click('#restore-coverage');
    await page.click('#county-download [data-delete]');
    await page.waitForSelector('#county-download [data-delete]',{state:'hidden'});
    assert.equal(await page.evaluate(() => localStorage.getItem('benefitpredict.wa.king.workplace.v2')),null);
    assert.equal(await page.evaluate(async () => (await caches.keys()).some(k => k.startsWith('bp-wa-king-'))),false);
    assert.deepEqual(errors,[]);
    console.log('Offline household, workplace price, map, billing code and removal passed.');
  } finally { await browser.close(); }
})();
