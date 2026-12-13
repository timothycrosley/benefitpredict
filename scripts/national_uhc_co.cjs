// Follow the public Colorado plan-year link with the normal browser download manager.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const [url, target] = process.argv.slice(2);
async function collect() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage();
    await page.goto(
      'https://www.uhc.com/member-resources/pharmacy-benefits/prescription-drug-lists/individual-exchange',
      { waitUntil: 'domcontentloaded', timeout: 90000 },
    );
    const link = page.locator('a[href*="IFP_M58661-CO_UHC_IFP_PY27_CO_PDL_v2.pdf"]').first();
    await link.waitFor({ state: 'attached' });
    assert.equal(await link.evaluate((a) => a.href), url);
    const [file] = await Promise.all([
      page.waitForEvent('download', { timeout: 90000 }),
      link.evaluate((a) => {
        a.download = 'colorado.pdf';
        a.click();
      }),
    ]);
    assert.equal(file.url(), url);
    const temp = target + '.part';
    await file.saveAs(temp);
    assert.equal(fs.readFileSync(temp).subarray(0, 4).toString(), '%PDF');
    fs.renameSync(temp, target);
  } finally {
    await browser.close();
  }
}
collect().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
