const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN});
  try {
    const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
    page.setDefaultTimeout(6000);
    const urls = [], errors = [];
    page.on('request', req => urls.push(req.url()));
    page.on('pageerror', err => errors.push(err.message));
    const audit = async () => {
      const problems = await page.evaluate(async () => {
        const report = await window.axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}});
        return [document.documentElement.scrollWidth - innerWidth,
          ...report.violations.map(v=>[v.id,v.nodes[0].target,v.nodes[0].failureSummary])];
      });
      assert.deepEqual(problems,[0]);
    };
    await page.goto(origin+'/us/');
    await page.addScriptTag({path: require.resolve('axe-core/axe.min.js')});
    await page.waitForSelector('#state option[value="CA"]',{state:'attached'});
    await audit();
    await page.selectOption('#state','CA');
    await page.selectOption('#county','06037');
    await page.waitForSelector('#zip');
    assert.equal(await page.isVisible('#results'),false);
    await page.fill('#zip','90012');
    await page.waitForSelector('article');
    assert.match(await page.textContent('#year'),/2026 historical/);
    await page.selectOption('#scenario','1');
    await page.click('article:first-child summary');
    await audit();
    await page.selectOption('#state','TX');
    await page.selectOption('#county','48201');
    await page.waitForFunction(()=>document.title.includes('Harris County'));
    if (await page.isVisible('#zip')) await page.fill('#zip','77002');
    await page.waitForSelector('article');
    assert.match(await page.textContent('#year'),/2027 marketplace/);
    await page.fill('#age','');
    assert.equal(await page.isVisible('#results'),false);
    await page.fill('#age','55');
    await page.click('#filters summary');
    await page.check('#hsa');
    await page.click('#reset');
    await page.click('#more');
    assert.ok(await page.locator('article').count()>12);
    await page.setViewportSize({width:1280,height:800});
    await page.click('article:first-child summary');
    await audit();
    assert.equal(urls.filter(u=>/\/data\/[A-Z]{2}\//.test(u)).length,2);
    assert.ok(urls.every(u=>u.startsWith(origin) && !u.includes('90012') && !u.includes('77002')));
    assert.deepEqual(errors,[]);
    await page.selectOption('#state','WA');
    await page.waitForURL(origin+'/wa/');
    console.log('National browser checks passed');
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
