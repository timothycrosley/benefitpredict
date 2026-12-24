const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
    page.setDefaultTimeout(6000);
    async function checkMapSize(selector) {
      for (const width of [1280, 360]) {
        await page.setViewportSize({ width, height: 800 });
        const box = await page.locator(selector).boundingBox();
        assert.ok(box.width <= width && box.width >= 240, `${selector} width at ${width}px`);
        assert.ok(box.height >= Math.min(box.width / 2, 400), `${selector} collapsed at ${width}px`);
      }
    }
    const urls = [],
      errors = [];
    page.on('request', (req) => urls.push(req.url()));
    page.on('pageerror', (err) => errors.push(err.message));
    const audit = async () => {
      const problems = await page.evaluate(async () => {
        const report = await window.axe.run({
          runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] },
        });
        return [
          document.documentElement.scrollWidth - innerWidth,
          ...report.violations.map((v) => [v.id, v.nodes[0].target, v.nodes[0].failureSummary]),
        ];
      });
      assert.deepEqual(problems, [0]);
    };
    async function openFilters() {
      if (await page.isHidden('#filters-drawer')) await page.click('#toggle-filters');
      assert.equal(await page.getAttribute('#toggle-filters', 'aria-expanded'), 'true');
    }
    async function chooseCounty(id) {
      await page.waitForSelector('#county:enabled', { state: 'attached' });
      if (await page.isVisible('#county')) {
        await page.selectOption('#county', id);
      } else {
        const state = await page.inputValue('#state');
        await page.click('#countyDirectory a[data-county="' + id + '"]');
        await page.waitForSelector('#county:visible');
      }
    }
    await page.goto(origin + '/us/');
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    await page.waitForSelector('#state option[value="CA"]', { state: 'attached' });
    await audit();
    await page.selectOption('#state', 'CA');
    await chooseCounty('06037');
    await page.waitForSelector('#zip');
    assert.equal(await page.isVisible('#results'), false);
    assert.ok(await page.isVisible('#zipHelp'));
    const originalViewport = page.viewportSize();
    for (const width of [320, 390, 820, 1024]) {
      await page.setViewportSize({ width, height: 820 });
      assert.ok(await page.evaluate(() => {
        const zip = document.querySelector('#zip').getBoundingClientRect();
        const county = document.querySelector('#county').getBoundingClientRect();
        return zip.width >= 82 && zip.right <= innerWidth && county.right <= innerWidth && (zip.top >= county.bottom || zip.left >= county.right);
      }), 'ZIP and county inputs at ' + width);
    }
    await page.setViewportSize(originalViewport);
    await page.waitForSelector('#zipList button');
    assert.equal(await page.locator('#zipList button').count(), 12);
    await page.click('#zipMore');
    assert.ok((await page.locator('#zipList button').count()) > 12);
    await page.fill('#zip', '9001');
    await page.click('#zipList button:text("90012")');
    assert.equal(await page.inputValue('#zip'), '90012');
    assert.ok(await page.isHidden('#zipHelp'));
    await page.waitForSelector('article');
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    // The initial example uses public county and state benchmarks. Detailed
    // provider, map and group files still require an explicit lookup.
    const benchmarks = urls.filter(u => u.includes('/us/prices/'));
    assert.ok(benchmarks.length);
    for (const u of benchmarks) assert.match(u, /\/us\/prices\/(?:index|benchmarks\/06|(?:kaiser\/|networks\/)?06037)\.json$/);
    assert.equal(await page.inputValue('#scenario'), '-2');
    await page.click('#care-h .editor-toggle');
    await page.selectOption('#scenario', '0');
    await page.click('.ranking-info summary');
    assert.match(await page.innerText('.ranking-info'), /network fit, plan quality and drug coverage/);
    await page.click('.ranking-info summary');
    const beforeGuide = await page.textContent('#leader strong');
    assert.equal(await page.locator('#publicGuide, #coverage-tools, #checkFamily').count(),0);
    assert.equal(await page.textContent('#leader strong'), beforeGuide);
    assert.equal(await page.evaluate(() => localStorage.length), 0);
    await audit();
    await page.selectOption('#scenario', '-1');
    assert.equal(await page.isVisible('#babyGuide'), false);
    await page.click('#hsaTool summary');
    assert.match(await page.textContent('#hsaLimit'), /4,500/);
    const beforeHsa = await page.textContent('#leader strong');
    await page.fill('#hsaDeposit', '5000');
    await page.fill('#hsaEmployer', '1000');
    await page.fill('#hsaRate', '22');
    assert.match(await page.textContent('#hsaResult'), /770.00 estimated/);
    assert.equal(await page.textContent('#leader strong'), beforeHsa);
    await audit();
    await page.click('#hsaTool summary');
    await page.click('#cards article:first-child .plan > summary');
    await page.click('#cards article:first-child button[aria-label^="Find care for"]');
    await page.waitForSelector('#directoryNote button');
    assert.match(await page.innerText('#directoryNote'), /Network data not available for this state/);
    assert.equal(await page.inputValue('#kind'), 'Clinician');
    assert.ok((await page.inputValue('#directoryPlan')).endsWith('@27'));
    await page.click('#directoryNote button');
    await page.waitForSelector('#countyMap circle');
    await checkMapSize('#countyMap');
    await page.waitForSelector('#countyMap .roads');
    await page.waitForSelector('#countyMap .towns text');
    const terrain = page.locator('#countyMap .terrain');
    const fitted = await terrain.getAttribute('transform');
    await page.click('#geo button[aria-label="Zoom in"]');
    assert.notEqual(await terrain.getAttribute('transform'), fitted);
    await page.click('#geo button[aria-label="Fit all matches"]');
    assert.equal(await terrain.getAttribute('transform'), fitted);
    await page.fill('#find', 'Westwood Plz');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#sites'), /WESTWOOD PLZ/);
    const countListings = async () =>
      parseInt((await page.textContent('#placesStatus')).replaceAll(',', ''), 10);
    const allWestwood = await countListings();
    assert.ok(!urls.some((url) => url.includes('/places/centers/')));
    await page.fill('#directoryOrigin', '90024');
    await page.waitForSelector('#directoryMiles:enabled');
    await page.selectOption('#directoryMiles', '5');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#placesStatus'), /nearest first/);
    assert.match(await page.textContent('#sites'), /Same ZIP area|Under 1 mile|About [1-5] mi/);
    assert.ok(urls.some((url) => url.endsWith('/places/centers/06037.json')));
    await page.fill('#directoryOrigin', '00000');
    await page.waitForSelector('#directoryDistanceNote:text("unavailable")');
    assert.ok(await page.isDisabled('#directoryMiles'));
    await page.fill('#directoryOrigin', '');
    await page.waitForSelector('#sites article');
    assert.equal(await countListings(), allWestwood);
    await page.check('#remoteOnly');
    await page.waitForSelector('#sites article');
    assert.ok((await countListings()) > 0 && (await countListings()) < allWestwood);
    for (const card of await page.locator('#sites article').allTextContents())
      assert.match(card, /Telehealth history · Medicare claims/);
    await audit();
    await page.selectOption('#kind', 'Pharmacy');
    assert.ok(await page.isHidden('#remoteField'));
    const blueShield = await page
      .locator('#directoryPlan option[value^="70285CA"]')
      .first()
      .getAttribute('value');
    await page.selectOption('#directoryPlan', blueShield);
    await page.waitForSelector('#directoryNote a[href*="rxultra?yr=2027"]');
    await page.fill('#find', '90024');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#placesStatus'), /network unverified/);
    assert.match(await page.innerText('#directoryNote'), /Network data not available for this state/);
    assert.match(await page.textContent('#sites'), /Unverified for this plan/);
    assert.equal(await page.locator('#sites button').count(), 0);
    assert.equal(await page.locator('#directoryNote a').getAttribute('rel'), 'noopener noreferrer');
    assert.equal(await page.inputValue('#directoryPlan'), blueShield);
    assert.ok(!urls.some((u) => u.includes('rxultra') || u.includes('90024')));
    await audit();
    await page.selectOption('#directoryPlan', '');
    await page.waitForSelector('#placesStatus:text("matching listings")');
    await page.click('[data-mode="results"]');
    await page.click('[data-mode="medicines"]');
    await page.waitForSelector('#drug:focus');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices details summary');
    await page.locator('#drugChoices details button').filter({ hasText: 'pantoprazole sodium TBEC' }).click();
    assert.match(await page.textContent('#drugPlans'), /does not confirm a particular strength/);
    assert.ok((await page.locator('#drugPlans a[href*="rxultra?yr=2027"]').count()) > 0);
    assert.match(await page.textContent('#drugPlans'), /Health Net.*QL\(1 EA daily\)/);
    assert.equal(await page.locator('#rxUnits').count(), 0);
    await page.fill('#drug', 'ibuprofen 800mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'ibuprofen 800 MG Oral Tablet' })
      .first()
      .click();
    assert.match(await page.textContent('#drugPlans'), /Health Net.*Tier 1/);
    await audit();
    await page.click('[data-mode="results"]');
    await page.fill('#zip', '90134');
    await page.waitForSelector('#cards article');
    await page.click('#hh-more > summary');
    assert.ok(await page.isVisible('#size'));
    assert.ok(await page.isVisible('#income'));
    await page.fill('#income', '23000');
    assert.ok(await page.isChecked('#aid'));
    await page.click('#household summary');
    assert.match(await page.textContent('#savings'), /additional California assistance/);
    await audit();
    await page.uncheck('#aid');
    await page.click('#household summary');
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    await page.fill('#zip', '90012');
    await page.waitForSelector('#cards article');
    assert.match(await page.textContent('#year'), /2026 historical/);
    assert.match(await page.textContent('#hsaLimit'), /4,400/);
    assert.equal(await page.inputValue('#hsaDeposit'), '');
    await page.check('#cards article:first-child input');
    await page.click('#sharePicks');
    const historical = await page.inputValue('#picksUrl');
    assert.match(historical, /\/ca\/los-angeles\/#2026\/\d{5}CA\d{7}$/);
    const other = await browser.newPage({ viewport: { width: 360, height: 800 } });
    other.setDefaultTimeout(6000);
    await other.goto(historical);
    await other.waitForSelector('#sharedStatus:not([hidden])');
    assert.match(await other.textContent('#sharedStatus'), /Enter your ZIP/);
    assert.match(await other.textContent('#year'), /2026 historical/);
    assert.equal(await other.inputValue('#zip'), '');
    await other.fill('#zip', '90012');
    await other.waitForSelector('#cards article');
    assert.match(await other.textContent('#sharedStatus'), /Opened 1 of 1/);
    await other.click('#care-h button');
    await other.click('#hsaTool summary');
    await other.fill('#hsaDeposit', '1134.56');
    await other.click('[data-mode="estimate"]');
    await other.click('#lineCheck summary');
    await other.fill('#lineShare', '987.65');
    await other.click('#saved summary');
    await other.click('#saveLocal');
    const snapshot = await other.evaluate(() => localStorage.getItem('benefitpredict.us.comparison.v1'));
    assert.ok(snapshot);
    assert.doesNotMatch(snapshot, /hsaDeposit|lineShare|987\.65|1134\.56/);
    await other.click('#year button');
    await other.waitForFunction(() => document.title.includes('2027'));
    await other.click('#openLocal');
    await other.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.equal(await other.inputValue('#zip'), '90012');
    assert.equal(await other.inputValue('#hsaDeposit'),'');
    assert.match(await other.textContent('#year'), /2026 historical/);
    await other.evaluate(() => localStorage.setItem('benefitpredict.us.comparison.v1', 'bad'));
    await other.click('#openLocal');
    assert.match(await other.textContent('#saveStatus'), /Could not fully reopen/);
    await other.click('#eraseLocal');
    assert.equal(await other.evaluate(() => localStorage.length), 0);
    await other.close();
    await page.click('#clearSelection');
    await page.click('#stateHelp summary');
    await page.fill('#stateHelp input', '4');
    assert.match(await page.textContent('#stateHelp'), /66,000/);
    await page.selectOption('#scenario', '1');
    await page.click('#cards article:first-child .plan > summary');
    await page.click('#cards article:first-child .planInfo details summary');
    await audit();
    const mode = async (id) => {
      await page.click('[data-mode="' + id + '"]');
      if (id === 'directory' && await page.isHidden('#directoryBrowse'))
        await page.click('#placeTypes [data-kind="All facilities"]');
    };
    await mode('estimate');
    await page.fill('#allowed', '111');
    await page.fill('#share', '20');
    const patientShare = () => page.textContent('#bill .owe strong');
    assert.equal(await patientShare(), '$20.00');
    assert.deepEqual(await page.locator('#bill .billLine strong').allTextContents(),
      ['$111.00', '-$91.00', '$0.00', '$20.00']);
    await page.click('#lineCheck summary');
    await page.fill('#lineAllowed', '100');
    await page.fill('#linePlan', '80');
    await page.fill('#lineShare', '20');
    await page.fill('#linePaid', '10');
    await page.fill('#lineBalance', '15');
    assert.match(await page.textContent('#lineResult'), /10.00 remaining.*20.00.*5.00 above/);
    assert.equal(await page.inputValue('#allowed'), '111');
    await audit();
    await page.selectOption('#state', 'RI');
    await chooseCounty('44007');
    await page.waitForFunction(() => document.title.includes('Providence County'));
    assert.match(await page.textContent('#year'), /Approximate premiums/);
    await mode('estimate');
    assert.equal(await page.inputValue('#lineShare'), '');
    await page.selectOption('#billPlan', 'RI27-13');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '100');
    await page.fill('#visits', '3');
    assert.match(await patientShare(), /\$35.00/);
    await page.selectOption('#priorVisits', '2');
    assert.match(await patientShare(), /\$105.00/);
    await page.fill('#visits', '1');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /18 of 18 local plans/);
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.waitForSelector('#drugChoices button');
    assert.match(await page.textContent('#drugChoices'), /pantoprazole sodium ec tab 20 mg/i);
    await page.fill('#drug', '');
    await mode('results');
    await page.selectOption('#scenario', '-1');
    await page.click('#toggle-filters');
    await page.selectOption('#metal', 'Silver');
    await page.click('#toggle-filters');
    assert.ok(await page.isVisible('#size'));
    assert.ok(await page.isVisible('#income'));
    await page.fill('#income', '23000');
    assert.ok(await page.isChecked('#aid'));
    await page.click('#household summary');
    assert.match(await page.textContent('#cards'), /Silver 94 savings/);
    assert.match(await page.textContent('#savings'), /RIMAP/);
    await page.uncheck('#aid');
    await page.click('#household summary');
    await audit();
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    assert.equal(await page.inputValue('#county'), '44007');
    await page.selectOption('#state', 'TX');
    await chooseCounty('48201');
    await page.waitForFunction(() => document.title.includes('Harris County'));
    if (await page.isVisible('#zip')) await page.fill('#zip', '77002');
    await page.waitForSelector('article');
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    await page.fill('#coveredAges', '');
    assert.ok(await page.isVisible("#coveredAges"));
    assert.match(await page.innerText("#householdError"), /whole age/);
    assert.equal(await page.locator("#cards article").count(), 0);
    assert.ok(await page.isHidden('#planJump'));
    await page.fill('#coveredAges', '55, 23, 6');
    assert.equal(await page.inputValue('#size'), '3');
    await page.fill('#size', '2');
    assert.match(await page.innerText('#householdError'), /from 3 to 99/);
    assert.equal(await page.getAttribute('#size', 'aria-invalid'), 'true');
    await page.fill('#size', '');
    await page.fill('#coveredAges', '55');
    assert.ok(await page.isHidden('#householdError'));
    await page.click('#toggle-filters');
    await page.selectOption('#includes', { index: 1 });
    const benefit = await page.inputValue('#includes');
    assert.ok(benefit && (await page.textContent('#cards')).includes(benefit));
    await page.check('#hsa');
    await page.click('#reset');
    await page.click('#more');
    assert.ok((await page.locator('article').count()) > 12);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.click('#cards article:first-child .plan > summary');
    await page.click('#cards article:first-child .planInfo details summary');
    await audit();
    assert.equal(urls.filter((u) => /\/data\/[A-Z]{2}\//.test(u)).length, 3);
    assert.ok(urls.every((u) => u.startsWith(origin) && !u.includes('90012') && !u.includes('77002')));
    await page.setViewportSize({ width: 375, height: 812 });
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    await page.selectOption('#directoryPlan', '33602TX0460563');
    await page.waitForSelector('#directoryNote a');
    await page.waitForSelector('#sites button');
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    assert.ok(!urls.some((u) => u.endsWith('/groups.json')));
    await page.selectOption('#kind', 'Group');
    await page.fill('#find', '1960 eye surgeons');
    await page.waitForSelector('#sites article button');
    assert.match(await page.textContent('#directoryNote'), /does not confirm that every doctor/);
    assert.match(await page.textContent('#sites'), /listing this practice group/);
    assert.deepEqual(
      urls.filter((u) => u.endsWith('/groups.json')).map((u) => new URL(u).pathname.replace(/^\/releases\/us-static-[a-f0-9]{64}\//, '/')),
      ['/us/places/48201/groups.json'],
    );
    await audit();
    await page.click('#sites button');
    await page.waitForSelector('#store button');
    assert.match(await page.textContent('#store'), /Practice group · 1960 EYE SURGEONS/);
    if (await page.isHidden('#saveLocal')) await page.click('#saved summary');
    await page.click('#saveLocal');
    await page.click('#store button');
    await page.click('#openLocal');
    await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.match(await page.textContent('#store'), /Practice group · 1960 EYE SURGEONS/);
    assert.doesNotMatch(await page.textContent('#saveStatus'), /could not be matched/);
    await page.click('#eraseLocal');
    await page.click('#store button');
    await mode('directory');
    await page.selectOption('#kind', 'Facility');
    await page.selectOption('#directoryPlan', 'any');
    await page.fill('#find', 'Genzyme Philadelphia');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#sites'), /No confirmed street location/);
    assert.equal(await page.isVisible('#geo'), false);
    await page.fill('#directoryOrigin', '77002');
    await page.waitForFunction(() => !document.querySelector('#directoryMiles').disabled);
    await page.selectOption('#directoryMiles', '50');
    await page.waitForSelector('#sites article', { state: 'detached' });
    await page.fill('#directoryOrigin', '');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '33602TX0460563');
    await page.waitForSelector('#preferredOnly');
    await page.fill('#find', 'HHH Caroline Clinic Pharmacy');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#sites'), /Non-preferred/);
    await page.check('#preferredOnly');
    await page.waitForSelector('#sites article', { state: 'detached' });
    await page.selectOption('#directoryPlan', '40220TX0080015');
    await page.waitForFunction(() =>
      document.querySelector('#pharmacyLevelHint').textContent.includes('No preferred listings'),
    );
    assert.ok(await page.isChecked('#preferredOnly'));
    await page.selectOption('#directoryPlan', '33602TX0460563');
    await page.fill('#find', 'RANDALLS PHARMACY #1773');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#sites'), /Preferred.*as preferred/s);
    await audit();
    await page.click('#sites button');
    await page.waitForSelector('#store button');
    assert.match(await page.textContent('#store'), /Preferred only/);
    assert.match(await page.textContent('#cards'), /Preferred pharmacy · RANDALLS PHARMACY #1773/i);
    if (await page.isHidden('#saveLocal')) await page.click('#saved summary');
    await page.click('#saveLocal');
    await page.click('#store button');
    await page.click('#openLocal');
    await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.match(await page.textContent('#store'), /Preferred only/);
    assert.match(await page.textContent('#cards'), /Preferred pharmacy · RANDALLS PHARMACY #1773/i);
    assert.doesNotMatch(await page.textContent('#saveStatus'), /could not be matched/);
    await checkRetail('$5', 'Preferred pharmacy');
    await page.click('#eraseLocal');
    await page.click('#store button');
    async function checkRetail(price, tier) {
      await mode('estimate');
      await page.selectOption('#billPlan', '33602TX0460688');
      await page.selectOption('#service', 'Preferred generic drugs');
      assert.ok((await page.textContent('#rule')).includes(price));
      assert.ok((await page.textContent('#billNote')).includes(tier));
      await mode('results');
    }
    await checkRetail('$15', 'Standard participating');
    await page.selectOption('#state', 'AR');
    await chooseCounty('05007');
    await page.waitForSelector('#cards article');
    assert.equal(await page.isChecked('#rewards'), false);
    const gross = await page.textContent('#leader');
    await page.check('#rewards');
    assert.match(await page.textContent('#rewardSources'), /My Health Pays/);
    assert.match(await page.textContent('#cards'), /before rewards/);
    assert.match(await page.textContent('#leader'), /after rewards/);
    await page.uncheck('#rewards');
    assert.equal(await page.textContent('#leader'), gross);
    // Build this family comparison from one specific visit.
    await page.click('#quickCare [data-clear]');
    assert.equal(await page.inputValue('#scenario'), '-1');
    await page.click('#household summary');
    await page.fill('#coveredAges', '55, 37, 5, 2');
    assert.match(await page.textContent('#rewardSources'), /estimated \$1,000 for 2 adults/);
    assert.match(await page.textContent('#hsaLimit'), /family.*9,000/);
    await page.check('#aid');
    await page.fill('#income', '67512');
    await page.waitForSelector('#savings');
    assert.match(await page.textContent('#savings'), /Silver/);
    await page.check('#cards article:first-child input');
    await page.click('#compare');
    assert.equal(await page.locator('#cards article').count(), 1);
    await page.click('#clearSelection');
    await page.selectOption('#metal', 'Gold');
    await page.click('#custom');
    assert.match(await page.textContent('#billPlan option:checked'), /Gold/i);
    await mode('results');
    await page.selectOption('#metal', '');
    await audit();
    await mode('estimate');
    await page.selectOption('#billPlan', '70525AR0070266');
    await page.selectOption('#service', 'Imaging');
    await page.waitForSelector('#billApproval a', { state: 'attached' });
    assert.match(await page.textContent('#billApproval a'), /70525AR0070266-0[456]/);
    await page.selectOption('#service', 'Emergency room');
    assert.equal(await page.textContent('#billApproval'), '');
    await page.selectOption('#billPlan', '70525AR0070264');
    await page.waitForSelector('#findPrice');
    assert.ok(await page.isHidden('#met'));
    await page.fill('#paid', '120');
    assert.equal(await page.inputValue('#met'), '');
    assert.match(await page.textContent('#beforeBalances'), /Deductible .120.*limit .120/);
    await page.click('#metField summary');
    await page.fill('#met', '150');
    assert.match(await page.textContent('#spendingError'), /exceed/);
    assert.equal(await page.locator('#beforeBalances .meter').count(), 0);
    await page.fill('#met', '0');
    assert.match(await page.textContent('#beforeBalances'), /Deductible .0 of/);
    await page.fill('#met', '100');
    await page.click('#metField summary');
    assert.match(await page.textContent('#beforeBalances'), /Deductible .100.*limit .120/);
    await page.click('#have-more summary');
    await page.click('#billCategories button:text("Lab tests")');
    assert.match(await page.textContent('#priceChoices'), /80061/);
    await page.fill('#findPrice', 'cholesterol');
    assert.equal(await page.isVisible('#billCategories'), false);
    assert.match(await page.textContent('#priceChoices'), /80061/);
    await page.fill('#findPrice', 'chest xray');
    assert.match(await page.textContent('#priceChoices'), /71046/);
    await page.fill('#findPrice', '71046');
    await page.click('#priceChoices button');
    assert.equal(await page.inputValue('#service'), 'X-rays');
    assert.equal(await page.inputValue('#met'), '100');
    assert.equal(await page.inputValue('#paid'), '120');
    assert.match(await page.textContent('#rateUsed'), /71046/);
    assert.match(await page.textContent('#billHeading'), /71046/);
    assert.match(await page.textContent('#bill'), /owe/);
    assert.equal(await page.locator('#bill .billLine').count(), 4);
    assert.match(await page.textContent('#afterBalances'), /Out-of-pocket limit after this/);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'billReceipt');
    assert.ok((await page.locator('#billReceipt').boundingBox()).y > (await page.locator('#billPicker').boundingBox()).y);
    await page.setViewportSize({ width: 1280, height: 900 });
    assert.ok((await page.locator('#billReceipt').boundingBox()).x > (await page.locator('#billPicker').boundingBox()).x);
    await page.setViewportSize({ width: 360, height: 800 });
    await page.click('#changeCare');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'findPrice');
    await page.fill('#findPrice', 'missing service');
    assert.match(await page.textContent('#priceChoices'), /No matching/);
    assert.ok(!urls.some((u) => u.includes('71046') || u.includes('missing%20service')));
    await page.fill('#findPrice', '');
    await page.selectOption('#service', 'Outpatient facility fee');
    await page.waitForSelector('#billApproval details[open]');
    assert.match(await page.textContent('#billApproval'), /Prior authorization may be required/i);
    assert.match(await page.textContent('#billApproval a'), /70525AR0070264-01/);
    assert.match(await page.textContent('#billNote'), /separate facility and professional prices/);
    await page.selectOption('#service', 'Eligible preventive care');
    assert.match(await page.textContent('#billNote'), /screening frequency/);
    assert.ok(!urls.some((u) => u.includes('/filings/AR2027')));
    const allowedBeforeGuide = await page.inputValue('#allowed');
    await page.click('#billPrevention');
    await page.waitForSelector('#preventivePlan a');
    assert.equal(await page.inputValue('#guidePlan'), '70525AR0070264');
    assert.match(await page.textContent('#preventivePlan'), /Covered in accordance with ACA guidelines/);
    assert.equal(await page.locator('#careTopics').count(), 0);
    await page.click('#filing > summary');
    await page.fill('#planNotes input', 'MRI');
    assert.match(await page.textContent('#planNotes'), /Prior authorization/);
    await page.fill('#planNotes input', 'missing private query');
    assert.match(await page.textContent('#planNotes'), /No match/);
    assert.ok(!urls.some((u) => u.includes('private')));
    await page.selectOption('#guidePlan', '70525AR0070266');
    await page.waitForSelector('#planNotes a');
    assert.match(await page.textContent('#planNotes a'), /70525AR0070266-0[456]/);
    assert.equal(await page.inputValue('#planNotes input'), 'missing private query');
    assert.equal(urls.filter((u) => u.endsWith('/filings/AR2027.json')).length, 1);
    await audit();
    await mode('estimate');
    assert.equal(await page.inputValue('#allowed'), allowedBeforeGuide);
    assert.equal(await page.inputValue('#billPlan'), '70525AR0070264');
    await page.selectOption('#service', 'Chiropractic care');
    assert.doesNotMatch(await page.textContent('#billNote'), /screening frequency/);
    await page.fill('#allowed', '80');
    await page.fill('#visits', '31');
    assert.match(await page.textContent('#rule'), /30 visits per year/);
    assert.ok(await page.isDisabled('#addVisit'));
    await page.fill('#visits', '1');
    assert.ok(await page.isEnabled('#addVisit'));
    await page.selectOption('#service', 'Outpatient mental health');
    await page.click('#groupPrices summary');
    await page.fill('#rates input', 'Rivers');
    await page.click('#groupPrices .groupPriceResults button:visible');
    assert.match(await page.textContent('#rateUsed'), /Rivers/);
    await page.click('#lineCheck summary');
    const actualCode = (await page.textContent('#rateUsed')).match(/· (\d{5}) ·/)[1];
    await page.fill('#lineCode', actualCode);
    assert.doesNotMatch(await page.textContent('#lineResult'), /code differs/);
    await page.fill('#lineCode', '99213');
    assert.match(await page.textContent('#lineResult'), /code differs/);
    assert.ok(!urls.some((u) => u.toLowerCase().includes('rivers')));
    await page.selectOption('#billPlan', '13262AR0230002');
    assert.doesNotMatch(await page.textContent('#billApproval'), /70525AR/);
    assert.match(await page.textContent('#billApproval'), /incomplete/);
    assert.equal(await page.inputValue('#lineCode'), '');
    await page.selectOption('#service', 'Primary care');
    await page.click('#rates button:first-of-type');
    await page.waitForFunction(() => document.querySelector('#bill').textContent.includes('owe'));
    await page.click('#addVisit');
    await page.waitForSelector('#basket > div');
    assert.match(await page.textContent('#basket'), /Primary care/);
    assert.match(await page.textContent('#cards'), /Family medical deductible/);
    assert.equal(await page.locator('#basket select option').count(), 4);
    await page.selectOption('#basket select', '3');
    assert.match(await page.textContent('#basket select option:checked'), /age 2$/);
    await page.fill('#coveredAges', '55, 37, 5');
    assert.match(await page.textContent('#assignment'), /Choose who/);
    assert.ok(await page.isHidden('#leader'));
    await page.selectOption('#basket select', '1');
    assert.ok(await page.isVisible('#leader'));
    await page.fill('#coveredAges', '55, 37, 5, 2');
    assert.equal(await page.inputValue('#basket select'), '1');
    assert.match(await page.textContent('#cards'), /Estimated care · Person 2/);
    await page.click('#basket [aria-label="Increase Primary care"]');
    await page.click('#basket button:text("Split visits")');
    assert.equal(await page.locator('#basket select').count(), 2);
    await page.locator('#basket button:text("Remove")').last().click();
    await audit();
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.waitForSelector('#countyMap circle');
    await page.click('#sites button');
    await page.waitForSelector('#store');
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    assert.equal(await page.isChecked('#remoteOnly'), false);
    await page.fill('#find', 'S');
    await page.waitForSelector('#sites article');
    await audit();
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'mupirocin ointment');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '0.02 MG/MG Topical Ointment' })
      .first()
      .click();
    assert.match(await page.textContent('.fillEditor'), /Total grams/);
    assert.equal(await page.inputValue('#rxPrice'), '');
    await page.fill('#rxUnits', '22');
    assert.ok(Number(await page.inputValue('#rxPrice')) > 10);
    await page.fill('#drug', 'ozempic 1.34');
    await page.click('#drugChoices button');
    assert.match(await page.textContent('.fillEditor'), /Total milliliters/);
    assert.equal(await page.inputValue('#rxUnits'), '');
    assert.ok(await page.isDisabled('.fillEditor button'));
    await page.fill('#rxUnits', '1.5');
    const partial = Number(await page.inputValue('#rxPrice'));
    assert.ok(partial > 10);
    await page.fill('#rxUnits', '3');
    assert.ok(Math.abs(Number(await page.inputValue('#rxPrice')) - (2 * partial - 10)) < 0.02);
    await page.fill('#rxUnits', '0');
    assert.equal(await page.inputValue('#rxPrice'), '');
    assert.ok(await page.isDisabled('.fillEditor button'));
    await page.fill('#rxPrice', '111.22');
    assert.equal(await page.inputValue('#rxUnits'), '');
    assert.ok(await page.isEnabled('.fillEditor button'));
    assert.ok(!urls.some((u) => /mupirocin|ozempic|111\.22/i.test(u)));
    await audit();
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices button');
    await page.waitForSelector('#drugPlans article');
    await audit();
    await page.click('#drugPlans > button');
    assert.match(await page.textContent('#medList'), /pantoprazole/i);
    assert.match(await page.locator('#cards article').first().textContent(), /pantoprazole/i);
    await page.click('#medList button');
    await mode('medicines');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices button');
    await page.waitForSelector('#rxUnits');
    const unitQuote = Number(await page.inputValue('#rxPrice'));
    assert.ok(unitQuote > 10);
    await page.fill('#rxUnits', '60');
    assert.ok(Number(await page.inputValue('#rxPrice')) > unitQuote);
    await page.fill('#rxPrice', '43.21');
    await page.fill('#rxFills', '7');
    await page.click('.fillEditor button');
    assert.match(await page.textContent('#basket'), /7 fills of pantoprazole.*43.21/i);
    assert.match(await page.textContent('#medList'), /In annual estimate/);
    await page.selectOption('#drugFilter', 'clear');
    assert.ok((await page.locator('#cards article').count()) > 0);
    assert.doesNotMatch(await page.textContent('#cards'), /Preapproval required|Coverage unverified/);
    await page.check('#cards article:first-child input');
    await page.click('#sharePicks');
    const link = await page.inputValue('#picksUrl');
    assert.match(link, /\/ar\/benton\/#2027\/\d{5}AR\d{7}$/);
    assert.ok(await page.evaluate(() => Object.keys(localStorage).every(key =>
      /^benefitpredict\.household\.[A-Z]{2}\.\d{5}$/.test(key) &&
      !/noFederal|pantoprazole|43\.21|90837/.test(localStorage.getItem(key)))));
    const guest = await browser.newPage();
    await guest.goto(link);
    await guest.waitForSelector('#sharedStatus:not([hidden])');
    assert.match(await guest.textContent('#sharedStatus'), /Opened 1 of 1/);
    assert.equal(await guest.locator('#cards article').count(), 1);
    assert.equal(await guest.inputValue('#income'), '');
    assert.equal(await guest.inputValue('#ages'), '');
    assert.equal(await guest.textContent('#basket'), '');
    await guest.click('[data-mode="medicines"]');
    await guest.fill('#drug', 'ozempic 1.34');
    await guest.click('#drugChoices button');
    await guest.fill('#rxUnits', '1.5');
    await guest.click('.fillEditor button');
    assert.match(await guest.textContent('#basket'), /1.5 mL per fill/);
    await guest.click('#saved summary');
    await guest.click('#saveLocal');
    await guest.reload();
    await guest.waitForSelector('#cards article');
    await guest.click('#saved summary');
    await guest.click('#openLocal');
    await guest.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.match(await guest.textContent('#basket'), /1.5 mL per fill/);
    for (const field of ['pricingUnit', 'rxCode']) {
      await guest.evaluate((field) => {
        const key = 'benefitpredict.us.comparison.v1';
        const snapshot = JSON.parse(localStorage.getItem(key));
        const fill = snapshot.basket.find((item) => item.benchmark);
        fill.pricingUnit = field === 'pricingUnit' ? 'GM' : 'ML';
        fill.rxCode = field === 'rxCode' ? '123' : '2398842';
        localStorage.setItem(key, JSON.stringify(snapshot));
      }, field);
      await guest.click('#openLocal');
      await guest.waitForFunction(() =>
        document.querySelector('#saveStatus').textContent.includes('Could not fully reopen'),
      );
    }
    await guest.close();
    if (await page.isVisible('#care-h [aria-expanded=false]')) await page.click('#care-h .editor-toggle');
    await page.click('#presets summary');
    await page.click('#presetsList button:first-child');
    await page.fill('#presetQuery', '90837');
    await page.selectOption('#careMember', '2');
    await page.fill('#careQty', '3');
    await page.click('#singleList button:visible');
    assert.match(await page.textContent('#basket'), /3 × Outpatient mental health.*90837/);
    if (await page.isHidden('#saveLocal')) await page.click('#saved summary');
    await page.click('#saveLocal');
    assert.match(await page.textContent('#saveStatus'), /Comparison saved/);
    const before = await page.textContent('#leader');
    await page.reload();
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    await page.waitForSelector('#cards article');
    // Household inputs resume locally. Detailed comparisons require explicit reopening.
    assert.equal(await page.inputValue('#income'), '67512');
    assert.equal(await page.inputValue('#coveredAges'), '55, 37, 5, 2');
    assert.equal(await page.textContent('#basket'), '');
    await page.click('#saved summary');
    await page.click('#openLocal');
    await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.equal(await page.inputValue('#income'), '67512');
    assert.equal(await page.inputValue('#coveredAges'), '55, 37, 5, 2');
    assert.equal(await page.inputValue('#size'), '4');
    assert.equal(await page.inputValue('#drugFilter'), 'clear');
    assert.match(await page.textContent('#basket'), /7 fills of pantoprazole.*43.21/i);
    assert.match(await page.textContent('#basket'), /Lab tests/);
    assert.equal(await page.locator('#basket select').first().inputValue(), '1');
    assert.match(await page.textContent('#basket'), /3 × Outpatient mental health.*90837/);
    assert.equal(await page.locator('#basket select').last().inputValue(), '2');
    assert.equal(await page.locator('#store button').count(), 1);
    assert.equal(await page.textContent('#leader'), before);
    assert.match(await page.textContent('#compare'), /1/);
    await audit();
    await page.click('#eraseLocal');
    assert.ok(await page.evaluate(() => Object.keys(localStorage).every(key =>
      /^benefitpredict\.household\.[A-Z]{2}\.\d{5}$/.test(key) &&
      !/noFederal|pantoprazole|43\.21|90837/.test(localStorage.getItem(key)))));
    await page.click('#clearSelection');
    await page.click('#medList button');
    assert.equal(await page.inputValue('#drugFilter'), '');
    assert.doesNotMatch(await page.textContent('#basket'), /pantoprazole/i);
    assert.ok(urls.every((u) => !u.includes('43.21') && !u.includes('251872')));
    if (await page.isVisible('#care-h [aria-expanded=false]')) await page.click('#care-h .editor-toggle');
    await page.click('#presets summary');
    await page.click('#presetsList button:first-child');
    assert.match(await page.textContent('#basket'), /Lab tests/);
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    await page.fill('#find', 'S');
    await page.waitForSelector('#sites button');
    await page.click('#sites button');
    assert.equal(await page.locator('#store button').count(), 2);
    await page.click('#saveLocal');
    await openFilters();
    await page.click('#reset');
    assert.ok(await page.isHidden('#store'));
    await page.click('#openLocal');
    await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.equal(await page.locator('#store button').count(), 2);
    assert.doesNotMatch(await page.textContent('#saveStatus'), /could not be matched/);
    await page.click('#eraseLocal');
    await page.click('#store button:first-of-type');
    await mode('guide');
    await audit();
    assert.ok(urls.every((u) => !u.includes('67512') && !u.toLowerCase().includes('pantoprazole')));
    assert.deepEqual(errors, []);
    assert.ok(!urls.some((u) => u.includes('/prices/moda/')));
    await page.selectOption('#state', 'OR');
    await chooseCounty('41051');
    await page.waitForSelector('#cards article');
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    assert.equal(await page.isVisible('#aid'), false);
    await page.selectOption('#scenario', '1');
    assert.match(await page.textContent('#leader'), /of .* plans priced/);
    await page.selectOption('#scenario', '-1');
    await mode('estimate');
    await page.selectOption('#billPlan', '39424OR1660002');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#rates a');
    assert.doesNotMatch(await page.textContent('#rates'), /This plan ID|Compare billing group/);
    await page.selectOption('#billPlan', '71287OR0420003');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '125');
    await page.fill('#visits', '2');
    assert.match(await patientShare(), /\$10.00/);
    await page.selectOption('#priorVisits', '2');
    assert.match(await patientShare(), /\$45.00/);
    await page.selectOption('#service', 'Outpatient mental health');
    await page.fill('#allowed', '130');
    assert.match(await patientShare(), /\$45.00/);
    await page.selectOption('#billPlan', '71287OR0420001');
    assert.ok(await page.isHidden('#priorField'));
    assert.equal(await page.inputValue('#priorVisits'), '0');
    await page.fill('#visits', '1');
    await audit();
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2027 drug/);
    await page.click('#year button');
    await page.waitForSelector('#cards article');
    assert.match(await page.textContent('#year'), /2026 historical/);
    assert.equal(await page.inputValue('#county'), '41051');
    await page.selectOption('#state', 'GA');
    await chooseCounty('13121');
    await page.waitForSelector('#zip');
    await page.fill('#zip', '30309');
    await page.waitForSelector('#cards article');
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    await page.selectOption('#scenario', '1');
    assert.match(await page.textContent('#savings'), /Silver/);
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    await page.fill('#find', 'S');
    await page.waitForSelector('#sites article a[href^="tel:"]');
    await page.waitForSelector('#sites button');
    await page.waitForSelector('#countyMap circle');
    const requestCount = urls.length;
    await page.fill('#find', '11720 Amber Park');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#sites'), /11720 AMBER PARK DR/);
    await page.fill('#find', 'project belle');
    await page.waitForSelector('#sites article');
    assert.match(await page.textContent('#sites'), /PROJECT BELLE/);
    await page.fill('#find', '');
    await page.selectOption('#directoryPlan', '70893GA0010006@27');
    await page.check('#remoteOnly');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#sites'), /Telehealth history/);
    await page.waitForSelector('#directoryNote a');
    await page.waitForSelector('#sites button');
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    assert.ok((await page.locator('#mapArea option').count()) > 2);
    await page.selectOption('#mapArea', { index: 1 });
    await page.waitForSelector('#countyMap circle.picked');
    await page.click('#allSites');
    await page.waitForSelector('#countyMap circle.picked', { state: 'detached' });
    await audit();
    await page.selectOption('#kind', 'Pharmacy');
    assert.equal(await page.inputValue('#directoryPlan'), '70893GA0010006@27');
    assert.equal(urls.length, requestCount);
    await page.waitForSelector('#sites button');
    await page.click('#sites button');
    await page.waitForSelector('#store button');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2027 drug/);
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('Fulton') && document.title.includes('2026'));
    if (await page.isVisible('#zip')) await page.fill('#zip', '30309');
    await page.waitForSelector('#cards article');
    assert.equal(await page.locator('#store button').count(), 0);
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2026 drug/);
    assert.deepEqual(errors, []);
    await page.selectOption('#state', 'NJ');
    await chooseCounty('34019');
    await page.waitForFunction(() => document.title.includes('Hunterdon'));
    await page.click('#hh-more > summary');
    await page.fill('#coveredAges', '40');
    await page.evaluate(() => (document.querySelector('#household').open = true));
    assert.equal(await page.inputValue('#size'), '1');
    await page.uncheck('#aid');
    await page.selectOption('#scenario', '-1');
    assert.equal(await page.textContent('#count'), '24 plans');
    assert.match(await page.textContent('#leader'), /514.55/);
    assert.match(await page.textContent('#leader'), /Get Covered New Jersey/);
    await page.click('#custom');
    assert.ok(await page.isEnabled('#allowed'));
    await mode('estimate');
    await page.selectOption('#billPlan', 'NJ27-40262');
    assert.match(await page.textContent('#bill'), /Only premiums/);
    assert.ok(await page.isDisabled('#allowed'));
    await page.selectOption('#billPlan', '23818NJ0010002');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    await page.fill('#visits', '1');
    await page.fill('#paid', '0');
    assert.match(await patientShare(), /\$20.00/);
    await chooseCounty('34001');
    await page.waitForFunction(() => document.title.includes('Atlantic'));
    await mode('results');
    assert.equal(await page.textContent('#count'), '39 plans');
    await page.check('#aid');
    await page.fill('#income', '23000');
    assert.match(await page.textContent('#savings'), /New Jersey Health Plan Savings/);
    await mode('estimate');
    await page.selectOption('#billPlan', 'NJ27-50697');
    assert.match(await page.textContent('#bill'), /Reduced Silver benefits/);
    await page.selectOption('#billPlan', '17970NJ0010003');
    await page.selectOption('#service', 'Primary care');
    assert.ok(await page.isHidden('#met'));
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$120.00/);
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2027 drug/);
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '17970NJ0010003@27');
    await page.waitForSelector('#sites button');
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    await audit();
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    assert.equal(await page.inputValue('#county'), '34001');
    await page.selectOption('#state', 'NV');
    await chooseCounty('32003');
    await page.waitForFunction(
      () => document.title.includes('Clark County, NV') && document.title.includes('2027'),
    );
    await mode('results');
    await page.evaluate(() => (document.querySelector('#household').open = true));
    await page.uncheck('#aid');
    await page.uncheck('#cat');
    await page.selectOption('#scenario', '-1');
    assert.equal(await page.textContent('#count'), '87 plans');
    await mode('estimate');
    await page.selectOption('#billPlan', '43314NV0010001');
    await page.selectOption('#service', 'Outpatient facility fee');
    await page.fill('#allowed', '200');
    assert.match(await page.textContent('#billApproval'), /requires preapproval/);
    assert.match(await page.getAttribute('#billApproval a', 'href'), /43314NV0010001-01/);
    await page.selectOption('#service', 'Primary care');
    assert.doesNotMatch(await page.textContent('#billApproval'), /requires preapproval/);
    await page.selectOption('#billPlan', '35107NV0010004');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$40[.]00/);
    await page.selectOption('#billPlan', '95865NV0030018');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '30');
    assert.match(await patientShare(), /\$15.00/);
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$25.00/);
    await page.selectOption('#billPlan', '45142NV0010002');
    assert.equal(await page.inputValue('#allowed'), '');
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$30.00/);
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2027 drug/);
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '45142NV0010002@27');
    await page.waitForSelector('#sites button');
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    await audit();
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    assert.equal(await page.inputValue('#county'), '32003');
    await page.selectOption('#state', 'PA');
    await chooseCounty('42101');
    await page.waitForFunction(
      () => document.title.includes('Philadelphia County, PA') && document.title.includes('2027'),
    );
    await mode('results');
    assert.equal(await page.textContent('#count'), '71 plans');
    await page.selectOption('#travel', 'Participating BlueCard PPO providers');
    assert.equal(await page.textContent('#count'), '11 plans');
    assert.match(await page.textContent('#cards'), /Clinical Services/);
    await page.selectOption('#travel', '');
    await mode('estimate');
    await page.selectOption('#billPlan', '98517PA0010006');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$40.00/);
    await page.click('#billHelp');
    assert.equal(await page.inputValue('#guidePlan'), '98517PA0010006');
    assert.match(
      await page.textContent('#appealExample'),
      /2027 · Oscar Health Plan of Pennsylvania · Silver Classic/,
    );
    assert.match(await page.getAttribute('#stateConsumer', 'href'), /consumer-assistance-grants\/pa$/);
    const summaryLink = page.locator('#guideBenefits a', { hasText: 'Summary of benefits' });
    assert.match(await summaryLink.getAttribute('href'), /000601.pdf$/);
    await page.click('#guideBenefits summary');
    await audit();
    await page.selectOption('#guidePlan', '15983PA0010002');
    assert.match(await page.textContent('#appealExample'), /Ambetter/);
    await mode('estimate');
    assert.equal(await page.inputValue('#allowed'), '120');
    assert.equal(await page.inputValue('#billPlan'), '98517PA0010006');
    await mode('results');
    await page.evaluate(() => (document.querySelector('#household').open = true));
    await page.check('#aid');
    await page.fill('#income', '23000');
    await mode('estimate');
    await page.selectOption('#billPlan', '31609PA0070003');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$5.00/);
    await page.selectOption('#service', 'Eligible preventive care');
    assert.match(await page.textContent('#billNote'), /Preventive Plus.*\$250/);
    await page.click('#billHelp');
    assert.match(await summaryLink.getAttribute('href'), /brochure.pdf#page=65$/);
    await page.click('#guideEstimate');
    await page.selectOption('#billPlan', '93909PA0010005');
    await page.selectOption('#service', 'Imaging');
    await page.fill('#allowed', '600');
    assert.match(await patientShare(), /\$50.00/);
    assert.match(await page.textContent('#billNote'), /Tier 1 Enhanced/);
    assert.match(await page.textContent('#billApproval'), /Some scans/);
    assert.match(await page.getAttribute('#billApproval a', 'href'), /total-silver-hmo-94-pa.pdf$/);
    await page.selectOption('#service', 'Primary care');
    assert.match(await page.textContent('#videoAlternative'), /Jefferson designated/);
    await page.click('#billHelp');
    assert.match(await summaryLink.getAttribute('href'), /total-silver-hmo-94-pa.pdf$/);
    await page.selectOption('#guidePlan', '98517PA0010006');
    assert.match(await summaryLink.getAttribute('href'), /000606.pdf$/);
    await page.click('#guideEstimate');
    assert.equal(await page.inputValue('#billPlan'), '98517PA0010006');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    assert.match(await patientShare(), /\$3.00/);
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2027 drug/);
    const jeffRx = page.locator('#drugPlans article').filter({ hasText: '19702PA0010005' });
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    await page.fill('#rxPrice', '73');
    assert.match(
      await jeffRx.textContent(),
      /Tier 2 · Generic.*Quantity limit.*60 .*30 days.*First fill · \$0.00/s,
    );
    assert.match(await jeffRx.locator('a').first().getAttribute('href'), /jeffersonhealthplans.*#page=91/);
    const ibxRx = page.locator('#drugPlans article').filter({ hasText: '31609PA0070002' });
    assert.match(await page.textContent('#drugStatus'), /Partial data for 23 plans/);
    assert.match(await ibxRx.textContent(), /No match in these changes/);
    await page.fill('#drug', 'allopurinol 200mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /allopurinol 200 MG Oral Tablet/i })
      .first()
      .click();
    assert.match(await ibxRx.textContent(), /Low-cost generic.*Preapproval required/);
    await page.fill('#rxPrice', '100');
    assert.match(await ibxRx.textContent(), /First fill · \$3[.]00/);
    await page.fill('#drug', 'Stelara Solution 45mg');
    await page.getByRole('button', { name: 'Stelara Solution 45mg/0.5ml Subcutaneous', exact: true }).click();
    assert.match(await ibxRx.textContent(), /Not covered.*Excluded/);
    assert.equal(await ibxRx.locator('a[href$="#page=22"]').count(), 1);
    await page.click('#drugPlans > button');
    await openFilters();
    await page.selectOption('#drugFilter', 'listed');
    assert.doesNotMatch(await page.textContent('#cards'), /Personal Choice PPO Gold/);
    await page.selectOption('#drugFilter', 'clear');
    assert.doesNotMatch(await page.textContent('#cards'), /Personal Choice PPO Gold/);
    await page.click('#medList button');
    await mode('medicines');
    await page.fill('#drug', 'ozempic');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /OZEMPIC .*2 MG\/3ML/i })
      .first()
      .click();
    assert.match(await jeffRx.textContent(), /Preapproval required.*Quantity limit/s);
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '15983PA0010002@27');
    await page.waitForSelector('#sites button');
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    await mode('results');
    await page.uncheck('#aid');
    await chooseCounty('42003');
    await page.waitForFunction(() => document.title.includes('Allegheny County, PA'));
    assert.equal(await page.textContent('#count'), '85 plans');
    await audit();
    await mode('estimate');
    await mode('results');
    await page.check('#aid');
    await page.fill('#income', '23000');
    await mode('estimate');
    await page.selectOption('#billPlan', '16481PA0050113');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '250');
    await page.fill('#visits', '1');
    assert.match(await page.textContent('#rule'), /No Charge/);
    assert.match(await page.textContent('#billNote'), /Premium Network.*page 27/);
    await page.click('#billHelp');
    assert.match(await page.textContent('#guideBenefits'), /Preferred generic/);
    assert.equal(await page.locator('#guideBenefits > a[href*="2027-inf-sales-guide"]').count(), 1);
    await mode('estimate');
    await page.selectOption('#billPlan', '16481PA0050101');
    await page.selectOption('#service', 'Specialist');
    await page.fill('#allowed', '250');
    await page.fill('#visits', '2');
    assert.match(await patientShare(), /\$50[.]00/);
    await page.fill('#visits', '1');
    await mode('results');
    await page.uncheck('#aid');
    await mode('estimate');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'allopurinol 100mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /allopurinol 100 MG Oral Tablet/i })
      .first()
      .click();
    const upmc = page.locator('#drugPlans article').filter({ hasText: '16481PA0050101' });
    await page.fill('#rxPrice', '100');
    assert.match(await upmc.textContent(), /Preferred generic .*First fill · \$10[.]00/);
    assert.equal(await upmc.locator('a[href$="#page=75"]').count(), 1);
    assert.equal(await upmc.locator('a[href*="findcare.upmchealthplan.com"]').count(), 1);
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices details summary');
    await page
      .getByRole('button', { name: 'pantoprazole oral tablet,delayed release (dr/ec)', exact: true })
      .click();
    assert.match(await upmc.textContent(), /Strength unspecified/);
    await page.fill('#drug', 'ozempic');
    await page.getByRole('button', { name: 'OZEMPIC SUBCUTANEOUS PEN INJECTOR', exact: true }).click();
    assert.match(await upmc.textContent(), /Preapproval required.*Quantity limit/);
    assert.ok(urls.every((url) => !url.toLowerCase().includes('ozempic')));
    await audit();
    await mode('estimate');
    await page.selectOption('#billPlan', '33709PA1630008');
    await page.selectOption('#service', 'Specialist');
    await page.fill('#allowed', '250');
    assert.match(await patientShare(), /35.00/);
    assert.match(await page.textContent('#videoAlternative'), /Highmark Virtual Choice/);
    await chooseCounty('42079');
    await page.waitForFunction(() => document.title.includes('Luzerne County, PA'));
    await mode('estimate');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    const ghpPlan = page.locator('#drugPlans article').filter({ hasText: '22444PA0010035' });
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    await page.fill('#rxPrice', '73');
    assert.match(await ghpPlan.textContent(), /Tier 3.*First fill · \$15.00/s);
    assert.doesNotMatch(await ghpPlan.textContent(), /Preapproval required/);
    assert.match(await ghpPlan.locator('a').first().getAttribute('href'), /2027.*#page=10/);
    await page.fill('#drug', 'pantoprazole packet');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole sodium 40 mg packet' })
      .first()
      .click();
    assert.match(await ghpPlan.textContent(), /Preapproval required/);
    await page.fill('#drug', 'AMJEVITA');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'AMJEVITA 10 MG/0.2ML SOLN PRSYR' })
      .first()
      .click();
    assert.match(await ghpPlan.textContent(), /Preapproval for new starts/);
    await audit();
    await mode('estimate');
    await page.selectOption('#billPlan', '79962PA0270003');
    await page.selectOption('#service', 'Primary care');
    assert.match(await page.textContent('#billNote'), /Standard providers cost .65/);
    await page.click('#billHelp');
    assert.match(await page.textContent('#guideBenefits'), /Enhanced · .55 .* Standard · .65/);
    await audit();
    await mode('results');
    await chooseCounty('42003');
    await page.waitForFunction(() => document.title.includes('Allegheny County, PA'));
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    assert.equal(await page.inputValue('#county'), '42003');
    await page.selectOption('#state', 'AK');
    await chooseCounty('02020');
    await page.waitForSelector('#zip');
    await page.waitForSelector('#zipList button[data-census]');
    await page.fill('#zip', '9950');
    await page.click('#zipList button:text("99501")');
    await mode('estimate');
    await page.selectOption('#billPlan', '73836AK0940001');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#rates a[href*="mrf.modahealth.com"]');
    assert.match(await page.textContent('#rates'), /Moda Health.*This plan ID/);
    assert.ok(!urls.some((u) => u.includes('/moda/groups/02020')));
    await page.locator('#rates button').filter({ hasText: '99213' }).first().click();
    assert.equal(Number(await page.inputValue('#allowed')), 319.2);
    await page.click('#groupPrices summary');
    await page.selectOption('#groupPrices select', '99213');
    await page.waitForSelector('#groupPrices .groupPriceResults button');
    assert.ok(urls.some((u) => u.includes('/moda/groups/02020')));
    await audit();
    await mode('results');
    await page.selectOption('#state', 'MT');
    await chooseCounty('30069'); // No local schedule. Exercise nonlocal samples.
    await page.click('#quickCare [data-clear]');
    await page.waitForSelector('#presets summary');
    await page.evaluate(() => (document.querySelector('#presets').open = true));
    await page.fill('#presetQuery', 'no-such-care');
    await page.waitForSelector('#careStatus:text("No matches")');
    await page.fill('#presetQuery', 'cbc');
    await page.selectOption('#careCategory', 'Lab tests');
    await page.waitForSelector('#singleList button:visible:text("85025")');
    assert.equal(await page.isVisible('#exampleGroup'), false);
    await audit();
    assert.ok(urls.every((u) => !u.includes('no-such-care')));
    await page.selectOption('#careCategory', '');
    await page.fill('#presetQuery', 'colonoscopy');
    await page.click(
      '#presetsList button:text("Diagnostic colonoscopy with biopsy · doctor + surgery center")',
    );
    assert.match(await page.textContent('#basket'), /45380-SG/);
    assert.match(await page.textContent('#basket'), /Ambetter surgery center sample/);
    assert.equal(await page.locator('#basket button:text("Enter a facility fee")').count(), 0);
    for (let i = 0; i < 2; i++) await page.locator('#basket button:text("Remove")').first().click();
    await page.fill('#presetQuery', 'barrett');
    await page.click('#presetsList button:text("Colonoscopy and upper endoscopy")');
    assert.match(await page.textContent('#basket'), /45380\+43239/);
    assert.match(await page.textContent('#basket'), /Doctor fees only/);
    await page.click('#basket button:text("Enter a facility fee")');
    assert.equal(await page.inputValue('#service'), 'Outpatient facility fee');
    assert.equal(await page.inputValue('#allowed'), '');
    await mode('results');
    await page.click('#basket button:text("Remove")');
    await page.fill('#presetQuery', '');
    await page.click('#presetsList button:text("Monthly therapy")');
    assert.match(await page.textContent('#basket'), /12 × Outpatient mental health.*nonlocal sample/);
    assert.match(await page.textContent('#description'), /nonlocal/);
    assert.match(await page.textContent('#cards'), /Nonlocal/);
    await page.click('#basket summary');
    await page.fill('#basket input', '-1');
    await page.click('#basket button:text("Apply price")');
    assert.match(await page.textContent('#basket'), /nonlocal sample/);
    await page.fill('#basket input', '112.34');
    await page.click('#basket button:text("Apply price")');
    assert.match(await page.textContent('#basket'), /112.34.*Personal quote/);
    assert.doesNotMatch(await page.textContent('#description'), /nonlocal/);
    await mode('estimate');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#rates button');
    assert.match(await page.textContent('#rates'), /Nonlocal price examples/);
    assert.doesNotMatch(await page.textContent('#rates'), /Compare billing group/);
    await page.fill('#findPrice', 'CPAP');
    await page.click('#priceChoices button:text("one month of rental")');
    assert.equal(await page.inputValue('#service'), 'Medical equipment');
    assert.match(await page.textContent('#rateUsed'), /E0601/);
    await page.fill('#findPrice', 'egd facility');
    await page.click('#priceChoices button:text("43239-SG")');
    assert.equal(await page.inputValue('#service'), 'Outpatient facility fee');
    assert.match(await page.textContent('#rateUsed'), /Ambetter.*nonlocal facility/);
    await page.fill('#findPrice', 'combined');
    await page.click('#priceChoices button:text("Colonoscopy and upper endoscopy")');
    assert.equal(await page.inputValue('#service'), 'Outpatient surgery professional fee');
    assert.match(await page.textContent('#rateUsed'), /excludes facility/);
    await audit();
    await page.fill('#findPrice', '99213');
    await page.click('#priceChoices button');
    assert.match(await page.textContent('#rateUsed'), /In-state sample/);
    assert.equal(await page.inputValue('#service'), 'Primary care');
    await audit();
    await mode('results');
    await page.selectOption('#state', 'MD');
    await chooseCounty('24510');
    await page.waitForFunction(() => document.title.includes('Baltimore city, MD · 2027'));
    assert.match(await page.textContent('#aidLabel'), /Maryland/);
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    const mdCare = page.locator('#drugPlans article').filter({ hasText: '28137MD0370016' });
    await page.fill('#rxPrice', '100');
    assert.match(await mdCare.textContent(), /Tier 1 · Generic.*First fill · \$20[.]00/);
    assert.ok(await mdCare.locator('a[href$="exchange-formulary-sum7277-2027.pdf#page=126"]').count());
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices details summary');
    await page
      .locator('#drugChoices details button')
      .filter({ hasText: 'pantoprazole sodium' })
      .first()
      .click();
    assert.match(await page.textContent('#drugPlans'), /does not confirm a particular strength/);
    assert.match(await page.textContent('#drugPlans'), /Tier 1 .*Medical service drug/);
    assert.match(await page.textContent('#drugPlans'), /can’t estimate a fill/);
    assert.equal(await page.locator('#rxPrice').count(), 0);
    assert.equal(await page.locator('#rxUnits').count(), 0);
    await page.fill('#drug', 'xifaxan');
    await page.getByRole('button', { name: 'XIFAXAN', exact: true }).click();
    assert.match(await page.textContent('#drugPlans'), /Tier 4 .*Preapproval required.*Quantity limit/);
    const mdKaiser = page.locator('#drugPlans article').filter({ hasText: '90296MD0610001' });
    assert.match(await mdKaiser.textContent(), /40% up to \$150 after deductible/);
    await page.fill('#rxPrice', '1000');
    assert.match(await mdKaiser.textContent(), /First fill · \$300.00/);
    assert.ok(urls.every((url) => !url.toLowerCase().includes('xifaxan')));
    await audit();
    await mode('estimate');
    await page.selectOption('#billPlan', '72375MD0070029');
    await page.selectOption('#service', 'Imaging');
    assert.match(await page.textContent('#rule'), /\$200/);
    assert.match(await page.textContent('#billNote'), /freestanding/);
    await page.selectOption('#service', 'Imaging (hospital)');
    assert.match(await page.textContent('#rule'), /\$800/);
    await page.selectOption('#billPlan', '90296MD0610018');
    await page.selectOption('#service', 'Primary care');
    await mode('results');
    await page.selectOption('#state', 'CO');
    await page.click('a[href="/co/denver/"]');
    await page.waitForSelector('#countyReference');
    assert.equal(await page.inputValue('#county'), '08031');
    assert.ok(await page.isHidden('#countyPrompt'));
    await page.click('#currentPremiums > summary');
    await page.waitForSelector('#referenceResults strong');
    assert.match(await page.textContent('#referenceResults'), /448.21/);
    assert.doesNotMatch(await page.textContent('#currentPremiums'), /2026 prices/);
    await page.click('#currentPremiums > summary');
    assert.match(await page.textContent('#countyReference'), /Denver County.*448.21.*550.57/);
    await page.selectOption('#scenario', '-1');
    assert.ok(await page.isHidden('#leader'));
    const coloradoQuote = await browser.newPage();
    await coloradoQuote.goto(origin + '/us/#CO/08031/2027/55584CO0030013');
    await coloradoQuote.waitForSelector('#quote-55584CO0030013 input', { timeout: 6000 });
    await coloradoQuote.fill('#quote-55584CO0030013 input', '456.78');
    await coloradoQuote.click('#quote-55584CO0030013 button');
    await coloradoQuote.selectOption('#dcSilver', '05');
    assert.equal(await coloradoQuote.inputValue('#quote-55584CO0030013 input'), '456.78');
    assert.match(await coloradoQuote.textContent('#cards'), /456.78/);
    await coloradoQuote.close();
    await page.selectOption('#dcSilver', '05');
    await mode('estimate');
    await page.selectOption('#billPlan', '97879CO0420051');
    await page.selectOption('#service', 'Urgent care');
    assert.match(await page.textContent('#videoAlternative'), /Designated Virtual Network Provider/);
    await page.selectOption('#service', 'Imaging');
    assert.match(await page.textContent('#rule'), /\$400/);
    assert.match(await page.textContent('#billNote'), /freestanding/);
    await page.selectOption('#service', 'Imaging (hospital)');
    assert.match(await page.textContent('#rule'), /\$800/);
    await page.selectOption('#billPlan', '55584CO0030013');
    await page.selectOption('#service', 'Specialist');
    assert.match(await page.textContent('#rule'), /\$30/);
    await mode('results');
    await page.selectOption('#dcSilver', '');
    const coQuote = 'form[id^="quote-"]';
    await page
      .locator(coQuote + ' input')
      .first()
      .fill('432.10');
    await page
      .locator(coQuote + ' button')
      .first()
      .click();
    assert.match(await page.textContent('#leader'), /Your quote.*432.10/);
    await page.fill('#coveredAges', '43');
    assert.ok(await page.isHidden('#leader'));
    await audit();
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.waitForSelector('#drugChoices button');
    assert.doesNotMatch(await page.textContent('#drugChoices'), /40 MG/i);
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .click();
    await page.waitForSelector('#rxUnits');
    assert.match(await page.textContent('#drugPlans'), /One-month retail cost sharing/);
    await audit();
    await page.fill('#drug', 'ozempic');
    await page.locator('#drugChoices button').filter({ hasText: 'OZEMPIC (1 MG/DOSE) SUBCUTANEOUS' }).click();
    const anthemCO = page.locator('#drugPlans article').filter({ hasText: '76680CO' }).first();
    assert.match(await anthemCO.textContent(), /Tier 3 .*Preapproval required.*Quantity limit/);
    assert.match(
      await page.locator('#drugPlans article').filter({ hasText: '76680CO0220020' }).textContent(),
      /Level 1 pharmacy/,
    );
    assert.ok(await page.isHidden('#rxUnits'));
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.getByRole('button', { name: 'pantoprazole tablet 20mg', exact: true }).click();
    assert.match(
      await page.locator('#drugPlans article').filter({ hasText: '97879CO' }).first().textContent(),
      /Tier 2/,
    );
    assert.ok(await page.isHidden('#rxUnits'));
    await page.fill('#drug', 'Jardiance');
    await page.getByRole('button', { name: 'JARDIANCE TAB', exact: true }).click();
    assert.equal(await page.locator('#drugPlans .excluded').count(), 7);
    assert.match(await page.textContent('#drugPlans'), /7 plans explicitly exclude this entry/);
    await audit();
    await mode('results');
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('Denver County, CO · 2026'));
    assert.equal(await page.locator('#countyReference').count(), 0);
    assert.ok(await page.isHidden('#currentPremiums'));
    await page.selectOption('#state', 'DC');
    await page.waitForFunction(() => document.title.includes('District of Columbia, DC · 2027'));
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'febuxostat 40mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /febuxostat 40 MG Oral Tablet/i })
      .first()
      .click();
    const dcCare = page.locator('#drugPlans article').filter({ hasText: 'DC27-CF01' });
    assert.match(await dcCare.textContent(), /Step therapy.*Preapproval if step not met/);
    assert.doesNotMatch(await dcCare.textContent(), /Preapproval required/);
    await mode('results');
    await page.selectOption('#scenario', '-1');
    await page.fill('#coveredAges', '40');
    await page.evaluate(() => {
      document.getElementById('filters').open = true;
      document.getElementById('household').open = true;
    });
    await page.fill('#coveredAges', '40');
    await page.selectOption('#company', 'Kaiser Permanente');
    const quote = '#quote-94506DC0390004';
    assert.match(await page.textContent(quote), /627.*698/);
    assert.ok(await page.isHidden('#leader'));
    await page.check('#dcProposed');
    assert.match(await page.textContent('#leader'), /Proposed premium.*588.96/);
    assert.equal(await page.inputValue(quote + ' input'), '');
    await page.fill(quote + ' input', '500');
    await page.click(quote + ' button');
    assert.match(await page.textContent('#leader'), /Your quote.*500/);
    await page.locator(quote).getByText('Remove quote').click();
    assert.match(await page.textContent('#leader'), /Proposed premium.*588.96/);
    await page.fill('#coveredAges', '40,18,12,8,4');
    assert.match(await page.textContent('#leader'), /Proposed premium.*1,774.11/);
    await page.fill('#coveredAges', '40');
    await page.uncheck('#dcProposed');
    assert.ok(await page.isHidden('#leader'));
    await page.fill(quote + ' input', '650.25');
    await page.click(quote + ' button');
    assert.match(await page.textContent('#leader'), /7,803[\s\S]*Your quote.*650\.25/);
    await page.selectOption('#dcSilver', '05');
    assert.match(await page.textContent('#leader'), /7,803/);
    await audit();
    await mode('estimate');
    await page.selectOption('#billPlan', '94506DC0390004');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    await page.fill('#visits', '1');
    assert.match(await patientShare(), /10[.]00/);
    await mode('results');
    await page.fill('#coveredAges', '41');
    assert.equal(await page.inputValue(quote + ' input'), '');
    assert.ok(await page.isHidden('#leader'));
    const oldIdaho = await browser.newPage();
    await oldIdaho.goto(origin + '/us/#ID/16001/2027/ID27-8ef1b8df71b0');
    await oldIdaho.waitForSelector('#sharedStatus:not([hidden])', { timeout: 6000 });
    assert.match(await oldIdaho.textContent('#sharedStatus'), /Opened 1 of 1/);
    await oldIdaho.click('#sharePicks');
    assert.match(await oldIdaho.inputValue('#picksUrl'), /26002ID0010012$/);
    await oldIdaho.close();
    await page.selectOption('#state', 'ID');
    await chooseCounty('16001');
    await page.waitForFunction(() => document.title.includes('Ada County, ID'));
    assert.match(await page.textContent('#year'), /age 40/);
    await mode('estimate');
    await page.selectOption('#billPlan', '38128ID0100002');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#rates a[href*="mrf.mmsanalytics.com"]');
    assert.match(await page.textContent('#rates'), /Mountain Health CO-OP · LINK.*This plan ID/);
    await page.click('#groupPrices summary');
    await page.waitForSelector('#groupPrices .groupPriceResults button');
    await page.selectOption('#billPlan', '26002ID0010012');
    await page.selectOption('#service', 'Tier 4 drugs');
    assert.match(await page.textContent('#rule'), /\$45 after deductible/);
    await page.selectOption('#billPlan', '92170ID0170001');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    await page.fill('#visits', '1');
    assert.match(await patientShare(), /25\.00/);
    await audit();
    await mode('results');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .click();
    await page.waitForSelector('#rxTierRxCore');
    const selectRx = page.locator('#drugPlans article').filter({ hasText: '26002ID0010068' });
    assert.match(await selectRx.textContent(), /Possible first fill/);
    await page.fill('#rxPrice', '100');
    assert.match(await selectRx.textContent(), /12 fills total · \$180.00 to \$420.00/);
    await page.selectOption('#rxTierRxCore', '2');
    assert.match(await selectRx.textContent(), /First fill · \$15[.]00/);
    await page.selectOption('#rxTierRxCore', '3');
    assert.match(await selectRx.textContent(), /First fill · \$35[.]00/);
    await page.fill('#drug', 'allopurinol 100mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /allopurinol 100 MG Oral Tablet/i })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const idahoRx = page.locator('#drugPlans article').filter({ hasText: '61589ID2360168' });
    assert.match(await idahoRx.textContent(), /Preferred generic.*First fill · \$10[.]00/);
    assert.ok(await idahoRx.locator('a[href$="2027-Blue-Cross-of-Idaho-QHP-Formulary.pdf#page=92"]').count());
    const coopGold = page.locator('#drugPlans article').filter({ hasText: '38128ID0100002' });
    assert.match(await coopGold.textContent(), /PREFERRED-GENERIC.*First fill · .5.00/);
    const idahoGold = page.locator('#drugPlans article').filter({ hasText: 'Hometown Southwest Gold 2000' });
    assert.match(await idahoGold.textContent(), /Preferred generic/);
    assert.doesNotMatch(await idahoGold.textContent(), /First fill/);
    await page.fill('#drug', 'lisinopril 10mg');
    assert.equal(
      await page.locator('#drugChoices button').first().textContent(),
      'lisinopril 10 MG Oral Tablet',
    );
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /^lisinopril 10 MG Oral Tablet$/i })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    assert.match(await coopGold.textContent(), /Value preventive · .0.*First fill · .0.00/);
    assert.ok(await coopGold.locator('a[href$="B935F2A#page=45"]').count());
    await audit();
    await mode('results');
    await page.selectOption('#state', 'NY');
    await chooseCounty('36055');
    await page.click('#currentPremiums > summary');
    await page.check('#referenceAid');
    await page.fill('#taxIncome', '35000');
    assert.match(await page.textContent('#referenceResults'), /Estimated federal credit up to/);
    await page.fill('#taxIncome', '30000');
    assert.match(await page.textContent('#referenceResults'), /Essential Plan/);
    await page.fill('#referenceAges', '40,41');
    assert.match(await page.textContent('#referenceResults'), /Enter one age/);
    await page.click('#currentPremiums > summary');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'allopurinol 100mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /allopurinol 100 MG Oral Tablet/i })
      .first()
      .click();
    const excDrug = page.locator('#drugPlans article').filter({ hasText: '78124NY0880007' });
    assert.match(await excDrug.textContent(), /Tier 1.*retail cost sharing · .10/);
    assert.ok(await excDrug.locator('a[href*="2981_v27.pdf#page=82"]').count());
    await mode('results');
    await chooseCounty('36061');
    await page.waitForSelector('#tier');
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    assert.ok(await page.isHidden('#household'));
    await mode('estimate');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    const nyDrug = page.locator('#drugPlans article').filter({ hasText: '54235NY0010001' });
    assert.match(
      await nyDrug.textContent(),
      /Tier 1.*Maximum of 3 tablets per day.*retail cost sharing · \$10/,
    );
    const leafDrug = page.locator('#drugPlans article').filter({ hasText: '91237NY0020003' });
    assert.match(await leafDrug.textContent(), /Tier 1.*retail cost sharing · \$10 after deductible/);
    assert.match(
      await leafDrug.locator('a[href*="assets.healthfirst.org"][href*="#page="]').getAttribute('href'),
      /#page=84$/,
    );
    await page.fill('#drug', 'febuxostat 40 mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /febuxostat 40 MG Oral Tablet/i })
      .first()
      .click();
    assert.match(await leafDrug.textContent(), /Step therapy.*Preapproval if step not met/);
    assert.doesNotMatch(await leafDrug.textContent(), /Preapproval required/);
    await mode('estimate');
    await page.selectOption('#billPlan', '11177NY0010001');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    await page.fill('#visits', '1');
    await page.selectOption('#priorVisits', '0');
    assert.match(await patientShare(), /50.00/);
    await page.selectOption('#priorVisits', '3');
    assert.match(await patientShare(), /120.00/);
    await mode('results');
    await audit();
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    assert.equal(await page.inputValue('#county'), '36061');
    await page.selectOption('#state', 'VT');
    await chooseCounty('50007');
    await page.waitForSelector('#tier');
    const individual = await page.textContent('#leader');
    await page.selectOption('#tier', '7');
    assert.notEqual(await page.textContent('#leader'), individual);
    assert.match(await page.textContent('#year'), /2027 marketplace/);
    assert.equal(await page.textContent('#count'), '26 plans');
    await page.selectOption('#tier', '0');
    await page.evaluate(() => (document.querySelector('#household').open = true));
    assert.ok(await page.isHidden('#ages'));
    await page.check('#aid');
    await page.fill('#size', '1');
    await page.fill('#income', '28000');
    assert.match(await page.textContent('#savings'), /35.00.*Vermont Premium Assistance/);
    await mode('estimate');
    await page.selectOption('#billPlan', 'VT27-22');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '120');
    await page.selectOption('#priorVisits', '3');
    await page.fill('#visits', '1');
    assert.match(await patientShare(), /10.00/);
    await page.click('#billHelp');
    assert.match(await page.getAttribute('#guideBenefits a[href*="Silver87"]', 'href'), /Silver87/);
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /pantoprazole Delayed Release/i })
      .first()
      .click();
    const vtRx = page.locator('#drugPlans article').filter({ hasText: 'VT27-22' });
    assert.match(await vtRx.textContent(), /Tier 1.*Quantity limit.*60 tabs.*[$]10/);
    assert.equal(
      await vtRx
        .locator('a[href$="vermont-small-group-individual-family-plan-formulary.pdf#page=246"]')
        .count(),
      1,
    );
    await page.fill('#drug', 'ozempic');
    await page.locator('#drugChoices button').filter({ hasText: 'OZEMPIC INJ 2MG/3ML' }).first().click();
    assert.match(await vtRx.textContent(), /Preapproval required.*Diabetic copay/);
    await mode('results');
    await page.uncheck('#aid');
    await page.selectOption('#scenario', '0');
    await audit();
    await page.click('#year button');
    await page.waitForFunction(() => document.title.includes('2026'));
    assert.equal(await page.inputValue('#county'), '50007');
    await page.selectOption('#scenario', '-1');
    for (const [state, county, id, other] of [
      ['PA', '42003', '33709PA0870007', '16481PA0050101'],
      ['WV', '54039', '31274WV0560001', '30882WV0010001'],
      ['DE', '10003', '76168DE0690001', '72760DE0010002'],
    ]) {
      await page.selectOption('#state', state);
      await chooseCounty(county);
      await page.waitForSelector('#cards article');
      await mode('estimate');
      await page.selectOption('#service', 'Primary care');
      await page.selectOption('#billPlan', id);
      await page.waitForSelector('#rates a[href*="mrfdata.hmhs.com"]');
      assert.match(await page.textContent('#rates'), /Derived estimate.*This product.*accounting/);
      await page.click('#groupPrices summary');
      await page.waitForSelector('#groupPrices .groupPriceResults button');
      await page.selectOption('#billPlan', other);
      await page.waitForFunction(() =>
        document.querySelector('#rates').textContent.includes('Different product'),
      );
      assert.equal(await page.locator('#groupPrices').count(), 0);
      await mode('results');
    }
    await page.selectOption('#state', 'WY');
    await chooseCounty('56021');
    await page.waitForSelector('#cards article');
    await mode('estimate');
    await page.selectOption('#service', 'Primary care');
    await page.selectOption('#billPlan', '11269WY0070004');
    await page.waitForSelector('#rates a[href*="mrfdata.hmhs.com"]');
    assert.match(await page.textContent('#rates'), /BlueSelect.*This product/);
    await page.click('#groupPrices summary');
    await page.waitForSelector('#groupPrices .groupPriceResults button');
    await page.selectOption('#billPlan', '11269WY0250001');
    await page.waitForFunction(() =>
      document.querySelector('#rates').textContent.includes('Different product'),
    );
    assert.equal(await page.locator('#groupPrices').count(), 0);
    await mode('results');
    await page.selectOption('#state', 'UT');
    await chooseCounty('49035');
    await page.waitForSelector('#cards article');
    await mode('estimate');
    await page.selectOption('#service', 'Primary care');
    for (const [id, network] of [
      ['22013UT2630017', 'UTCN'],
      ['34541UT0280005', 'UTVN'],
    ]) {
      await page.selectOption('#billPlan', id);
      await page.waitForSelector('#groupPrices summary');
      assert.match(await page.textContent('#rates'), /This plan ID/);
      const path = '/prices/networks/groups/' + network + '/49035.json';
      assert.ok(!urls.some((url) => url.endsWith(path)));
      await page.click('#groupPrices summary');
      await page.waitForSelector('#groupPrices .groupPriceResults button');
      assert.ok(urls.some((url) => url.endsWith(path)));
      await page.click('#showPriceMap');
      await page.waitForSelector('#priceMap circle');
    }
    await mode('results');
    await page.selectOption('#state', 'HI');
    await chooseCounty('15003');
    await page.waitForSelector('#cards article');
    await mode('estimate');
    await page.selectOption('#billPlan', '60612HI0110006');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#groupPrices summary');
    assert.match(await page.textContent('#rates'), /Kaiser Permanente/);
    await page.click('#groupPrices summary');
    await page.waitForSelector('#groupPrices .groupPriceResults button');
    await page.selectOption('#groupPrices select', '99213');
    await page.check('#groupContactOnly');
    await page.fill('#groupPrices input[type=search]', '660 Kailua Rd');
    const office = page.locator('#groupPrices .groupOffice').filter({ hasText: 'CASTLE PHYSICIAN NETWORK' });
    assert.match(await office.textContent(), /Registry address · 660 KAILUA RD/);
    assert.equal(await office.locator('a').getAttribute('href'), 'tel:+18082632273');
    assert.ok(!urls.some((u) => u.toLowerCase().includes('kailua')));
    await audit();
    await page.uncheck('#groupContactOnly');
    await page.fill('#groupPrices input[type=search]', '');
    assert.ok(!urls.some((url) => url.includes('/prices/maps/15003.json')));
    await page.click('#showPriceMap');
    await page.waitForSelector('#priceMap circle');
    await checkMapSize('#priceMap');
    await page.waitForSelector('#priceMap .roads');
    assert.ok(urls.some(url => url.endsWith('/basemaps/15003.json')));
    assert.ok(urls.some((url) => url.endsWith('/prices/maps/15003.json')));
    const originalDots = await page.locator('#priceMap circle').count();
    await page.fill('#groupOrigin', '96814');
    await page.waitForSelector('#groupMiles:enabled');
    await page.selectOption('#groupMiles', '5');
    assert.ok((await page.locator('#priceMap circle').count()) < originalDots);
    assert.match(await page.textContent('#groupPrices'), /Same ZIP area/);
    assert.ok(!urls.some((url) => url.includes('96814') || url.includes('90024')));
    await page.fill('#groupOrigin', '');
    assert.equal(await page.locator('#priceMap circle').count(), originalDots);
    const zipArea = await page.locator('#priceArea option').nth(1).getAttribute('value');
    await page.selectOption('#priceArea', zipArea);
    await page.waitForSelector('#priceMap circle.picked');
    assert.ok((await page.textContent('#priceGeography .priceSummary')).includes('Lowest in ' + zipArea));
    assert.ok(
      (await page.locator('#groupPrices .groupPriceResults button').allTextContents()).every((s) => s.includes(zipArea)),
    );
    await audit();
    await page.locator('#priceMap circle.picked').dispatchEvent('click');
    assert.equal(await page.inputValue('#priceArea'), '');
    const firstPrice = page.locator('#groupPrices .groupPriceResults button').first();
    assert.match(await firstPrice.textContent(), /owe \$10.00 total/);
    await page.fill('#visits', '3');
    assert.match(await firstPrice.textContent(), /owe \$30.00 total/);
    assert.match(await page.textContent('#priceArea'), /owe \$30.00 total/);
    await page.fill('#paid', '50000');
    assert.match(await firstPrice.textContent(), /owe \$0.00 total/);
    await page.fill('#paid', '0');
    await page.fill('#rates input', 'nonexistent area');
    assert.equal(await page.isVisible('#priceMap'), false);
    await page.fill('#rates input', 'Honolulu');
    await page.waitForSelector('#priceMap circle');
    await page.waitForSelector('#groupPrices .groupPriceResults button');
    await audit();
    await firstPrice.click();
    assert.match(await patientShare(), /\$30.00/);
    assert.match(await page.textContent('#rateUsed'), /Kaiser Permanente/);
    assert.ok(!urls.some((url) => url.toLowerCase().includes('honolulu')));
    await page.selectOption('#state', 'CA');
    await chooseCounty('06107');
    await page.fill('#zip', '93261');
    await page.waitForSelector('#cards article');
    await mode('estimate');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '20 MG Delayed Release Oral Tablet' })
      .click();
    assert.match(await page.textContent('#drugPlans'), /QLC .*4 tabs\/day/);
    assert.match(await page.textContent('#drugPlans'), /Preapproval and step therapy unknown/);
    assert.match(await page.textContent('#drugPlans'), /First-fill estimate available/);
    assert.equal(await page.locator('#drugPlans details a').filter({ hasText: 'PDF' }).count(), 2);
    await audit();
    await page.fill('#drug', 'fentanyl 100');
    await page.locator('#drugChoices button').filter({ hasText: 'td patch 72hr 100' }).click();
    assert.match(await page.textContent('#drugPlans'), /Preapproval required/);
    await mode('estimate');
    assert.equal(await page.locator('#billPlan option[value="70285CA8040010"]').count(), 0);
    await page.fill('#zip', '93618');
    const tulare = require('../site/us/prices/networks/06107.json');
    for (const [id, network] of [
      ['70285CA1270001', 'PPO'],
      ['70285CA8040010', 'HMO'],
    ]) {
      const median = tulare.find(row => row.schedule === 'BSCA' + network).related['99213'][0];
      await page.selectOption('#billPlan', id);
      await page.fill('#findPrice', '99213');
      const choice = page.locator('#priceChoices button').filter({ hasText: 'Blue Shield of California · ' + network });
      await choice.first().click();
      assert.equal(Number(await page.inputValue('#allowed')), Number(median));
    }
    await page.fill('#findPrice', '');
    await page.fill('#zip', '93261');
    await page.selectOption('#billPlan', '40513CA0380001');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#rates a[href*="KFHP-SC"]');
    await page.click('#rates button:first-of-type');
    await page.fill('#zip', '93618');
    await page.waitForSelector('#rates a[href*="KFHP-NC"]');
    assert.equal(await page.inputValue('#allowed'), '');
    assert.deepEqual(errors, []);
    await page.selectOption('#state', 'AL');
    await chooseCounty('01073');
    await page.waitForFunction(() => document.title.includes('Jefferson County, AL · 2027'));
    await mode('estimate');
    await page.selectOption('#billPlan', '53932AL0100003');
    await page.selectOption('#service', 'Specialist');
    assert.ok(await page.isHidden('#videoAlternative'));
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '150');
    await page.fill('#visits', '1');
    await page.fill('#paid', '0');
    assert.match(await page.textContent('#videoAlternative'), /Ambetter Virtual/);
    assert.match(await patientShare(), /40.00/);
    await page.click('#addVisit');
    await page.waitForSelector('#basket > div');
    assert.equal(await page.isChecked('#video'), true);
    await openFilters();
    await page.selectOption('#company', 'Ambetter of Alabama');
    assert.match(await page.textContent('#cards'), /Video could save/);
    await audit();
    await page.uncheck('#video');
    assert.doesNotMatch(await page.textContent('#cards'), /Video could save/);
    await page.click('#reset');
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '69461AL0110004');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#directoryNote'), /Showing directory matches/);
    await page.selectOption('#kind', 'Clinician');
    await page.waitForFunction(() =>
      document.querySelector('#sites').textContent.includes('listing this clinician'),
    );
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page.click('#drugChoices button');
    await page.waitForFunction(() =>
      document.querySelector('#drugPlans').textContent.includes('UnitedHealthcare'),
    );
    await audit();
    await page.setViewportSize({ width: 360, height: 800 });
    await page.selectOption('#state', 'NC');
    await chooseCounty('37119');
    // Compare six fills in isolation against the quoted tier range.
    await mode('results');
    if (await page.isHidden('#quickCare')) await page.click('#care-h button');
    await page.click('#quickCare [data-clear]');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    const ncBronze = page.locator('#drugPlans article').filter({ hasText: '11512NC0060059' });
    assert.match(await ncBronze.textContent(), /Listed · tier unspecified.*All five tiers/);
    assert.match(await ncBronze.textContent(), /Essential Q \(D\)/);
    await page.fill('#rxPrice', '31.25');
    assert.match(await ncBronze.textContent(), /First fill · \$31.25/);
    const preferredNC = page.locator('#drugPlans article').filter({ hasText: '11512NC0060002' });
    const standardNC = page.locator('#drugPlans article').filter({ hasText: '11512NC0060050' });
    assert.match(await preferredNC.textContent(), /Possible first fill · \$15.00 to \$31.25/);
    assert.match(await preferredNC.textContent(), /12 fills total · \$180.00 to \$375.00/);
    await page.fill('#rxPrice', '1000');
    assert.match(await ncBronze.textContent(), /12 fills total · \$8,700.00/);
    await page.fill('#rxPrice', '31.25');
    await page.fill('#rxFills', '1');
    assert.doesNotMatch(await preferredNC.textContent(), /fills total/);
    await page.fill('#rxFills', '2.5');
    assert.doesNotMatch(await preferredNC.textContent(), /first fill|fills total/);
    await page.fill('#rxFills', '6');
    await page.selectOption('#rxTierQ', '1');
    assert.match(await preferredNC.textContent(), /6 fills total · \$90.00/);
    assert.match(await preferredNC.textContent(), /First fill · \$15.00 · Tier 1/);
    assert.match(await standardNC.textContent(), /Possible first fill/);
    await page.selectOption('#rxTierQS', '2');
    assert.match(await standardNC.textContent(), /First fill · \$30.00 · Tier 2/);
    await page.selectOption('#rxTierQ', '');
    assert.match(await preferredNC.textContent(), /Possible first fill/);
    await page.click('.fillEditor button');
    while (await page.isVisible('#more')) await page.click('#more');
    assert.match(await page.textContent('#cards'), /Annual range before rewards/);
    assert.match(await page.textContent('#cards'), /Your care · \$90[.]00 to \$187[.]50/);
    assert.match(await page.textContent('#notice'), /excluded from the ranking/);
    await audit();
    await page.click('#medList button');
    await audit();
    await mode('directory');
    await page.selectOption('#kind', 'Facility');
    await page.waitForSelector('#facilityType option[value="Hospital"]', { state: 'attached' });
    await page.selectOption('#facilityType', 'Hospital');
    await page.fill('#find', 'ATRIUM HEALTH');
    await page.waitForSelector('#sites article button');
    assert.match(await page.textContent('#directoryNote'), /Blue Cross and Blue Shield of NC/);
    await page.selectOption('#directoryPlan', 'any');
    await page.waitForSelector('#sites article button');
    await audit();
    await page.click('#sites button');
    await page.waitForSelector('#store button');
    assert.match(await page.textContent('#store'), /Hospital · ATRIUM HEALTH/);
    if (await page.isHidden('#saveLocal')) await page.click('#saved summary');
    await page.click('#saveLocal');
    await page.click('#store button');
    await page.click('#openLocal');
    await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
    assert.match(await page.textContent('#store'), /Hospital · ATRIUM HEALTH/);
    assert.doesNotMatch(await page.textContent('#saveStatus'), /could not be matched/);
    await page.click('#eraseLocal');
    await page.click('#store button');
    await page.selectOption('#state', 'LA');
    await chooseCounty('22001');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    for (const [id, charge] of [
      ['19636LA0220005', '$15 after deductible'],
      ['19636LA0220012', '40% after deductible'],
      ['19636LA0220017', '$25'],
    ]) {
      const row = page.locator('#drugPlans article').filter({ hasText: id });
      assert.ok((await row.textContent()).includes('One-month retail cost sharing · ' + charge));
      assert.equal(await row.getByText('Louisiana Blue drug tiers ↗').count(), 1);
    }
    await audit();
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '19636LA0220005');
    await page.waitForSelector('#sites button');
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    await page.selectOption('#kind', 'Facility');
    await page.waitForSelector('#facilityType option[value="Dialysis"]', { state: 'attached' });
    await page.selectOption('#facilityType', 'Dialysis');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#directoryNote'), /HMO Louisiana/);
    assert.match(await page.textContent('#sites'), /Dialysis Clinic INC/);
    assert.equal(await page.inputValue('#directoryPlan'), '19636LA0220005');
    await audit();
    await page.selectOption('#state', 'WY');
    await chooseCounty('56001');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'actimmune');
    await page.locator('#drugChoices button').filter({ hasText: 'ACTIMMUNE INJ' }).first().click();
    const wy = page.locator('#drugPlans article').filter({ hasText: '11269WY0070014' });
    assert.match(
      await wy.textContent(),
      /Preapproval required.*Tier 4 benefit summary.*40% after deductible/,
    );
    await page.click('#drugPlans > button');
    await page.waitForSelector('#cards article');
    assert.match(await page.textContent('#cards'), /Preapproval required/);
    await openFilters();
    await page.selectOption('#drugFilter', 'clear');
    assert.ok(!(await page.textContent('#cards')).includes('BlueSelect Silver Classic'));
    await page.selectOption('#state', 'FL');
    await chooseCounty('12069');
    await page.waitForSelector('#cards article');
    assert.ok(!urls.some((url) => url.includes('/rx/retail/FL2027.json')));
    await chooseCounty('12127');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '20 MG Delayed Release Oral Tablet' })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const fhcpDrug = page.locator('#drugPlans article').filter({ hasText: '56503FL3480008' });
    assert.ok(await fhcpDrug.locator('a.pharmacyFinder').count());
    assert.match(await fhcpDrug.textContent(), /Tier 3.*preferred pharmacy prices.*First fill · .30.00/);
    assert.ok(await fhcpDrug.locator('a[href$="2027_QHP_NS.pdf#page=81"]').count());
    assert.equal(await fhcpDrug.locator('a[href*="2027_QHP_Formulary.pdf"]').count(), 0);
    await page.selectOption('#state', 'OH');
    await chooseCounty('39099');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '20 MG Delayed Release Oral Tablet' })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const ohioDrug = page.locator('#drugPlans article').filter({ hasText: '80627OH0250005' });
    assert.match(await ohioDrug.textContent(), /Tier 1B.*30-day retail prices.*First fill · .20.00/);
    assert.ok(await ohioDrug.locator('a[href$="2027Drugs#page=111"]').count());
    await page.selectOption('#state', 'NH');
    await chooseCounty('33001');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'diflunisal 500mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /500 MG Oral Tablet/i })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const nhFive = page.locator('#drugPlans article').filter({ hasText: '59025NH0370113' });
    const nhFour = page.locator('#drugPlans article').filter({ hasText: '59025NH0370119' });
    assert.match(await nhFive.textContent(), /Tier 2.*Core NH 5-tier.*First fill · .45.00/);
    assert.match(await nhFour.textContent(), /Tier 1.*Core NH 4-tier.*First fill · .15.00/);
    assert.ok(await nhFive.locator('a[href$="HPHC-NH-5T-Comprehensive.pdf#page=4"]').count());
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '20 MG Delayed Release Oral Tablet' })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const clarity = page.locator('#drugPlans article').filter({ hasText: '13219NH0010001' });
    assert.match(await clarity.textContent(), /Tier 2.*Quantity limit.*1 per 1 day.*First fill · .30.00/);
    assert.ok(await clarity.locator('a[href$="2027.pdf?hsLang=en#page=94"]').count());
    await page.selectOption('#state', 'WI');
    await chooseCounty('55137');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '20 MG Delayed Release Oral Tablet' })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const tierPlan = page.locator('#drugPlans article').filter({ hasText: '79475WI0550102' });
    assert.match(
      await tierPlan.textContent(),
      /TIER-TWO.*One-month retail cost sharing.*60.00.*First fill · \$60.00/,
    );
    assert.match(
      await tierPlan.locator('a').filter({ hasText: 'Plan benefit summary' }).getAttribute('href'),
      /DG166712159132.pdf$/,
    );
    await audit();
    await page.selectOption('#state', 'IL');
    await chooseCounty('17031');
    await page.waitForSelector('#historicalGate:not([hidden])');
    assert.ok(await page.isHidden('#workspace'));
    assert.ok(await page.isDisabled('#saveLocal'));
    assert.match(await page.title(), /2027 estimates/);
    await page.waitForSelector('#ilVariant');
    await page.click('#currentPremiums > summary');
    await page.waitForSelector('#referenceResults strong');
    await page.fill('#referenceAges', '21');
    assert.deepEqual(await page.locator('#referenceResults strong').allTextContents(), [
      '$322.60',
      '$440.08',
      '$444.70',
      '$388.04',
    ]);
    assert.match(await page.textContent('#referenceResults'), /United.*HCSC/);
    const ilCards = page.locator('.designGrid .panel:visible');
    assert.equal(await ilCards.count(), 20);
    assert.ok(!urls.some((u) => u.includes('IL2027-ambetter-retail')));
    await page.selectOption('#ilVariant', 'Silver 87');
    await page.selectOption('#designCare .fields select:first-of-type', 'Preferred generic drugs');
    await page.fill('#designCare .fields input:not([required])', '100');
    const champion = ilCards.filter({ hasText: 'Blue Choice Preferred Silver PPO - Champion' });
    await champion.locator('input').fill('100');
    assert.match(await champion.textContent(), /With premiums · [$]1,210.00/);
    await page.selectOption('#ilPharmacy', 'preferred');
    assert.match(await champion.textContent(), /With premiums · [$]1,200.00/);
    assert.ok(!urls.some((u) => u.includes('IL2027-retail')));
    await page.locator('#standardDesigns details summary').first().click();
    await page.fill('#ilDrug', 'ozempic');
    await page
      .getByRole('button', { name: /OZEMPIC/ })
      .first()
      .click();
    assert.match(await page.textContent('#standardDesigns details'), /Preapproval required/);
    await page.fill('#ilDrug', 'pantoprazole 20mg');
    await page.getByRole('button', { name: /pantoprazole Delayed Release Oral Tablet · All strengths/ }).click();
    assert.ok(Number(await page.inputValue('#ilFill')) > 0);
    await page.fill('#ilFill', '100');
    await page.click('#ilAddFill');
    assert.match(await champion.textContent(), /pantoprazole.*Quantity limit/s);
    await page.selectOption('#ilPharmacy', 'other');
    assert.match(await champion.textContent(), /With premiums · [$]1,220.00/);
    assert.ok(!urls.some((u) => /ozempic|pantoprazole/i.test(u)));
    const ambGold = ilCards.filter({ hasText: 'Ambetter Everyday Gold Open' });
    assert.match(await ambGold.textContent(), /27833IL0140019-01.*27833IL0140064-01/s);
    assert.match(await ambGold.textContent(), /Tier 1b.*Quantity limit/s);
    await ambGold.locator('input').fill('50');
    assert.match(await ambGold.textContent(), /Lowest quoted total/);
    await page.selectOption('#ilIssuer', 'ambetter');
    assert.equal(await ilCards.count(), 8);
    assert.match(await ilCards.filter({ hasText: 'Focused Silver Open' }).textContent(), /27833IL0140029-05/);
    await page.check('#ilDental');
    assert.equal(await ilCards.count(), 7);
    assert.match(await ambGold.textContent(), /27833IL0150005-01/);
    assert.equal(await ambGold.locator('input').inputValue(), '');
    await page.fill('#ilDrug', 'humira');
    assert.match(await page.innerText('#standardDesigns .nmChoices'), /Prefilled Syringe/);
    await page.selectOption('#ilIssuer', 'blue');
    assert.doesNotMatch(await page.innerText('#standardDesigns .nmChoices'), /Prefilled Syringe/);
    assert.equal(await ilCards.count(), 12);
    await page.check('#il-bav');
    assert.equal(await ilCards.count(), 20);
    await page.selectOption('#ilIssuer', 'both');
    assert.equal(await ilCards.count(), 27);
    await audit();
    await page.click('#toggleHistorical');
    assert.ok(await page.isVisible('#workspace'));
    assert.ok(!(await page.isDisabled('#saveLocal')));
    await mode('directory');
    await page.waitForSelector('#ambNetwork');
    await page.selectOption('#kind', 'Group');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#directoryNote'), /2026 practice group matches/);
    await page.selectOption('#kind', 'Facility');
    await page.fill('#find', 'surgery center');
    await page.waitForSelector('#sites article button');
    assert.match(await page.textContent('#directoryNote'), /2026 facility matches/);
    assert.match(await page.textContent('#sites'), /900 N MICHIGAN SURGICAL CTR LLC.*FLR 15/s);
    assert.ok(!urls.some((u) => u.toLowerCase().includes('surgery%20center')));
    assert.ok(!urls.some((u) => u.includes('ambetter-network/17031.json')));
    await page.click('#ambNetwork summary');
    await page.selectOption('#ambKind', 'Pharmacy');
    await page.fill('#ambSearch', 'Walgreens 00039');
    assert.match(await page.innerText('.ambLocations'), /WALGREENS #00039/);
    assert.ok(!urls.some((u) => u.includes('00039')));
    await page.fill('#ambSearch', '');
    await page.selectOption('#ambKind', 'Clinician');
    await page.check('#ambAccepting');
    assert.match(await page.innerText('.ambLocations'), /Listed as accepting new patients/);
    await page.click('#ambNetwork button');
    assert.equal(await page.locator('.ambLocations li').count(), 20);
    await audit();
    await mode('results');
    await chooseCounty('17111');
    await page.waitForSelector('#ilVariant');
    await page.click('#currentPremiums > summary');
    await page.waitForSelector('#referenceResults strong');
    await page.fill('#referenceAges', '21');
    assert.match(await page.textContent('#referenceNotes'), /conflicting lowest price/);
    assert.equal(await ilCards.count(), 7);
    assert.equal(
      await page
        .locator('.designGrid')
        .getByText(/MyBlue Plus/)
        .count(),
      0,
    );
    assert.deepEqual(await page.locator('#referenceResults strong').allTextContents(), [
      '$330.79',
      '$544.39',
      '$464.60',
    ]);
    await audit();
    const outage = '**/standards/IL2027-ambetter-retail.json';
    await page.route(outage, (route) => route.fulfill({ status: 503 }));
    await chooseCounty('17001');
    await page.waitForSelector('#ilIssuer');
    await page.locator('#standardDesigns details summary').first().click();
    await page.fill('#ilDrug', 'pantoprazole 20mg');
    await page.getByRole('button', { name: /pantoprazole Delayed Release Oral Tablet · All strengths/ }).click();
    assert.match(await page.innerText('#standardDesigns details'), /Ambetter drug listings could not load/);
    assert.match(await page.innerText('#standardDesigns details'), /Quantity limit/);
    await page.unroute(outage);
    await page.selectOption('#state', 'VA');
    await chooseCounty('51059');
    await page.waitForSelector('#carrierZip');
    const virginiaPrices = await page.textContent('#referenceResults');
    assert.equal(await page.locator('#carrierGuide li').count(), 7);
    assert.equal(await page.locator('#carrierGuide strong').count(), 3);
    assert.ok(!urls.some((url) => url.includes('standards/VA2027')));
    await page.click('#vaDesigns summary');
    await page.waitForSelector('#vaDesigns #designCare');
    const careFirstCards = page.locator('#vaDesigns .panel:visible');
    assert.equal(await careFirstCards.count(), 0);
    await page.fill('#carrierZip', '22003');
    assert.equal(await careFirstCards.count(), 11);
    await page.fill('#vaDesigns .designHousehold input', '40');
    await page.selectOption('#designCare .fields select:first-of-type', 'Primary care');
    await page.fill('#designCare .fields input:not([required])', '150');
    const referral = careFirstCards.filter({ hasText: 'Referral Bronze 8250' });
    assert.match(await referral.innerText(), /Estimated care for the year · \$55.00/);
    await page.check('#vaVirtual');
    assert.match(await referral.innerText(), /Estimated care for the year · \$0.00/);
    await page.uncheck('#vaVirtual');
    await careFirstCards.filter({ hasText: 'PPO Standard Gold 2000' }).locator('input').fill('10');
    await careFirstCards.filter({ hasText: 'HMO Standard Bronze 7500' }).locator('input').fill('200');
    assert.ok((await page.innerText('#vaDesigns')).includes('Lowest yearly total among 2'));
    await page.fill('#carrierZip', '20598');
    assert.equal(await careFirstCards.count(), 7);
    assert.ok(!(await page.innerText('#vaDesigns')).includes('Lowest yearly total'));
    assert.ok((await page.innerText('#vaDesigns')).includes('$466.78/mo premium'));
    assert.ok(!(await page.innerText('#vaDesigns')).includes('BluePreferred PPO'));
    assert.equal(await page.locator('#carrierGuide strong:text("ZIP listed")').count(), 1);
    assert.equal(await page.textContent('#referenceResults'), virginiaPrices);
    assert.ok(!urls.some((url) => url.includes('20598')));
    await audit();
    await chooseCounty('51600');
    await page.waitForSelector('#carrierGuide li');
    assert.equal(await page.locator('#carrierZip').count(), 0);
    await page.selectOption('#state', 'KY');
    await chooseCounty('21001');
    await page.waitForSelector('#carrierGuide li');
    assert.match(await page.textContent('#carrierGuide'), /Pathway HMO.*Ambetter/);
    assert.equal(await page.locator('#carrierGuide a[href^="tel:"]').count(), 2);
    assert.ok(!urls.some((url) => url.includes('standards/KY2027')));
    await page.click('#kyDesigns > summary');
    await page.waitForSelector('#kyVariant');
    const kyCards = page.locator('#kyDesigns .designGrid .panel:visible');
    assert.equal(await kyCards.count(), 11);
    assert.ok(!urls.some((url) => url.includes('KY2027-retail')));
    await page.click('#kyDesigns details > summary');
    await page.fill('#kyDrug', 'humira');
    await page.locator('#kyDesigns .nmChoices button').first().click();
    assert.match(await page.innerText('#kyDesigns'), /Preapproval required/);
    await page.fill('#kyDrug', 'pantoprazole 20mg');
    await page.locator('#kyDesigns .nmChoices button').first().click();
    await page.fill('#kyFill', '100');
    assert.match(await page.innerText('#kyDesigns'), /Quantity limit/);
    await page.click('#kyAddFill');
    const everyday = kyCards.filter({ hasText: 'Everyday Bronze' });
    assert.ok((await everyday.innerText()).includes('Estimated care for the year · $30.00'));
    await page.selectOption('#kyVariant', 'Silver 87');
    await page.check('#kyDental');
    assert.equal(await kyCards.count(), 11);
    assert.ok(
      (await kyCards.filter({ hasText: 'Complete Silver' }).innerText()).includes('72001KY0030005-05'),
    );
    assert.ok((await everyday.innerText()).includes('Estimated care for the year · $30.00'));
    await audit();
    await everyday.locator('input').fill('155');
    await page.getByRole('button', { name: /Find 2027 Ambetter/ }).click();
    await page.selectOption('#ambKind', 'Pharmacy');
    assert.ok(await page.isHidden('#toolBar'), 'historical toolBar should stay hidden in standalone 2027 Ambetter directory');
    assert.ok(await page.isHidden('#extraModes'), 'historical extraModes should stay hidden in standalone 2027 Ambetter directory');
    await page.fill('#ambSearch', 'CVS 10049');
    assert.match(await page.innerText('.ambLocations'), /803 JAMESTOWN ST/);
    assert.equal(await page.locator('.ambLocations a').getAttribute('href'), 'tel:+12703840539');
    assert.ok(!urls.some((u) => u.includes('10049') || u.includes('jamestown')));
    await audit();
    await page.click('.networkBack');
    assert.equal(await everyday.locator('input').inputValue(), '155');
    await chooseCounty('21017');
    await page.waitForSelector('#carrierGuide li');
    assert.equal(await page.locator('#kyDesigns').count(), 0);
    await page.click('#toggleHistorical');
    await mode('directory');
    await page.waitForSelector('#kind:enabled');
    assert.equal(await page.locator('#ambNetwork').count(), 0);
    await mode('results');
    await chooseCounty('21001');
    await page.waitForSelector('#currentPremiums:not([hidden])');
    await audit();
    await page.click('#toggleHistorical');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const kyPlan = page.locator('#drugPlans article').filter({ hasText: '72001KY0020003' });
    assert.match(
      await kyPlan.textContent(),
      /GENERIC.*Quantity limit.*One-month retail cost sharing.*First fill · \$30.00/,
    );
    await audit();
    await page.selectOption('#state', 'NM');
    await chooseCounty('35001');
    await page.waitForSelector('#standardDesigns:not([hidden])');
    await page.waitForSelector('#nmVariant');
    const nmDesigns = page.locator('.designGrid .panel:visible');
    assert.equal(await nmDesigns.count(), 16);
    const phpSelect = nmDesigns.filter({ hasText: 'Presbyterian Gold Select' });
    await page.getByLabel('Person 1 age', { exact: true }).fill('40');
    assert.match(await phpSelect.textContent(), /Before savings · [$]631.94/);
    await page.selectOption('#designCare .fields select:first-of-type', 'Preferred generic drugs');
    await page.fill('#designCare .fields input:not([required])', '100');
    assert.match(await nmDesigns.first().textContent(), /Gold 205.*Estimated care for the year · [$]10.00/s);
    await nmDesigns.first().locator('input').fill('300');
    assert.ok(!urls.some((u) => u.includes('NM2027-retail')));
    const lookup = page.locator('#standardDesigns details').filter({ hasText: 'Find a BCBS pharmacy' });
    await lookup.locator('summary').click();
    await page.fill('#nmDrug', 'pantoprazole 20 mg');
    await lookup.getByRole('button', { name: /pantoprazole Delayed Release Oral Tablet · All strengths/ }).click();
    const survey = require('../site/us/rx/products.json').products;
    const expectedFill = (code, qty) => (survey[code][1] * qty + 10).toFixed(2);
    assert.equal(await page.inputValue('#nmFill'), '11.20');
    await lookup.locator('.fillUnits').fill('60');
    assert.equal(await page.inputValue('#nmFill'), '12.41');
    await page.fill('#nmFill', '100');
    assert.equal(await lookup.locator('.fillUnits').inputValue(), '');
    assert.match(await lookup.textContent(), /Using your price/);
    assert.match(
      await lookup.textContent(),
      /Clear Cost tier · page 45.*Quantity limit.*First fill [$]10.00.*Tier 1 · Generic drugs.*First fill [$]20.00/s,
    );
    await page.click('#nmAddFill');
    const annualRx = page.locator('#designCare fieldset').nth(1);
    await annualRx.locator('.fields input[required]').fill('12');
    assert.match(await nmDesigns.first().textContent(), /Quantity limit.*Estimated care for the year · .130.00/s);
    assert.match(await phpSelect.textContent(), /Yearly total unavailable/);
    await annualRx.locator('summary').click();
    const phpTier = annualRx.getByLabel(/Presbyterian Gold Select/);
    await phpTier.selectOption('Non-preferred generic drugs');
    assert.match(await phpSelect.textContent(), /confirmed by you.*Estimated care for the year · .60.00/s);
    await audit();
    await page.fill('#nmStore', 'Walgreens 9608');
    await lookup.getByRole('button', { name: /WALGREENS #9608/ }).click();
    assert.equal(await page.inputValue('#nmPharmacy'), 'preferred');
    assert.match(await lookup.textContent(), /First fill [$]0.00/);
    await page.fill('#nmStore', 'Highland Pharmacy');
    await lookup.getByRole('button', { name: /HIGHLAND PHARMACY.*Verify conflicting tiers/ }).click();
    assert.match(await lookup.textContent(), /level above is unchanged/);
    assert.equal(await page.inputValue('#nmPharmacy'), 'preferred');
    assert.match(await nmDesigns.first().textContent(), /Estimated care for the year · .0.00/);
    assert.match(await phpSelect.textContent(), /Estimated care for the year · .60.00/);
    await page.fill('#nmDrug', 'acthar');
    await lookup.getByRole('button', { name: /ACTHAR INJ/ }).click();
    assert.match(await lookup.textContent(), /Preapproval required/);
    assert.equal(await page.inputValue('#nmFill'), '');
    assert.ok(!urls.some((u) => /acthar|9608/i.test(u)));
    assert.match(await nmDesigns.first().textContent(), /With premiums · [$]3,600.00/);
    await page.selectOption('#nmVariant', 'Turquoise 2');
    assert.equal(await nmDesigns.count(), 6);
    assert.match(await annualRx.textContent(), /pantoprazole/i);
    assert.equal(await annualRx.getByLabel(/Presbyterian Clear Cost Silver Select/).inputValue(), '');
    await annualRx.locator('button:text("Remove")').click();
    assert.equal(await nmDesigns.first().locator('input').inputValue(), '');
    await page.click('#designAddPerson');
    assert.doesNotMatch(await nmDesigns.last().textContent(), /Before savings/);
    await page.getByLabel('Person 2 age', { exact: true }).fill('12');
    assert.match(
      await nmDesigns.last().textContent(),
      /Family deductible [$]800.00.*Before savings · [$]1,457.98/s,
    );
    await audit();
    await page.click('#standardDesigns > summary');
    await page.click('#toggleHistorical');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    assert.match(await page.textContent('#drugStatus'), /2026 drug/);
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
      .first()
      .click();
    const nm = page.locator('#drugPlans article').filter({ hasText: '75605NM0390072' });
    assert.match(await nm.textContent(), /PREFERRED-GENERIC.*Quantity limit/);
    await page.fill('#rxPrice', '100');
    assert.match(await nm.textContent(), /non-preferred in-network pharmacy.*First fill · \$10.00/);
    assert.match(
      await nm.locator('a').filter({ hasText: 'Plan benefit summary' }).getAttribute('href'),
      /ghsh30cnninmp-nm-2026.pdf$/,
    );
    await mode('estimate');
    await page.selectOption('#billPlan', '75605NM0390072');
    await page.selectOption('#service', 'Primary care');
    await page.fill('#allowed', '100');
    assert.match(await patientShare(), /\$35.00/);
    await page.selectOption('#service', 'Other service · enter a rate');
    assert.ok(await page.isVisible('#manual'));
    await page.selectOption('#service', 'Specialist');
    assert.ok(!(await page.isVisible('#manual')));
    await audit();
    await page.selectOption('#state', 'MA');
    await chooseCounty('25003');
    await page.waitForSelector('#standardDesigns:not([hidden])');
    await page.waitForSelector('#connectorType');
    assert.match(await page.textContent('#standardDesigns'), /no longer serves Berkshire/);
    assert.doesNotMatch(
      await page.textContent('#standardDesigns'),
      /Community Care Connector|Tufts Health Direct Gold/,
    );
    const maIndividual = page.locator('#maIndividual');
    await maIndividual.locator(':scope > summary').click();
    const planChoices = maIndividual.locator('.panel select');
    await planChoices.first().selectOption('42690MA1250012-01');
    await planChoices.last().selectOption('42690MA1290077-01');
    await maIndividual.locator('fieldset input').first().fill('150');
    await maIndividual.locator('.panel input').first().fill('400');
    await maIndividual.locator('.panel input').last().fill('400');
    assert.match(await maIndividual.textContent(), /First plan could cost .5.00 less per year/);
    await maIndividual.locator('button:visible').first().click();
    assert.equal(await maIndividual.locator('fieldset').count(), 2);
    assert.doesNotMatch(await maIndividual.textContent(), /less per year/);
    await planChoices.last().selectOption('42690MA1250024-01');
    assert.equal(await maIndividual.locator('.panel input').last().inputValue(), '');
    await maIndividual.locator(':scope > summary').click();
    await page.selectOption('#connectorType', '2B');
    const activeDesign = page.locator('.designGrid .panel:visible');
    assert.match(await activeDesign.textContent(), /Estimated care for the year · [$]5.00/);
    await activeDesign.locator('input').fill('55');
    assert.match(await activeDesign.textContent(), /665.00/);
    await page.selectOption('#connectorType', '2A');
    assert.equal(await activeDesign.locator('input').inputValue(), '');
    await page.selectOption('#connectorType', '3C');
    await page.click('#designAddPerson');
    await page.click('#addDesignCare');
    assert.match(
      await activeDesign.textContent(),
      /Family medical limit.*3,000.*Family drug limit.*1,500.*Estimated care for the year · [$]25.00/s,
    );
    await audit();
    await page.selectOption('#state', 'MN');
    await chooseCounty('27053');
    await page.waitForSelector('#standardDesigns:not([hidden])');
    await page.waitForSelector('#standardDesigns ul');
    assert.ok(!urls.some((u) => u.includes('/premiums/MN')));
    await page.click('#currentPremiums > summary');
    await page.waitForSelector('#referenceResults strong');
    assert.match(await page.textContent('#referenceResults'), /482.92/);
    await page.fill('#referenceAges', '40,12');
    assert.match(await page.textContent('#referenceResults'), /838.97/);
    await page.check('#referenceAid');
    await page.fill('#taxIncome', '41000');
    assert.match(await page.textContent('#referenceResults'), /Estimated federal credit/);
    await page.click('#currentPremiums details summary');
    const quotes = page.locator('#quoteRows input');
    await quotes.first().fill('100');
    const current = page.locator('#quoteRows');
    assert.ok(await current.locator('.range-scale-key').isVisible());
    assert.match(await current.locator('.rl-least').innerText(), /1,200/);
    assert.match(await current.locator('.rl-est').innerText(), /Care unavailable/);
    assert.match(await current.locator('.rl-most').innerText(), /Limit unknown/);
    assert.equal(await current.locator('.dot-expected.range-dot,.dot-worst.range-dot').count(), 0);
    await quotes.first().fill('');
    assert.equal(await current.locator('.range-scale-key,.cost-range').count(), 0);
    for (const [index, value] of ['100', '500', '1500', '150', '0'].entries())
      await quotes.nth(index).fill(value);
    assert.equal(await current.locator('.range-scale-key').count(), 1);
    assert.equal(await current.locator('.range-dot').count(), 5);
    assert.match(await page.textContent('#quoteRows'), /1,700.00.*Lowest total.*100.00 more per year/s);
    await audit();
    assert.match(await page.textContent('#standardDesigns'), /Hennepin County.*482.92.*838.97/s);
    assert.equal(await page.locator('#standardDesigns li').count(), 4);
    assert.match(await page.textContent('#year'), /2026 historical/);
    await audit();
    await page.click('#toggleHistorical');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'allopurinol 100mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /allopurinol 100 MG Oral Tablet/i })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const mnDrug = page.locator('#drugPlans article').filter({ hasText: '31616MN0420005' });
    assert.match(await mnDrug.textContent(), /Preferred generic.*First fill · \$30[.]00/);
    assert.doesNotMatch(
      await page.locator('#drugPlans article').filter({ hasText: '31616MN0420011' }).textContent(),
      /First fill/,
    );
    await mode('results');
    await chooseCounty('27001');
    assert.equal(await quotes.count(), 0);
    await page.waitForSelector('#standardDesigns ul');
    assert.match(await page.textContent('#standardDesigns'), /Aitkin County.*573.02.*998.97/s);
    assert.equal(await page.locator('#standardDesigns li').count(), 2);
    await page.selectOption('#state', 'ME');
    await chooseCounty('23005');
    await page.waitForSelector('#standardDesigns:not([hidden])');
    await page.waitForSelector('.designGrid');
    assert.match(await page.textContent('#standardDesigns'), /Cumberland County.*597.98.*778.89/s);
    assert.equal(await page.locator('.designGrid > div:visible').count(), 7);
    await page.fill('#standardDesigns .fields input:not([required])', '150');
    await page.fill('#standardDesigns .fields input[required]', '3');
    await page.locator('.designGrid input').first().fill('250');
    assert.equal(await page.locator('.designGrid .range-scale-key:visible').count(), 2);
    assert.match(await page.locator('.designGrid .rl-est').first().innerText(), /3,090/);
    assert.ok(await page.locator('.designGrid .range-note').first().isVisible());
    assert.match(
      await page.locator('.designGrid > div').first().textContent(),
      /First visit could cost [$]0.*90.00.*3,090.00/,
    );
    await page.click('#addDesignCare');
    const secondService = page.locator('#designCare fieldset').nth(1);
    await secondService.locator('select').first().selectOption('Primary care');
    await secondService.locator('input').first().fill('125');
    assert.match(
      await page.locator('.designGrid > div').first().textContent(),
      /Estimated care for the year · .135.00.*3,135.00/,
    );
    await page.locator('.designGrid input').nth(1).fill('245');
    assert.match(await page.textContent('.designSummary'), /Bronze .7,500.*3,075.00/);
    await page.click('#designAddPerson');
    assert.equal(await page.locator('.designGrid input').first().inputValue(), '');
    await secondService.locator('.designPerson').selectOption('1');
    assert.ok(await page.isDisabled('#designRemovePerson'));
    assert.match(
      await page.locator('.designGrid > div').first().textContent(),
      /Family deductible .14,000.00.*Person 2 .*First visit could cost [$]0.*Estimated care for the year · .90.00/,
    );
    await page.locator('.designGrid input').first().fill('400');
    assert.match(await page.locator('.designGrid > div').first().textContent(), /4,890.00/);
    await page.selectOption('#meVariant', 'standard');
    assert.equal(await page.locator('.designGrid > div:visible').count(), 12);
    await page.selectOption('#meVariant', '87');
    const silverCards = page.locator('.designGrid > div:visible');
    assert.equal(await silverCards.count(), 5);
    assert.match(
      await silverCards.first().textContent(),
      /Harvard Pilgrim.*800 CSR 87.*Estimated care for the year · .50.00/,
    );
    assert.match(
      await silverCards.nth(1).textContent(),
      /Preferred providers only.*Estimated care for the year · .40.00/,
    );
    assert.equal(await silverCards.first().locator('input').inputValue(), '');
    assert.ok(!urls.some((u) => u.includes('ME2027-retail')));
    await page.click('#meRetail summary');
    await page.fill('#meDrug', 'thyroid 120mg');
    assert.match(await page.textContent('#meRetail'), /Multiple tiers/);
    assert.equal(
      await page.locator('#meRetail .panel').filter({ hasText: 'Multiple tiers' }).locator('button').count(),
      0,
    );
    await page.fill('#meDrug', 'celecoxib 100mg');
    await page.click('#meRetail button');
    const pricedRow = page.locator('#designCare fieldset').nth(2);
    const dose = pricedRow.getByLabel('Strength for this fill');
    const allowedPrice = pricedRow.getByLabel('Allowed price per service ($)');
    assert.equal(await dose.inputValue(), '');
    assert.equal(await allowedPrice.inputValue(), '12.17');
    await dose.selectOption({ label: '100 mg' });
    assert.equal(await allowedPrice.inputValue(), expectedFill('205322', 30));
    await dose.selectOption({ label: '200 mg' });
    assert.equal(await allowedPrice.inputValue(), expectedFill('205323', 30));
    await allowedPrice.fill('8');
    assert.equal(await pricedRow.locator('.fillUnits').inputValue(), '');
    assert.match(await silverCards.first().textContent(), /Estimated care for the year · .58.00/);
    await audit();
    await pricedRow.locator('button:text("Remove")').click();
    await page.fill('#meDrug', 'pantoprazole 40mg');
    assert.match(await page.textContent('#meRetail'), /Preapproval required/);
    await audit();
    await page.click('#meRetail button');
    const drugRow = page.locator('#designCare fieldset').nth(2);
    assert.equal(await drugRow.locator('select').first().inputValue(), 'Tier 3 drugs');
    await drugRow.locator('input').first().fill('125');
    assert.match(await silverCards.first().textContent(), /Estimated care for the year · .100.00/);
    await silverCards.first().locator('input').fill('125');
    await page.selectOption('#meVariant', '94');
    assert.equal(await silverCards.first().locator('input').inputValue(), '');
    assert.match(await drugRow.textContent(), /pantoprazole.*Preapproval required/);
    await secondService.locator('select').first().selectOption('Hospital CT, PET or MRI');
    await secondService.locator('input').first().fill('2000');
    await audit();
    await page.selectOption('#meVariant', '');
    assert.match(await page.textContent('.designSummary'), /Choose a service/);
    assert.equal(await drugRow.locator('select').first().inputValue(), '');
    assert.doesNotMatch(await drugRow.textContent(), /pantoprazole/);
    await drugRow.locator('button:text("Remove")').click();
    assert.equal(await page.locator('.designGrid input').first().inputValue(), '400');
    await secondService.locator('select').first().selectOption('Primary care');
    await secondService.locator('input').first().fill('125');
    await audit();
    await secondService.locator('button:text("Remove")').click();
    await page.click('#designRemovePerson');
    assert.equal(await page.locator('.designGrid input').first().inputValue(), '250');
    assert.match(await page.textContent('.designSummary'), /3,030.00/);
    await audit();
    await page.selectOption('#state', 'CT');
    await chooseCounty('09001');
    await page.waitForSelector('#standardDesigns:not([hidden])');
    await page.waitForSelector('.designGrid');
    assert.match(await page.textContent('#standardDesigns'), /843.71/);
    await page.fill('#standardDesigns .fields input:first-of-type:not([required])', '120');
    await page.fill('#standardDesigns .fields input[required]', '3');
    await page.locator('.designGrid input').first().fill('301.22');
    assert.match(await page.locator('.designGrid > div').first().textContent(), /3,704.64/);
    await page.click('#addDesignCare');
    assert.equal(await page.locator('.designGrid strong').first().textContent(), '');
    await secondService.locator('select').first().selectOption('Lab tests');
    await page.click('#designSamples');
    const sampleSelect = secondService.locator('select:visible').nth(1);
    await sampleSelect.selectOption({ index: 1 });
    assert.ok(Number(await secondService.locator('input').first().inputValue()) > 0);
    await secondService.locator('input').first().fill('100');
    assert.equal(await sampleSelect.inputValue(), '');
    assert.match(await page.locator('.designGrid > div').first().textContent(), /115.00.*3,729.64/);
    await secondService.locator('button:text("Move earlier")').click();
    assert.equal(await page.locator('#designCare select').first().inputValue(), 'Lab tests');
    await secondService.locator('select').first().selectOption('Tier 4 retail drugs');
    await secondService.locator('input').first().fill('5000');
    assert.match(
      await page.locator('.designGrid > div').first().textContent(),
      /Drug deductible .50.00.*Estimated care for the year · .175.00/,
    );
    await secondService.locator('select').first().selectOption('MRI or CT scan');
    await secondService.locator('input').first().fill('1200');
    await secondService.locator('input').nth(1).fill('7');
    assert.match(
      await page.locator('.designGrid > div').first().textContent(),
      /Annual copay cap .375.00.*Estimated care for the year · .400.00/,
    );
    await page.click('#designAddPerson');
    await secondService.locator('.designPerson').selectOption('1');
    assert.match(
      await page.locator('.designGrid > div').first().textContent(),
      /Family drug deductible .100.00.*Family spending limit .17,000.00/,
    );
    await audit();
    await chooseCounty('09015');
    await page.waitForSelector('.designGrid');
    assert.equal(await page.locator('.designGrid input').first().inputValue(), '');
    assert.match(await page.textContent('#standardDesigns'), /779.51/);
    await page.selectOption('#state', 'MA');
    await chooseCounty('25003');
    await page.click('#currentPremiums > summary');
    await page.fill('#referenceZip', '99999');
    assert.match(await page.textContent('#referenceResults'), /No price/);
    await page.fill('#referenceZip', '01008');
    assert.match(await page.textContent('#referenceResults'), /729.73/);
    await audit();
    assert.match(await page.textContent('#year'), /2026 historical/);
    await page.selectOption('#state', 'MI');
    await chooseCounty('26163');
    await mode('directory');
    await page.selectOption('#kind', 'Pharmacy');
    await page.selectOption('#directoryPlan', '15560MI0350001');
    for (const kind of ['Pharmacy', 'Clinician', 'Group', 'Facility']) {
      await page.selectOption('#kind', kind);
      await page.waitForSelector('#sites button');
      assert.match(await page.textContent('#directoryNote'), /Showing directory matches/);
      if (kind === 'Group')
        assert.match(await page.textContent('#directoryNote'), /every doctor in the practice/);
    }
    await audit();
    for (const [state, county, id] of [
      ['WI', '55025', '94529WI0240019'],
      ['NJ', '34013', '23818NJ0010001@27'],
    ]) {
      await page.selectOption('#state', state);
      await chooseCounty(county);
      await mode('directory');
      await page.selectOption('#kind', 'Pharmacy');
      await page.selectOption('#directoryPlan', id);
      for (const kind of ['Pharmacy', 'Clinician', 'Facility']) {
        await page.selectOption('#kind', kind);
        await page.waitForSelector('#sites button');
        assert.equal(await page.inputValue('#directoryPlan'), id);
        assert.match(await page.textContent('#directoryNote'), /Showing directory matches/);
      }
      await audit();
    }
    for (const [state, county, planId, price] of [
      ['IA', '19153', '25896IA0370003', '$30.00'],
      ['SD', '46005', '50305SD0310008', '$35.00'],
    ]) {
      await page.selectOption('#state', state);
      await chooseCounty(county);
      await mode('medicines');
      await page.waitForSelector('#drug:enabled');
      await page.fill('#drug', 'pantoprazole 20mg');
      await page
        .locator('#drugChoices button')
        .filter({ hasText: 'pantoprazole Delayed Release Oral Tablet · All strengths' })
        .first()
        .click();
      await page.fill('#rxPrice', '100');
      const wellmarkDrug = page.locator('#drugPlans article').filter({ hasText: planId });
      assert.ok((await wellmarkDrug.textContent()).includes('First fill · ' + price));
      assert.ok(
        await wellmarkDrug.locator('a[href*="wellmark.adaptiverx.com/web/pdf"][href$="#page=165"]').count(),
      );
      await audit();
    }
    await page.selectOption('#state', 'WI');
    await chooseCounty('55061');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'clopidogrel 75mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: /clopidogrel 75 MG Oral Tablet/i })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const primeDrug = page.locator('#drugPlans article').filter({ hasText: '38345WI0240009' });
    assert.match(await primeDrug.textContent(), /Tier 2 · Preferred generic.*First fill/);
    assert.ok(await primeDrug.locator('a[href$="2027-prime-4-tier-formulary.pdf#page=31"]').count());
    await audit();
    await page.selectOption('#state', 'ND');
    // Earlier counties may use Sanford benchmarks. Detailed groups still
    // require a lookup and changing the state cannot fetch a new county.
    for (const url of urls.filter(url => url.includes('/prices/sanford/'))) {
      assert.match(url, /\/prices\/sanford\/(?!38)\d{5}\.json$/);
    }
    await chooseCounty('38017');
    await mode('medicines');
    await page.waitForSelector('#drug:enabled');
    await page.fill('#drug', 'pantoprazole 20mg');
    await page
      .locator('#drugChoices button')
      .filter({ hasText: '20 MG Delayed Release Oral Tablet' })
      .first()
      .click();
    await page.fill('#rxPrice', '100');
    const medicaDrug = page.locator('#drugPlans article').filter({ hasText: '73751ND0140029' });
    assert.match(
      await medicaDrug.textContent(),
      /Tier 2 · Preferred generic.*Quantity limit.*34 per 34 days.*First fill · .35.00/,
    );
    assert.ok(await medicaDrug.locator('a[href$="2027-IFB-Formulary-ND.pdf#page=76"]').count());
    await mode('estimate');
    await page.selectOption('#service', 'Primary care');
    await page.waitForSelector('#rates a[href*="downloads.sanfordhealthplan.com"]');
    assert.match(await page.textContent('#rates'), /Sanford county benchmark.*combine several networks/);
    assert.doesNotMatch(await page.textContent('#rates'), /This plan ID|Compare billing group/);
    await page.locator('#rates button').filter({ hasText: '99213' }).first().click();
    assert.equal(await page.inputValue('#allowed'), '182.28');
    await audit();
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    await page.selectOption('#directoryPlan', '89364ND0090007');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#directoryNote'), /Showing directory matches/);
    await page.selectOption('#kind', 'Pharmacy');
    await page.waitForSelector(
      '#directoryNote a[href*="sanfordhealthplan.com/members/pharmacy-information"]',
    );
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#directoryNote'), /Showing directory matches/);
    assert.doesNotMatch(await page.textContent('#sites'), /unverified/);
    await audit();
    await mode('results');
    for (const [county, id, network] of [
      ['38035', '37160ND2480015', 'NDAL'],
      ['38101', '37160ND2480018', 'NDTR'],
      ['38017', '37160ND2410014', 'NDPP'],
    ]) {
      await chooseCounty(county);
      await page.waitForSelector('#cards article');
      await mode('estimate');
      await page.selectOption('#billPlan', id);
      await page.selectOption('#service', 'Specialist');
      await page.waitForSelector('#rates a[href*="mrfdata.hmhs.com"]');
      assert.match(await page.textContent('#rates'), /This product/);
      assert.equal((await page.textContent('#billNote')).includes('DakotaBlue Tier 1'), network !== 'NDPP');
      await page.click('#groupPrices summary');
      await page.waitForSelector('#groupPrices .groupPriceResults button');
      assert.ok(
        urls.some((url) => url.endsWith('/prices/networks/groups/' + network + '/' + county + '.json')),
      );
      await mode('results');
    }
    await chooseCounty('38051');
    await page.waitForSelector('#travel option[value="Participating BlueCard PPO providers"]', {
      state: 'attached',
    });
    await openFilters();
    await page.selectOption('#travel', 'Participating BlueCard PPO providers');
    assert.ok((await page.locator('article').count()) > 0);
    for (const card of await page.locator('article').allTextContents())
      assert.match(card, /BlueCard PPO Network/);
    await audit();
    await page.selectOption('#state', 'NH');
    await chooseCounty('33017');
    await mode('directory');
    await page.selectOption('#kind', 'Clinician');
    await page.selectOption('#directoryPlan', '13219NH0010001');
    await page.waitForSelector('#sites button');
    assert.match(await page.textContent('#directoryNote'), /Showing directory matches/);
    for (const [kind, query] of [
      ['Pharmacy', '30 Grapevine Dr'],
      ['Facility', 'Goodwin Community Health'],
    ]) {
      await page.selectOption('#kind', kind);
      await page.fill('#find', query);
      await page.waitForSelector('#sites button');
      assert.equal(await page.inputValue('#directoryPlan'), '13219NH0010001');
      assert.match(await page.textContent('#sites'), new RegExp(query, 'i'));
      assert.ok(!urls.some((u) => u.toLowerCase().includes(kind === 'Facility' ? 'goodwin' : 'grapevine')));
    }
    await audit();
    assert.deepEqual(errors, []);
    assert.equal(await page.locator('a[href^="../wa/"]').count(), 0);
    await page.getByRole('link', { name: 'BenefitPredict home' }).click();
    await page.waitForURL(origin + '/');
    await page.locator('footer a[href="./terms.html"]').click();
    await page.getByText('Back to BenefitPredict').click();
    await page.waitForURL(origin + '/');
    await page.locator('#markets [data-code="CO"] a').click();
    await page.waitForSelector('a[href="/co/denver/"]');
    // Each state gets its own local drawing. Keep the selector clear at both
    // breakpoints and make sure the phone header still has visible controls.
    const codes = await page.locator('#state option').evaluateAll((options) =>
      options.map((o) => o.value).filter((code) => code && code !== 'WA'),
    );
    assert.equal(codes.length, 50);
    for (const code of codes) {
      await page.selectOption('#state', code);
      await page.waitForFunction((state) => {
        const art = document.getElementById('stateArt');
        return art.src.endsWith('/' + state + '.svg') && art.naturalWidth && !document.getElementById('county').disabled;
      }, code);
      for (const width of [320, 820, 1440]) {
        await page.setViewportSize({ width, height: 820 });
        assert.ok(await page.evaluate(() => {
          const art = document.getElementById('stateArt').getBoundingClientRect();
          const menu = document.getElementById('state').getBoundingClientRect();
          return document.documentElement.scrollWidth <= innerWidth + 1 &&
            (art.right <= menu.left || art.left >= menu.right || art.bottom <= menu.top + 1 || art.top >= menu.bottom - 1) &&
            [...document.querySelectorAll('header button:not([hidden])')].every((btn) =>
              btn.querySelector('svg').getBoundingClientRect().width ||
              btn.querySelector('span').offsetWidth);
        }), code + ' header at ' + width);
      }
    }
    await page.setViewportSize({ width: 360, height: 820 });
    await page.goto(origin + '/ca/san-francisco/#94110');
    await page.waitForSelector('#cards article');
    assert.equal(await page.locator('#zip:focus').count(), 0);
    assert.equal(await page.inputValue('#zip'), '94110');
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    await page.click('[data-mode="directory"]');
    await page.waitForSelector('#clinicQuery:focus');
    await page.waitForSelector('#clinicMap .mapPrice');
    await page.fill('#clinicQuery', 'mri');
    await page.waitForSelector('#clinicList button.clinicRow');
    assert.match(await page.textContent('#clinicCare'), /MRI/i);
    await page.click('#clinicMap .mapPrice');
    assert.ok(await page.inputValue('#clinicArea'));
    await page.click('#clinicReset');
    assert.equal(await page.inputValue('#clinicArea'), '');
    await page.fill('#clinicLocation', '94110');
    await page.click('#clinicReset');
    await page.click('#clinicToggle');
    assert.ok(await page.isHidden('#clinicMap'));
    await page.click('#clinicToggle');
    await page.waitForSelector('#clinicMap .mapPrice');
    await audit();
    const findPlan = await page.inputValue('#clinicPlan');
    const findAmount = await page.locator('#clinicList button.clinicRow span:last-child').first().textContent();
    await page.locator('#clinicList button.clinicRow').first().click();
    await page.click('#clinicList [data-estimate-place]:visible');
    await page.waitForSelector('#billPlan');
    assert.equal(await page.inputValue('#billPlan'), findPlan);
    assert.equal(Number(await page.inputValue('#allowed')), Number(findAmount.replace(/[^0-9.]/g, '')));
    assert.equal(await page.inputValue('#service'), 'Imaging');
    await page.fill('#paid', '234');
    await page.click('[data-mode="directory"]');
    await page.waitForSelector('#clinicList button.clinicRow');
    assert.match(await page.locator('#clinicCare option:checked').innerText(), /MRI/i);
    assert.match(await page.innerText('#clinicTerms'), /234.00 paid/);
    const share = await page.locator('#clinicList button.clinicRow b').first().innerText();
    await page.locator('#clinicList button.clinicRow').first().click();
    await page.click('#clinicList [data-estimate-place]:visible');
    assert.equal(await page.inputValue('#paid'), '234');
    assert.ok((await page.innerText('#bill')).includes(share.match(/\$[\d,.]+/)[0]));
    assert.ok(!urls.some(url => url.includes('94110')));
    await page.goto(origin + '/ca/');
    await page.waitForSelector('#countySearch:focus');
    await page.keyboard.type('San Francisco');
    await page.keyboard.press('Enter');
    await page.waitForSelector('#zip:focus');
    await page.waitForSelector('#zipList button');
    await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
    await audit();
    await page.keyboard.type('9418');
    assert.equal(await page.locator('#zipList button').count(), 1);
    await page.press('#zip', 'Enter');
    await page.waitForSelector('#cards article');
    assert.match(await page.inputValue('#zip'), /^9418[0-9]$/);
    await page.click('#zipToggle');
    await page.click('#zipList button:text("94110")');
    assert.ok(await page.isHidden('#zipList'));
    await page.waitForURL(origin + '/ca/san-francisco/');
    await page.goBack();
    await page.waitForSelector('#countyDirectory a[href="/ca/san-francisco/"]');
    await page.goto(origin + '/us/#AR/05007');
    await page.waitForURL(origin + '/ar/benton/');
    await page.waitForSelector('#cards article');
    for (const width of [320, 390, 820, 1024, 1520]) {
      await page.setViewportSize({ width, height: 820 });
      assert.ok(await page.evaluate(() => {
        const rect = (s) => document.querySelector(s).getBoundingClientRect();
        const tabs = [...document.querySelectorAll('#modes button')];
        return document.documentElement.scrollWidth <= innerWidth + 1 &&
          tabs.length === 3 && tabs.every(b => b.getBoundingClientRect().top === rect('#modes button').top) &&
          rect('#stateArt').bottom <= rect('#modes').top + 1 &&
          (innerWidth > 820 || rect('#stateArt').top >= rect('#introTitle').bottom);
      }), 'Calculator layout at ' + width);
      for (const tab of await page.locator('#modes button').all()) {
        await page.mouse.move(1, 1);
        const appearance = () => tab.evaluate(button => {
          const style = getComputedStyle(button);
          return [style.backgroundColor, style.boxShadow, button.getAttribute('aria-pressed')];
        });
        const before = await appearance();
        await tab.hover();
        const after = await appearance();
        assert.equal(after[1], before[1], 'Hover keeps the selected tab indicator');
        if (before[2] === 'true') assert.deepEqual(after, before);
        else assert.notEqual(after[0], before[0], 'Inactive tab gets a hover tint');
      }
    }
    await page.setViewportSize({ width: 360, height: 820 });
    const beforeExample = await page.inputValue('#coveredAges');
    assert.equal(beforeExample, '55, 37, 5, 2');
    await page.click('#profiles');
    const [example] = await Promise.all([
      page.waitForEvent('popup'),
      page.click('#modal a:has-text("Routine care")'),
    ]);
    await example.waitForSelector('#basket > div');
    assert.equal(await example.inputValue('#coveredAges'), '40, 39, 8, 5');
    assert.equal(await example.inputValue('#size'), '4');
    assert.equal(await example.inputValue('#income'), '');
    await example.close();
    await page.click('#modal [aria-label=Close]');
    assert.equal(await page.inputValue('#coveredAges'), beforeExample);
    await page.click('#resetArea');
    await page.waitForSelector('#cards article');
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    assert.equal(await page.inputValue('#coveredAges'), '40');
    await page.click('#compareThree');
    await page.waitForSelector('#sideBySide table');
    assert.equal(await page.locator('#sideBySide thead th').count(), 4);
    assert.equal(await page.locator('#cards article').count(), 3);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.click('#clearSelection');
    await page.click('#toggle-filters');
    await page.click('#filters-drawer #priorities summary');
    await page.click('#priorities button:has-text("Medical deductible")');
    assert.equal(await page.inputValue('#sort'), 'ded');
    await page.click('#toggle-filters');
    await page.selectOption('#sort', 'total');
    await page.click('#care-h .editor-toggle');
    await page.waitForSelector('#quickCare button[aria-pressed=true]');
    await page.click('#quickCare button:text("Routine care")');
    assert.equal(await page.inputValue('#scenario'), '-1');
    await page.click('#quickCare button:text("Routine care")');
    await page.waitForSelector('#quickCare button[aria-pressed=true]');
    assert.equal(await page.innerText('#itemCount'), '3');
    assert.equal(await page.inputValue('#scenario'), '-2');
    await page.click('#quickCare button:text("Routine care")');
    assert.equal(await page.inputValue('#scenario'), '-1');
    await page.click('#findPharmacy');
    await page.waitForFunction(() => document.getElementById('kind').value === 'Pharmacy');
    await page.click('[data-mode="results"]');
    await page.click('#privacyLink');
    assert.ok(await page.isVisible('#saveLocal'));
    await page.click('#modal [aria-label=Close]');
    await page.click('[data-jump="filters"]');
    assert.ok(await page.isVisible('#company'));
    await page.click('[data-jump="keepPanel"]');
    const jumpBar = await page.locator('#compareJumps').boundingBox();
    assert.equal(jumpBar.y, 0);
    assert.ok((await page.locator('#keepPanel').boundingBox()).y >= jumpBar.height);
    await page.selectOption('#keepKind', 'Pharmacy');
    await page.fill('#keepQuery', 'Bentonville');
    await page.click('#keepSearch button');
    await page.waitForFunction(() => document.getElementById('find').value === 'Bentonville');
    await page.waitForFunction(() => document.getElementById('kind').value === 'Pharmacy');
    assert.equal(await page.inputValue('#find'), 'Bentonville');
    assert.ok(!urls.some(url => url.includes('Bentonville')));
    await page.click('[data-mode="results"]');
    await page.click('[data-jump="expectedPanel"]');
    await page.click('#scenarioChoices button:text("Therapy")');
    await page.waitForSelector('#presetsList button:visible');
    assert.equal(await page.inputValue('#presetQuery'), 'therapy');
    await page.click('#presetsList button:visible');
    await page.waitForSelector('#basket > div');
    assert.equal(await page.inputValue('#scenario'), '-2');
    await page.click('[data-jump="planResults"]');
    await page.click('#leader button.secondary');
    await page.waitForSelector('#my-plan #selected-plan-banner');
    assert.match(await page.innerText('#my-plan'), /enroll/i);
    await page.click('#go-estimate-costs');
    await page.waitForSelector('#billPlan');
    await page.click('[data-mode="plan"]');
    await page.click('#shop-different-plan');
    await page.click('#hh-more > summary');
    await page.fill('#coveredAges', '54');
    await page.click('#howLink');
    assert.ok(await page.isVisible('#methodology p'));
    await Promise.all([page.waitForEvent('load'), page.click('#resetArea')]);
    await page.waitForSelector('#cards article');
    assert.equal(await page.inputValue('#coveredAges'), '40');
    assert.equal(await page.inputValue('#county'), '05007');
    assert.deepEqual(errors, []);
    await page.selectOption('#state', 'WA');
    await page.waitForURL(origin + '/wa/');

    // Keep the county changes below separate from marketplace request counts.
    await page.goto(origin + '/us/');
    await page.waitForSelector('#state option[value="MS"]', { state: 'attached' });
    await page.selectOption('#state', 'MS');
    // Guides load separately from county catalogs and can finish in either order.
    const medicaid = page.locator('#medicaidPlans:not([aria-busy])');
    await medicaid.locator('summary').first().click();
    assert.equal(await medicaid.locator('a[href="tel:+18669126285"]').count(), 1);
    await medicaid.getByText('Choose plans to compare', { exact: true }).click();
    await medicaid.getByRole('checkbox', { name: 'TrueCare' }).check();
    assert.equal(await medicaid.locator('dl').first().locator('dt').count(), 1);
    await medicaid.getByRole('checkbox', { name: 'Molina Healthcare' }).check();
    assert.equal(await medicaid.locator('dl').first().locator('dt').count(), 2);
    await medicaid.getByRole('button', { name: 'Clear selection' }).click();
    assert.equal(await medicaid.locator('dl').first().locator('dt').count(), 3);
    await medicaid.locator('input[type=search]').fill('MRI');
    await medicaid.getByText('Diagnostic CT, MRI or PET').click();
    assert.match(await medicaid.innerText(), /Prior approval required/);
    assert.match(await medicaid.innerText(), /Rule not verified/);
    assert.ok(await medicaid.evaluate(el => el.scrollWidth <= el.clientWidth));
    await page.selectOption('#state', 'KY');
    await medicaid.locator('input[type=search]').fill('MRI');
    await medicaid.locator('summary').filter({ hasText: /imaging/i }).first().click();
    assert.match(await medicaid.innerText(), /Historical guidance only/);
    assert.ok(await medicaid.getByRole('link', { name: /Check current Passport requirements/ }).isVisible());
    assert.equal(await medicaid.locator('a[href*="welcometopassport.com"]').count(), 0);
    await page.selectOption('#state', 'IA');
    const meals = medicaid.locator('details').filter({ has: page.locator('summary', { hasText: 'Meal delivery' }) });
    await meals.locator('summary').click();
    assert.equal(await meals.locator('dd a').count(), 3);
    assert.match(await meals.innerText(), /high-risk pregnancies/);
    await medicaid.locator('summary').filter({ hasText: 'Asthma support' }).click();
    assert.match(await medicaid.innerText(), /Benefit not verified/);
    await medicaid.getByText('Choose plans to compare', { exact: true }).click();
    await medicaid.getByRole('checkbox', { name: 'Iowa Total Care' }).check();
    assert.doesNotMatch(await medicaid.innerText(), /Asthma support/);
    await page.selectOption('#state', 'FL');
    const otc = medicaid.locator('details').filter({ has: page.locator('summary', { hasText: 'Over-the-counter supplies' }) });
    await otc.locator('summary').click();
    assert.match(await otc.innerText(), /every three months/);
    assert.match(await otc.innerText(), /CMS specialty plan only/);
    assert.equal(await otc.locator('dd a').count(), 11);
    assert.ok(await medicaid.evaluate(el => el.scrollWidth <= el.clientWidth));
    await page.selectOption('#state', 'TX');
    await chooseCounty('48175');
    await page.selectOption('#person-coverage select','appleMember');
    await page.locator('#medicaidPlans[data-county="48175"]:not([aria-busy]) summary').first().waitFor();
    assert.match(await medicaid.innerText(), /Nueces STAR extra benefits/);
    assert.equal(await medicaid.locator('a[href="tel:+18772206376"]').count(), 1);
    await medicaid.getByText('Extra eyewear · 2026', { exact: true }).click();
    assert.match(await medicaid.innerText(), /ages 2–20/);
    await chooseCounty('48215');
    await page.selectOption('#person-coverage select','appleMember');
    await page.locator('#medicaidPlans[data-county="48215"]:not([aria-busy]) summary').first().waitFor();
    assert.match(await medicaid.innerText(), /Hidalgo STAR extra benefits/);
    assert.equal(await medicaid.locator('a[href="tel:+18554253247"]').count(), 1);
    assert.doesNotMatch(await medicaid.textContent(), /877-220-6376/);
    await page.selectOption('#state', 'MA');
    const town = medicaid.getByLabel('Medicaid town or city');
    await town.selectOption('Cambridge');
    assert.match(await medicaid.innerText(), /Somerville service area/);
    assert.match(await medicaid.textContent(), /Tufts Health Together with CHA/);
    await town.selectOption('Lowell');
    assert.doesNotMatch(await medicaid.textContent(), /Tufts Health Together with CHA/);
    assert.ok(await medicaid.evaluate(el => el.scrollWidth <= el.clientWidth));
    await page.selectOption('#state', 'CA');
    await medicaid.locator('input[type=search]').fill('MRI');
    const imaging = medicaid.locator('details').filter({ has: page.locator('summary', { hasText: 'Imaging and scans' }) });
    await imaging.locator('summary').click();
    assert.match(await imaging.innerText(), /Diagnostic CT, MRI or PET/);
    assert.match(await imaging.innerText(), /Advanced imaging/);
    assert.match(await imaging.innerText(), /Rule not verified/);
    assert.equal(await imaging.locator('dt').count(), 23);
    await chooseCounty('06027');
    await page.fill('#zip','93526');
    await page.selectOption('#person-coverage select','appleMember');
    await medicaid.getByText('Asthma remediation', { exact: true }).click();
    assert.match(await medicaid.innerText(), /January 1, 2027/);
    assert.doesNotMatch(await medicaid.innerText(), /13 of 15 counties/);
    await medicaid.locator('summary').first().click();
    await chooseCounty('06037');
    await page.fill('#zip','90012');
    await page.selectOption('#person-coverage select','appleMember');
    await page.locator('#medicaidPlans[data-county="06037"]:not([aria-busy]) summary').first().waitFor();
    assert.equal(await medicaid.locator('input[type=search]').inputValue(), '');
    assert.match(await medicaid.textContent(), /Los Angeles County/);
    assert.doesNotMatch(await medicaid.textContent(), /Alameda Alliance/);
    assert.deepEqual(errors, []);
    console.log('National browser checks passed');
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
