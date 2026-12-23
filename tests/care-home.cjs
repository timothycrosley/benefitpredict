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
    await page.waitForSelector('#national-map:visible');
    assert.equal(await page.locator('#national-map path[data-state]').count(),51);
    assert.equal(await page.locator('#national-map g[data-county]').count(),3);
    await page.click('#national-map path[data-state="WA"]');
    assert.equal(await page.inputValue('#map-state'),'WA');
    assert.equal(await page.locator('#map-county option').count(),40);
    await page.waitForSelector('#sample:text("Washington sample · Before insurance")');
    assert.notDeepEqual(await read(),initial);
    assert.match(await page.innerText('#providers'),/, WA/);
    const washington = await read();
    assert.equal(await page.locator('#map-note button').count(),3);
    await page.selectOption('#map-state','TX');
    await page.waitForSelector('#sample:text("Texas sample · Before insurance")');
    assert.notDeepEqual(await read(),washington);
    await page.selectOption('#map-state','WA');
    await page.waitForSelector('#map-note button:text("King County")');
    await page.click('#map-note button:text("King County")');
    await page.waitForSelector('#rate-map .mapPrice');
    assert.equal(await page.inputValue('#map-county'),'53033');
    await page.click('#map-back');
    await page.waitForSelector('#national-map:visible');
    assert.deepEqual(await read(),initial);
    const examples = page.locator('#quotes button:not(.out)');
    assert.ok(new Set(await examples.locator('span').allTextContents()).size > 1);
    const example = examples.first();
    const place = await example.locator('small').innerText();
    const price = await example.locator('b').innerText();
    await example.click();
    assert.equal(await page.innerText('#rate-price'), price);
    assert.ok((await page.innerText('#rate-location')).includes(place));
    await page.click('#compare-rate');
    assert.equal(await page.innerText('#providers .picked b'), price);
    await page.click('#popular button[value="73721"]');
    await page.click('.values button:last-child');
    assert.equal(await page.innerText('#providers button:first-child b'),initial[2]);
    await page.press('.scale','Home');
    assert.equal(await page.innerText('#providers .picked b'),initial[0]);
    await page.click('.scale');
    await page.click('#providers .picked');
    assert.ok(await page.isVisible('#rate-detail'));
    await page.keyboard.press('Escape');
    await page.fill('#provider-filter','nonexistent-location');
    assert.match(await page.innerText('#providers'),/No matches/);
    await page.fill('#provider-filter','');
    await page.click('#more-rates');
    assert.equal(await page.locator('#providers button').count(),15);
    await page.click('#where');
    await page.fill('#area', '98022');
    assert.equal(await page.locator('#counties button').count(), 3);
    await page.fill('#area', '98101');
    await page.press('#area', 'Enter');
    await page.waitForSelector('#sample:text("King County")');
    await page.waitForSelector('#rate-map .mapPrice');
    assert.match(await page.innerText('#map-note'), /city centers/);
    await page.locator('#rate-map .mapPrice').first().click();
    assert.ok(await page.inputValue('#map-point'));
    assert.match(await page.innerText('#map-status'), /from/);
    await page.selectOption('#map-point','');
    await page.click('#price-view [aria-label="Zoom in"]');
    assert.equal(await page.isEnabled('#price-view [aria-label="Zoom out"]'), true);
    await page.click('#price-view [aria-label="Fit all matches"]');
    const local = await read();
    assert.notDeepEqual(local, initial);
    await page.selectOption('#plan','0');
    await page.waitForSelector('#plot:visible');
    const filtered = await read();
    assert.notDeepEqual(local, filtered);
    await page.selectOption('#plan','');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),local);
    // 87880 is searchable but missing from WA's preset service book. Two
    // plans sharing a network must not double its weight in the county median.
    const files = {
      index: { codes: {87880:'micro'}, groups: {micro:{part:'part-n'}},
        networks: {a:{}, b:{}} },
      'king/plans': {2027:{plans:[
        {id:'61836WA0050008', network:'a'}, {id:'61836WA0050016', network:'a'},
        {id:'53732WA0790024', network:'b'},
      ]}, providers:[['Example','Seattle',1]]},
      'king/part-n': {87880:[
        [0,'a','negotiated','lab','',[1000,1500]],
        [0,'b','negotiated','lab','',[3000]],
      ]},
    };
    for (const [path, json] of Object.entries(files)) {
      await page.route('**/releases/wa-2026.12.16.2/WA/' + path + '.json.gz', route => route.fulfill({json}));
    }
    await page.fill('#procedure','strep');
    await page.press('#procedure','Enter');
    await page.waitForSelector('#sample:text("3 rates")');
    await page.waitForSelector('#rate-map circle');
    assert.equal(await page.locator('#rate-map circle').count(),1);
    assert.match(await page.locator('#rate-map .mapPrice').first().textContent(),/Seattle.*\$10/);
    assert.deepEqual(await read(), ['$10','$15','$30']);
    assert.equal(await page.locator('#plan optgroup').first().locator('option').count(),3);
    await page.selectOption('#plan','0');
    await page.waitForSelector('#sample:text("2 rates")');
    assert.deepEqual(await read(), ['$10','$12.50','$15']);
    await page.selectOption('#plan','');
    await page.waitForSelector('#sample:text("3 rates")');
    await page.click('#popular button[value="73721"]');
    await page.waitForSelector('#plot:visible');
    await page.click('#where');
    await page.click('#counties button:first-child');
    assert.deepEqual(await read(),initial);
    await page.waitForSelector('#national-map:visible');
    await page.click('#national-map [data-county="47037"] rect');
    await page.waitForSelector('#rate-map circle');
    assert.match(await page.innerText('#map-note'),/ZIP centers/);
    assert.equal(await page.inputValue('#map-county'),'47037');
    await page.waitForSelector('#rate-map circle');
    assert.match(await page.innerText('#providers'),/, TN/);
    await page.selectOption('#map-point',{index:1});
    const postal = await page.inputValue('#map-point');
    assert.ok(postal && (await page.innerText('#providers')).includes(postal));
    await page.click('#map-toggle');
    assert.equal(await page.isVisible('#price-view'),false);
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
