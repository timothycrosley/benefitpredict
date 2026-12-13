// North Carolina's published CMS index is served as a browser document.
// Download only its public files, without submitting any applicant information.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const assert = require('node:assert/strict');

const base = 'https://assets.bcbsnc.com/assets/cms/data/';
const root = path.join(process.argv[2], 'mr');

async function collect() {
  fs.mkdirSync(root, { recursive: true });
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage();
    await page.goto(base + 'cms-data-index.json', { timeout: 90000 });
    await page.locator('pre').waitFor({ timeout: 30000 });
    const index = JSON.parse(await page.locator('pre').innerText());
    assert.deepEqual(
      index.formulary_urls.slice().sort(),
      ['drugs-1.json', 'drugs-2.json'].map((f) => base + f),
    );
    for (const url of index.formulary_urls) {
      const file = path.join(root, createHash('sha256').update(url).digest('hex').slice(0, 20) + '.json');
      if (fs.existsSync(file)) continue;
      // Files are too large to render or buffer. Save through Chromium's
      // download manager and validate before making the cache entry visible.
      const [download] = await Promise.all([
        page.waitForEvent('download', { timeout: 90000 }),
        page.evaluate((href) => {
          const link = document.createElement('a');
          link.download = href.split('/').pop();
          link.href = href;
          link.click();
        }, url),
      ]);
      assert.equal(download.url(), url);
      const temp = file + '.part';
      await download.saveAs(temp);
      const head = Buffer.alloc(512);
      const fd = fs.openSync(temp, 'r');
      try {
        fs.readSync(fd, head);
      } finally {
        fs.closeSync(fd);
      }
      assert.equal(head.toString().trimStart()[0], '[', 'Expected CMS drug array');
      fs.renameSync(temp, file);
      await download.delete();
      console.log(url, fs.statSync(file).size);
    }
  } finally {
    await browser.close();
  }
}
collect().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
