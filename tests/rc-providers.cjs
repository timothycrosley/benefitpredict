// Standalone local pilot test. Requires the verified dataset and preview server.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch();
  try {
    for (const width of [375, 1280]) {
      const page = await browser.newPage({viewport: {width, height: 850}});
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      await page.goto("http://127.0.0.1:"+(process.env.RC_PORT||8137)+"/wa/workplace/providers.html");
      for (const payer of ["cigna","uhc","bcbs","anthem","aetna"]) {
        await page.selectOption("#payer",payer);
        await page.fill("#code","99213");
        await page.click("form button");
        await page.waitForSelector("article",{timeout: 10000});
        console.log(width,payer,await page.textContent("#status"));
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
        assert.match(await page.locator("article strong").first().textContent(),/^\$/);
        await page.fill("#clinic","zzz missing provider");
        assert.equal(await page.locator("article").count(),0);
        await page.fill("#clinic","");
        await page.fill("#search","zzz missing network");
        assert.match(await page.textContent("#status"),/No matching network/);
        await page.fill("#search","");
        await page.selectOption("#county","Pierce");
        assert.match(await page.textContent("#status"),/Pierce County/);
        await page.selectOption("#county","King");
      }
      await page.fill("#code","D1111");
      await page.click("form button");
      assert.equal(await page.locator("article").count(),0);
      assert.match(await page.textContent("#status"),/non-dental/);
      assert.deepEqual(errors,[]);
      await page.close();
    }
  } finally {await browser.close();}
})();
