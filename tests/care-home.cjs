// Run against wa_site_r2.py serve, just like browser.cjs.
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN});
  // CI has the static split and WA site cache, but no private build mirrors.
  const cache = new Map();
  async function openPage(options) {
    const page = await browser.newPage(options);
    if (process.env.BP_PUBLIC_CARE) {
      await page.context().route('**/releases/**', async route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin || !/^\/releases\/(care-|workplace-|marketplace-(bundle|prices)-|wa-\d|medicare-)/.test(url.pathname)) {
          return route.fallback();
        }
        if (!cache.has(url.pathname)) {
          cache.set(url.pathname, fetch('https://data.benefitpredict.org' + url.pathname).then(async response => ({
            status: response.status, contentType: response.headers.get('content-type'),
            body: Buffer.from(await response.arrayBuffer())
          })));
        }
        await route.fulfill(await cache.get(url.pathname));
      });
    }
    return page;
  }
  try {
    await require('./home-backup.cjs')(browser, origin);
    const page = await openPage({viewport: {width: 360, height: 800}, reducedMotion: 'reduce'});
    page.setDefaultTimeout(process.env.BP_PUBLIC_CARE ? 30000 : 8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error));
    const seasonal = await openPage({viewport:{width:320,height:720}});
    await seasonal.clock.install({time:new Date('2027-02-01T09:59:00Z')});
    await seasonal.goto(origin);
    const notice = seasonal.locator('#enrollment-notice');
    assert.ok(await notice.isVisible());
    await notice.click();
    assert.equal(new URL(seasonal.url()).hash,'#insurance');
    await seasonal.locator('#insurance h2').waitFor({state:'visible'});
    assert.ok(await seasonal.locator('#insurance h2').evaluate(el => el.getBoundingClientRect().top < innerHeight));
    assert.equal(await seasonal.evaluate(() => document.documentElement.scrollWidth),320);
    await seasonal.clock.fastForward(61000);
    assert.ok(await notice.isHidden());
    await seasonal.reload();
    assert.ok(await notice.isHidden());
    await seasonal.close();
    for (const width of [1280, 390]) {
      const motion = await openPage({viewport:{width,height:850}, reducedMotion:'no-preference'});
      await motion.goto(origin);
      await motion.waitForSelector('#plot:visible');
      const highlight = motion.locator('.explorer h1 + p strong');
      assert.deepEqual(await highlight.evaluate(el => [
        getComputedStyle(el).display, getComputedStyle(el,'::after').content
      ]), ['inline','none']);
      const field = motion.locator('#quotes');
      if (width < 1100) {
        assert.ok(await field.isHidden());
        await motion.click('#popular button[value="73721"]');
        await motion.waitForSelector('#providers button:visible');
        assert.ok(await field.isHidden());
        await motion.fill('#procedure','');
        await motion.waitForSelector('#plot:visible');
      } else {
        assert.ok(await field.isVisible());
        await field.evaluate(el => {
          el.addEventListener('animationstart', e => {
            if (e.target.matches('button.out')) el.dataset.exit = e.animationName;
          });
        });
        const examples = field.locator('button:not(.out)');
        const count = await examples.count();
        // Choose the state of a visible example. State and US samples differ,
        // but that provider's card should survive both changes in place.
        const kept = await examples.first().elementHandle();
        const state = (await kept.evaluate(el => el.querySelector('small').textContent)).split(', ').pop();
        await kept.evaluate(el => { window.keptAnimation = el.getAnimations()[0]; });
        await motion.selectOption('#map-state',state);
        await motion.waitForSelector('#plot:visible');
        assert.ok(await kept.evaluate(el => el.isConnected && !el.inert));
        assert.equal(await kept.evaluate(el => el.getAnimations()[0] === window.keptAnimation),true);
        await motion.click('#map-back');
        await motion.waitForSelector('#sample:text("United States")');
        assert.ok(await kept.evaluate(el => el.isConnected && !el.inert));
        assert.equal(await examples.count(),count);
        await motion.waitForSelector('#quotes .out', {state:'detached'});
        await field.evaluate(el => delete el.dataset.exit);
        await motion.click('#popular button[value="73721"]');
        await motion.waitForSelector('#quotes[data-exit] button:not(.out)', {state:'attached'});
        assert.equal(await field.getAttribute('data-exit'),'discard');
        assert.ok(await examples.count() < count);
        assert.equal(await examples.first().evaluate(el => getComputedStyle(el).animationName),'fly');
        await motion.fill('#procedure','');
        await motion.waitForSelector('#quotes button:not(.out):nth-last-child(12)', {state:'attached'});
        assert.equal(await examples.count(),count);
        assert.equal(await examples.last().evaluate(el => getComputedStyle(el).animationName),'fly');
      }
      await motion.dblclick('#national-map [data-region="TX"] rect');
      await motion.waitForSelector('#national-map.zoomed .state-prices');
      assert.equal(await motion.inputValue('#map-state'),'TX');
      assert.equal(await motion.locator('#national-map path').count(),1);
      assert.match(await motion.innerText('#providers'),/, TX/);
      await motion.click('#map-focus');
      assert.equal(await motion.locator('#national-map path').count(),51);
      await motion.dblclick('#national-map path[data-state="WA"]');
      await motion.waitForSelector('#national-map [data-county="53033"]');
      assert.equal(await motion.locator('#national-map path').count(),39);
      await motion.click('#map-back');
      assert.equal(await motion.inputValue('#map-state'),'');
      await motion.click('#popular button[value="73721"]');
      await motion.click('#compare-household');
      await Promise.all([motion.waitForEvent('domcontentloaded'), motion.click('header .brand')]);
      await motion.waitForSelector('#plot:visible');
      assert.equal(motion.url(),origin+'/');
      assert.equal(await motion.inputValue('#procedure'),'');
      const stats = motion.locator('.overview dl');
      const titles = await stats.locator('dt').allTextContents();
      const totals = await stats.locator('dd').allTextContents();
      await stats.evaluate(el => el.scrollIntoView({block:'center',behavior:'instant'}));
      await motion.waitForFunction(() => {
        const first = document.querySelector('.overview dd');
        return first.hasAttribute('aria-label') && parseInt(first.textContent) > 0;
      });
      const counting = await stats.locator('dd').allTextContents();
      const number = value => parseFloat(value.replaceAll(',', ''));
      assert.ok(number(counting[0]) < number(totals[0]));
      assert.match(counting[titles.indexOf('Searchable prices')], /B\+$/);
      assert.match(counting[titles.indexOf('US coverage')], / \+ DC$/);
      await motion.waitForSelector('.overview dd[aria-label]',{state:'detached'});
      assert.deepEqual(await stats.locator('dd').allTextContents(),totals);
      await motion.goto(origin+'/sources/');
      await motion.click('#loadDirectory');
      await motion.waitForSelector('#matches:text("Showing")');
      assert.equal(await motion.locator('#matches').evaluate(el => getComputedStyle(el).position),'static');
      await motion.click('#guide summary:first-of-type');
      for (const colorScheme of ['light','dark']) {
        await motion.emulateMedia({colorScheme});
        const colors = await motion.locator('#guide dt a').evaluateAll(links =>
          [...new Set(links.map(link => getComputedStyle(link).color))]);
        assert.deepEqual(colors,[await motion.locator('#guide summary').first().evaluate(el => getComputedStyle(el).color)]);
      }
      await motion.close();
    }
    await page.goto(origin);
    await page.waitForSelector('#plot:visible');
    const read = () => page.locator('#plot b').allInnerTexts();
    assert.match(await page.innerText('#sample'),/1,459,657,391 rates/);
    assert.equal((await read())[1],'$147.24');
    assert.equal(await page.locator('.clear-filter:visible').count(),0);
    await page.selectOption('#coverage-scope','work');
    assert.ok(await page.isHidden('#clear-filters'));
    await page.click('#network-scope');
    await page.click('#network-results button:first-child');
    assert.ok(await page.isVisible('#clear-filters'));
    await page.click('[aria-label="Clear network"]');
    assert.equal(await page.inputValue('#coverage-scope'),'work');
    assert.ok(await page.isHidden('[aria-label="Clear network"]'));
    await page.press('[aria-label="Clear coverage"]','Enter');
    assert.ok(await page.isVisible('#coverage-scope:focus'));
    assert.equal(await page.inputValue('#coverage-scope'),'');
    await page.selectOption('#coverage-scope','market');
    await page.waitForSelector('#sample:text("245,823,577 rates")');
    const all = await read();
    await page.fill('#procedure','blood');
    assert.match(await page.innerText('#matches button:first-child'),/85025/);
    const matches = await page.locator('#matches').boundingBox();
    assert.ok(matches.y + matches.height <= (await page.locator('#popular').boundingBox()).y);
    await page.press('#procedure','Escape');
    await page.route('**/US/85025.json', route => route.fulfill({status:404}), {times:1});
    await page.click('#popular button[value="85025"]');
    await page.click('#sample button:text("Retry")');
    await page.waitForSelector('#plot:visible');
    assert.match(await page.innerText('#caption'),/85025/);
    await page.selectOption('#map-state','WA');
    await page.click('#clear-filters');
    assert.equal(await page.locator('.clear-filter:visible').count(),0);
    assert.ok(await page.isHidden('#clear-filters'));
    assert.match(await page.innerText('#caption'),/85025/);
    await page.selectOption('#coverage-scope','market');
    await page.click('#clear-procedure');
    assert.ok(await page.isHidden('#clear-procedure'));
    assert.equal(await page.inputValue('#procedure'),'');
    await page.waitForSelector('#plot:visible');
    assert.equal(await page.getAttribute('header .source-link','href'),'https://github.com/timothycrosley/benefitpredict');
    assert.ok(await page.isVisible('header nav [href="#insurance"]'));
    assert.ok(await page.isHidden('#local-setup'));
    await page.click('#compare-household');
    assert.equal(new URL(page.url()).hash,'#insurance');
    assert.ok(await page.locator('#insurance h2').evaluate(el => el.getBoundingClientRect().top < innerHeight));
    async function choosePlan(id, year = '2027') {
      await page.fill('#plan-search',id);
      await page.selectOption('#plan-year',year);
      assert.equal(await page.locator('#plan-results button').count(),1);
      await page.press('#plan-search','Enter');
      await page.waitForSelector('#plan-picker',{state:'hidden'});
    }
    async function clearPlan() {
      await page.click('#plan');
      await page.click('#plan-clear');
    }
    await page.click('#plan');
    await page.fill('#plan-place','98022');
    assert.equal(await page.locator('#plan-results button').count(),2);
    await page.fill('#plan-place','98101');
    await page.press('#plan-place','Enter');
    await page.waitForSelector('#plan-search:visible');
    assert.ok(await page.locator('#plan-results button').count()>100);
    await page.fill('#plan-search','silver ambetter');
    await page.selectOption('#plan-issuer','Ambetter');
    await page.selectOption('#plan-metal','Silver');
    await page.selectOption('#plan-year','2027');
    assert.ok(await page.locator('#plan-results button').count()>1);
    assert.doesNotMatch(await page.innerText('#plan-results'), /2026|Bronze/);
    await page.fill('#plan-search','nomatches');
    assert.match(await page.innerText('#plan-status'), /No plans/);
    await page.click('#plan-reset');
    await page.keyboard.press('Escape');
    assert.equal(await page.inputValue('#map-state'),'');
    await page.click('#plan');
    await page.selectOption('#plan-state','WA');
    await page.click('#plan-results button:text-is("King County, WA")');
    await choosePlan('61836WA0050008');
    await page.waitForSelector('#sample:text("49,700 rates")');
    assert.equal(await page.inputValue('#map-county'),'53033');
    assert.equal(await page.getAttribute('#local-setup','href'),'./wa/king/');
    await page.click('[aria-label="Clear plan"]');
    assert.ok(await page.isHidden('[aria-label="Clear plan"]'));
    assert.equal(await page.inputValue('#map-county'),'53033');
    await page.click('[aria-label="Clear county"]');
    assert.equal(await page.inputValue('#map-state'),'WA');
    await page.click('[aria-label="Clear state"]');
    await page.waitForSelector('#sample:text("United States")');
    assert.deepEqual(await read(),all);
    assert.equal(await page.inputValue('#procedure'),'');
    assert.match(await page.innerText('#caption'),/All services/i);
    const tables = await page.evaluate(async () =>
      (await fetch('/releases/' + document.documentElement.dataset.careRelease + '/US/all.json')).json());
    const published = tables.negotiated;
    assert.equal(await page.locator('.price-stats').count(),0);
    const metrics = await page.locator('.overview dl div').evaluateAll(items =>
      Object.fromEntries(items.map(el => [el.querySelector('dt').innerText, el.querySelector('dd').innerText])));
    assert.equal(Object.keys(metrics).length, 12);
    const states = Object.values(require('../scripts/combined_coverage.json').states);
    assert.equal(metrics['2027 Marketplace plans'],
      states.reduce((sum, row) => sum + row.plans, 0).toLocaleString('en-US'));
    const market = require('../scripts/care_release.json').stats;
    const work = require('../scripts/workplace_release.json').summary.workplace;
    const billions = n => (Math.floor(n / 1e7) / 100).toFixed(2);
    assert.equal(metrics['Searchable prices'],
      billions(Object.values(work).reduce((sum, n) => sum + n, market.total)) + 'B+');
    const negotiated = billions(market.negotiated + work.negotiated);
    assert.equal(metrics['Negotiated rates'], negotiated + 'B+');
    assert.ok((await page.innerText('.explorer h1 + p')).includes(negotiated + ' billion'));
    assert.ok(await page.isHidden('#local-comparison'));
    const formatted = x => [x.low,x.mid,x.high].map(v => (v/100).toLocaleString('en-US',
      {style:'currency',currency:'USD',minimumFractionDigits:v%100 ? 2 : 0}));
    assert.deepEqual(all,formatted(published.US));
    assert.ok(published.US.count > published.US.rows.length);
    await page.click('.values button:last-child');
    assert.equal(await page.innerText('#providers button:first-child b'),all[2]);
    await page.click('#providers button:first-child');
    assert.match(await page.innerText('#rate-service'),/Lenmeldy gene therapy · J3391/i);
    assert.match(await page.innerText('#rate-heading'),/Fred Hutchinson/);
    assert.equal(await page.innerText('#rate-unit'),'per treatment');
    assert.match(await page.innerText('#rate-summary'),/metachromatic leukodystrophy/);
    assert.equal(await page.locator('#rate-references a').count(),2);
    await page.click('#compare-rate');
    await page.waitForSelector('#sample:text("United States")');
    assert.equal((await read())[2],all[2]);
    await page.fill('#procedure','gene therapy');
    await page.press('#procedure','Enter');
    await page.waitForSelector('#plot:visible');
    assert.match(await page.innerText('#caption'),/J3391/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth),360);
    await page.click('#popular button[value=""]');
    await page.waitForSelector('#plot:visible');
    await page.waitForSelector('#national-map:visible');
    assert.equal(await page.locator('#national-map path[data-state]').count(),51);
    assert.equal(await page.locator('#national-map .covered').count(),51);
    // New national coverage includes services formerly routed exclusively to WA.
    const service = async code => page.evaluate(async code =>
      (await fetch('/releases/' + document.documentElement.dataset.careRelease + '/US/' + code + '.json')).json(),code);
    const labels = await service('LABELS');
    const indexed = Object.keys(labels.codes).length;
    assert.ok(indexed > 19000);
    assert.ok((await page.textContent('.overview details')).includes(indexed.toLocaleString('en-US')));
    const injection = (await service('J2470')).negotiated;
    await page.fill('#procedure','pantoprazole');
    await page.press('#procedure','Enter');
    await page.waitForSelector('#caption:has-text("J2470"):has-text("Negotiated rates")');
    assert.deepEqual(await read(),formatted(injection.US));
    await page.click('#providers button:first-child');
    assert.match(await page.innerText('#rate-service'),/Pantoprazole injection · J2470/i);
    assert.equal(await page.innerText('#rate-unit'),'per 40 mg');
    await page.keyboard.press('Escape');
    const gene = (await service('J3391')).negotiated;
    assert.ok(gene.US.count > gene.WA.count);
    await page.fill('#procedure','J3391');
    await page.press('#procedure','Enter');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),formatted(gene.US));
    await page.click('#popular button[value=""]');
    await page.waitForSelector('#plot:visible');
    for (const state of ['CA','TX','CO','HI','MD','DC']) {
      await page.selectOption('#map-state',state);
      await page.waitForSelector('#plot:visible');
      assert.equal((await page.innerText('#context')).includes('Historical prices only'),['MD','DC'].includes(state));
      assert.ok(published[state].count > 0);
      assert.deepEqual(await read(),formatted(published[state]));
    }
    await page.selectOption('#map-county','11001');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),formatted(published.DC));
    await page.click('#plan');
    await choosePlan('94506DC0390001','2026');
    await page.waitForSelector('#plot:visible');
    assert.match(await page.innerText('#context'), /Historical 2026 plan/);
    const dc = await service('11001/all');
    const network = dc.plans['2026/94506DC0390001'][0];
    assert.deepEqual(await read(),formatted(dc[network].negotiated));
    await page.click('#popular button[value="99213"]');
    await page.waitForSelector('#plot:visible');
    assert.match(await page.innerText('#providers'),/, DC/);
    await page.click('#map-back');
    await page.click('#popular button[value=""]');
    await page.waitForSelector('#plot:visible');
    for (const state of ['CT','ME','NH','MA']) {
      await page.selectOption('#map-state',state);
      await page.waitForSelector('#plot:visible');
      assert.deepEqual(await read(),formatted(published[state]));
      assert.equal((await page.innerText('#context')).includes('Historical prices only'),state !== 'NH');
      await page.selectOption('#price-type','fee');
      await page.waitForSelector('#plot:visible');
      assert.deepEqual(await read(),formatted(tables.fee[state]));
      assert.equal(await page.getAttribute('#national-map .chosen','data-kind'),'fee');
      assert.match(await page.innerText('#providers'),/Fee schedule/i);
      await page.click('[aria-label="Clear price type"]');
    }
    await page.selectOption('#price-type','facility');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),formatted(tables.facility.MA));
    await page.selectOption('#map-county','25005');
    await page.waitForSelector('#sample:text("Bristol County")');
    assert.match(await page.innerText('#caption'),/Facility only/i);
    await page.click('#plan');
    await choosePlan('31779MA0110001','2026');
    await page.waitForSelector('#sample:text("No matching prices")');
    assert.equal(await page.inputValue('#map-county'),'25005');
    assert.match(await page.innerText('#context'),/31779MA0110001.*Inferred match/);
    await page.selectOption('#price-type','');
    await page.waitForSelector('#plot:visible');
    assert.match(await page.innerText('#caption'),/Negotiated rates/i);
    await clearPlan();
    await page.click('#map-back');
    await page.selectOption('#map-state','WA');
    await page.selectOption('#price-type','fee');
    await page.waitForSelector('#sample:text("No matching")');
    assert.equal(await page.isVisible('#plot'),false);
    await page.selectOption('#price-type','');
    await page.waitForSelector('#plot:visible');
    await page.click('#map-back');
    await page.click('#national-map path[data-state="WA"]');
    assert.equal(await page.inputValue('#map-state'),'WA');
    assert.equal(await page.locator('#map-county option').count(),40);
    await page.waitForSelector('#sample:text("Washington · Before insurance")');
    assert.deepEqual(await read(),formatted(published.WA));
    assert.match(await page.innerText('#providers'),/, WA/);
    const washington = await read();
    assert.ok(await page.locator('#map-note button').count());
    await page.selectOption('#map-state','TX');
    await page.waitForSelector('#sample:text("Texas · Before insurance")');
    assert.notDeepEqual(await read(),washington);
    await page.dblclick('#national-map path[data-state="WA"]');
    await page.click('#national-map [data-area="53033"]');
    await page.waitForSelector('#rate-map .mapPrice');
    const markers = page.locator('#rate-map circle');
    const totalPins = await markers.count();
    assert.ok(totalPins > 1);
    await page.locator('#rate-map .mapPrice').first().dblclick();
    await page.waitForSelector('#rate-map .mapPrice');
    assert.equal(await markers.count(),1);
    assert.ok(await page.inputValue('#map-point'));
    await page.selectOption('#map-point','');
    await page.waitForSelector('#rate-map .mapPrice');
    assert.equal(await markers.count(),totalPins);
    assert.equal(await page.inputValue('#map-county'),'53033');
    // Independent Parquet checks for the pinned WA 2026.12.16.2 release.
    assert.match(await page.innerText('#sample'), /5,205,608 rates/);
    assert.deepEqual(await read(), ['$0.20','$119.43','$10,586,750']);
    await page.click('#map-back');
    await page.waitForSelector('#national-map:visible');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),all);
    await page.setViewportSize({width:1099,height:800});
    assert.ok(await page.isHidden('#quotes'));
    await page.setViewportSize({width:1100,height:800});
    const examples = page.locator('#quotes button:not(.out)');
    assert.ok(new Set(await examples.locator('span').allTextContents()).size > 1);
    const example = examples.first();
    const place = await example.locator('small').innerText();
    const price = await example.locator('b').innerText();
    await example.click();
    assert.equal(await page.innerText('#rate-price'), price);
    assert.ok((await page.innerText('#rate-location')).includes(place));
    await page.click('#compare-rate');
    await page.setViewportSize({width:360,height:800});
    await page.waitForSelector('#plot:visible');
    await page.click('#popular button[value="73721"]');
    await page.waitForSelector('#sample:text("United States")');
    const initial = await read();
    assert.notDeepEqual(initial,all);
    await page.click('.values button:last-child');
    assert.equal(await page.innerText('#providers button:first-child b'),initial[2]);
    await page.press('.scale','Home');
    assert.equal(await page.innerText('#providers .picked b'),initial[0]);
    await page.click('.scale');
    await page.click('#providers .picked');
    assert.ok(await page.isVisible('#rate-detail'));
    await page.keyboard.press('Escape');
    await page.fill('#provider-filter','nonexistent-location');
    assert.match(await page.innerText('#providers'),/No matches/);
    await page.fill('#provider-filter','');
    await page.click('#more-rates');
    assert.equal(await page.locator('#providers button').count(),15);
    await page.click('#where');
    await page.fill('#area', '98022');
    assert.equal(await page.locator('#counties button').count(), 3);
    await page.fill('#area', '98101');
    await page.press('#area', 'Enter');
    await page.waitForSelector('#sample:text("King County")');
    await page.waitForSelector('#rate-map .mapPrice');
    assert.match(await page.innerText('#map-note'), /city centers/);
    await page.locator('#rate-map .mapPrice').first().click();
    assert.ok(await page.inputValue('#map-point'));
    assert.match(await page.innerText('#map-status'), /from/);
    await page.selectOption('#map-point','');
    await page.click('#price-view [aria-label="Zoom in"]');
    assert.equal(await page.isEnabled('#price-view [aria-label="Zoom out"]'), true);
    await page.click('#price-view [aria-label="Fit all matches"]');
    const local = await read();
    const pair = page.locator('#local-comparison');
    assert.match(await pair.innerText(),/Knee MRI.*\$129.51 apart/);
    assert.equal(await pair.locator('button').count(),2);
    await pair.locator('button').first().click();
    assert.equal(await page.innerText('#rate-price'),'$450.70');
    await page.keyboard.press('Escape');
    assert.deepEqual(local,['$121.11','$398.94','$1,039.54']);
    assert.notDeepEqual(local, initial);
    await page.click('#plan');
    await choosePlan('61836WA0050008');
    await page.waitForSelector('#plot:visible');
    const filtered = await read();
    assert.match(await page.innerText('#sample'),/before deductibles, copays or coinsurance/);
    assert.equal(await page.innerText('#middle'),'Median');
    assert.equal(await page.innerText('#plan'),'Ambetter ▾');
    assert.equal(await page.locator('.values .share').count(),0);
    assert.ok(await page.isVisible('#compare-household'));
    assert.ok(await page.evaluate(() => document.querySelector('#hint').getBoundingClientRect().top <
      document.querySelector('#compare-household').getBoundingClientRect().top));
    assert.deepEqual(filtered,['$290.14','$397.58','$594.78']);
    assert.notDeepEqual(local, filtered);
    await clearPlan();
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),local);
    // 87880 is searchable but missing from WA's preset service book. Two
    // plans sharing a network must not double its weight in the county median.
    const files = {
      index: { codes: {87880:'micro'}, groups: {micro:{part:'part-n'}},
        networks: {a:{}, b:{}} },
      'king/plans': {2027:{plans:[
        {id:'61836WA0050008', network:'a'}, {id:'61836WA0050016', network:'a'},
        {id:'53732WA0790024', network:'b'},
      ]}, providers:[['Example','Seattle',1]]},
      'king/part-n': {87880:[
        [0,'a','negotiated','lab','',[1000,1500]],
        [0,'b','negotiated','lab','',[3000]],
      ]},
    };
    for (const [path, json] of Object.entries(files)) {
      await page.route('**/releases/' + require('../scripts/care_release.json').wa + '/WA/' + path + '.json.gz', route => route.fulfill({json}));
    }
    await page.click('#where');
    await page.fill('#area','98101');
    await page.press('#area','Enter');
    await page.fill('#procedure','strep');
    await page.press('#procedure','Enter');
    await page.waitForSelector('#sample:text("3 rates")');
    await page.waitForSelector('#rate-map circle');
    assert.equal(await page.locator('#rate-map circle').count(),1);
    assert.match(await page.locator('#rate-map .mapPrice').first().textContent(),/Seattle.*\$10/);
    assert.deepEqual(await read(), ['$10','$15','$30']);
    await page.click('#plan');
    await page.check('#plan-priced');
    assert.equal(await page.locator('#plan-results button').count(),3);
    await choosePlan('61836WA0050008');
    await page.waitForSelector('#sample:text("2 rates")');
    assert.deepEqual(await read(), ['$10','$12.50','$15']);
    await clearPlan();
    await page.waitForSelector('#sample:text("3 rates")');
    await page.click('[aria-label="Clear ZIP"]');
    assert.equal(await page.inputValue('#map-state'),'');
    await page.unrouteAll();
    await page.click('#popular button[value=""]');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),all);
    await page.click('#popular button[value="73721"]');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),initial);
    await page.waitForSelector('#national-map:visible');
    await page.selectOption('#map-state','CA');
    await page.selectOption('#map-county','06037');
    await page.waitForSelector('#sample:text("Los Angeles County")');
    assert.match(await page.innerText('#providers button:first-child'),/Network price/);
    assert.match(await page.innerText('#providers button:first-child'),/provider scope unverified/);
    assert.equal((await read())[0],'$131.92');
    await page.selectOption('#map-state','TN');
    await page.selectOption('#map-county','47037');
    await page.waitForSelector('#rate-map circle');
    assert.match(await page.innerText('#map-note'),/city centers/);
    assert.equal(await page.inputValue('#map-county'),'47037');
    await page.waitForSelector('#rate-map circle');
    assert.match(await page.innerText('#providers'),/, TN/);
    await page.selectOption('#map-point',{index:1});
    const city = await page.inputValue('#map-point');
    assert.ok(city && (await page.innerText('#providers')).toLowerCase().includes(city));
    await page.click('#map-toggle');
    assert.equal(await page.isVisible('#price-view'),false);
    await page.fill('#procedure','85025');
    await page.press('#procedure','Enter');
    assert.match(await page.innerText('#caption'),/85025/);
    const saved = JSON.stringify({activePersonId:'b', people:[
      {id:'a', name:'Taylor', selectedPlan:{kind:'market',year:2027,id:'12435WA0010001'}},
      {id:'b', name:'Alex', progressByYear:{2027:{paid:1890,met:1450}}, selectedPlan:{kind:'market',year:2027,id:'61836WA0050008'}},
    ]});
    const key = 'benefitpredict.wa.king.v2';
    await page.evaluate(([k,v]) => localStorage.setItem(k,v), [key,saved]);
    await page.reload();
    await page.waitForSelector('#context:text("Using saved plan")');
    await page.waitForSelector('#plot:visible');
    assert.match(await page.innerText('#sample'), /49,700 rates/);
    assert.deepEqual(await read(),['$1','$105.36','$5,120.72']);
    await page.click('#popular button[value="73721"]');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),filtered);
    assert.match(await page.innerText('#person option:checked'),/Alex/);
    assert.ok(await page.isHidden('#compare-household'));
    assert.equal(await page.getAttribute('#household-link','href'),'./wa/king/');
    assert.match(await page.innerText('#share-note'),/1,450 deductible met/);
    assert.deepEqual(await page.locator('.values .share').allTextContents(),
      ['You pay ≈ $58.03','You pay ≈ $79.52','You pay ≈ $118.96']);
    await page.click('#providers button:first-child');
    assert.equal(await page.innerText('#member-amount'),'You pay ≈ $58.03');
    await page.check('#outside');
    assert.equal(await page.innerText('#member-amount'),'You pay ≈ $290.14');
    await page.click('#dismiss');
    assert.match(await page.innerText('#providers button:first-child'),/Out of network/);
    await page.click('#providers button:first-child');
    await page.uncheck('#outside');
    assert.equal(await page.innerText('#member-amount'),'You pay ≈ $58.03');
    await page.click('#dismiss');
    await page.selectOption('#person','1');
    await page.waitForSelector('#sample:text("No matching prices")');
    assert.equal(await page.isVisible('#plot'),false);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth),360);
    await page.click('[aria-label="Clear household selection"]');
    await page.waitForSelector('#plot:visible');
    assert.equal(await page.inputValue('#coverage-scope'),'');
    assert.notDeepEqual(await read(),initial);
    await page.selectOption('#coverage-scope','market');
    await page.waitForSelector('#plot:visible');
    assert.deepEqual(await read(),initial);
    assert.equal(await page.evaluate(k => localStorage.getItem(k), key),saved);
    assert.ok(await page.isVisible('#compare-household'));
    assert.equal(await page.locator('.values .share').count(),0);
    // The plan service book treats a home sleep study as a diagnostic test.
    await page.evaluate(k => localStorage.setItem(k,JSON.stringify({people:[{
      name:'Riley',selectedPlan:{kind:'market',year:2026,id:'38498WA0320010'}
    }]})),key);
    await page.reload();
    await page.waitForSelector('#context:text("Using saved plan")');
    await page.fill('#procedure','95806');
    await page.press('#procedure','Enter');
    await page.waitForSelector('.values .share');
    assert.equal(await page.inputValue('#care-benefit'),'xray');
    await page.fill('#provider-filter','Optum Care Washington');
    await page.click('#providers button:first-child');
    assert.match(await page.innerText('#rate-location'),/Bothell/);
    assert.equal(await page.innerText('#rate-price'),'$216.79');
    assert.equal(await page.innerText('#member-amount'),'You pay ≈ $30');
    await page.click('#change-benefit');
    await page.selectOption('#care-benefit','specialist');
    await page.waitForSelector('#share-note:text("Specialist")');
    await page.fill('#procedure','Ozempic');
    await page.click('#matches button:text("Ozempic 1 mg weekly")');
    await page.waitForSelector('#plan-visit:visible');
    assert.match(await page.innerText('#plan-visit'),/You pay ≈ .60/);
    assert.ok(await page.isHidden('#plot'));
    await page.click('#popular button[value="73721"]');
    await page.waitForSelector('#plot:visible');
    assert.ok(await page.isHidden('#plan-visit'));
    assert.equal(await page.inputValue('#care-benefit'),'imaging');
    await page.evaluate(() => localStorage.setItem('benefitpredict.no_remember','1'));
    await page.reload();
    await page.waitForSelector('#plot:visible');
    assert.equal(await page.isVisible('#person'),false);
    await page.evaluate(() => localStorage.clear());
    await page.goto(origin+'/tn/davidson/');
    await page.click('#leader button.secondary');
    await page.waitForSelector('#my-plan #selected-plan-banner');
    const plan = await page.inputValue('#plan');
    await page.fill('#paid','789');
    await page.click('#metField summary');
    await page.fill('#met','456');
    await page.reload();
    await page.waitForSelector('#leader button.secondary');
    assert.equal(await page.inputValue('#paid'),'789');
    assert.equal(await page.inputValue('#met'),'456');
    await page.fill('#person-name','Alex');
    await page.click('#add-person');
    await page.fill('#person-name','Taylor');
    assert.equal(await page.inputValue('#paid'),'');
    await page.click('#leader button.secondary');
    await page.waitForSelector('#my-plan #selected-plan-banner');
    await page.fill('#paid','125');
    await page.selectOption('#spending-member','0');
    assert.equal(await page.inputValue('#paid'),'789');
    await page.evaluate(() => localStorage.setItem('benefitpredict.wa.king.v2', JSON.stringify({
      people:[{id:'p1',name:'Alex',age:40}]
    })));
    await page.goto(origin);
    await page.waitForSelector('#context:text("Using saved plan")');
    assert.ok((await page.getAttribute('#plan','title')).includes(plan));
    assert.ok(await page.isHidden('#compare-household'));
    await page.click('#popular button[value="99213"]');
    await page.waitForSelector('.values .share');
    assert.match(await page.innerText('#share-note'),/Primary care.*789 paid.*456 deductible met/);
    await page.selectOption('#person','1');
    await page.waitForSelector('#share-note:text("125 paid")');
    const menu = page.locator('#household-menu');
    await menu.locator('summary').click();
    assert.equal(await menu.locator('#household-members button').count(),3);
    const duplicate = menu.getByRole('button',{name:/Remove Alex.*King County/});
    page.once('dialog',dialog => dialog.dismiss());
    await duplicate.click();
    assert.equal(await menu.locator('#household-members button').count(),3);
    page.once('dialog',dialog => {
      assert.match(dialog.message(), /last member/);
      dialog.accept();
    });
    await duplicate.click();
    assert.equal(await menu.locator('#household-members button').count(),2);
    assert.equal(await page.evaluate(() => localStorage.getItem('benefitpredict.wa.king.v2')),null);
    page.once('dialog',dialog => dialog.accept());
    await menu.getByRole('button',{name:/Remove Alex.*Davidson/}).click();
    assert.equal(await menu.locator('#household-members button').count(),1);
    await menu.getByRole('link',{name:/Taylor/}).click();
    await page.waitForSelector('#leader button.secondary');
    assert.equal(await page.inputValue('#person-name'),'Taylor');
    assert.equal(await page.inputValue('#paid'),'125');
    assert.deepEqual(errors,[]);
    console.log('Care homepage filters, households, privacy and plan handoff passed');
  } finally {
    await browser.close();
  }
})();
