// Exercise the production transfer modules with synthetic data only.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const store = 'benefitpredict.wa.example.v2';
    async function profile() {
      const page = await browser.newPage();
      await page.route('**/wa/king/', route=>route.fulfill({contentType:'text/html', body:'<link rel="manifest" href="./household.webmanifest">'}));
      await page.goto(origin+'/wa/king/');
      await page.evaluate(async store=>{
        window.options = {store, downloadStore:store+'.download', remembering:()=>!localStorage.getItem('benefitpredict.no_remember')};
        window.transfer = await import('./household-transfer.js');
      },store);
      return page;
    }
    const source = await profile();
    const app = await profile();
    async function prepare(length) {
      return source.evaluate(async length=>{
        const names = ['Avery','Morgan'];
        // Exercise a large launch fragment without relying on compressible padding.
        const padding = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(length))));
        localStorage.setItem(options.store,JSON.stringify({people:names.map(name=>({name})),noFederal:true,padding}));
        await transfer.prepareInstall(options,()=>{});
        const doc = await (await fetch(document.querySelector('link').href)).json();
        return doc.start_url.split('#install=')[1];
      },length);
    }
    const payload = await prepare(5500);
    const cookies = await source.context().cookies();
    assert.equal(cookies.length,1);
    const [cookie] = cookies;
    assert.equal(cookie.name,'__Secure-bp_install');
    assert.ok(cookie.secure && cookie.sameSite === 'Strict');
    assert.ok(cookie.expires > Date.now()/1000 && cookie.expires <= Date.now()/1000+601);
    assert.equal(cookie.value.length,43);
    assert.ok(payload.startsWith('v1.') && payload.length>5500 && !payload.includes(cookie.value));
    assert.doesNotMatch(payload,/Avery|Morgan/);
    await app.context().addCookies(cookies);
    const receive = (value=payload) => app.evaluate(data=>transfer.receiveInstall(data,options),value);
    assert.equal(await receive('v1.AAAA'),false);
    assert.equal(await receive(payload.slice(0,-4)),false);
    await assert.rejects(app.evaluate(data=>transfer.receiveInstall(data,{...options,store:'benefitpredict.wa.other.v2'}),payload));
    assert.equal((await app.context().cookies()).length,0);
    await app.context().addCookies(cookies);
    await assert.rejects(app.evaluate(async data=>{
      const now=Date.now;
      Date.now=()=>now()+601000;
      try { if (!await transfer.receiveInstall(data,options)) throw Error('expired'); }
      finally { Date.now=now; }
    },payload),/expired/);
    assert.equal(await app.evaluate(store=>localStorage.getItem(store),store),null);
    await app.context().addCookies(cookies);
    await app.evaluate(()=>localStorage.setItem('benefitpredict.no_remember','1'));
    assert.equal(await receive(),false);
    await app.evaluate(()=>localStorage.removeItem('benefitpredict.no_remember'));
    assert.ok(await receive());
    const saved = await app.evaluate(store=>JSON.parse(localStorage.getItem(store)),store);
    assert.deepEqual(saved.people.map(p=>p.name),['Avery','Morgan']);
    assert.ok(!('noFederal' in saved));
    assert.equal((await app.context().cookies()).length,0);
    await source.evaluate(()=>transfer.cancelInstall());
    assert.equal((await source.context().cookies()).length,0);
    await assert.rejects(prepare(20000));
    assert.equal((await source.context().cookies()).length,0);
    console.log('Encrypted fragment, county binding, expiry, opt-out, excluded answer, cleanup and oversized household passed.');
  } finally {await browser.close();}
})();
