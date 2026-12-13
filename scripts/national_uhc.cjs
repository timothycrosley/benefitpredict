// Follow the public state plan-year link with the normal browser download manager.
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
    if (url === '--summaries' || url === '--colorado-summaries') {
      const hashes =
        url === '--summaries'
          ? require('./national_uhc_sbc.json')
          : Object.fromEntries(
              Object.entries(require('./national_colorado_retail.json'))
                .filter(([id]) => id.startsWith('97879CO'))
                .map(([id, row]) => [id + '-01', row.sha256]),
            );
      for (const [key, digest] of Object.entries(hashes)) {
        const dest = require('node:path').join(target, key + '.pdf');
        if (fs.existsSync(dest)) continue;
        const href = 'https://www.uhc.com/ifp/sbc.' + key + '.en.2027.pdf';
        const [file] = await Promise.all([
          page.waitForEvent('download', { timeout: 90000 }),
          page.evaluate((href) => {
            const a = document.createElement('a');
            a.href = href;
            a.download = 'summary.pdf';
            a.click();
          }, href),
        ]);
        assert.equal(file.url(), href.slice(0, -4));
        await file.saveAs(dest + '.part');
        assert.equal(
          require('node:crypto')
            .createHash('sha256')
            .update(fs.readFileSync(dest + '.part'))
            .digest('hex'),
          digest,
          key,
        );
        fs.renameSync(dest + '.part', dest);
        await file.delete();
      }
      return;
    }
    const link = page.locator(`a[href*="${new URL(url).pathname}"]`).first();
    await link.waitFor({ state: 'attached' });
    assert.equal(await link.evaluate((a) => a.href), url);
    const [file] = await Promise.all([
      page.waitForEvent('download', { timeout: 90000 }),
      link.evaluate((a) => {
        a.download = 'formulary.pdf';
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
