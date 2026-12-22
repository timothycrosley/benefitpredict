// Run against scripts/wa_public_coverage.py --serve 8137 after building the WA extracts.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  const errors = [];
  try {
    for (const [slug, width, fee] of [
      ["king", 1280, "107.07"],
      ["spokane", 375, "97.11"],
    ]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      page.on("pageerror", (error) => {
        console.error(error);
        errors.push(error);
      });
      page.setDefaultTimeout(6000);
      await page.route("**/*", (route) =>
        new URL(route.request().url()).hostname === "127.0.0.1" ? route.continue() : route.abort(),
      );
      await page.goto("http://127.0.0.1:8137/wa/" + slug + "/");
      const choose = async (value) => {
        const direct = page.locator(`#person-coverage [data-cov="${value}"]`);
        if (await direct.count()) await direct.click();
        else await page.selectOption("#program", value);
        assert.equal(await page.textContent("#person-coverage-label"), "Coverage", value);
      };
      const mode = (name) => page.click(`.modes [data-mode="${name}"]`);
      async function pickItem(query, id) {
        await page.fill("#have-q", query);
        await page.click(`#have-picker [data-item="${id}"]`);
        await page.waitForSelector("#eob .eob [data-cost]");
        assert.ok(await page.isVisible("#have-care"));
        assert.equal(await page.locator("[data-coverage-overview]").count(), 0);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), id);
      }
      async function capture(name) {
        if (!process.env.SCREENSHOTS) return;
        await page.locator(".modes").evaluate((el) => el.scrollIntoView({ block: "start" }));
        await page.screenshot({ path: "build/wa-public-coverage/" + name + "-" + slug + ".png" });
      }
      const buttons = () => page.locator("#person-coverage [data-cov]").allTextContents();
      const options = () => page.locator("#program option:not([disabled])").allTextContents();
      const cost = () => page.innerText("[data-cost]");
      await page.waitForSelector("#program");
      assert.deepEqual(await buttons(), ["Marketplace", "Workplace"]);
      assert.deepEqual(await options(), ["Apple Health", "Original Medicare (Parts A & B)", "Uninsured"]);
      await page.fill("#income", "10000");
      assert.deepEqual(await buttons(), ["Apple Health", "Marketplace"]);
      assert.deepEqual(await options(), ["Workplace", "Original Medicare (Parts A & B)", "Uninsured"]);
      await page.fill("#income", "");
      await page.fill("#person-age", "85");
      await page.waitForSelector("#program-panel [name=supplement]");
      assert.deepEqual(await buttons(), ["Medicare", "Workplace"]);
      assert.deepEqual(await options(), ["Apple Health", "Marketplace", "Uninsured"]);
      await page.fill("#person-age", "45");
      assert.equal(await page.getAttribute("[data-cov=market]", "aria-pressed"), "true");
      await page.fill("#person-age", "66");
      await page.waitForSelector(".program-year");
      assert.deepEqual(await page.locator("[name=supplement] option").allTextContents(), [
        "None",
        "Medigap Plan G",
        "Medigap Plan F",
      ]);
      await page.waitForSelector('#plan-year-estimate [data-price-item="pcp"]');
      await capture("coverage");
      await mode("have");
      await pickItem("primary", "pcp");
      await page.waitForFunction((fee) => document.querySelector("[data-cost]")?.textContent === "$" + fee, fee);
      await capture("service");
      await pickItem("physical", "physical");
      assert.equal(await cost(), "Not covered");
      await page.selectOption("[name=visitType]", "wellness");
      assert.equal(await cost(), "$0.00");
      await pickItem("emergency", "er");
      assert.match(await cost(), /clinician/);
      await pickItem("sertraline", "rx_sertraline");
      assert.equal(await cost(), "Part D is separate");
      await page.click("[data-add-program]");
      await page.check("#pay-cash");
      assert.match(await cost(), /^\$/);
      await mode("plan");
      const check = '#plan-care-checklist [data-use-cash="rx_sertraline"]';
      await page.waitForSelector(check + ":checked");
      const before = await page.innerText("#hh-total-full");
      await page.uncheck(check);
      assert.notEqual(await page.innerText("#hh-total-full"), before);
      await page.check(check);
      await page.reload();
      await page.waitForSelector(check + ":checked");
      await page.selectOption("[name=supplement]", "F");
      await page.fill("[name=gapPremium]", "125");
      await page.locator("[name=gapPremium]").blur();
      await mode("have");
      await pickItem("primary", "pcp");
      assert.equal(await cost(), "$0.00");
      await mode("find");
      await page.waitForSelector("#map-list [data-row]");
      await mode("plan");
      await choose("workplace");
      assert.match(await page.innerText("#program-hint"), /pays first/);
      assert.deepEqual(await buttons(), ["Original Medicare (Parts A & B)", "Workplace"]);
      if (process.env.SCREENSHOTS)
        await page.locator("#person-coverage").screenshot({ path: "build/wa-public-coverage/choice-" + slug + ".png" });
      await choose("market");
      assert.match(await page.innerText("#program-hint"), /Full Marketplace/);
      await choose("appleMember");
      await page.waitForSelector("#plans .apple-row");
      for (const w of width === 375 ? [320, 360, 375] : [width]) {
        await page.setViewportSize({ width: w, height: 900 });
        const space = await page.locator("#program").evaluate((menu) => {
          const style = getComputedStyle(menu);
          const ctx = document.createElement("canvas").getContext("2d");
          ctx.font = style.font;
          return menu.clientWidth - ctx.measureText(menu.selectedOptions[0].text).width;
        });
        if (process.env.SCREENSHOTS)
          await page.locator("#person-coverage").screenshot({ path: "build/wa-public-coverage/apple-picker-" + w + ".png" });
        assert.ok(space >= 30, "Apple Health needs space for padding and the dropdown arrow at " + w);
      }
      await page.locator("#plans .apple-row summary").first().click();
      await page.locator("[data-use-apple]").first().click();
      await page.waitForSelector("#my-benefits .apple-plan");
      await page.click("#add-person");
      await page.fill("#person-age", "12");
      await choose("medicare");
      await page.waitForSelector("[name=supplement]");
      await page.fill("#person-age", "35");
      assert.equal(await page.inputValue("#program"), "medicare");
      assert.equal(await page.textContent("#program option:checked"), "Medicare");
      assert.equal(await page.textContent("#person-coverage-label"), "Coverage");
      if (process.env.SCREENSHOTS)
        await page.locator("#person-coverage").screenshot({ path: "build/wa-public-coverage/selected-" + slug + ".png" });
      for (const id of ["workplace", "market", "workplace"]) {
        await choose(id);
        assert.deepEqual(await buttons(), ["Marketplace", "Workplace"]);
        assert.deepEqual(await options(), ["Apple Health", "Original Medicare (Parts A & B)", "Uninsured"]);
      }
      await choose("none");
      await mode("have");
      await page.fill("#have-q", "primary");
      await page.click('#have-picker [data-item="pcp"]');
      assert.match(await page.innerText("#eob"), /Hospital charges only/i);
      await capture("cash");
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.click("#open-wizard");
      const wizard = page.locator('[data-wiz-field="coverage"]').last();
      const medicare = wizard.locator('option[value="medicare"]');
      assert.equal(await medicare.textContent(), "Original Medicare (Parts A & B)");
      await wizard.selectOption("medicare");
      assert.equal(await medicare.textContent(), "Medicare");
      await wizard.selectOption("market");
      assert.equal(await medicare.textContent(), "Original Medicare (Parts A & B)");
      await page.close();
      console.log(slug, "passed");
    }
    if (process.env.ALL_COUNTIES) {
      const counties = Object.keys(require("../build/wa-site-r2/WA/apple-health/plans.json").counties);
      assert.equal(counties.length, 39);
      const page = await browser.newPage();
      page.setDefaultTimeout(7000);
      page.on("pageerror", (e) => errors.push(e));
      await page.route("**/*", (route) =>
        new URL(route.request().url()).hostname === "127.0.0.1" ? route.continue() : route.abort(),
      );
      for (const county of counties) {
        await page.goto("http://127.0.0.1:8137/wa/" + county.toLowerCase().replaceAll(" ", "-") + "/");
        await page.selectOption("#program", "medicare");
        await page.waitForSelector(".program-year");
        await page.click('.modes [data-mode="have"]');
        await page.fill("#have-q", "primary");
        await page.click('#have-picker [data-item="pcp"]');
        await page.waitForFunction(() => document.querySelector("[data-cost]")?.textContent.startsWith("$"));
      }
      console.log("All WA counties priced Medicare");
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
