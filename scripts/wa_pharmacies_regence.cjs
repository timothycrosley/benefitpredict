// Search a public pharmacy finder by WA ZIP. No member or user data is involved.
// This finder alone cannot establish plan-specific network participation.
const {chromium} = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const [folder, zipFile] = process.argv.slice(2);
const zips = JSON.parse(fs.readFileSync(zipFile));
const suffix = "/api/prime";
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH});
  try {
    const page = await browser.newPage();
    await page.goto("https://www.shop.regence.com/individual/pharmacy", {waitUntil:"domcontentloaded"});
    const input = page.locator("#pac-input");
    for (const zip of zips) {
      if (!/^9[89]\d{3}$/.test(zip)) throw Error("Invalid ZIP");
      const target = path.join(folder, "reg-" + zip + ".json");
      if (fs.existsSync(target)) continue;
      await input.fill(zip);
      const place = page.locator(".pac-item").filter({hasText:zip}).filter({hasText:/, WA/}).first();
      try {
        await place.waitFor({timeout:5000});
        const [response] = await Promise.all([
          page.waitForResponse(r => new URL(r.url()).pathname.endsWith(suffix) && r.status() === 200, {timeout:15000}),
          place.click()
        ]);
        const rows = (await response.json()).data.rxPlanPharmaciesNearMe;
        if (!Array.isArray(rows)) throw Error("Unexpected Regence finder response");
        fs.writeFileSync(target, JSON.stringify(rows));
        console.log(zip, rows.length);
      } catch (e) {
        console.warn(zip, e.message.split("\n")[0]);
      }
      await page.waitForTimeout(1500);
    }
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
