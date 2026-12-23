// Run against wa_site_r2.py serve, just like browser.cjs.
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN});
  try {
    const page = await browser.newPage({viewport: {width: 360, height: 800}, reducedMotion: 'reduce'});
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error));
    await page.goto(origin);
    await page.waitForSelector('#plot:visible');
    const read = () => page.locator('#plot b').allInnerTexts();
    const initial = await read();
    await page.click('#where');
    await page.fill('#area', '98022');
    assert.equal(await page.locator('#counties button').count(), 3);
    await page.fill('#area', '98101');
    await page.press('#area', 'Enter');
    await page.waitForSelector('#sample:text("King County")');
    const local = await read();
    assert.notDeepEqual(local, initial);
    await page.selectOption('#plan','0');
    await page.waitForSelector('#plot:visible');
    const filtered = await read();
    assert.notDeepEqual(local, filtered);
    await page.selectOption('#plan','');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),local);
    await page.click('#where');
    await page.click('#counties button:first-child');
    assert.deepEqual(await read(),initial);
    await page.fill('#procedure','85025');
    await page.press('#procedure','Enter');
    assert.match(await page.innerText('#caption'),/85025/);
    const saved = JSON.stringify({activePersonId:'b', people:[
      {id:'a', name:'Taylor', selectedPlan:{kind:'market',year:2027,id:'12435WA0010001'}},
      {id:'b', name:'Alex', selectedPlan:{kind:'market',year:2027,id:'61836WA0050008'}},
    ]});
    const key = 'benefitpredict.wa.king.v2';
    await page.evaluate(([k,v]) => localStorage.setItem(k,v), [key,saved]);
    await page.reload();
    await page.waitForSelector('#context:text("Using saved plan")');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),filtered);
    assert.match(await page.innerText('#person option:checked'),/Alex/);
    await page.selectOption('#person','1');
    await page.waitForSelector('#sample:text("No matching negotiated prices")');
    assert.equal(await page.isVisible('#plot'),false);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth),360);
    await page.selectOption('#person','');
    assert.deepEqual(await read(),initial);
    assert.equal(await page.evaluate(k => localStorage.getItem(k), key),saved);
    await page.evaluate(() => localStorage.setItem('benefitpredict.no_remember','1'));
    await page.reload();
    await page.waitForSelector('#plot:visible');
    assert.equal(await page.isVisible('#person'),false);
    await page.evaluate(() => localStorage.clear());
    await page.goto(origin+'/tn/davidson/');
    await page.click('#leader button.secondary');
    await page.waitForSelector('#my-plan #selected-plan-banner');
    const plan = await page.inputValue('#plan');
    await page.goto(origin);
    await page.waitForSelector('#context:text("Using saved plan")');
    assert.ok((await page.innerText('#plan option:checked')).includes(plan));
    assert.deepEqual(errors,[]);
    console.log('Care homepage filters, households, privacy and plan handoff passed');
  } finally {
    await browser.close();
  }
})();
