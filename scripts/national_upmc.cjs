// Use the public sales guide's Download button. Its PDF URL expires.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

async function guide(root) {
  const target = path.join(root, 'pa', 'upmc-guide.pdf');
  if (fs.existsSync(target)) return;
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage();
    await page.goto('https://flipbooks.upmc.com/2027-inf-sales-guide', { waitUntil: 'domcontentloaded' });
    const button = page
      .frameLocator('#player-iframe')
      .locator('button[aria-label="Download"],button[title="Download"]')
      .first();
    await button.waitFor({ state: 'attached' });
    const download = page.waitForEvent('download');
    await button.press('Enter');
    const url = (await download).url();
    assert.match(
      url,
      /^https:\/\/d3u72tnj701eui\.cloudfront\.net\/E5565E77C6F\/collections\/zklbijho7k\/export\/zklbijho7k\.pdf\?/,
    );
    const pdf = await page.request.get(url);
    assert.ok(pdf.ok() && pdf.headers()['content-type'].startsWith('application/pdf'));
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, await pdf.body());
  } finally {
    await browser.close();
  }
}
guide(process.argv[2]).catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
