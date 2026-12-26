// Start a static server for site/ before running. See README for dependencies.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const axe = require.resolve("axe-core/axe.min.js");
const origin = process.env.TEST_ORIGIN || "http://127.0.0.1:8123";

async function audit(page, view) {
  const result = await page.evaluate(async () => {
    const report = await window.axe.run({runOnly:{type:"tag",values:["wcag2a","wcag2aa","wcag21aa"]}});
    return {
      overflow: document.documentElement.scrollWidth - innerWidth,
      issues: report.violations.map(v => [v.id,v.nodes[0].target,v.nodes[0].failureSummary]),
    };
  });
  assert.deepEqual(result, {overflow:0,issues:[]}, view+" "+JSON.stringify(result));
}

async function checkCareSearch(page, mode) {
  const picker = page.locator(`#${mode}-picker`);
  const input = picker.locator("input");
  const categories = picker.locator(".chips");
  const results = picker.locator(".options");
  assert.ok(await categories.isVisible());
  await input.fill("pa");
  assert.ok(await categories.isHidden());
  assert.ok(await results.locator("button").count() > 1);
  const field = await input.boundingBox();
  const first = await results.locator("button").first().boundingBox();
  assert.ok(first.y - field.y - field.height < 55);
  for (const query of ["pantoprazole 20mg", "Pantoprazole 20 mg", "Protonix 20MG"]) {
    await input.fill(query);
    assert.ok(await results.locator('[data-item="rx_pantoprazole_20_all"]').isVisible());
    assert.doesNotMatch(await results.innerText(), /40 mg/);
  }
  await input.fill("pantoprazole 40mg");
  assert.ok(await results.locator('[data-item="rx_pantoprazole_20_all"]').isVisible());
  await input.fill("zzzmissing");
  assert.match(await results.innerText(), /Nothing matches/);
  await picker.locator("[data-browse]").click();
  assert.equal(await input.inputValue(), "");
  assert.ok(await categories.isVisible());
  await input.fill("vaccine");
  assert.ok(await results.locator("[data-guide=highlights][data-topic=vaccin]").isVisible());
  await input.fill("");
  assert.ok(await categories.isVisible());
}

async function checkProcedureSearch(browser) {
  const { gzipSync } = require("node:zlib");
  const fixtureIndex = gzipSync(Buffer.from(JSON.stringify({
    codes: {
      "87880": "g_micro", "87651": "g_micro", "87070": "g_micro",
      "87804": "g_micro", "90686": "g_vax", "87631": "g_micro",
      "J0897": "g_drug", "73721": "g_img", "70551": "g_img", "70553": "g_img",
      "71250": "g_img", "71260": "g_img", "A7035": "g_dme", "A7036": "g_dme", "E0601": "g_dme",
      "45378": "g_proc", "17000": "g_legacy_wart", "17110": "g_proc",
    },
    groups: {
      g_micro: { name: "Microbiology tests · E", part: "p1" },
      g_vax: { name: "Immunization or injection · A", part: "p1" },
      g_drug: { name: "Medication administered by a provider", part: "p1" },
      g_img: { name: "Diagnostic imaging · A", part: "p1" },
      g_dme: { name: "Home medical equipment", part: "p1" },
      g_proc: { name: "Outpatient procedure · A", part: "p1" },
      g_legacy_wart: { name: "Wart or skin spot freeze", part: "p1" },
    },
    networks: { regence: { date: "2026-12-01", link: "verified" } },
  })));

  const page = await browser.newPage({ viewport: { width: 1280, height: 820 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(6000);
  try {
    await page.route("**/releases/wa-*/WA/index.json.gz", r => r.fulfill({
      status: 200,
      contentType: "application/gzip",
      body: fixtureIndex,
    }));
    await page.goto(origin + "/wa/king/");
    await page.waitForSelector("#status", { state: "hidden" });

    for (const [mode, inputSel, listSel] of [
      ["have", "#have-q", "#have-picker .options"],
      ["choose", "#choose-q", "#choose-picker .options"],
    ]) {
      await page.click(`[data-mode=${mode}]`);
      await page.fill(inputSel, "strep");
      await page.waitForSelector(`${listSel} [data-r2-code="87880"]`);
      const strepItems = await page.locator(`${listSel} li button`).allInnerTexts();
      assert.ok(strepItems.slice(0, 3).some(t => /87880/.test(t)), `${mode}: expected 87880 in top 3 for strep, got ${strepItems.slice(0, 4).join(" | ")}`);
      assert.ok(strepItems.slice(0, 3).some(t => /87651/.test(t)), `${mode}: expected 87651 in top 3 for strep, got ${strepItems.slice(0, 4).join(" | ")}`);
      assert.ok(!strepItems.some(t => /CPAP/i.test(t)), `${mode}: strep must not return CPAP equipment, got ${strepItems.join(" | ")}`);

      await page.fill(inputSel, "flu");
      await page.waitForSelector(`${listSel} [data-r2-code="87804"]`);
      const fluItems = await page.locator(`${listSel} li button`).allInnerTexts();
      const idx87804 = fluItems.findIndex(t => /87804/.test(t));
      const idxFluox = fluItems.findIndex(t => /Fluoxetine/i.test(t));
      assert.ok(idx87804 >= 0 && idx87804 < 5, `${mode}: expected Rapid flu swab test (87804) in top 5 for flu, got index ${idx87804}`);
      assert.ok(idxFluox === -1 || idx87804 < idxFluox, `${mode}: 87804 must rank above Fluoxetine for flu`);

      await page.fill(inputSel, "knee mri with contrast");
      const contrastItems = await page.locator(`${listSel} li button`).allInnerTexts();
      assert.ok(!contrastItems.some(t => /73721|without contrast/i.test(t)), `${mode}: knee mri with contrast must exclude without-contrast 73721`);

      await page.fill(inputSel, "brain mri with and without contrast");
      await page.waitForSelector(`${listSel} [data-r2-code="70553"]`);

      // Exact code 45378 preserves independent billing lookup alongside curated Screening colonoscopy.
      await page.fill(inputSel, "45378");
      await page.waitForSelector(`${listSel} [data-r2-code="45378"]`);
      const c45378First = await page.locator(`${listSel} li button`).first().innerText();
      assert.match(c45378First, /45378/, `${mode}: exact code 45378 must surface independent lookup first, got ${c45378First}`);

      // Exact code 17000 preserves Premalignant skin spot freeze first, and wart excludes 17000.
      await page.fill(inputSel, "17000");
      await page.waitForSelector(`${listSel} [data-r2-code="17000"]`);
      const c17000First = await page.locator(`${listSel} li button`).first().innerText();
      assert.match(c17000First, /Premalignant/i, `${mode}: exact code 17000 must surface premalignant freeze first, got ${c17000First}`);

      await page.fill(inputSel, "wart");
      await page.waitForSelector(`${listSel} [data-r2-code="17110"]`);
      const wartItems = await page.locator(`${listSel} li button`).allInnerTexts();
      assert.ok(!wartItems.some(t => /17000|Wart or skin spot freeze/i.test(t)), `${mode}: wart must not return 17000, got ${wartItems.join(" | ")}`);

      // CPAP search inherits priority so CPAP machine ranks #1 ahead of accessories.
      await page.fill(inputSel, "cpap");
      const cpapFirst = await page.locator(`${listSel} li button`).first().innerText();
      assert.match(cpapFirst, /CPAP machine/i, `${mode}: cpap must rank CPAP machine #1, got ${cpapFirst}`);

      await page.fill(inputSel, "J0897");
      if (mode === "choose") {
        const disabledBtn = page.locator(`${listSel} li button[disabled]`).first();
        assert.ok(await disabledBtn.isVisible(), "choose: J0897 must be disabled as Unit price only");
        assert.match(await disabledBtn.innerText(), /Unit price only/);
      } else {
        assert.ok(await page.locator(`${listSel} [data-r2-code="J0897"]`).isVisible(), "have: J0897 must remain selectable for unit lookup");
      }
    }

    // Repeated search after adding 87880 to expected care must NOT duplicate the billing code.
    const fixturePlans = gzipSync(Buffer.from(JSON.stringify({
      2027: { plans: [{ id: "PLAN1", network: "regence" }] },
      providers: [["Seattle Clinic", "Seattle", 1]],
      referrals: {},
    })));
    const fixturePart = gzipSync(Buffer.from(JSON.stringify({
      "87880": [[0, "regence", "negotiated", "professional", "", [2500]]],
    })));
    await page.route("**/releases/wa-*/WA/king/plans.json.gz", r => r.fulfill({ status: 200, contentType: "application/gzip", body: fixturePlans }));
    await page.route("**/releases/wa-*/WA/king/p1.json.gz", r => r.fulfill({ status: 200, contentType: "application/gzip", body: fixturePart }));
    await page.click("[data-mode=choose]");
    await page.fill("#choose-q", "87880");
    await page.click('#choose-picker .options [data-r2-code="87880"]');
    await page.waitForSelector('#cart [data-line="code:87880"]');
    await page.fill("#choose-q", "flu");
    await page.fill("#choose-q", "87880");
    const repeat87880 = await page.locator("#choose-picker .options li button").allInnerTexts();
    assert.equal(repeat87880.length, 1, `expected single 87880 row after adding to care, got ${repeat87880.join(" | ")}`);
    assert.match(repeat87880[0], /✓ 1/);
  } finally {
    await page.close();
  }

  // Failed & delayed R2 index loads must preserve static vocabulary search and never regress to legacy labels or screening-only 45378.
  const offlinePage = await browser.newPage({ viewport: { width: 1280, height: 820 }, reducedMotion: "reduce" });
  offlinePage.setDefaultTimeout(6000);
  try {
    let releaseDelayed;
    const delayedGate = new Promise(resolve => { releaseDelayed = resolve; });
    await offlinePage.route("**/releases/wa-*/WA/index.json.gz", async r => {
      await delayedGate;
      await r.abort();
    });
    await offlinePage.goto(origin + "/wa/king/");
    await offlinePage.waitForSelector("#status", { state: "hidden" });
    await offlinePage.click("[data-mode=have]");

    // While index is still delayed/loading, strep already returns 87880 & 87651 with loading indicator.
    await offlinePage.fill("#have-q", "strep");
    await offlinePage.waitForSelector('#have-picker .options [data-r2-code="87880"]');
    const loadingText = await offlinePage.locator('#have-picker .options [data-r2-code="87880"]').innerText();
    assert.match(loadingText, /Checking local prices/);

    // Once index load fails, results remain searchable with clear unavailable-prices status.
    releaseDelayed();
    await offlinePage.waitForFunction(() => /Local prices unavailable/.test(document.querySelector("#have-picker .options")?.innerText || ""));

    await offlinePage.fill("#have-q", "45378");
    const offline45378First = await offlinePage.locator("#have-picker .options li button").first().innerText();
    assert.match(offline45378First, /45378/, `offline 45378 must still show independent lookup first, got ${offline45378First}`);

    await offlinePage.fill("#have-q", "wart");
    const offlineWart = await offlinePage.locator("#have-picker .options li button").allInnerTexts();
    assert.ok(offlineWart.some(t => /17110/.test(t)), `offline wart must still show 17110, got ${offlineWart.join(" | ")}`);
    assert.ok(!offlineWart.some(t => /17000|Wart or skin spot freeze/i.test(t)), `offline wart must never show legacy 17000, got ${offlineWart.join(" | ")}`);

    await offlinePage.fill("#have-q", "17000");
    const offline17000 = await offlinePage.locator("#have-picker .options li button").allInnerTexts();
    assert.ok(!offline17000.some(t => /Wart or skin spot freeze/i.test(t)), `offline 17000 must never show legacy wart label, got ${offline17000.join(" | ")}`);
  } finally {
    await offlinePage.close();
  }

  // Delayed-to-loaded transition when a known service (99406) has no published WA prices: must stay visible, never fall back to CPAP, and disable adding in Choose a plan.
  const partialPage = await browser.newPage({ viewport: { width: 1280, height: 820 }, reducedMotion: "reduce" });
  partialPage.setDefaultTimeout(6000);
  try {
    let releaseIndex;
    const indexGate = new Promise(resolve => { releaseIndex = resolve; });
    await partialPage.route("**/releases/wa-*/WA/index.json.gz", async r => {
      await indexGate;
      await r.fulfill({ status: 200, contentType: "application/gzip", body: fixtureIndex });
    });
    await partialPage.goto(origin + "/wa/king/");
    await partialPage.waitForSelector("#status", { state: "hidden" });
    await partialPage.click("[data-mode=choose]");
    await partialPage.fill("#choose-q", "quit-smoking counseling");
    await partialPage.waitForSelector('#choose-picker .options [data-r2-code="99406"]');
    assert.match(await partialPage.locator('#choose-picker .options [data-r2-code="99406"]').innerText(), /Checking local prices/);

    // Once the index finishes loading without 99406, 99406 stays #1 with "No published WA prices" and disabled "No WA prices" button.
    releaseIndex();
    await partialPage.waitForFunction(() => /No published WA prices/.test(document.querySelector("#choose-picker .options")?.innerText || ""));
    const firstChoose = await partialPage.locator("#choose-picker .options li button").first().innerText();
    assert.match(firstChoose, /Quit-smoking counseling/);
    assert.match(firstChoose, /99406/);
    assert.match(firstChoose, /No WA prices/);
    assert.ok(await partialPage.locator("#choose-picker .options li button").first().isDisabled());
    assert.doesNotMatch(firstChoose, /CPAP/i);
  } finally {
    await partialPage.close();
  }
}

async function checkCounties(browser) {
  const page = await browser.newPage({viewport:{width:375,height:820}});
  page.setDefaultTimeout(7000);
  await page.clock.setFixedTime(new Date("2026-12-12T20:00:00Z"));

  const errors = [];
  page.on("pageerror",e=>errors.push(e.message));
  await page.goto(origin+"/wa/king/");
  await page.click(".county");
  await page.waitForSelector(".directory");
  const urls = await page.locator(".directory a").evaluateAll(nodes=>nodes.map(a=>a.href));
  assert.equal(new Set(urls).size,39);
  await page.addScriptTag({path:axe});
  await audit(page,"Washington directory");
  const downloads = [];
  page.on("request", req=>downloads.push(req.url()));
  for (const url of urls) {
    downloads.length = 0;
    await page.goto(url);
    await page.waitForSelector(".best h2");
    const name = await page.getAttribute("body","data-county") || "King";
    await page.waitForSelector('#areaSelectors #county:enabled');
    assert.equal(await page.inputValue('#state'), 'WA');
    assert.equal(await page.locator('#county option').count(), 40);
    assert.ok((await page.textContent(".county")).includes(name+" County"),url);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth - innerWidth),0,url);
    assert.ok(!downloads.some(path=>/\.pmtiles|\/(?:doctors|practices|clinic-prices|quotes)\.json/.test(path)),url);
    const slug = name.toLowerCase().replaceAll(" ", "-");
    const states = origin + '/us/data/states.json';
    const json = downloads.filter(path=>path.includes("/data/"));
    const waRel = path => {
      const pn = new URL(path).pathname;
      const m = pn.match(/^\/releases\/wa-site-[^/]+\/WA\/(.+)$/);
      return m ? m[1] : pn.startsWith("/wa/") ? pn.slice(4) : null;
    };
    const allowedData = path => {
      const rel = waRel(path);
      return path === states || rel && (rel.startsWith(slug + "/data/") || rel === "data/off-exchange.json" || rel === "data/cash-prices.json");
    };
    assert.equal(json.filter(path => path === states).length, 1, url);
    assert.ok(json.length >= 6 && json.every(allowedData), url);
    const fs = require("node:fs"), pathMod = require("node:path");
    const waRoot = fs.existsSync(pathMod.join(__dirname, "../site/wa/king/data/plans.json"))
      ? pathMod.join(__dirname, "../site/wa") : pathMod.join(__dirname, "../build/wa-site-r2/WA");
    const bytes = json.reduce((n,p) => n + fs.statSync(p === states
      ? pathMod.join(__dirname, '../site/us/data/states.json') : pathMod.join(waRoot, waRel(p))).size, 0);
    assert.ok(bytes < 1800000, url+" loaded "+bytes+" bytes of initial JSON");
    const modules = downloads.filter(path=>path.split("?")[0].endsWith(".js")).map(path=>path.split("?")[0]);
    assert.equal(new Set(modules).size,modules.length,"Duplicate JS on "+url);
    await page.click('.best details.best-details > summary');
    await page.click('.best .plan-guides-bar [data-guide="pharmacy"]');
    await page.waitForSelector("#guide-count");
    assert.doesNotMatch(await page.innerText("#modal-content"),/undefined|Invalid Date|NaN/);
    if (name === "Wahkiakum") assert.match(await page.innerText("#guide-count"), /no local|don’t have local/i);
    await page.keyboard.press("Escape");
    await page.click("[data-mode=have]");
    await page.waitForSelector("#eob .owe strong");
    assert.doesNotMatch(await page.innerText("#eob"),/undefined|NaN/);
    if (name !== "King") assert.doesNotMatch(await page.innerText("body"),/King County price/);
    assert.ok(downloads.filter(path=>path.includes("/data/")).every(allowedData),url);
  }
  for (const width of [320,360,375,390,430,620,621]) {
    await page.setViewportSize({width,height:820});
    const tabs = await page.locator(".modes button").evaluateAll(buttons => buttons.map(b => {
      const box = b.getBoundingClientRect();
      return {top:box.top, right:box.right, left:box.left, height:box.height,
        fits:b.scrollWidth <= b.clientWidth, label:b.innerText};
    }));
    assert.equal(tabs.length,3);
    assert.equal(new Set(tabs.map(t => t.top)).size,1,`Tabs split at ${width}px`);
    assert.ok(tabs.every(t => t.height >= 44 && t.left >= 0 && t.right <= width && t.fits &&
      !t.label.includes("\n")), JSON.stringify({width,tabs}));
    if (width <= 620) assert.deepEqual(tabs.map(t => t.label),["Shop for plans","Estimate costs","Find care"]);
  }
  for (const width of [375,1280]) {
    await page.setViewportSize({width,height:820});
    await page.evaluate(() => localStorage.clear());
    await page.goto(origin+"/wa/clark/");
    await page.waitForSelector(".best h2");
    if (width > 900) {
      const lines = await page.locator("#care-h").evaluate(heading => {
        const copy = heading.cloneNode(true);
        heading.after(copy);
        copy.querySelector("#care-title").textContent = "Timothy’s expected care in 2027";
        const badge = copy.querySelector(".count");
        const counts = [9, 10, 100].map(count => {
          badge.textContent = count;
          const range = document.createRange();
          range.selectNodeContents(badge);
          return range.getClientRects().length;
        });
        copy.remove();
        return counts;
      });
      assert.deepEqual(lines, [1, 1, 1], "Expected care counts should stay on one line");
    }
    await page.addScriptTag({path:axe});
    await page.fill("#income","32000");
    await page.click("#toggle-filters");
    await page.selectOption("#insurer","kaiser_nw");
    await page.check("#hsaOnly");
    await audit(page,"Clark County");
    await page.click(".estimate-plan");
    await page.click("#go-estimate-costs");
    await page.waitForSelector("#eob .owe strong");
    assert.match(await page.innerText("#eob header"),/Kaiser Northwest/);
    await page.click("[data-mode=find]");
    await page.click('[data-kind="hospitals"]');
    await page.waitForSelector("#map-pins button");
    assert.ok(downloads.some(url=>url.endsWith("/clark/map/county.pmtiles")));
    assert.ok(!downloads.some(url=>url.endsWith("/king.pmtiles")));
    await page.click("[data-mode=plan]");
    await page.click("#shop-different-plan");
    if (width <= 900) await page.click("#care-h button");
    await page.click('a[href="./quotes.html"]');
    await page.waitForSelector(".county-plan");
    await page.addScriptTag({path:axe});
    await page.click("#add-quote");
    await page.fill(".price","230");
    await page.selectOption("#medicine","rx_pantoprazole_20");
    await page.selectOption("#carrier","kaiser_nw");
    await page.check("#hsa");
    assert.match(await page.innerText("#matches"),/Coverage unverified/);
    await page.click("#clear");
    await page.locator(".county-plan summary").first().click();
    await audit(page,"Clark County quotes");
    await page.click('a[href="./"]');
    await page.click(".county");
    await page.click('.directory a[href="./grays-harbor/"]');
    await page.waitForSelector(".best h2");
    assert.equal(await page.inputValue("#income"),"");
  }
  assert.deepEqual(errors,[]);
  await page.close();
}

async function checkHouseholdSelection(browser, width) {
  const page = await browser.newPage({viewport:{width,height:900}});
  try {
    await page.goto(origin+"/wa/king/");
    await page.waitForSelector(".best h2");
    const tabs = page.locator("#people-tabs-bar");
    assert.ok(await tabs.isHidden());
    assert.ok(await page.locator("#person-panel #add-person").isVisible());
    await page.fill("#person-age","34");
    await page.click("#add-person");
    assert.ok(await tabs.isVisible());
    assert.equal(await tabs.locator(".person-tab").count(), 2);
    if (width <= 900) {
      assert.equal(await tabs.evaluate(el => getComputedStyle(el).position), "static");
      assert.ok(await page.isHidden("#hh-total-bar"));
      assert.ok(await page.isVisible("#hh-total-full"));
      assert.ok(await page.isHidden("#care-content"));
      await page.click("#care-h button");
      await tabs.locator(".person-tab").first().click();
      assert.ok(await page.isVisible("#starters"));
      await tabs.locator(".person-tab").last().click();
      await page.click("#starters [data-clear]");
      assert.match(await page.textContent("#care-summary"), /No services/);
      await page.click('#starters [data-starter="Preventive only"]');
      await page.click("#care-h button");
      assert.match(await page.innerText("#care-h"), /Preventive only · 1 service$/);
      await tabs.locator(".person-tab").first().click();
      assert.match(await page.innerText("#care-h"), /Mostly healthy · 7 services/);
      await tabs.locator(".person-tab").last().click();
      assert.match(await page.innerText("#care-h"), /Preventive only · 1 service$/);
    }
    await page.click("#remove-person");
    assert.ok(await tabs.isHidden());
    assert.ok(await page.locator("#add-person").isVisible());
    await page.click("[data-undo-remove]");
    assert.ok(await tabs.isVisible());
    const actions = page.locator(".best .select-actions button");
    assert.equal(await actions.first().innerText(), "Select for Person 2");
    const primary = actions.last();
    assert.ok(await primary.evaluate(button => button.matches(".estimate-plan[data-use-all]")));
    const people = () => page.evaluate(() => JSON.parse(localStorage.getItem("benefitpredict.wa.king.v2")).people);
    assert.match(await primary.innerText(), /Select for all \(2\)/);
    await page.locator(".plan-row-select[data-use-all]").first().click();
    const [first, second] = await people();
    assert.equal(first.selectedPlan.id, second.selectedPlan.id);
    await page.click("#shop-different-plan");
    await page.click(".best .select-actions [data-use]");
    await page.click("#shop-different-plan");
    assert.match(await primary.innerText(), /Select for Person 2/);
    assert.ok(await page.locator(".plan-row-select[data-use]").first().isVisible());
    await page.click(".best .select-actions [data-use-all]");
    await page.click("#shop-different-plan");
    await page.click(".plan-row-select[data-use-uninsured=all]");
    assert.ok((await people()).every(p => p.coverage === "none"));
  } finally { await page.close(); }
}

async function checkPregnancyNotice(browser, width) {
  const page = await browser.newPage({viewport:{width,height:820},reducedMotion:"reduce"});
  await page.clock.setFixedTime(new Date("2026-12-12T20:00:00Z"));
  await page.goto(origin+"/wa/king/");
  await page.waitForSelector(".best h2");
  await page.fill("#person-age","34");
  await page.click("#add-person");
  await page.fill("#person-age","36");
  await page.check("#person-pregnant");
  await page.selectOption("#person-pregnant-when","ended");
  await page.fill("#income","40000");
  await page.locator("#people-tabs .group-apple .person-tab").waitFor();
  await page.locator("#people-tabs .people-group:not(.group-apple) .person-tab").click();
  await page.waitForSelector("#plans .plan-wrap");
  assert.doesNotMatch(await page.innerText("#plans"), /recently pregnant|These prices leave them out/);
  await page.locator("#people-tabs .group-apple .person-tab").click();
  await page.fill("#income","83050");
  assert.match(await page.innerText("#plans"), /exceeds the screening threshold for After-Pregnancy Coverage/);
  await page.close();
}

async function exercise(browser, width, colorScheme) {
  const page = await browser.newPage({viewport:{width,height:820},colorScheme,reducedMotion:"reduce"});
  page.setDefaultTimeout(6000);
  const errors = [], requests = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => requests.push(r.url()));
  await page.goto(origin+"/wa/king/");
  await page.waitForSelector("#status",{state:"hidden"});
  assert.match(page.url(), /\/wa\/king\//);
  await page.addScriptTag({path:axe});
  await page.click("[data-mode=choose]");
  assert.doesNotMatch(await page.innerText("#keep-h"), /optional/i);
  if (width <= 900) {
    assert.ok(await page.isHidden("#starters"));
    assert.ok(await page.isHidden("#keep-q"));
    assert.ok(await page.isHidden("#peek"));
    assert.equal(await page.locator("#steps").count(), 0);
    assert.match(await page.innerText("#care-h"), /Mostly healthy · 7 services/);
    assert.match(await page.innerText("#keep-h"), /No providers or pharmacies selected/);
    await audit(page,"Folded comparison");
    await page.click("#care-h button");
    await page.fill("#choose-q", "vaccine");
    await page.click("#care-h button");
    assert.ok(await page.isHidden("#choose-q"));
    await page.setViewportSize({width:1100,height:820});
    await page.waitForSelector("#choose-q");
    assert.ok(await page.isVisible("#keep-q"));
    await page.setViewportSize({width,height:820});
    await page.waitForSelector("#care-h button");
    assert.ok(await page.isHidden("#choose-q"));
    await page.click("#care-h button");
    assert.equal(await page.inputValue("#choose-q"), "vaccine");
    await page.fill("#choose-q", "");
  }
  await checkCareSearch(page,"choose");
  await page.click('#plans .ranking-info summary');
  assert.match(await page.innerText('#plans .ranking-info'), /network fit, plan quality and whether your drugs are covered/);
  await audit(page,"Compare");
  await page.click('#plans .ranking-info summary');
  if (width <= 620) {
    const hero = await page.locator(".hero .wrap").evaluate(el => {
      const skyline = getComputedStyle(el, "::after");
      const copy = el.querySelector("p").getBoundingClientRect();
      const buttons = [...el.querySelectorAll("[data-mode]")].map(b => b.getBoundingClientRect());
      return {
        artHeight: parseFloat(skyline.height),
        gap: Math.min(...buttons.map(b => b.top)) - copy.bottom,
        target: Math.min(...buttons.map(b => b.height))
      };
    });
    assert.ok(hero.artHeight > 0 && hero.gap >= hero.artHeight, "Reserve the skyline above every mobile tab");
    assert.ok(hero.target >= 44, "Keep mobile tabs easy to tap");
  }
  const deadlineVisible = await page.isVisible("#enrollment-deadline");
  await page.click("#toggle-hero");
  assert.ok(await page.isHidden("#household-bar"));
  assert.ok(await page.isVisible("#freshness"));
  assert.equal(await page.isVisible("#enrollment-deadline"), deadlineVisible);
  await page.click("#toggle-hero");
  assert.equal(await page.locator('aside.support, a[href*="pnw.kids"]').count(), 0);
  assert.ok(await page.locator('footer a[href="https://timothycrosley.com"]').isVisible());
  await page.click("#toggle-filters");
  await page.selectOption("#insurer","regence");
  assert.equal(await page.locator("details.plan").count(),8); // 12 total, 8 shown initially
  await page.selectOption("#market","on");
  assert.equal(await page.locator("details.plan").count(),6);
  await page.check("#hsaOnly");
  assert.equal(await page.locator("details.plan").count(),3);
  assert.match(await page.innerText(".best h2"),/Regence/);
  assert.match(await page.innerText(".best .best-meta"),/HSA-eligible/);
  const bestName = await page.innerText(".best h2");
  for (const row of await page.locator(".plan-wrap:not(.is-best) details.plan > summary").allInnerTexts()) {
    assert.match(row,/Regence/);
    assert.match(row,/HSA-eligible/);
    assert.ok(!row.includes(bestName), "Top plan should not be duplicated in the list below");
  }
  const controlsBox = await page.locator(".plan-controls").boundingBox();
  const bestBox = await page.locator(".panel.best").boundingBox();
  assert.ok(controlsBox.y + controlsBox.height <= bestBox.y + 4, "Plan filter bar should sit above the top plan");
  await page.selectOption("#metal","Silver");
  await page.waitForSelector("#clear-company-hsa");
  assert.equal(await page.locator(".best").count(),0);
  await page.click("#clear-company-hsa");
  assert.equal(await page.inputValue("#metal"),"Silver");
  assert.equal(await page.inputValue("#insurer"),"");
  assert.equal(await page.isChecked("#hsaOnly"),false);
  for (const metal of ["Gold", "Bronze"]) {
    await page.selectOption("#metal",metal);
    const recommended = await page.innerText(".best h2");
    await page.click(".best .estimate-plan");
    assert.equal(await page.innerText("#plan option:checked"),recommended);
    assert.equal(await page.getAttribute('[data-year="2027"]',"aria-pressed"),"true");
    await page.click("#shop-different-plan");
  }
  await page.selectOption("#metal","");
  await page.click('.best details.best-details > summary');
  await page.click('.best .plan-guides-bar [data-guide="pharmacy"]');
  await page.selectOption("#guide-year","2027");
  await page.selectOption("#guide-plan","87718WA2170004");
  await page.fill("#guide-search","859 Northgate");
  await page.waitForSelector("#guide-results .locations li");
  assert.match(await page.innerText("#guide-results"), /Listed in Regence’s finder/);
  assert.match(await page.innerText("#guide-results"), /WALGREENS #0*4157/);
  assert.match(await page.innerText("#guide-benefits"), /1,200 Washington pharmacies/);
  await audit(page,"Regence pharmacy");
  await page.click("#guide-results [data-add-store]");
  await page.click("#modal form button");
  await page.click("#plans [data-all]");
  const regence = page.locator("details.plan").filter({hasText:"Regence Bronze Essential 9000"});
  await regence.locator(":scope > summary").click();
  assert.match(await regence.innerText(), /Listed in Regence’s pharmacy finder/);
  assert.match(await regence.innerText(), /WALGREENS #0*4157/);
  if (width <= 900) {
    assert.match(await page.innerText("#keep-h"), /1 pharmacy/);
    await page.click("#keep-h button");
  }
  await page.click("#keep .kept button");
  if (width <= 900) {
    await page.click("#keep-h button");
    assert.match(await page.innerText("#keep-h"), /No providers or pharmacies selected/);
  }
  await page.click('.best details.best-details > summary');
  await page.click("[data-experience]");
  await page.waitForSelector("#modal-content details[open]");
  await audit(page,"Member experience");
  await page.keyboard.press("Escape");
  await page.focus("#top-plans");
  await page.keyboard.press("Enter");
  assert.equal(await page.locator("#compare-table thead th").count(),4);
  await audit(page,"Plan table");
  await page.check("#differences");
  assert.ok(await page.locator("#compare-table .different:visible").count());
  await page.click("details:has(#crossing) > summary");
  await page.click("#crossing");
  assert.match(await page.textContent("#cross-result"),/additional/);
  await page.keyboard.press("Escape");
  assert.equal(await page.evaluate(()=>document.activeElement.id),"top-plans");
  await page.click("#renew");
  await page.selectOption("#previous", {index:1});
  assert.match(await page.textContent("#renewal-cost"),/2026/);
  await page.fill("#previous-payment","240");
  await page.click("#alternatives");
  assert.equal(await page.inputValue("#previous-payment"),"240");
  assert.match(await page.textContent("#renewal-cost"),/After aid/);
  await page.keyboard.press("Escape");
  await page.click("#hh-more > summary");
  await page.fill("#size","2");
  assert.match(await page.innerText("#hh-summary"), /tax size 2/);
  await page.click("#hh-more > summary");
  await page.fill("#person-age","34");
  await page.click("#add-person");
  await page.fill("#person-age","36");
  await page.fill("#income","83050");
  if (width > 980) {
    await page.waitForSelector("#hh-summary.has-gauge");
    const offset = await page.evaluate(() =>
      document.querySelector("#income").getBoundingClientRect().bottom -
      document.querySelector("#open-wizard").getBoundingClientRect().bottom);
    assert.ok(Math.abs(offset) < 2, `Guided setup is offset from populated income by ${offset}px`);
  }
  await page.check("#person-pregnant");
  await page.selectOption("#person-pregnant-when","ended");
  await page.check("#rewards");
  await page.selectOption("#reward-mode","custom");
  await page.fill("[data-cap=regence]","35");
  await page.click("#privacy");
  await page.check("#remember");
  await page.keyboard.press("Escape");
  await page.reload();
  await page.waitForSelector("#status",{state:"hidden"});
  await page.addScriptTag({path:axe});
  assert.ok(await page.isChecked("#person-pregnant"));
  assert.equal(await page.inputValue("#person-pregnant-when"),"ended");
  assert.equal(await page.evaluate(() => document.getElementById("hh-more").open),false);
  assert.equal(await page.inputValue("[data-cap=regence]"),"35");
  assert.equal(await page.locator("#people-tabs .person-tab").count(),2);
  assert.equal(await page.inputValue("#person-age"),"36");
  await page.click("#share");
  const shared = async () => JSON.parse(decodeURIComponent(new URL(await page.inputValue("#manual")).hash.slice(1)));
  assert.deepEqual((await shared()).care,{physical:1});
  assert.equal((await shared()).income,"");
  await page.click("details:has(#manual) > summary");
  await page.check("[data-share=ages]");
  await page.check("[data-share=income]");
  assert.equal(Number((await shared()).income),83050);
  assert.ok(!("pregnancy" in await shared()));
  await page.keyboard.press("Escape");
  await page.click("[data-mode=have]");
  if (width <= 900) {
    const plan = await page.locator("#have-plan-summary").boundingBox();
    const care = await page.locator("#have-care").boundingBox();
    const estimate = await page.locator("#eob").boundingBox();
    assert.ok(plan.y + plan.height <= care.y && care.y + care.height <= estimate.y);
    assert.ok(await page.isHidden("#have-picker .chips"));
    assert.ok(await page.isHidden("#have-picker [data-drug-rules]"));
    await page.fill("#have-q", "knee MRI");
    await page.locator("#have-picker .options button").first().waitFor();
    await page.fill("#have-q", "");
    await page.click("#have-more summary");
  }
  await checkCareSearch(page,"have");
  await page.click(".bill-review summary");
  for (const [key,v] of Object.entries({charge:500,allowed:420,paid:100,deductible:90,share:100})) {
    await page.fill(`#bill-form [name=${key}]`,String(v));
  }
  await page.click("#bill-form .btn");
  assert.match(await page.textContent("#bill-form [role=status]"),/add up/);
  await audit(page,"Bill");
  const clinics = page.locator("#where [data-clinic]");
  // Long hospital estimates used to collapse the provider name to a few letters.
  const readable = await clinics.first().evaluate(original => {
    const row = original.cloneNode(true);
    row.style.width = "258px";
    row.querySelector("b").textContent = "Example Medical Group";
    row.querySelector(".amt").textContent = "$3,341.75";
    row.querySelector("small").textContent = "Federal Way";
    original.after(row);
    const name = row.querySelector("b");
    const before = name.offsetWidth;
    row.querySelector("small:last-child").textContent = "with ~$2,525 hospital fee · could be $817–$3,342";
    const fits = name.offsetWidth >= 120 && name.offsetWidth === before && row.scrollWidth <= row.clientWidth;
    row.remove();
    return fits;
  });
  assert.ok(readable, "Price notes must wrap independently of provider names");
  for (const index of [2, 6]) {
    const choice = clinics.nth(index);
    const name = await choice.locator("b").evaluate(b => b.firstChild.textContent.trim());
    const price = await choice.locator(".amt").innerText();
    await choice.click();
    await page.waitForSelector("#where .clinic-feedback");
    assert.equal(await choice.getAttribute("aria-pressed"), "true");
    assert.ok((await page.innerText("#eob header")).includes(name));
    assert.equal(await page.locator("#eob .owe strong").first().innerText(), price);
    assert.equal(await page.locator("[data-view-estimate]").count(), 1);
  }
  await audit(page,"Selected clinic");
  await page.click("[data-view-estimate]");
  assert.ok(await page.locator("#eob:focus").count());
  await clinics.nth(6).click();
  await page.waitForSelector("#where .clinic-feedback:has-text('Back to')");
  assert.match(await page.innerText("#eob header"), /Typical King County price/);
  await page.click('#eob [data-community="guide"]');
  await page.selectOption("#local-hospital","500051");
  assert.match(await page.textContent("#local-detail"),/Overlake/);
  await page.fill("#aid-size","1");
  await page.fill("#aid-income","50000");
  assert.match(await page.textContent("#aid-result"),/discount of 75%/);
  await audit(page,"Hospital help");
  await page.selectOption("#local-hospital","500138");
  assert.match(await page.textContent("#aid-result"),/Above the state/);
  await page.keyboard.press("Escape");
  await page.waitForSelector("#aid-income",{state:"detached"});
  assert.ok(requests.some(u=>u.endsWith("clinic-prices.json")));
  assert.ok(!requests.some(u=>u.includes("/prices/")));
  assert.equal(await page.locator('[data-mode=save], [data-guide=preventive]').count(),0);
  await page.click('#eob [data-appeal]');
  await page.locator("#modal summary").filter({hasText:"My insurer denied"}).click();
  await page.selectOption("#dialog-appeal select","drug");
  await page.click("#dialog-appeal summary");
  assert.match(await page.inputValue("#dialog-appeal textarea"), /48.43.420/);
  await page.selectOption("#dialog-appeal select","preventive");
  assert.match(await page.inputValue("#dialog-appeal textarea"), /147.130/);
  await audit(page,"Appeal example");
  await page.click("#modal form button");
  await page.click('#eob [data-community="centers"]');
  await page.fill("#center-q","Seattle");
  await page.check("#center-fixed");
  await page.waitForSelector("#center-list .center");
  await audit(page,"Community clinics");
  await page.keyboard.press("Escape");
  assert.ok(!requests.some(url=>url.includes("/map/")));
  await page.click("[data-mode=find]");
  await page.waitForSelector("#map-pins button");
  await audit(page,"Find care");
  await page.selectOption("#map-year","2027");
  await page.selectOption("#map-plan","87718WA2170015");
  await page.selectOption("#map-care","mri_knee");
  await page.fill("#map-zip","98101");
  await page.selectOption("#map-radius","10");
  await page.click("#map-pins button");
  assert.match(await page.innerText("#map-count"),/at this pin/);
  await page.click("#map-reset");
  const first = page.locator("#map-list [data-row]").first();
  const cost = await first.locator("b").innerText();
  await first.click();
  await page.click("#find [data-estimate]");
  await page.waitForSelector("#eob .owe strong");
  assert.equal(await page.locator("#eob .owe strong").first().innerText(),cost);
  await page.click("[data-open-map]");
  await page.click('[data-kind="pharmacies"]');
  await page.fill("#map-query","859 NE NORTHGATE");
  await page.waitForSelector("#map-list strong:has-text('WALGREENS')");
  await page.check("#map-matches");
  await page.click("#map-toggle");
  await first.click();
  await page.waitForSelector('.place-detail a:has-text("Directions")');
  await audit(page,"Pharmacy list");
  await page.click("#map-toggle");
  await page.click('[data-kind="hospitals"]');
  await first.click();
  await page.waitForSelector("#map-list [data-community]");
  await page.click('[data-kind="centers"]');
  await page.waitForSelector("#map-list [data-row]");
  assert.ok(requests.filter(url=>url.startsWith("http")).every(url=>url.startsWith(origin+"/") || url.startsWith("https://data.benefitpredict.org/releases/")));
  await page.click("[data-mode=have]");
  await page.fill("#have-q", "combined colonoscopy upper endoscopy");
  await page.click('#have-picker [data-item="combined_scopes"]');
  await page.waitForSelector("#scope-alternative");
  if (width <= 900) {
    assert.equal(await page.inputValue("#have-q"), "");
    assert.ok(await page.isHidden("#have-picker .options"));
    assert.ok(await page.isHidden("#have-picker .chips"));
  }
  assert.equal(await page.locator("#eob table.lines").count(),2);
  assert.match(await page.innerText("#eob"),/one colonoscopy facility fee/);
  await audit(page,"Combined scopes");
  await page.click("[data-mode=choose]");
  if (width <= 900) await page.click("#care-h button");
  await page.fill("#choose-q","egd colonoscopy");
  await page.click('#choose-picker [data-item="combined_scopes"]');
  await page.waitForSelector('#cart [data-line="combined_scopes"]');
  assert.match(await page.innerText("#scope-note"),/diagnostic scopes/);
  await page.click("#how-link");
  await page.waitForSelector(".quality-row");
  await page.selectOption("#quality-year","2026");
  await page.locator(".quality-row summary").filter({hasText:"LifeWise"}).first().waitFor();
  await audit(page,"Method");
  assert.deepEqual(errors,[]);
  await page.close();
}

async function checkDeveloperGuides(browser) {
  const page = await browser.newPage({viewport:{width:360,height:800}});
  try {
    await page.goto(origin);
    const links = await page.locator("#developers a").evaluateAll(items => items.map(a => a.href));
    assert.deepEqual(links.map(url => new URL(url).pathname),
      ["/python/", "/javascript/", "/typescript/", "/rust/", "/blood/"]);
    for (const url of links) {
      await page.goto(url);
      await page.addScriptTag({path:axe});
      await audit(page, url);
      assert.match(await page.locator("article h2").first().innerText(), /plans and (provider )?prices/i);
      assert.ok(await page.locator(".county-form button").isVisible());
      await page.locator(".county-form summary").click();
      await page.locator('.county-form [name="state"]').fill("WA");
      await page.locator(".county-form button").click();
      await page.getByRole("status").filter({hasText:"county FIPS"}).waitFor();
      await audit(page, "County export");
      await page.locator(".county-form summary").click();
      assert.equal(await page.locator("header [aria-current=page]").evaluate(a => a.href), url);
      assert.ok(await page.locator("aside a").evaluateAll(items =>
        items.every(a => document.getElementById(a.hash.slice(1)))));
      if (url.endsWith("/python/")) {
        const command = page.locator(".install:visible code");
        assert.equal(await command.innerText(), 'pip install --upgrade "benefitpredict[native]"');
        await page.click('[data-mode="data"]');
        assert.equal(await command.innerText(), "pip install --upgrade benefitpredict");
        assert.ok(await page.isHidden("#native"));
        assert.ok(await page.isVisible("#quickstart"));
        await audit(page, "Data only");
        await page.click('[data-mode="native"]');
        assert.ok(await page.isVisible("#native"));
      }
      for (const demo of await page.locator("section:has(.choices)").all()) {
        const code = demo.locator(".sample code").first();
        const initial = await code.textContent();
        const output = demo.locator(".result dl");
        const recorded = await output.textContent();
        await demo.locator(".choices button").first().click();
        assert.notEqual(await output.textContent(), recorded);
        assert.notEqual(await code.textContent(), initial);
        const pending = page.waitForEvent("download");
        await demo.locator("[data-save]").click();
        const download = await pending;
        const source = await require("node:fs/promises").readFile(await download.path(), "utf8");
        assert.equal(source, await code.textContent() + "\n");
        await demo.locator(".choices button").nth(1).click();
        assert.equal(await code.textContent(), initial);
        assert.equal(await output.textContent(), recorded);
      }
    }
  } finally { await page.close(); }
}


(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    await checkDeveloperGuides(browser);
    for (const [width, colorScheme] of [[360, "light"], [1280, "dark"]]) {
      const home = await browser.newPage({viewport:{width,height:800}, colorScheme});
      home.setDefaultTimeout(6000);
      await home.goto(origin);
      await home.waitForSelector("#procedure:focus");
      await home.addScriptTag({path:axe});
      assert.equal(await home.locator("#markets a").count(),51);
      assert.equal(await home.locator(".tiles a").count(),51);
      await home.locator(".tiles a", {hasText: /^WA$/}).focus();
      assert.match(await home.innerText("#readout"), /Washington .*plans/);
      assert.equal(await home.locator(".features h2").count(),4);
      assert.match(await home.innerText(".features"), /doesn’t recommend a plan/);
      assert.equal(await home.locator('.features a[href="./sources/"]').count(),1);
      await home.click(".offline summary");
      assert.match(await home.innerText(".offline"), /Use this plan offline/);
      assert.equal(await home.locator('.offline a').getAttribute('href'), './offline/');
      await audit(home,"Offline instructions");
      await home.click(".offline summary");
      await home.click(".overview summary");
      assert.match(await home.innerText(".overview details"), /match to at least one plan/);
      await audit(home,"National directory");
      await home.fill("#search","98022");
      await home.waitForSelector('#jump a[href="./wa/pierce/"]');
      assert.equal(await home.locator("#jump a").count(),2);
      await home.press("#search","Enter");
      assert.equal(home.url(),origin+"/");
      await home.fill("#search","02108");
      await home.waitForSelector('#jump a[href="./ma/suffolk/"]');
      await home.fill("#search","98101");
      await home.press("#search","Enter");
      await home.waitForURL(origin+"/wa/king/");
      await home.waitForSelector(".best h2");
      await home.goto(origin);
      assert.equal(await home.isVisible("#resume"),false);
      await home.evaluate(()=>{
        const key = "benefitpredict.wa.king.v2";
        const saved = JSON.parse(localStorage.getItem(key));
        saved.people[0].care.pcp = 5;
        localStorage.setItem(key, JSON.stringify(saved));
      });
      await home.reload();
      await home.waitForSelector('#resume a[href="./wa/king/"]');
      assert.equal(await home.innerText("#resume a"),"Continue estimating care in King County, WA →");
      await home.click("#resume a");
      await home.waitForURL(origin+"/wa/king/");
      await home.waitForSelector(".best h2");
      await home.goto(origin);
      await home.fill("#search","zzzz");
      assert.match(await home.innerText("#count"), /No matching state/);
      await home.fill("#search","co");
      assert.equal(await home.locator("#markets a:visible").count(),1);
      assert.equal(await home.innerText('.tiles .found'), 'CO');
      await home.click('.tiles .found');
      await home.waitForSelector('a[href="/co/denver/"]');
      await home.waitForSelector("#countySearch:focus");
      assert.equal(await home.inputValue("#state"),"CO");
      await home.addScriptTag({path:axe});
      assert.equal(await home.locator("#countyDirectory a").count(),64);
      assert.equal(await home.locator("h1:visible").count(),1);
      assert.ok(await home.isHidden("#county"));
      assert.ok(await home.isHidden("#age"));
      const positions = await home.locator("#countyDirectory a").evaluateAll(links =>
        links.slice(0,2).map(link => link.getBoundingClientRect().top));
      assert.equal(positions[0]===positions[1], width>=850, "Desktop directory uses multiple columns");
      await audit(home,"Colorado counties");
      await home.fill("#countySearch","Denver County");
      assert.equal(await home.locator("#countyDirectory a:visible").count(),1);
      await home.press("#countySearch","Enter");
      await home.waitForSelector("#countyReference");
      assert.equal(await home.inputValue("#county"),"08031");
      await home.click("#browseCounties");
      await home.fill("#countySearch","no-such-county");
      assert.match(await home.innerText(".county-search [role=status]"),/No matches/);
      await home.fill("#countySearch","Boulder");
      await home.click("#countyDirectory a:visible");
      await home.waitForURL(origin+"/co/boulder/");
      await home.goBack();
      await home.waitForFunction(()=>document.querySelector("#county").value==="08031");
      await home.goBack();
      await home.waitForSelector("#countySearch");
      assert.equal(await home.inputValue("#county"),"");
      await home.goto(origin);
      await home.fill("#search","washington");
      await home.click('[data-code="WA"] a');
      await home.waitForSelector('.directory a[href="./king/"]');
      await home.waitForSelector("#countySearch:focus");
      assert.match(home.url(),/\/wa\/$/);
      await home.addScriptTag({path:axe});
      assert.equal(await home.locator(".directory a").count(),39);
      assert.equal(await home.locator(".wa-map path").count(),39);
      assert.equal(await home.locator(".wa-map").evaluate(el=>el.open),width>=850);
      await home.fill("#countySearch","Seattle");
      assert.equal(await home.locator(".directory a:visible").getAttribute("href"),"./king/");
      await home.fill("#countySearch","Bothell");
      assert.equal(await home.locator(".directory a:visible").count(),2);
      await home.fill("#countySearch","98022");
      assert.equal(await home.locator(".wa-map .match path").count(),2);
      await home.press("#countySearch","Enter");
      assert.equal(home.url(),origin+"/wa/");
      await home.fill("#countySearch","Grays Harbor County");
      assert.equal(await home.locator(".directory a:visible").count(),1);
      await audit(home,"Washington county search");
      await home.click(".brand a");
      await home.waitForURL(origin+"/");
      await home.click('.features a[href="./sources/"]');
      await home.waitForSelector("#loadDirectory");
      assert.equal(await home.evaluate(() => performance.getEntriesByType('resource')
        .some(entry => entry.name.endsWith('/sources/directory.json'))),false);
      await home.click('a[href="#directory"]');
      await home.waitForSelector("#results article");
      await home.waitForSelector("#query:focus");
      await home.addScriptTag({path:axe});
      await home.locator("#guide summary").first().click();
      await audit(home,"Data transparency");
      await home.click("#more");
      assert.equal(await home.locator("#results article").count(),40);
      await home.fill("#query","11819TX0030010");
      await home.selectOption("#state","TX");
      await home.selectOption("#topic","Plan benefits");
      assert.match(await home.innerText("#results"), /11819TX0030010/);
      await home.fill("#query","zz-no-such-record");
      assert.match(await home.innerText("#matches"), /No matching/);
      await home.click('#filters button[type="reset"]');
      await home.waitForSelector("#results article");
      await home.selectOption("#state","WA");
      await home.fill("#query","CHPW");
      await home.selectOption("#topic","Pharmacies");
      assert.match(await home.innerText("#results"), /CHPW/);
      await audit(home,"Source filters");
      await home.click(".brand");
      await home.waitForURL(origin+"/");
      await home.close();
    }
    await checkProcedureSearch(browser);
    await checkCounties(browser);
    for (const width of [1280, 390]) await checkHouseholdSelection(browser, width);
    for (const width of [1280, 390]) await checkPregnancyNotice(browser, width);
    await exercise(browser,1280,"light");
    await exercise(browser,375,"dark");
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    await page.clock.setFixedTime(new Date("2027-01-01T07:59:00Z"));
    await page.route("**/data/services.json",r=>r.abort());
    await page.goto(origin+"/wa/king/");
    await page.waitForSelector("#status button");
    await page.unroute("**/data/services.json");
    await page.route("**/data/pharmacies.json",r=>r.abort());
    await page.route("**/map/king.pmtiles",r=>r.abort());
    await page.click("#status button");
    await page.waitForSelector("#status",{state:"hidden"});
    await page.click("[data-mode=choose]");
    await page.waitForSelector("#top-plans");
    const badge = page.locator("#enrollment-deadline");
    assert.equal(await badge.innerText(), "Enroll by Dec 31 for Jan 1 coverage");
    await page.clock.setFixedTime(new Date("2027-01-01T08:00:00Z"));
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    assert.equal(await badge.innerText(), "Enroll by Jan 15 for Feb 1 coverage");
    await page.clock.setFixedTime(new Date("2027-01-16T08:00:00Z"));
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    assert.ok(await badge.isHidden());
    await page.click('#starters [data-starter="One regular prescription"]');
    await page.waitForSelector('#cart [data-line="rx_generic"]');
    await page.locator(".plan-wrap:not(.plan-uninsured) details.plan > summary").first().click();
    await page.locator("details.plan[open]").getByText(/Everyday generic prescription/).first().waitFor();
    assert.doesNotMatch(await page.textContent("#plans"), /Check drug coverage|Drug coverage needs review|Check drug list/);
    await page.click("[data-mode=find]");
    await page.waitForSelector(".no-map #map-list [data-row]");
    assert.match(await page.innerText("#map-frame"),/Map unavailable/);
    await require("./rx-strength-browser.cjs")(browser, origin);
    console.log("Desktop, mobile, accessibility, prescription and data recovery checks passed");
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
