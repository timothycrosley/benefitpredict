// Download the visible Nevada DOI individual reports. Never submit applicant data.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const root = path.join(process.argv[2], 'nv');
const source = 'https://di.nv.gov/nv/r/doi/insurance-rates/health-insurance-rates';

async function collect() {
  fs.mkdirSync(root, { recursive: true });
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(45000);
    await page.goto(source, { waitUntil: 'domcontentloaded' });
    await page.selectOption('#P2_PLAN_YEAR', { label: '2027' });
    await page.selectOption('#P2_ONEXCHANGE', 'Yes');
    await page.selectOption('#P2_INS_TYPE', 'Individual');
    const report = page.locator('#xlsx_ir');
    const rows = report.locator('table tbody tr td:first-child a');
    const search = page.getByRole('button', { name: 'Search', exact: true }).first();
    for (const age of [21, ...Array.from({ length: 51 }, (_, i) => i + 14).filter((n) => n !== 21)]) {
      const file = path.join(root, 'age' + age + '.json');
      if (fs.existsSync(file)) continue;
      const value = age === 14 ? '0-14' : age === 64 ? '64 and over' : String(age);
      await page.selectOption('#P2_AGE', value);
      await Promise.all([page.waitForNavigation({ waitUntil: 'domcontentloaded' }), search.click()]);
      await rows.first().waitFor();
      await page.waitForTimeout(1500);
      if ((await rows.count()) === 50) await page.selectOption('#xlsx_row_select', { label: 'All' });
      await rows.nth(2031).waitFor({ state: 'attached' });
      assert.equal(await rows.count(), 2032);
      assert.equal(await page.inputValue('#P2_PLAN_YEAR'), '1/1/2027');
      assert.equal(await page.inputValue('#P2_AGE'), value);
      assert.equal(await page.inputValue('#P2_ONEXCHANGE'), 'Yes');
      assert.equal(await page.inputValue('#P2_INS_TYPE'), 'Individual');
      const data = await report.locator('table tbody tr').evaluateAll(
        (els, links) =>
          els.map((e) => {
            const cells = [...e.cells].map((c) => c.innerText);
            if (links && e.cells[0].querySelector('a') && cells[0] !== 'Plan Name')
              cells.push(e.cells[0].querySelector('a').href);
            return cells;
          }),
        age === 21,
      );
      fs.writeFileSync(file, JSON.stringify(data));
      console.log('Collected Nevada age', value);
    }
  } finally {
    await browser.close();
  }
}
collect().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
