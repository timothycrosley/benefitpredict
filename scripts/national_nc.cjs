// North Carolina's published CMS index is served as a browser document.
// Download only its public files, without submitting any applicant information.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const assert = require('node:assert/strict');

const base = 'https://assets.bcbsnc.com/assets/cms/data/';
const { pipeline } = require('node:stream/promises');
const { createGzip } = require('node:zlib');
const root = process.argv[2];

async function summaries(browser) {
  const dir = path.join(__dirname, '../site/us/data/NC');
  const urls = new Set();
  for (const file of fs.readdirSync(dir).filter((name) => name.endsWith('.json'))) {
    for (const plan of JSON.parse(fs.readFileSync(path.join(dir, file))).plans) {
      if (!plan.id.startsWith('11512NC')) continue;
      urls.add(plan.links['Summary of benefits']);
      for (const variant of Object.values(plan.variants || {})) urls.add(variant.summary);
    }
  }
  const folder = path.join(root, 'nc-sbc');
  fs.mkdirSync(folder, { recursive: true });
  const missing = [...urls].filter((url) => {
    assert.match(
      url,
      /^https:\/\/buyonline\.bcbsnc\.com\/assets\/bol\/public\/pdf\/sbc\/Blue_\w+_2027\.pdf$/,
    );
    return !fs.existsSync(path.join(folder, path.basename(url)));
  });
  if (!missing.length) return;
  const page = await browser.newPage();
  await Promise.all([
    page.waitForResponse(
      (r) => r.url() === missing[0] && r.headers()['content-type']?.includes('application/pdf'),
    ),
    page.goto(missing[0], { waitUntil: 'commit' }),
  ]);
  for (const url of missing) {
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.evaluate((href) => {
        const link = document.createElement('a');
        link.href = href;
        link.download = href.split('/').pop();
        link.click();
      }, url),
    ]);
    assert.equal(download.url(), url);
    const data = fs.readFileSync(await download.path());
    assert.equal(data.subarray(0, 5).toString(), '%PDF-');
    fs.writeFileSync(path.join(folder, path.basename(url)), data);
    await download.delete();
  }
  await page.close();
}

async function collect() {
  fs.mkdirSync(root, { recursive: true });
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    await summaries(browser);
    if (process.argv.includes('--summaries-only')) return;
    const page = await browser.newPage();
    await page.goto(base + 'cms-data-index.json', { timeout: 90000 });
    await page.locator('pre').waitFor({ timeout: 30000 });
    const index = JSON.parse(await page.locator('pre').innerText());
    assert.deepEqual(
      index.formulary_urls.slice().sort(),
      ['drugs-1.json', 'drugs-2.json'].map((f) => base + f),
    );
    assert.deepEqual(
      index.provider_urls.slice().sort(),
      [1, 2, 3, 4].map((n) => base + 'providers-' + n + '.json'),
    );
    for (const url of [...index.formulary_urls, ...index.provider_urls]) {
      const providers = index.provider_urls.includes(url);
      const folder = path.join(root, providers ? 'providers' : 'mr');
      fs.mkdirSync(folder, { recursive: true });
      const file = path.join(
        folder,
        createHash('sha256').update(url).digest('hex').slice(0, 20) + (providers ? '.json.gz' : '.json'),
      );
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
      const raw = await download.path();
      const head = Buffer.alloc(512);
      const fd = fs.openSync(raw, 'r');
      try {
        fs.readSync(fd, head);
      } finally {
        fs.closeSync(fd);
      }
      assert.equal(head.toString().trimStart()[0], '[', 'Expected CMS data array');
      if (providers)
        await pipeline(fs.createReadStream(raw), createGzip({ level: 1 }), fs.createWriteStream(temp));
      else await download.saveAs(temp);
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
