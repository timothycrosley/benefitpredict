const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const url = (process.env.TEST_ORIGIN || "http://127.0.0.1:8123") + "/wa/king/";

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    page.on("pageerror", (e) => { throw e; });
    page.setDefaultTimeout(12000);

    await page.goto(url);
    await page.waitForSelector(".best h2", { timeout: 30000 });

    const topPlanName = (await page.locator(".best h2").textContent()).trim();
    const topEyebrow = (await page.locator(".best .eyebrow").textContent()).trim();
    assert.match(topEyebrow, /Lowest estimated cost among plans/);
    assert.ok(await page.locator(".uninsured-reference").isVisible(), "uninsured reference block should be visible");

    // Handoff from Shop to Find care should open on the top-ranked 2027 plan.
    await page.click("[data-mode=find]");
    await page.waitForSelector("#map-heading");
    assert.equal(await page.inputValue("#map-year"), "2027");
    const headingA1 = (await page.locator("#map-heading").textContent()).trim();
    assert.ok(headingA1.includes("2027") && headingA1.includes(topPlanName), `expected 2027 ${topPlanName}, got ${headingA1}`);

    // Person A manually picks a different 2027 plan in Find care.
    const altOption = await page.evaluate(() => {
      const sel = document.getElementById("map-plan");
      const current = sel.value;
      const opt = [...sel.options].find((o) => o.value && o.value !== current);
      return opt ? { value: opt.value, label: opt.textContent.trim() } : null;
    });
    assert.ok(altOption, "expected an alternate 2027 plan option");
    await page.selectOption("#map-plan", altOption.value);
    const headingA2 = (await page.locator("#map-heading").textContent()).trim();
    assert.ok(headingA2.includes("2027") && headingA2.includes(altOption.label), `expected manual plan ${altOption.label}, got ${headingA2}`);

    // Add Person B, rank in Shop, and open Find care for Person B.
    await page.click("[data-mode=choose]");
    await page.waitForSelector(".best h2");
    await page.click("#add-person");
    await page.waitForSelector("#people-tabs-bar .person-tab");
    assert.equal(await page.locator("#people-tabs-bar .person-tab").count(), 2);
    await page.waitForSelector(".best h2");
    const topPlanB = (await page.locator(".best h2").textContent()).trim();
    await page.click("[data-mode=find]");
    await page.waitForSelector("#map-heading");
    const headingB = (await page.locator("#map-heading").textContent()).trim();
    assert.ok(headingB.includes("2027") && headingB.includes(topPlanB), `expected Person B top plan ${topPlanB}, got ${headingB}`);

    // Return to Person A and verify Person A's manually chosen plan is preserved.
    await page.locator("#people-tabs-bar .person-tab").first().click();
    await page.waitForSelector("#map-heading");
    const headingAReturn = (await page.locator("#map-heading").textContent()).trim();
    assert.ok(
      headingAReturn.includes("2027") && headingAReturn.includes(altOption.label),
      `Person A manual plan lost after switching household members: expected ${altOption.label}, got ${headingAReturn}`,
    );

    // Return directly to Person B from Find care and verify Person B's automatic ranked plan is preserved.
    await page.locator("#people-tabs-bar .person-tab").nth(1).click();
    await page.waitForSelector("#map-heading");
    const headingBReturn = (await page.locator("#map-heading").textContent()).trim();
    assert.ok(
      headingBReturn.includes("2027") && headingBReturn.includes(topPlanB),
      `Person B automatic plan bled from Person A: expected ${topPlanB}, got ${headingBReturn}`,
    );

    console.log("WA Find care handoff and multi-person plan retention passed");
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
