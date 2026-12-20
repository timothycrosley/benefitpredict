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
    // Change only the previous download in an isolated, temporary profile.
    const names = await page.evaluate(async url=>{
      const key='benefitpredict.wa.king.v2';
      const state=JSON.parse(localStorage.getItem(key));
      const person=state.people[0];
      const entry=await (await (await caches.open('bp-wa-downloads')).match(url)).json();
      const cache=await caches.open(entry.cache);
      const files=await cache.keys();
      const path=n=>files.find(r=>r.url.endsWith('/king/data/'+n+'.json'));
      const read=async n=>(await cache.match(path(n))).json();
      const plan=(await read('plans'))[person.selectedPlan.year].plans.find(p=>p.id===person.selectedPlan.id);
      const drugs=await read('services');
      const med=drugs.drugs.find(d=>d.on?.[plan.drugs]==='-');
      med.on[plan.drugs]='1';
      state.care=person.care={[med.id]:1};
      await cache.put(path('services'),Response.json(drugs));
      const docs=await read('doctors');
      const bit=1<<(await read('meta')).carriers.findIndex(c=>c.id===(plan.net||plan.carrier));
      const doc=docs.doctors.find(d=>!(d[3]&bit));
      doc[3]|=bit;
      state.keep=person.keep=[{npi:doc[0],name:doc[1]}];
      await cache.put(path('doctors'),Response.json(docs));
      localStorage.setItem(key,JSON.stringify(state));
      return [med.name,doc[1]];
    },url);
    assert.ok(await page.isHidden('#app-update'));
    await page.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
    await page.goto(url+'?care');
    await page.waitForSelector('#app-update');
    for (const width of [320,375,390,430,1280]) {
      await page.setViewportSize({width,height:850});
      const bar = await page.locator('.top .wrap').evaluate(el=>{
        const center = selector => {
          const rect=el.querySelector(selector).getBoundingClientRect();
          return rect.y+rect.height/2;
        };
        return el.scrollWidth<=el.clientWidth && Math.abs(center('.brand')-center('#app-update'))<2 &&
          Math.abs(center('#privacy')-center('#app-update'))<2;
      });
      assert.ok(await page.isVisible('#app-update svg'),'Show refresh icon at '+width);
      assert.ok(bar,'Top bar must fit one line at '+width);
    }
    await page.setViewportSize({width:390,height:850});
    await context.setOffline(true);
    await page.click('#app-update');
    assert.match(await page.innerText('[data-info]'),/Last updated .*Current download .*MB/s);
    assert.ok(await page.isDisabled('[data-update]'));
    assert.ok(await page.isHidden('[data-delete]'));
    await context.setOffline(false);
    await page.waitForSelector('[data-update]:enabled');
    const cacheName=()=>page.evaluate(async url=>(await (await (await caches.open('bp-wa-downloads')).match(url)).json()).cache,url);
    const previous=await cacheName();
    // Fail the replacement HTML request once, before the service worker.
    await page.evaluate(()=>{
      const fetch=window.fetch;
      window.fetch=function(input,options) {
        if (String(input).includes('?download=')) {
          window.fetch=fetch;
          return Promise.reject(new TypeError('Simulated download interruption'));
        }
        return fetch(input,options);
      };
    });
    await page.click('[data-update]');
    await page.waitForSelector('[data-update]:has-text("Retry update")');
    assert.equal(await cacheName(),previous);
    assert.match(await page.innerText('#county-download'),/previous download is still available/);
    await Promise.all([page.waitForEvent('load',{timeout:120000}),page.click('[data-update]')]);
    await page.waitForSelector('.update-report');
    assert.notEqual(await cacheName(),previous);
    assert.equal(await page.locator('.update-report li').count(),2);
    assert.equal(await page.innerText('.update-report button'),'Dismiss');
    for (const name of names) assert.ok((await page.innerText('.update-report')).includes(name));
    await page.click('.update-report button');
    await page.waitForSelector('#eob .owe strong');
    await page.click('[data-mode=plan]');
    await page.click('#household-offline');
    await Promise.all([page.waitForEvent('load',{timeout:120000}),page.click('[data-update]')]);
    await page.waitForSelector('.update-success');
    assert.ok(await page.isVisible('#my-plan'));
    assert.equal(await page.locator('.update-report li').count(),0);
    assert.match(await page.innerText('.update-report'),/Updated successfully/);
    await page.waitForSelector('.update-report',{state:'detached'});
    await page.reload();
    await page.waitForSelector('#eob .owe strong');
    assert.equal(await page.locator('.update-report').count(),0);
    console.log('Update reports two prior matches once and reloads without repeated alerts.');
  } finally {await browser.close();}
})();
