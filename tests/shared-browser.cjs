// Run with BP_RELEASE_MIRROR set to the verified staging directory to exercise
// immutable production bytes without network access or private staging APIs.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';
const checkPrices = require('./price-bars.cjs');
const mirror = process.env.BP_RELEASE_MIRROR;

// Compare actual layout and behavior, independent of issuer prices,
// region-specific deadlines and the number of available examples.
async function sameCalculator(browser) {
  for (const width of [1366, 390]) {
    const layouts = [];
    for (const route of ['/wa/king/', '/tx/harris/']) {
      const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
      page.setDefaultTimeout(8000);
      // Include the enrollment deadline in the layout comparison year-round.
      await page.clock.setFixedTime(new Date('2026-12-12T20:00:00Z'));
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(origin + route);
      await page.waitForSelector('.best .estimate-plan');
      await checkPrices(page, { full: true });
      if (route.startsWith('/tx/')) {
        if (width < 900) await page.click('#care-h button');
        await page.selectOption('#scenario', '-1');
        assert.ok(await page.isVisible('.best .dot-best'));
        assert.ok(await page.isVisible('.best .dot-worst'));
        assert.ok(!await page.isVisible('.best .range-dot.dot-expected'));
        await page.selectOption('#scenario', '-2');
        if (width < 900) await page.click('#care-h button');
        await checkPrices(page, { full: true });
        for (const sort of ['premium', 'total']) {
          await page.selectOption('#sort', sort);
          await checkPrices(page, { full: true });
          const featured = await page.getAttribute('.best [data-compare-id]', 'data-compare-id');
          assert.ok(featured);
          assert.equal(await page.locator('#cards [data-compare-id="' + featured + '"]').count(), 0);
          assert.ok(await page.locator('#leader .planInfo').count());
        }
      }
      await page.waitForSelector('#areaSelectors #county:enabled');
      assert.equal(await page.inputValue('#state'), route.split('/')[1].toUpperCase());
      if (route.startsWith('/wa/')) assert.ok(await page.isVisible('#enrollment-deadline'));
      await page.waitForSelector('.shopping-results .plan-wrap:not(.is-best) > .plan > summary');
      await page.evaluate(() => scrollTo({ top: 0, behavior: 'instant' }));
      const positions = await page.evaluate(() => {
        const layout = {};
        for (const selector of ['.top', '#household-bar', '#person-panel', '#modes', '#care-h', '.plan-controls']) {
          const { x, y, width, height } = document.querySelector(selector).getBoundingClientRect();
          layout[selector] = [x, y, width, height];
        }
        return layout;
      });
      layouts.push(positions);
      if (width < 900) {
        for (const selector of ['#care-h', '#keep-h']) {
          const toggle = page.locator(selector + ' button');
          assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
          await toggle.click();
          assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
          await page.waitForSelector('#compareJumps');
          await toggle.click();
        }
      }
      // An unselected example has a transparent background. A page-wide
      // button color must never make its label disappear against the panel.
      if (width < 900) await page.click('#care-h button');
      const starter = page.locator('.care-starters .chip[aria-pressed=false]').first();
      await starter.waitFor();
      assert.ok(await starter.evaluate(button => {
        const style = getComputedStyle(button);
        return button.textContent.trim() && style.color !== getComputedStyle(button.closest('.panel')).backgroundColor;
      }), route + ' visible care examples');
      if (width < 900) await page.click('#care-h button');
      await page.click('#toggle-filters');
      await page.waitForSelector('#filters-drawer');
      await page.click('#filters-drawer .priorities summary');
      await page.waitForSelector('.priorities-grid button');
      await page.click('#toggle-filters');
      await page.locator('.best .estimate-plan').first().click();
      await page.waitForSelector('#my-plan .selected-banner');
      const id = await page.inputValue('#plan');
      assert.ok(id);
      assert.match(await page.getAttribute('#enrollment-warning a', 'href'), /^https:\/\//);
      await page.click('#mark-enrolled');
      assert.equal(await page.isVisible('#enrollment-warning'), false);
      assert.equal(await page.evaluate(() => document.activeElement.id), 'plan');
      await page.fill('#paid', '234');
      await page.click('#go-estimate-costs');
      await page.waitForSelector('.estimate .have-plan-select');
      assert.equal(await page.inputValue('.have-plan-select'), id);
      await page.waitForSelector('.estimate .owe strong');
      const share = page.locator('.estimate tr').filter({hasText: 'Estimated plan share'}).first();
      assert.match(await share.locator('td').innerText(), /^(?:-\$[\d,.]+|\$0\.00)$/);
      const search = page.locator('.estimate-picker > input');
      await search.waitFor();
      if (width < 900) {
        const picker = page.locator('.estimate-picker').locator('..');
        assert.ok(await picker.evaluate(panel => !!panel.nextElementSibling?.querySelector('.owe')),
          route + ' ready estimate follows the care search');
        assert.equal(await page.isVisible('#have-more .chips'), false);
        await page.click('#have-more summary');
        await page.waitForSelector('#have-more .chips button');
        await page.click('#have-more summary');
        await search.fill('99213');
        await page.waitForSelector('.estimate-picker > :is(.options, #priceChoices) button');
        await page.setViewportSize({ width: 1100, height: 900 });
        await page.setViewportSize({ width, height: 900 });
        assert.equal(await search.inputValue(), '99213');
        await search.fill('');
        await page.waitForSelector('#have-more summary');
      }

      await page.click('[data-mode=plan]');
      assert.equal(await page.isVisible('#enrollment-warning'), false);
      assert.equal(await page.inputValue('#paid'), '234');
      assert.equal(await page.inputValue('#plan'), id);
      await page.click('#shop-different-plan');
      await page.waitForSelector('.shopping .plan-controls');
      await page.locator('#modes button').nth(2).click();
      await page.waitForSelector('.care-directory .map-fields .code-field input');
      await page.waitForSelector('.location-list .map-row button');
      const distance = page.locator('.map-fields [data-distance]');
      assert.equal(await distance.locator('label').first().innerText(), 'Your ZIP');
      assert.deepEqual(await distance.locator('option').allTextContents(),
        ['Any', '5 miles', '10 miles', '25 miles', '50 miles', '100 miles']);
      assert.deepEqual(errors, []);
      await page.close();
    }
    for (const [selector, a] of Object.entries(layouts[0])) {
      const b = layouts[1][selector];
      assert.ok(a.every((value, i) => Math.abs(value - b[i]) <= 2),
        `${width}px ${selector} differs between King (${a}) and Harris (${b})`);
    }
  }
  console.log('King and Harris shared layout, plan selection, spending and care passed');
}

// Secondary tasks must work without a price mirror. Use real public routes
// with different source schemas, including an editable county comparison.
async function careExamples(browser) {
  for (const route of ['/wa/king/', '/wa/spokane/', '/tx/harris/']) {
    const page = await browser.newPage({ reducedMotion: 'reduce' });
    page.setDefaultTimeout(8000);
    try {
      await page.goto(origin + route);
      await page.waitForSelector('.best .cost-range');
      const search = page.getByLabel('Add care, medicine, or equipment', { exact: true });
      assert.ok(await search.isVisible());
      if (route.startsWith('/tx/')) {
        await search.fill('85025');
        await page.waitForSelector('#singleList button:visible:text("85025")');
        await search.fill('');
        await page.click('#scenarioChoices [data-group="Lab tests"]');
        assert.ok(await page.isVisible('#singleList button:visible'));
        assert.ok(await page.isHidden('#exampleGroup'));
        await page.click('#scenarioChoices [data-group="Lab tests"]');
        assert.ok(await page.isVisible('#exampleGroup'));
        await page.click('#presets summary');
      }
      await page.click('.care-starters [data-clear]');
      await page.click('.care-starters [data-starter="Two primary care visits"]');
      await page.waitForSelector('#care-content .step');
      for (const [sort, cls] of [['best','least'], ['worst','most'], ['total','est']]) {
        await page.selectOption('#sort', sort);
        const price = await page.innerText('.best .rl-' + cls + ' b');
        assert.equal(await page.innerText('.best .annual-price'), price);
        const prices = await page.locator('.plan-wrap:not(.plan-uninsured) .rl-' + cls + ' b').allInnerTexts();
        const dollars = text => Number(text.replace(/[^0-9]/g, ''));
        assert.ok(prices.length > 1 && prices.every(text => dollars(text) >= dollars(price)));
      }
      const counts = page.locator('#care-content .step output');
      assert.deepEqual(await counts.allInnerTexts(), ['2']);
      const care = await page.innerText('.best .rl-est');
      await page.click('#care-content .step [data-step="1"]');
      assert.deepEqual(await counts.allInnerTexts(), ['3']);
      await page.click('#care-content .step [data-step="-1"]');
      assert.equal(await page.innerText('.best .rl-est'), care);
      await page.click('.care-starters [data-clear]');
      await page.click('.care-starters [data-starter="Two primary care visits"]');
      await page.waitForSelector('#care-content .step');
      await page.click('#more-examples');
      await page.waitForSelector('#modal[open] #example-search');
      await page.click('#survey-examples');
      const survey = page.locator('#example-results [data-example^="Type 2 diabetes"]');
      assert.equal(await survey.count(), 2);
      await survey.first().click();
      assert.deepEqual(await counts.allTextContents(), ['2']);
      await survey.last().click();
      assert.deepEqual(await counts.allTextContents(), ['3']);
      assert.equal(await survey.first().getAttribute('aria-pressed'), 'false');
      assert.equal(await survey.last().getAttribute('aria-pressed'), 'true');
      await survey.last().click();
      await page.fill('#example-search', 'no such example zzz');
      assert.match(await page.innerText('#example-results'), /No examples/);
      await page.click('#examples-done');
      await page.waitForSelector('#modal', { state: 'hidden' });
      assert.deepEqual(await counts.allInnerTexts(), ['2']);
      assert.equal(await page.innerText('.best .rl-est'), care);
      await page.check('#rewards');
      await page.selectOption('#reward-mode', 'custom');
      const cap = page.locator('#caps input').first();
      await cap.fill('35');
      await page.fill('#person-age', '42');
      assert.equal(await cap.inputValue(), '35');
      assert.ok(await page.isVisible('.best .range-dot.dot-expected'));
      assert.deepEqual(await counts.allInnerTexts(), ['2']);
      if (route.startsWith('/tx/')) {
        const prices = await page.innerText('.best .range-labels');
        await page.click('#saved summary');
        await page.click('#saveLocal');
        await page.reload();
        await page.waitForSelector('#leader h2');
        await page.click('#saved summary');
        await page.click('#openLocal');
        await page.waitForSelector('#saveStatus:has-text("reopened")');
        assert.equal(await cap.inputValue(), '35');
        assert.deepEqual(await counts.allInnerTexts(), ['2']);
        assert.equal(await page.innerText('.best .range-labels'), prices);
      }
    } finally { await page.close(); }
  }
  console.log('Equivalent care quantities, reward settings and saved estimates passed');
}

async function starterOwnership(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(8000);
  try {
    await page.goto(origin + '/tx/harris/');
    await page.waitForSelector('.best .dot-expected');
    await page.click('#hh-more > summary');
    await page.fill('#coveredAges', '66, 42');
    assert.equal(await page.innerText('#assignment'), '');
    assert.ok(await page.isVisible('.best .dot-expected'));
    assert.match(await page.locator('#careMember option').textContent(), /Person 2/);
    await page.locator('#basket [data-step="1"]').first().click();
    await page.fill('#coveredAges', '42, 66');
    assert.match(await page.textContent('#assignment'), /Choose who/);
    assert.equal(await page.locator('#basket select').first().inputValue(), '');
    await page.fill('#coveredAges', '42, 42');
    assert.equal(await page.locator('#basket select').first().inputValue(), '1');
    assert.ok(await page.isVisible('.best .dot-expected'));
  } finally { await page.close(); }
}

async function premiumQuote(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(8000);
  try {
    await page.goto(origin + '/co/denver/');
    const card = page.locator('#cards article').first();
    await card.locator('.range-note').waitFor();
    assert.match(await card.innerText(), /Care costs only/);
    assert.equal(await page.isVisible('.best'), false);
    for (const width of [1366, 905, 768, 360]) {
      await page.setViewportSize({ width, height: 900 });
      const prices = await card.locator('.metrics dd').evaluateAll(cells => cells
        .filter(el => /^\$[\d,.]+$/.test(el.innerText))
        .map(el => {
          const r = document.createRange();
          r.selectNodeContents(el);
          return r.getClientRects().length;
        }));
      assert.ok(prices.length >= 2 && prices.every(lines => lines === 1), width + 'px amount wrapped');
    }
    const quote = card.locator('[id^=quote-]').first();
    await quote.locator('input').fill('456.78');
    await quote.locator('button').click();
    await page.waitForSelector('.best .dot-expected');
    assert.match(await page.innerText('.best .rl-least'), /5,481/);
    assert.match(await page.innerText('.best'), /Your quote/);
    await checkPrices(page);
  } finally { await page.close(); }
}

async function secondaryTools(browser) {
  for (const [route, serviceBook] of [['/wa/king/', true], ['/tx/harris/', false]]) {
    for (const width of [1366, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
      page.setDefaultTimeout(10000);
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      const check = async view => {
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), route + view);
        assert.deepEqual(await page.evaluate(() => {
          const ids = [...document.querySelectorAll('[id]')].map(e => e.id).filter(Boolean);
          return ids.filter((id, index) => ids.indexOf(id) !== index);
        }), [], route + ' duplicate controls in ' + view);
      };
      try {
        await page.goto(origin + route);
        await page.waitForSelector('.best .estimate-plan');
        const start = await page.innerText('.best h2');
        await page.click('#publicGuide > summary');
        await page.fill('#publicSize', '3');
        await page.fill('#publicIncome', '3210');
        await page.check('#publicGuide input[type=checkbox]');
        await page.fill('#babies', '1');
        assert.match(await page.innerText('#publicResult'), /Pregnancy · 4 people/);
        assert.equal(await page.innerText('.best h2'), start);
        await check('eligibility');
        await page.waitForSelector('#medicaidPlans:not([aria-busy]) > summary');
        await page.click('#openMedicaid');
        assert.equal(await page.locator('#medicaidPlans').evaluate(el => el.open), true);
        const choose = page.locator('#medicaidPlans summary').filter({ hasText: 'Choose plans to compare' });
        await choose.click();
        await page.locator('#medicaidPlans input[type=checkbox]').first().check();
        assert.match(await choose.innerText(), /1 selected/);
        await check('programs');
        await page.click('#extraModes [data-mode=medicines]');
        await page.waitForSelector('#drug:enabled');
        await page.fill('#drug', serviceBook ? 'sertraline' : 'atorvastatin');
        await page.locator('#drugChoices button').first().click();
        await page.waitForSelector('#drugPlans .drug-rule');
        await check('prescriptions');
        if (serviceBook) {
          await page.selectOption('#rules-year', '2026');
          await page.waitForSelector('#rules-results .drug-rule');
        }
        const plan = await page.inputValue('#plan');
        await page.click('#extraModes [data-mode=guide]');
        await page.waitForSelector('#guidePlan option', { state: 'attached' });
        await page.selectOption('#guidePlan', { index: 1 });
        assert.equal(await page.inputValue('#plan'), plan);
        await page.locator('#guideBenefits details > summary').first().click();
        await page.waitForSelector('#guideBenefits .benefit-table');
        await check('documents');
        await page.locator('#modes button').first().click();
        await page.click(serviceBook ? '#top-plans' : '#compareThree');
        await page.waitForSelector('#modal[open] #compare-table');
        assert.equal(await page.locator('#compare-table thead th').count(), 4);
        assert.equal(await page.textContent('#compare-table caption'), 'Selected plans · 2027');
        assert.equal(await page.getByRole('rowheader', { name: 'Monthly premium', exact: true }).count(), 1);
        await page.check('#differences');
        assert.ok(await page.locator('#compare-table .different:visible').count());
        await check('comparison');
        if (!serviceBook) {
          await page.click('#sharePicks');
          assert.match(await page.inputValue('#picksUrl'), /TX/);
        }
        await page.keyboard.press('Escape');
        await page.waitForSelector('#modal', { state: 'hidden' });
        if (!serviceBook) {
          await page.waitForSelector('.shopping-results #sideBySide table');
          await page.click('#clearSelection');
        }
        await page.locator('.best .estimate-plan').first().click();
        await page.waitForSelector('#my-benefits .plan-key-stats');
        await check('details');
        await page.click('#household-offline');
        await page.waitForSelector('#modal[open] #transfer-household');
        await page.waitForSelector('#modal #offlineTools summary');
        await page.click('#modal [data-transfer] > summary');
        await page.fill('#modal [data-unlock]', 'example');
        await check('offline');
        await page.keyboard.press('Escape');
        await page.waitForSelector('#modal', { state: 'hidden' });
        await page.click(serviceBook ? '#privacy' : '#privacyLink');
        await page.waitForSelector('#modal[open] .privacy-controls');
        if (!serviceBook) assert.equal(await page.inputValue('#transfer-household [data-unlock]'), '');
        await check('privacy');
        await page.keyboard.press('Escape');
        await page.waitForSelector('#modal', { state: 'hidden' });
        assert.deepEqual(errors, []);
      } finally { await page.close(); }
    }
  }
  console.log('Shared program, guide, drug, comparison, backup and privacy tasks passed');
}

async function exercise(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [], requests = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', r => requests.push(r.url()));
  page.setDefaultTimeout(8000);
  await page.goto(origin + '/tx/harris/');
  await page.waitForSelector('#member-editor:visible');
  await page.fill('#person-name', 'Local123');
  await page.fill('#income', '48123');
  await page.click('#add-person');
  await page.fill('#person-age', '9');
  await page.click('#person-coverage [data-cov=workplace]');
  assert.equal(await page.inputValue('#coveredAges'), '40, 9');
  await page.reload();
  await page.waitForSelector('#member-editor:visible');
  // Reload restores the last edited person, including an unnamed dependent.
  assert.equal(await page.inputValue('#person-age'), '9');
  await page.locator('#people-tabs .person-tab').first().click();
  assert.equal(await page.inputValue('#person-name'), 'Local123');
  assert.equal(await page.inputValue('#income'), '48123');
  assert.equal(await page.inputValue('#coveredAges'), '40, 9');
  await page.click('#open-wizard');
  await page.waitForSelector('#wiz-next');
  await page.click('[data-wiz-preset=family]');
  await page.click('#wiz-next');
  await page.fill('#wiz-income', '48123');
  await page.click('#wiz-next');
  await page.click('#wiz-next');
  assert.doesNotMatch(await page.innerText('#modal'), /Washington|Apple Health/);
  await page.click('#wiz-done');
  assert.equal(await page.inputValue('#coveredAges'), '40, 38, 8, 5');
  await page.click('#privacyLink');
  await page.click('#forget');
  assert.deepEqual(await page.evaluate(() => Object.keys(localStorage)), ['benefitpredict.no_remember']);
  await page.reload();
  await page.waitForSelector('#member-editor:visible');
  assert.equal(await page.inputValue('#income'), '');
  assert.ok(!(await page.isChecked('#remember')));
  await page.fill('#income', '48123');
  assert.deepEqual(await page.evaluate(() => Object.keys(localStorage)), ['benefitpredict.no_remember']);
  for (const url of [...requests, page.url()]) assert.doesNotMatch(url, /Local123|48123|noFederal/);
  await page.selectOption('#state', 'AK');
  await page.selectOption('#state', 'HI');
  await page.waitForSelector('#county:enabled', { state: 'attached' });
  assert.equal(await page.inputValue('#state'), 'HI');
  assert.ok((await page.locator('#county option').allTextContents()).some(v => v.includes('Honolulu')));
  assert.deepEqual(errors, []);
  console.log('Mixed household, wizard, privacy and state switching passed');
  await page.close();
}

async function installation(browser) {
  const path = '/tx/harris/';
  const requests = [];
  async function open(standalone, url, cookies = []) {
    const context = await browser.newContext();
    context.on('request', req => requests.push(req.url()));
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    await context.addCookies(cookies);
    if (standalone) await page.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: true }));
    await page.goto(url);
    await page.waitForSelector('#member-editor:visible');
    return page;
  }
  const page = await open(false, origin + path);
  await page.fill('#income', '55123');
  await page.fill('#person-name', 'TestLocal');
  await page.click('#privacyLink');
  await page.click('#transfer-household summary');
  await page.click('[data-prepare]');
  await page.waitForSelector('link[data-personalized]', { state: 'attached' });
  const start = await page.evaluate(async () => {
    const link = document.querySelector('link[data-personalized]');
    return (await (await fetch(link.href)).json()).start_url;
  });
  assert.ok(start.startsWith(origin + path + '?care#install=v1.'));
  const cookies = await page.context().cookies();
  assert.equal(cookies.length, 1);
  assert.ok(cookies[0].path.startsWith('/wa/transfer-worker.js/'));
  assert.ok(!start.includes(cookies[0].value));
  const ordinary = await open(false, start, cookies);
  assert.equal(await ordinary.inputValue('#person-name'), '');
  assert.ok(!ordinary.url().includes('#'));
  const other = await open(true, start.replace(path, '/ar/benton/'), cookies);
  assert.equal(await other.inputValue('#person-name'), '');
  const app = await open(true, start, cookies);
  assert.equal(await app.inputValue('#income'), '55123');
  assert.equal(await app.inputValue('#person-name'), 'TestLocal');
  assert.equal((await app.context().cookies()).length, 0);
  assert.ok(!app.url().includes('#'));
  for (const url of requests) {
    assert.doesNotMatch(url, /TestLocal|55123|#install|transfer-worker\.js\//);
    assert.ok(!url.includes(cookies[0].value));
  }
  for (const view of [page, ordinary, other, app]) await view.context().close();
  console.log('County-bound installation, standalone restriction, key deletion and request privacy passed');
}

async function releases(browser) {
  const page = await browser.newPage({ viewport: { width: 768, height: 900 } });
  const errors = [], seen = [];
  let corrupt = false;
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(10000);
  // Resolve the same site bytes on a secure preview origin to exercise the
  // public catalog path rather than the development Pages mirror.
  const preview = 'https://preview.invalid';
  await page.route(preview + '/**', async route => {
    const response = await route.fetch({ url: route.request().url().replace(preview, origin) });
    await route.fulfill({ response });
  });
  await page.route('https://data.benefitpredict.org/**', async route => {
    const url = new URL(route.request().url());
    assert.equal(url.search, '');
    seen.push(url.pathname);
    const [, , revision, state, name] = url.pathname.split('/');
    // The split preview also loads national static files from this origin.
    // The local preview server serves those independently of the pricing mirror.
    if (!revision.startsWith('marketplace-')) {
      const response = await route.fetch({ url: origin + url.pathname });
      return route.fulfill({ response, headers: { 'access-control-allow-origin': '*' } });
    }
    const file = revision.startsWith('marketplace-bundle-') ? 'build/broad23/candidate.json' :
      revision.startsWith('marketplace-prices-') ?
        path.join(mirror, 'broad-20261223', 'public', state, name) :
        path.join(mirror, url.pathname.slice('/releases/'.length));
    const body = corrupt ? Buffer.from('{}') : await fs.readFile(file);
    await route.fulfill({ body, headers: { 'access-control-allow-origin': '*' } });
  });
  await page.goto(preview + '/tx/harris/');
  await page.waitForSelector('#cards article');
  assert.ok(seen.some(p => p.endsWith('/TX/catalog.json.gz')));
  assert.ok(!seen.some(p => p.includes('marketplace-prices')));
  assert.ok(await page.isHidden('#release-note'));
  await page.click('[data-mode=estimate]');
  await page.selectOption('#billPlan', '47501TX0040003');
  await page.click('#unit-prices summary');
  await page.waitForFunction(() => document.querySelector('#unit-status').textContent.includes('14,942'));
  await page.fill('#unit-query', '99213');
  await page.click('#unit-search');
  await page.waitForSelector('[data-code-pid]');
  assert.match(await page.innerText('#unit-status'), /Exact plan ID/);
  await page.click('[data-code-pid]');
  const price = await page.inputValue('#unit-value');
  await page.click('#unit-apply');
  assert.ok(Number(price) > 0);
  assert.equal(Number(await page.inputValue('#allowed')), Number(price));
  assert.match(await page.innerText('#rateUsed'), /participation unverified/);
  // A unit outside the original estimator catalog must reach the bill, and
  // a shared block must not disclose the query in its URL.
  await page.fill('#unit-query', 'J1745');
  await page.click('#unit-search');
  await page.waitForSelector('[data-code-pid]');
  assert.match(await page.innerText('#unit-status'), /Exact plan ID/);
  await page.click('[data-code-pid]');
  const expandedPrice = Number(await page.inputValue('#unit-value'));
  assert.ok(expandedPrice > 0);
  await page.click('#unit-apply');
  assert.equal(Number(await page.inputValue('#allowed')), expandedPrice);
  assert.match(await page.innerText('#rateUsed'), /J1745/);
  assert.ok(seen.some(p => /\/TX\/part-\d+\.json\.gz$/.test(p)));
  assert.ok(!seen.some(p => p.includes('J1745')));
  assert.ok(!seen.some(p => p.includes('47501TX0040003')));
  await page.selectOption('#state', 'IL');
  await page.waitForSelector('#county:enabled', { state: 'attached' });
  await page.click('#countyDirectory [data-county="17031"]');
  await page.waitForSelector('#toggleHistorical');
  await page.click('#toggleHistorical');
  await page.click('[data-mode=estimate]');
  await page.selectOption('#billPlan', '11574IL0020030');
  await page.click('#unit-prices summary');
  await page.fill('#unit-query', '99213');
  await page.click('#unit-search');
  await page.waitForSelector('[data-code-pid]');
  assert.match(await page.innerText('#unit-status'), /Historical 2026 · Inferred/);
  corrupt = true;
  await page.goto(preview + '/tx/harris/');
  await page.waitForSelector('#cards article');
  assert.match(await page.innerText('#release-note'), /earlier catalog/);
  await page.click('[data-mode=estimate]');
  await page.click('#unit-prices summary');
  await page.waitForFunction(() => /unavailable/.test(document.querySelector('#unit-status').textContent));
  assert.equal(await page.locator('[data-code-pid]').count(), 0);
  assert.deepEqual(errors, []);
  console.log('Pinned releases, exact and historical inferred joins, cache invalidation and corrupt responses passed');
  await page.close();
}

async function guideFailure(browser) {
  const page = await browser.newPage();
  const errors = [], guides = [];
  page.setDefaultTimeout(10000);
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', r => {
    const url = new URL(r.url());
    if (url.pathname.startsWith('/us/medicaid/')) guides.push(url.pathname);
  });
  await page.route('**/us/medicaid/TX.mjs*', route => route.abort());
  // Finish the failed state import before the county list arrives. A fast
  // catalog can otherwise hide a second import behind a pending request.
  await page.route('**/us/data/TX.json', async route => {
    await page.locator('#medicaidPlans:not([aria-busy]) > p').filter({ hasText: 'guide is unavailable' }).waitFor({ state: 'attached' });
    await route.continue();
  });
  await page.goto(origin + '/tx/harris/');
  await page.waitForSelector('#leader h2');
  await page.click('#medicaidPlans:not([aria-busy]) summary');
  assert.match(await page.innerText('#medicaidPlans'), /guide is unavailable/);
  assert.deepEqual(guides, ['/us/medicaid/TX.mjs']);
  await page.selectOption('#state', 'WA');
  await page.waitForURL(origin + '/wa/');
  await page.waitForSelector('#state option[value="HI"]', {state: 'attached'});
  await page.selectOption('#state', 'HI');
  await page.waitForURL(origin + '/hi/');
  await page.waitForSelector('#medicaidPlans:not([aria-busy]) summary');
  assert.match(await page.textContent('#medicaidPlans'), /Hawaii/);
  assert.deepEqual(guides, ['/us/medicaid/TX.mjs','/us/medicaid/HI.mjs']);
  assert.deepEqual(errors, []);
  await page.close();
  console.log('Single-market guide loading, failure isolation and cross-market navigation passed');
}

async function offlineCounty(browser) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(12000);
  const county = origin + '/tx/harris/';
  const copy = () => page.evaluate(async scope =>
    (await (await caches.open('bp-wa-downloads')).match(scope))?.json(), county);
  try {
    await page.goto(county);
    await page.waitForSelector('#leader h2');
    await page.fill('#person-name', 'LocalOnly5');
    await page.fill('#income', '58321');
    const leader = await page.textContent('#leader h2');
    const range = await page.innerText('#leader .range-labels');
    assert.match(range, /Estimated.*\$/s);
    await page.click('#privacyLink');
    await page.click('#offline-area summary');
    await page.click('[data-save-area]');
    await page.waitForFunction(() => /offline ·|Could not/.test(document.querySelector('#offline-area [role=status]').textContent));
    assert.match(await page.innerText('#offline-area [role=status]'), /saved offline/);
    const before = await copy();
    assert.equal(before.year, 2027);
    const keys = await page.evaluate(async name => (await (await caches.open(name)).keys()).map(r => r.url), before.cache);
    for (const url of keys) {
      assert.ok(url.startsWith(origin + '/'));
      assert.doesNotMatch(url, /LocalOnly5|58321|#|noFederal|care=|transfer-worker\.js\//);
      assert.match(new URL(url).search, /^(?:\?v=[a-f0-9]+)?$/);
    }
    // The worker already controls the page and can bypass request routing.
    await page.evaluate(() => {
      window.liveFetch = window.fetch;
      window.fetch = (url, options) => String(url).endsWith('/us/data/states.json')
        ? Promise.resolve(Response.json({})) : window.liveFetch(url, options);
    });
    await page.click('[data-save-area]');
    await page.waitForSelector('#offline-area [role=status]:has-text("Could not")');
    assert.deepEqual(await copy(), before);
    await page.evaluate(() => { window.fetch = window.liveFetch; });
    await context.setOffline(true);
    await page.reload();
    await page.waitForSelector('#leader h2');
    assert.equal(await page.textContent('#leader h2'), leader);
    assert.equal(await page.innerText('#leader .range-labels'), range);
    assert.equal(await page.inputValue('#person-name'), 'LocalOnly5');
    await page.click('[data-mode=estimate]');
    await page.waitForSelector('#billPlan');
    await page.click('#privacyLink');
    await page.click('#offline-area summary');
    await page.click('[data-remove-area]');
    await page.waitForSelector('#offline-area [role=status]:has-text("Removed")');
    assert.equal(await copy(), undefined);
    assert.deepEqual(errors, []);
    console.log('Offline county calculator, private cache, failed refresh rollback and removal passed');
  } finally { await context.close(); }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    await sameCalculator(browser);
    await careExamples(browser);
    await starterOwnership(browser);
    await premiumQuote(browser);
    await secondaryTools(browser);
    await guideFailure(browser);
    await offlineCounty(browser);
    await exercise(browser);
    await installation(browser);
    if (mirror) await releases(browser);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
