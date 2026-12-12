const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
    page.setDefaultTimeout(6000);
    const urls = [],
      errors = [];
    page.on('request', (req) => urls.push(req.url()));
    page.on('pageerror', (err) => errors.push(err.message));
    const audit = async () => {
      const problems = await page.evaluate(async () => {
        const report = await window.axe.run({
          runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] },
        });
        return [
          document.documentElement.scrollWidth - innerWidth,
          ...report.violations.map((v) => [v.id, v.nodes[0].target, v.nodes[0].failureSummary]),
        ];
      });
      assert.deepEqual(problems, [0]);
    };
    await page.goto(origin + '/us/');
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    await page.waitForSelector('#state option[value="CA"]', { state: 'attached' });
    await audit();
    await page.selectOption('#state', 'CA');
    await page.selectOption('#county', '06037');
    await page.waitForSelector('#zip');
    assert.equal(await page.isVisible('#results'), false);
    await page.fill('#zip', '90012');
    await page.waitForSelector('article');
    assert.match(await page.textContent('#year'), /2026 historical/);
    await page.selectOption('#scenario', '1');
    await page.click('article:first-child summary');
    await audit();
    const mode = (id) => page.click('[data-mode="' + id + '"]');
    await mode('estimate');
    await page.fill('#allowed', '111');
    await page.fill('#share', '20');
    await page.waitForFunction(() => document.querySelector('#bill').textContent.includes('$20.00'));
    await audit();
    await page.selectOption('#state', 'TX');
    await page.selectOption('#county', '48201');
    await page.waitForFunction(() => document.title.includes('Harris County'));
    if (await page.isVisible('#zip')) await page.fill('#zip', '77002');
    await page.waitForSelector('article');
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    await page.fill('#age', '');
    assert.equal(await page.isVisible('#results'), false);
    await page.fill('#age', '55');
    await page.click('#filters summary');
    await page.check('#hsa');
    await page.click('#reset');
    await page.click('#more');
    assert.ok((await page.locator('article').count()) > 12);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.click('article:first-child summary');
    await audit();
    assert.equal(urls.filter((u) => /\/data\/[A-Z]{2}\//.test(u)).length, 2);
    assert.ok(urls.every((u) => u.startsWith(origin) && !u.includes('90012') && !u.includes('77002')));
    await page.setViewportSize({ width: 375, height: 812 });
    await page.selectOption('#state', 'AR');
    await page.selectOption('#county', '05007');
    await page.waitForSelector('#cards article');
    await page.click('#household summary');
    await page.fill('#ages', '37, 5, 2');
    await page.check('#aid');
    await page.fill('#income', '67512');
    await page.waitForSelector('#savings');
    assert.match(await page.textContent('#savings'), /Silver/);
    await page.check('#cards article:first-child input');
    await page.click('#compare');
    assert.equal(await page.locator('#cards article').count(), 1);
    await page.click('#clearSelection');
    await page.selectOption('#metal', 'Gold');
    await page.click('#custom');
    assert.match(await page.textContent('#billPlan option:checked'), /Gold/i);
    await mode('results');
    await page.selectOption('#metal', '');
    await audit();
    await mode('estimate');
    await page.selectOption('#billPlan', '13262AR0230002');
    await page.selectOption('#service', 'Primary care');
    await page.click('#rates button:first-of-type');
    await page.waitForFunction(() => document.querySelector('#bill').textContent.includes('owe'));
    await page.click('#addVisit');
    assert.match(await page.textContent('#basket'), /Primary care/);
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.waitForSelector('#countyMap circle');
    await page.click('#sites button');
    await page.waitForSelector('#store');
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    await page.fill('#find', 'S');
    await page.waitForSelector('#sites article');
    await audit();
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices button');
    await page.waitForSelector('#drugPlans article');
    await audit();
    await page.click('#drugPlans > button');
    assert.match(await page.textContent('#medList'), /pantoprazole/i);
    assert.match(await page.locator('#cards article').first().textContent(), /pantoprazole/i);
    await page.click('#medList button');
    await page.click('#presets summary');
    await page.click('#presetsList button:first-child');
    assert.match(await page.textContent('#basket'), /Lab tests/);
    await mode('directory');
    await page.waitForSelector('#sites button');
    await page.click('#sites button');
    assert.equal(await page.locator('#store button').count(), 2);
    await page.click('#store button:first-of-type');
    await mode('guide');
    await audit();
    assert.ok(urls.every((u) => !u.includes('67512') && !u.toLowerCase().includes('pantoprazole')));
    assert.deepEqual(errors, []);
    await page.selectOption('#state', 'WA');
    await page.waitForURL(origin + '/wa/');
    console.log('National browser checks passed');
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
