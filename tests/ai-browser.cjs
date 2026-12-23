// Run on the Pages split as well as against the deployed website.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const origin = process.env.TEST_ORIGIN || "http://127.0.0.1:8123";
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 375, height: 810 } });
    page.setDefaultTimeout(20000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(origin + "/");
    const tools = page.locator("#ai-tools");
    assert.match(await tools.innerText(), /all 50 states and DC/);
    assert.equal(await tools.locator('a[href$="llms.txt"]').getAttribute("href"), "./llms.txt");
    const directory = await page.request.get(origin + "/llms.txt");
    assert(directory.ok());
    assert((await directory.text()).includes("/dc/llms.txt"));
    await tools.locator('a[href$="#local-mcp"]').click();
    await page.waitForURL(origin + "/ai/#local-mcp");
    await page.locator('[data-ai-panel="local"]').waitFor({ state: "visible" });
    assert(await page.locator("#local-mcp").evaluate(el => el.getBoundingClientRect().top < innerHeight));
    await page.goBack();
    await tools.locator(".dataset-link").click();
    await page.waitForURL(origin + "/ai/");
    assert.equal(await page.locator("#ai-market option").count(), 52);
    for (const [state, route] of [
      ["wa", "/wa/king/"],
      ["tx", "/tx/harris/"],
      ["dc", "/dc/district-of-columbia/"],
    ]) {
      await page.goto(origin + route, { waitUntil: "domcontentloaded" });
      const guide = "/" + state + "/ai/";
      await page.waitForFunction((url) => [...document.links].some((a) => a.pathname === url), guide);
      await page.locator('a[href$="ai/"]:visible').first().click();
      await page.waitForURL(origin + guide);
      assert.equal(await page.inputValue("#ai-market"), guide);
      assert.equal(await page.locator("tbody tr").count(), 12);
      const file = "/" + state + "/llms.txt";
      assert.equal(await page.locator("#code-guide").textContent(), "https://benefitpredict.org" + file);
      const response = await page.request.get(origin + file);
      assert(response.ok());
      assert((await response.text()).includes("lookup_billing_code"));
      await page.locator('[data-ai-tab="url"]').press("ArrowRight");
      assert(await page.locator("#code-offline").isVisible());
      assert((await page.locator("#code-offline").textContent()).includes("--state " + state.toUpperCase()));
      for (const id of ["claude", "cursor", "api"]) {
        await page.locator('[data-ai-tab="' + id + '"]').click();
        assert(await page.locator('[data-ai-panel="' + id + '"]').isVisible());
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      }
      assert(
        (await page.locator("#code-curl").textContent()).includes('"state":"' + state.toUpperCase() + '"'),
      );
      assert.equal(
        JSON.parse(await page.locator("#code-cursor").textContent()).mcpServers.benefitpredict.args[0],
        "/path/to/benefitpredict/mcp/server.mjs",
      );
    }
    await page.selectOption("#ai-market", "/ca/ai/");
    await page.waitForURL(origin + "/ca/ai/");
    assert.equal(await page.inputValue("#ai-market"), "/ca/ai/");
    assert.deepEqual(errors, []);
    console.log("AI links, market switching, tools, keyboard tabs and mobile layout passed");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
