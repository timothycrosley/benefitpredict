// Local preview, two isolated browser profiles to exercise standalone storage.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const url = (process.env.TEST_ORIGIN || 'http://127.0.0.1:8123') + '/wa/king/';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const requests = [];
    async function open(standalone, launch=url, cookies=[]) {
      const context = await browser.newContext({viewport:{width:390,height:810},
        userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 Version/26.0 Mobile/15E148 Safari/604.1'});
      const page = await context.newPage();
      await page.context().addCookies(cookies);
      page.context().on('request', request => {
        if (request.url().startsWith("http")) requests.push(request.allHeaders().then(h=>request.url()+JSON.stringify(h)));
        assert.doesNotMatch(decodeURIComponent(request.url()) + (request.postData() || ''), /Avery|Morgan/);
      });
      page.setDefaultTimeout(8500);
      const dev = await page.context().newCDPSession(page);
      if (standalone) {
        await dev.send('Emulation.setEmulatedMedia', {features:[{name:'display-mode',value:'standalone'}]});
        await page.addInitScript(() => { Object.defineProperty(navigator,'standalone',{value:true}); });
      }
      await page.goto(launch);
      await page.waitForSelector(standalone ? '#coverage-required:visible, #eob .owe strong' : '.best h2');
      const manifest = await dev.send('Page.getAppManifest');
      assert.deepEqual(manifest.errors,[]);
      assert.equal(new URL(JSON.parse(manifest.data).start_url,manifest.url).href,url + '?care');
      return page;
    }
    const page = await open(false);
    await page.fill('#person-name','Avery');
    await page.click('[data-mode=have]');
    const clinic=page.locator('#where [data-clinic]').filter({hasNot:page.locator('.tag:has-text("Estimated"),.tag:has-text("BlueCard")')}).first();
    const provider=await clinic.locator('b').evaluate(b=>b.firstChild.textContent.trim());
    await clinic.click();
    assert.match(await page.innerText('#where [data-save-care]'),/Use this plan & save care/);
    await page.click('#where [data-save-care]');
    assert.match(await page.innerText('#where [data-save-care]'),/Saved · View in plan/);
    await page.click('#where [data-save-care]');
    assert.ok((await page.innerText('#saved-care[open] .saved-rate')).includes(provider));
    await page.click('[data-find-clinics=pcp]');
    await page.waitForSelector('#map-list [data-row]');
    assert.equal(await page.inputValue('#map-care'),'pcp');
    await page.click('[data-mode=have]');
    await page.click('[data-track-care]');
    await page.check('[data-check-done=pcp][data-check-idx="0"]');
    await page.fill('[data-check-paid=pcp]','95');
    assert.equal(await page.inputValue('#track-paid'),'95');
    await page.fill('#track-met','50');
    await page.keyboard.press('Escape');
    await page.click('#add-person');
    await page.fill('#person-name','Morgan');
    await page.locator('.person-tab').first().click();
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    assert.equal(await page.locator('[data-save]:visible').count(),2);
    assert.ok(await page.isDisabled('[data-save=all]'));
    assert.match(await page.innerText('[data-missing]'), /Morgan/);
    assert.ok(await page.isChecked('[data-auto]'));
    await page.uncheck('[data-auto]');
    assert.ok(await page.isVisible('[data-backup]'));
    await page.check('[data-auto]');
    assert.ok(await page.isHidden('[data-backup]'));
    await page.click('[data-save=one]');
    await page.waitForURL(url+'setup.html',{timeout:120000});
    await page.waitForSelector('[data-stop]');
    assert.equal(await page.locator('link[rel=manifest]').count(),1);
    assert.doesNotMatch(await page.innerText('body'),/import|export|encrypted file|app only|Morgan|Avery/i);
    assert.match(await page.innerText('#setup-steps'),/BenefitPredict/);
    const cdp = await page.context().newCDPSession(page);
    const generated = await cdp.send('Page.getAppManifest');
    const launch = generated.manifest.startUrl;
    assert.ok(launch.startsWith(url+'?care#install=v1.'));
    assert.equal(generated.manifest.name,'BenefitPredict');
    const cookies = await page.context().cookies();
    const visit = await page.context().newPage();
    await visit.goto(url+'setup.html');
    await visit.waitForSelector('#setup-status:has-text("isn’t active")');
    assert.equal(await visit.locator('link[rel=manifest]').count(),0);
    await visit.close();
    assert.ok(cookies.length && cookies.every(c=>c.path.startsWith('/wa/transfer-worker.js/')));
    assert.equal(cookies.length,1);
    assert.equal(cookies[0].value.length,43);
    assert.ok(!launch.includes(cookies[0].value));
    const damaged = await open(true, launch, cookies.map(c => ({...c,value:(c.value[0]==='A'?'B':'A')+c.value.slice(1)})));
    assert.ok(await damaged.isVisible('[data-import] [data-file]'));
    assert.match(await damaged.innerText('#coverage-required'),/could not unlock/);
    const lost = await open(true,launch);
    assert.match(await lost.innerText('#coverage-required'),/temporary key was missing/);
    await lost.close();
    assert.equal((await damaged.context().cookies()).length,0);
    await damaged.close();
    const copied = await open(true, launch, cookies);
    assert.equal(copied.url(),url+'?care');
    assert.equal((await copied.context().cookies()).length,0);
    assert.match(await copied.innerText('#care-person'),/Avery/);
    await copied.click('#track-household');
    assert.equal(await copied.inputValue('#track-met'),'50');
    await copied.fill('#track-met','70');
    await copied.keyboard.press('Escape');
    await copied.waitForSelector('#install-progress:has-text("ready offline")',{timeout:120000});
    for (const width of [390, 960, 1280]) {
      await copied.setViewportSize({width,height:810});
      const bounds = () => copied.locator('.modes button').evaluateAll(buttons => buttons.map(button => {
        const {x,y,width,height} = button.getBoundingClientRect();
        return [x,y,width,height];
      }));
      const expected = await bounds();
      for (const mode of ['plan','find','have']) {
        await copied.click('[data-mode=' + mode + ']');
        assert.deepEqual(await bounds(),expected,mode + ' moved the care tabs at ' + width);
      }
    }
    await copied.context().setOffline(true);
    await copied.click('[data-mode=plan]');
    await copied.click('#saved-care summary');
    assert.ok((await copied.innerText('.saved-rate')).includes(provider));
    await copied.click('[data-reestimate]');
    await copied.waitForSelector('#where [data-save-care]');
    assert.ok((await copied.innerText('#eob header')).includes(provider));
    await copied.context().setOffline(false);
    await copied.context().addCookies(cookies);
    await copied.context().setOffline(true);
    await copied.goto('about:blank');
    await copied.goto(launch);
    await copied.click('#track-household');
    assert.equal(await copied.inputValue('#track-met'),'70');
    await page.click('[data-stop]');
    assert.equal(await page.locator('link[rel=manifest]').count(),0);
    assert.equal((await page.context().cookies()).length,0);
    const outbound = [];
    await page.context().route('**/*', route => {
      outbound.push(route.request().url());
      return route.abort();
    });
    await page.click('[data-open-care]');
    await page.waitForSelector('#care-person');
    assert.equal(page.url(),url + '?care');
    assert.equal(await page.evaluate(() => document.cookie),'');
    assert.ok(await page.isHidden('#people-tabs-bar'));
    assert.match(await page.innerText('#care-person'),/Avery/);

    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    await page.click('[data-transfer] summary');
    const [file] = await Promise.all([page.waitForEvent('download'),page.click('[data-backup]')]);
    const key = await page.inputValue('[data-secret]');
    assert.ok(key.length > 20);
    await page.context().setOffline(true);
    await page.goto(url + '?care');
    assert.ok(await page.isHidden('[data-mode=choose]'));
    await page.waitForSelector('#eob .owe strong');
    assert.ok(await page.isHidden('#people-tabs-bar'));
    const savedCount = p => p.evaluate(() => JSON.parse(localStorage.getItem('benefitpredict.wa.king.v2')).people.length);
    assert.equal(await savedCount(page),2);
    await page.click('#track-household');
    assert.equal(await page.inputValue('#track-met'),'50');
    assert.deepEqual(outbound,[]);
    const installed = await open(true,launch);
    assert.ok(await installed.isVisible('[data-import] [data-file]'));
    await installed.setInputFiles('[data-file]',await file.path());
    await installed.fill('[data-unlock]','wrong');
    await installed.click('[data-restore]');
    await installed.waitForSelector('[data-import] [role=status]:has-text("Could not restore")');
    await installed.fill('[data-unlock]',key);
    installed.once('dialog',dialog=>dialog.accept());
    await Promise.all([installed.waitForEvent('load'),installed.click('[data-restore]')]);
    await installed.waitForSelector('#eob .owe strong');
    assert.equal(await installed.inputValue('#person-name'),'Avery');
    assert.equal(await savedCount(installed),1);
    await installed.click('#track-household');
    assert.equal(await installed.inputValue('#track-paid'),'95');
    assert.equal(await installed.inputValue('#track-met'),'50');
    assert.ok(await installed.isChecked('[data-check-done=pcp][data-check-idx="0"]'));
    await installed.keyboard.press('Escape');
    assert.ok(await installed.isHidden('#add-person'));
    assert.ok(await installed.isHidden('#quick-plan'));
    assert.equal(await installed.locator('[data-mode=choose]').count(),0);
    await installed.waitForSelector('#install-progress:has-text("ready offline")',{timeout:120000});
    for (const request of await Promise.all(requests)) {
      assert.ok(!request.includes('bp_install') && !request.includes(launch.split('=')[1]) &&
        !cookies.some(c=>request.includes(c.value)), 'Handoff leaked in a request');
    }
    console.log('Manifest, transfer, saved visit, deductible and focused app passed.');
  } finally { await browser.close(); }
})();
