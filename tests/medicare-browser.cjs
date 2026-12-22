// Local candidate with national CMS files. All household inputs stay in the browser.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const origin = process.env.TEST_ORIGIN || "http://127.0.0.1:8137";
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage({ viewport: { width: 375, height: 900 } });
    const errors = [],
      urls = [];
    page.on("pageerror", (e) => {
      errors.push(e.message);
      console.log(e.message);
    });
    page.setDefaultTimeout(7000);
    await page.route("**/*", (r) => {
      urls.push(r.request().url());
      return r
        .request()
        .url()
        .startsWith(origin + "/")
        ? r.continue()
        : r.abort();
    });
    await page.goto(origin + "/us/");
    await page.selectOption("#state", "TX");
    await page.waitForSelector("#county:enabled", { state: "attached" });
    if (await page.isVisible("#county")) await page.selectOption("#county", "48201");
    else await page.click('#countyDirectory a[data-county="48201"]');
    await page.waitForFunction(() => document.title.includes("Harris County"));
    if (await page.isVisible("#zip")) await page.fill("#zip", "77002");
    await page.click("#hh-more > summary");
    await page.waitForSelector("#coveredAges");
    await page.fill("#coveredAges", "62");
    await page.fill("#size", "2");
    await page.fill("#income", "43000");
    const premiums = async () => {
      const first = page.locator("#cards article").first();
      if (await first.locator(".metrics").isHidden()) await first.locator(".plan > summary").click();
      return first.locator(".metrics").innerText();
    };
    const solo = await premiums(),
      savings = await page.innerText("#savings");
    assert.match(savings, /federal credit/i);
    await page.fill("#size", "");
    await page.fill("#coveredAges", "66, 62");
    await page.waitForSelector("[data-person-year]");
    assert.equal(await page.inputValue("#size"), "2");
    assert.equal(await page.innerText("#savings"), savings);
    assert.match(await page.innerText("[data-shopping]"), /1 shopping/);
    assert.equal(await page.locator("#careMember option").count(), 1);
    assert.match(await page.locator("#careMember option").textContent(), /Person 2/);
    const mixed = await premiums();
    assert.match(mixed, /household year/i);
    const premium = (s) => s.split(/Premium \/ month/i)[1]?.split("\n")[1];
    assert.ok(premium(solo));
    assert.equal(premium(mixed), premium(solo));
    const p = page.locator('[data-person="0"]');
    await p.locator("[name=providerZip]").fill("77002");
    await p.locator("[name=providerZip]").blur();
    await p.locator("[data-care]").selectOption("tsh");
    assert.match(await p.locator(".member-line strong").innerText(), /\$0\.00/);
    assert.match(await p.locator(".member-line").innerText(), /medically necessary/);
    await p.locator('[data-remove="tsh"]').click();
    await p.locator("[data-care]").selectOption("pcp");
    await p.locator('[data-count="pcp"]').fill("4");
    await p.locator('[data-count="pcp"]').blur();
    assert.match(await p.innerText(), /Part B|assigned/);
    assert.doesNotMatch(await p.innerText(), /No matching fee|CMS rates unavailable/);
    const unprotected = await p.locator("[data-person-year]").innerText();
    await p.locator('[data-setting="pcp"]').selectOption("1");
    assert.match(await p.innerText(), /Clinician only/);
    assert.notEqual(await p.locator("[data-person-year]").innerText(), unprotected);
    await p.locator('[data-setting="pcp"]').selectOption("0");
    assert.equal(await p.locator("[data-person-year]").innerText(), unprotected);
    await p.locator("[name=supplement]").selectOption("G");
    assert.match(await p.innerText(), /Medigap premium/);
    await p.locator("[name=gapPremium]").fill("100");
    await p.locator("[name=gapPremium]").blur();
    assert.notEqual(await p.locator("[data-person-year]").innerText(), unprotected);
    assert.match(await p.locator(".member-line strong").first().innerText(), /292\.00/);
    await p.locator("[name=supplement]").selectOption("F");
    assert.match(await p.locator(".member-line strong").first().innerText(), /0\.00/);
    await p.locator("[data-care]").selectOption("er");
    assert.match(await p.innerText(), /Clinician only/);
    assert.match(await p.innerText(), /Partial 2027/);
    await page.locator("#coverageMembers").screenshot({ path: "build/wa-public-coverage/national-household.png" });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (await page.isHidden("#saveLocal")) await page.click("#saved summary");
    await page.click("#saveLocal");
    await p.locator("[name=supplement]").selectOption("none");
    await page.click("#openLocal");
    await page.waitForFunction(() => document.querySelector("#saveStatus").textContent.includes("reopened"));
    assert.equal(await p.locator("[name=supplement]").inputValue(), "F");
    assert.equal(await p.locator('[data-count="pcp"]').inputValue(), "4");
    assert.equal(await page.innerText("#savings"), savings);
    await page.locator("#program").selectOption("market");
    assert.match(await page.innerText("#savings"), /Full Marketplace/);
    await page.locator('#person-coverage [data-cov="workplace"]').click();
    assert.match(await p.innerText(), /pays first/);
    const medicare = page.locator('#person-coverage [data-cov="medicare"]');
    assert.equal(await medicare.textContent(), "Original Medicare (Parts A & B)");
    await medicare.click();
    assert.equal(await medicare.textContent(), "Medicare");
    await page.fill("#coveredAges", "66, 69");
    assert.match(await page.innerText("[data-household-year]"), /6,225\.60/);
    if (await page.isHidden("#saveLocal")) await page.click("#saved summary");
    await page.click("#saveLocal");
    await page.fill("#coveredAges", "66");
    await page.click("#openLocal");
    await page.waitForFunction(() => document.querySelector("#saveStatus").textContent.includes("reopened"));
    assert.ok(await page.isEnabled("#saveLocal"));
    assert.match(await page.innerText("[data-household-year]"), /6,225\.60/);
    await page.fill("#coveredAges", "66");
    assert.equal(await page.locator("#cards article").count(), 0);
    assert.ok(await p.locator("[data-person-year]").isVisible());
    await page.fill("#coveredAges", "8");
    await page.locator("#program").selectOption("appleMember");
    const otherMedicare = page.locator('#program option[value="medicare"]');
    assert.equal(await otherMedicare.textContent(), "Original Medicare (Parts A & B)");
    await page.locator("#program").selectOption("medicare");
    assert.equal(await otherMedicare.textContent(), "Medicare");
    assert.ok(await p.locator("[name=supplement]").isVisible());
    assert.ok(!urls.some((u) => u.includes("77002") || u.includes("43000") || u.includes("/wa/review/")));
    assert.deepEqual(errors, []);
    console.log("Mixed household premiums, savings, age defaults, care, Medigap, phone layout and privacy passed");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
