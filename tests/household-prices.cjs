const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const url = (process.env.TEST_ORIGIN || 'http://127.0.0.1:8123') + '/wa/king/';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const context = await browser.newContext({viewport:{width:390,height:850}});
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    await page.goto(url);
    await page.waitForSelector('.best h2',{timeout:30000});
    await page.click('[data-mode=have]');
    await page.click('[data-confirm-plan]');
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    await page.click('[data-save=one]');
    await page.waitForSelector('#county-download:has-text("Ready offline")',{timeout:120000});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
    await context.setOffline(true);
    await page.goto(url+'?care');
    await page.waitForSelector('#where [data-clinic]');
    const direct=page.locator('#where [data-clinic]').filter({hasNot:page.locator('.tag:has-text("Estimated"),.tag:has-text("BlueCard")')}).first();
    const name=await direct.locator('b').evaluate(b=>b.firstChild.textContent.trim());
    await direct.click();
    await page.click('#where [data-save-care]');
    await page.click('[data-mode=find]');
    await page.waitForSelector('#map-list [data-row]');
    await page.fill('#map-query',name);
    await page.locator('#map-list [data-row]').first().click();
    assert.match(await page.innerText('#map-list [data-save-care]'),/Saved/);
    await page.click('#map-list [data-save-care]');
    await page.waitForSelector('#saved-care[open]');
    assert.equal(await page.locator('.saved-rate').count(),1);
    await page.click('[data-unwatch]');
    await page.click('[data-mode=find]');
    await page.waitForSelector('#map-list [data-row]');
    await page.fill('#map-query',name);
    await page.locator('#map-list [data-row]').first().click();
    await page.click('#map-list [data-save-care]');
    await page.reload();
    await page.click('[data-mode=plan]');
    await page.click('#saved-care summary');
    assert.ok((await page.innerText('.saved-rate')).includes(name));
    await page.click('[data-reestimate]');
    await page.waitForSelector('#where [aria-pressed=true] + .clinic-feedback [data-save-care]');
    assert.ok((await page.innerText('#eob header')).includes(name));
    await page.fill('#have-q','70552');
    await page.click('#have-picker [data-r2-code="70552"]');
    await page.waitForSelector('#where [data-code-pid]');
    const codeProvider=page.locator('#where [data-code-pid]').filter({hasText:'negotiated'}).first();

    const codeName=await codeProvider.locator('b').evaluate(b=>b.firstChild.textContent.trim());
    await codeProvider.click();
    await page.click('#where [data-save-care]');
    await page.click('[data-mode=plan]');
    assert.equal(await page.locator('.saved-rate').count(),2);
    await page.locator('[data-reestimate]').last().click();
    await page.waitForSelector('#where [data-code-pid][aria-pressed=true]');
    await page.click('[data-mode=find]');
    await page.waitForSelector('#map-list [data-row]');
    await page.fill('#map-query',codeName);
    await page.locator('#map-list [data-row]').first().click();
    assert.match(await page.innerText('#map-list [data-save-care]'),/Saved/);
    // Only the old price in this isolated test profile changes.
    await page.evaluate(async url=>{
      const [watch]=JSON.parse(localStorage.getItem('benefitpredict.wa.king.v2')).people[0].savedCare;
      const entry=await (await (await caches.open('bp-wa-downloads')).match(url)).json();
      const cache=await caches.open(entry.cache);
      const files=await cache.keys();
      const path=n=>files.find(r=>r.url.endsWith('/king/data/'+n+'.json'));
      const read=async n=>(await cache.match(path(n))).json();
      const clinic=(await read('clinics')).findIndex(c=>c.n===watch.provider);
      const col=1+(await read('meta')).carriers.findIndex(c=>c.id===watch.network);
      const prices=await read('clinic-prices');
      prices[watch.service].find(row=>row[0]===clinic)[col]=Math.round(watch.price/2)/100;
      await cache.put(path('clinic-prices'),Response.json(prices));
    },url);
    await context.setOffline(false);
    for (const count of [1,0]) {
      await page.click('#app-update');
      await Promise.all([page.waitForEvent('load',{timeout:120000}),page.click('[data-update]')]);
      await page.waitForSelector('.update-report');
      assert.ok(await page.isVisible('#find'));
      assert.equal(await page.locator('.update-report li').count(),count);
      if (count) assert.match(await page.innerText('.update-report li'),/→.*\(\+/);
      if (count) await page.click('.update-report button');
      await page.waitForSelector('#app-update');
    }
    await page.click('[data-mode=plan]');
    await page.click('#saved-care summary');
    await page.waitForSelector('.saved-rate .rate-rise');
    for (const width of [320,390,1024]) {
      await page.setViewportSize({width,height:850});
      assert.ok(await page.locator('#saved-care').evaluate(el=>el.scrollWidth<=el.clientWidth));
    }
    await page.locator('[data-alternatives]').first().click();
    await page.waitForSelector('#map-list [data-row]');
    assert.equal(await page.inputValue('#map-query'),'');
    assert.deepEqual(errors,[]);
    console.log('Offline save from both views, deduplication, removal, price alert, reload and nearby comparison passed.');
  } finally {await browser.close();}
})();
