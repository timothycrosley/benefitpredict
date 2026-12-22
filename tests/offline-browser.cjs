// Run against the same static server and Playwright installation as browser.cjs.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const {pathToFileURL} = require('node:url');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'bp-test-'));
  const context = await browser.newContext({viewport:{width:375,height:820}});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(8000);
  try {
    const quotes = [];
    for (const region of ['WA','NE','AR']) {
      const wa = region === 'WA', matched = region === 'AR';
      await page.goto(origin + (wa ? '/wa/king/' : matched ? '/us/#AR/05007/2027/70525AR0070264' : '/us/#NE/31019'));
      if (wa) {
        await page.click('#toggle-filters');
        await page.waitForSelector('#insurer');
        await page.selectOption('#insurer','regence');
        await page.waitForSelector('.best .estimate-plan');
        await page.click('.best .estimate-plan');
        await page.fill('#paid','2512.47');
        await page.click('[data-mode=have]');
      } else {
        await page.click('[data-mode=estimate]');
        if (matched) await page.selectOption('#billPlan','70525AR0070264');
        await page.fill('#paid','2512.47');
      }
      if (wa) {
        await page.fill('#have-q', 'knee MRI');
        await page.locator('#have-picker .options button').first().click();
        await page.waitForSelector('#eob header h2:text("Knee MRI")');
      } else {
        await page.fill('#findPrice','73721');
        await page.click('#priceChoices button');
      }
      const expected = await page.innerText(wa ? '#eob .owe strong' : '#bill .billLine:last-child strong');
      if (wa) await page.click('[data-mode=plan]');
      await page.click('#offlineTools summary');
      const [download] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
      const file = path.join(dir, download.suggestedFilename());
      await download.saveAs(file);
      const html = await fs.readFile(file,'utf8');
      assert.ok(!html.includes('2512.47'));
      assert.ok(!html.includes('src="./app.js"'));
      console.log('Exported', download.suggestedFilename(), html.length, expected);
      await page.click('[data-offline=save]');
      await page.waitForSelector('#offlineStatus a');
      const link = await page.locator('#offlineStatus a').getAttribute('href');
      quotes.push({file,link,expected,wa,matched});
    }
    await page.goto(origin + '/us/#TX/48201');
    await page.click('[data-mode=estimate]');
    await page.selectOption('#billPlan','40220TX0080015');
    await page.fill('#findPrice','MS-DRG 807');
    await page.click('#priceChoices button');
    await page.click('#groupPrices summary');
    await page.locator('#groupPrices select').first().selectOption('MS-DRG-807-HOSP');
    await page.check('#groupContactOnly');
    await page.fill('#groupPrices input[type=search]', 'CHASEWOOD PARK');
    assert.equal(await page.getAttribute('#groupPrices .groupOffice a','href'),'tel:+18325345000');
    await page.locator('#groupPrices button').filter({hasText:/LUKES/i}).first().click();
    const expectedTX = await page.innerText('#bill .billLine:last-child strong');
    assert.match(expectedTX,/^\$[0-9]/);
    await page.click('#offlineTools summary');
    const [txDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const txFile = path.join(dir, txDownload.suggestedFilename());
    await txDownload.saveAs(txFile);
    const localOffices = [];
    for (const [county, plan, clinic, price, evidence, code = "99213"] of [
      ['CA/06001','70285CA1250001','1417294232',140.80,'Blue Shield of California · PPO','99203-UC'],
      ['CA/06001','70285CA8040006','1417294232',160.68,'Blue Shield of California · HMO','99203-UC'],
      ['GA/13003','49046GA0700001','1518062199',72.87,'Anthem · Fee schedule'],
      ['MD/24003','72545MD0010002','1891756359',88.29,'Wellpoint · Fee schedule','90834'],
      ['MI/26005','74917MI0020005','CRYSTAL LAKE CLINIC',76.42,'Issuer and network match'],
      ['MI/26011','74917MI0020017','McLaren Bay Region',76.42,'Issuer and network match'],
      ['LA/22001','97176LA0340010','Acadia Total Health',72.24,'Plan ID match'],
      ['TX/48201','47501TX0030001','1225018112',95.19,'Wellpoint · Fee schedule'],
      ['FL/12011','44228FL0040001','1689779472',34.29,'Wellpoint · Fee schedule'],
      ['ID/16001','61589ID2360081','A Balanced Life Experience',119.98,'Plan ID match','90834'],
      ['ID/16001','61589ID2360092','Boise Family Medicine',170.37,'Plan ID match'],
    ]) {
      // Reload so that opening a second county exercises a fresh plan and price lookup.
      await page.goto('about:blank');
      await page.goto(origin + '/us/#' + county);
      if (county === 'CA/06001') await page.fill('#zip', '94501');
      if (county === 'TX/48201' && await page.isVisible('#zip')) await page.fill('#zip', '77002');
      await page.click('[data-mode=estimate]');
      await page.selectOption('#billPlan', plan);
      await page.fill('#findPrice',code);
      await page.locator('#priceChoices button').filter({hasText:/McLaren|Louisiana Blue|Blue Cross of Idaho|Wellpoint|Anthem|Blue Shield of California/}).first().click();
      await page.click('#groupPrices summary');
      await page.locator('#groupPrices select').first().selectOption(code);
      await page.fill('#groupPrices input[type=search]',clinic);
      await page.locator('#groupPrices button').filter({hasText:clinic}).first().click();
      const owe = await page.innerText('#bill .billLine:last-child strong');
      await page.click('#offlineTools summary');
      const [download] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
      const file = path.join(dir, download.suggestedFilename());
      await download.saveAs(file);
      localOffices.push({file,clinic,price,evidence,owe,code});
      if (plan === '70285CA1250001') {
        await page.click('#addVisit');
        await page.waitForSelector('#basket p');
        assert.match(await page.innerText('#basket'), /Provider prices matched on [1-9]/);
        while (await page.isVisible('#more')) await page.click('#more');
        const cards = await page.textContent('#cards');
        assert.match(cards, /PPO · \$140\.80 per visit/);
        assert.match(cards, /HMO · \$160\.68 per visit/);
        assert.match(cards, /Provider price unverified/);
        if (await page.isHidden('#saveLocal')) await page.click('#saved summary');
        await page.click('#saveLocal');
        await page.click('#openLocal');
        await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('reopened'));
        assert.match(await page.innerText('#basket'), /Provider prices matched on [1-9]/);
        await page.click('#eraseLocal');
      }
    }
    await page.goto('about:blank');
    // One HIOS product, two local networks, distinct rates for the same visit.
    await page.goto(origin + '/us/#IA/19011');
    await page.click('[data-mode=estimate]');
    const wellmarkFiles = [];
    for (const [id, name] of [['25896IA0370003','Iowa HMO'],['25896IA0370010','UnityPoint Health']]) {
      await page.selectOption('#billPlan',id);
      await page.fill('#findPrice','99213');
      await page.locator('#priceChoices button').filter({hasText:name}).first().waitFor();
      const choices = await page.innerText('#priceChoices');
      assert.ok(!choices.includes(name === 'Iowa HMO' ? 'UnityPoint Health' : 'Iowa HMO'));
      if (!await page.locator('#offlineTools').evaluate(el => el.open)) await page.click('#offlineTools summary');
      const [download] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
      const file = path.join(dir,download.suggestedFilename());
      await download.saveAs(file);
      wellmarkFiles.push(file);
    }
    await page.goto(origin + '/us/#NY/36055');
    await page.click('[data-mode=estimate]');
    await page.selectOption('#billPlan','78124NY0880001');
    await page.fill('#findPrice','99213');
    await page.locator('#priceChoices button').first().click();
    await page.click('#groupPrices summary');
    await page.locator('#groupPrices select').first().selectOption('99213');
    await page.fill('#groupPrices input[type=search]', 'INTERNAL MEDICINE GROUP');
    await page.locator('#groupPrices button').filter({hasText:/INTERNAL MEDICINE GROUP/}).first().click();
    const expectedExcellus = await page.innerText('#bill .billLine:last-child strong');
    await page.click('#offlineTools summary');
    const [excellusDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const excellusFile = path.join(dir, excellusDownload.suggestedFilename());
    await excellusDownload.saveAs(excellusFile);
    await page.goto(origin + '/us/#NY/36055');
    await page.click('[data-mode=estimate]');
    await page.selectOption('#billPlan','56184NY0140030');
    await page.fill('#findPrice','73721');
    await page.waitForSelector('#priceChoices button:has-text("MVP Health Care")');
    assert.match(await page.innerText('#priceChoices'), /MVP Health Care · Fee schedule/);
    await page.fill('#findPrice','99213');
    await page.locator('#priceChoices button').first().click();
    await page.click('#groupPrices summary');
    await page.locator('#groupPrices select').first().selectOption('99213');
    await page.fill('#groupPrices input[type=search]', '1841745213');
    await page.locator('#groupPrices button').filter({hasText:/1841745213/}).first().click();
    const expectedMVP = await page.innerText('#bill .billLine:last-child strong');
    await page.click('#offlineTools summary');
    const [mvpDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const mvpFile = path.join(dir, mvpDownload.suggestedFilename());
    await mvpDownload.saveAs(mvpFile);
    await page.goto(origin + '/us/#VA/51059');
    await page.fill('#zip','22003');
    await page.waitForSelector('#historicalGate:not([hidden])');
    await page.click('#toggleHistorical');
    await page.click('[data-mode=estimate]');
    await page.selectOption('#billPlan','41921VA0020012');
    await page.click('#referencePrices summary');
    await page.waitForSelector('#referencePrices .referencePrice');
    assert.match(await page.innerText('#referencePrices'), /Allowed price/);
    assert.doesNotMatch(await page.innerText('#referencePrices'), /You could owe/);
    await page.click('#showReferenceMap');
    await page.waitForSelector('#referenceMap circle');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.click('#offlineTools summary');
    const [priceDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const priceFile = path.join(dir, priceDownload.suggestedFilename());
    await priceDownload.saveAs(priceFile);
    await page.goto(origin + '/us/#NC/37183');
    await page.click('[data-mode=estimate]');
    await page.selectOption('#billPlan','11512NC0390001');
    await page.fill('#findPrice','99213');
    await page.click('#priceChoices button');
    await page.click('#groupPrices summary');
    await page.locator('#groupPrices select').first().selectOption('99213');
    await page.fill('#groupPrices input[type=search]', 'NPI ');
    const row = page.locator('#groupPrices button').filter({hasText:/NPI \d{10}/}).first();
    const npi = (await row.innerText()).match(/NPI (\d{10})/)[1];
    await row.click();
    const expectedNC = await page.innerText('#bill .billLine:last-child strong');
    await page.click('#offlineTools summary');
    const [ncDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const ncFile = path.join(dir, ncDownload.suggestedFilename());
    await ncDownload.saveAs(ncFile);
    await page.goto(origin + '/us/#NY/36001');
    await page.click('[data-mode="estimate"]');
    await page.selectOption('#billPlan','94788NY0280129');
    const checkOffice = async () => {
      await page.click('#hospitalPrices summary');
      const text = await page.innerText('#hospitalPrices');
      assert.match(text, /CDPHP office fees · plan match unverified/);
      assert.match(text, /CDPHP fee schedule/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    };
    await checkOffice();
    await page.click('#offlineTools summary');
    const [nyDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const nyFile = path.join(dir, nyDownload.suggestedFilename());
    await nyDownload.saveAs(nyFile);
    await page.goto(origin + '/us/#VT/50001');
    await page.click('[data-mode=estimate]');
    await page.selectOption('#billPlan','VT27-14');
    async function checkReferences() {
      await page.click('#hospitalPrices summary');
      await page.selectOption('#hospitalService', 'Knee MRI · 73721');
      const references = await page.innerText('#hospitalPrices');
      assert.match(references, /MVP · Commercial/);
      assert.match(references, /Facility charges/);
      assert.match(references, /Professional charges/);
      assert.doesNotMatch(references, /BCBS/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    await checkReferences();
    await page.click('#offlineTools summary');
    const [vtDownload] = await Promise.all([page.waitForEvent('download'), page.click('[data-offline=download]')]);
    const vtFile = path.join(dir, vtDownload.suggestedFilename());
    await vtDownload.saveAs(vtFile);
    await context.setOffline(true);
    for (const {file,clinic,price,evidence,owe,code} of localOffices) {
      await page.goto(pathToFileURL(file).href);
      await page.fill('#query',code);
      await page.locator('#matches button').first().click();
      await page.fill('#groupSearch',clinic);
      await page.selectOption('#site',{index:1});
      assert.equal(Number(await page.inputValue('#price')), price);
      assert.ok((await page.innerText('#source')).includes(evidence));
      if (clinic === "Boise Family Medicine") assert.match(await page.innerText("#source"), /Published fee schedule/);
      assert.equal(await page.innerText('#owe'),owe);
      if (code.endsWith('-UC')) assert.equal(owe, evidence.endsWith('PPO') ? '$20.00' : '$40.00');
      if (code.endsWith('-UC')) assert.match(await page.innerText('#source'), /Urgent care visit only/);
      if (clinic === '1518062199') assert.equal(owe, '$40.00');
      if (code === '90834') {
        assert.equal(owe, clinic === '1891756359' ? '$35.00' : '$25.00');
        assert.match(await page.innerText('body'), /Office visits? only/);
      }
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    for (const [i, file] of wellmarkFiles.entries()) {
      await page.goto(pathToFileURL(file).href);
      await page.fill('#query','99213');
      await page.locator('#matches button').first().click();
      await page.selectOption('#site',{index:1});
      assert.equal(Number(await page.inputValue('#price')), i ? 87.93 : 111.30);
      assert.equal((await page.innerText('#source')).includes('Published fee schedule'), i === 0);
    }
    await page.goto(pathToFileURL(excellusFile).href);
    await page.fill('#query','99213');
    await page.locator('#matches button').first().click();
    await page.fill('#groupSearch','INTERNAL MEDICINE GROUP');
    await page.selectOption('#site',{index:1});
    assert.equal(await page.inputValue('#price'),'78.08');
    assert.equal(await page.innerText('#owe'),expectedExcellus);
    assert.match(await page.innerText("#source"), /INTERNAL MEDICINE GROUP/i);
    await page.goto(pathToFileURL(mvpFile).href);
    await page.fill('#query','73721');
    await page.locator('#matches button').first().click();
    await page.selectOption('#site',{index:1});
    assert.match(await page.innerText('#source'),/Published fee schedule/);
    await page.fill('#query','99213');
    await page.locator('#matches button').first().click();
    await page.fill('#groupSearch','1841745213');
    await page.selectOption('#site',{index:1});
    assert.equal(await page.inputValue('#price'),'63.85');
    assert.equal(await page.innerText('#owe'),expectedMVP);
    await page.goto(pathToFileURL(txFile).href);
    await page.fill('#query', '807');
    await page.locator('#matches button').filter({hasText:/MS-DRG 807/}).first().click();
    await page.fill('#groupSearch','77070');
    await page.selectOption('#site',{index:1});
    assert.match(await page.innerText('#source'), /LUKES/i);
    assert.match(await page.innerText('#source'), /20171 CHASEWOOD PARK DR/i);
    assert.equal(await page.getAttribute('#source a','href'),'tel:+18325345000');
    assert.equal(await page.innerText('#owe'), expectedTX);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.goto(pathToFileURL(ncFile).href);
    await page.fill('#query', '99213');
    await page.locator('#matches button').first().click();
    await page.fill('#groupSearch',npi);
    await page.selectOption('#site',{index:1});
    assert.match(await page.innerText('#source'),new RegExp(npi));
    assert.equal(await page.innerText('#owe'), expectedNC);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.goto(pathToFileURL(nyFile).href);
    await checkOffice();
    await page.goto(pathToFileURL(vtFile).href);
    await checkReferences();
    await page.goto(pathToFileURL(priceFile).href);
    await page.waitForSelector('#site');
    await page.selectOption('#site',{index:1});
    assert.match(await page.innerText('#source'),/Cigna.*Fee schedule/i);
    assert.match(await page.innerText('#warning'),/Allowed prices only/);
    assert.ok(await page.isHidden('#result'));
    assert.ok(await page.isHidden('#paid'));
    for (const {file,link,expected,wa,matched} of quotes) {
      for (const url of [pathToFileURL(file).href, link]) {
        console.log('Checking', url);
        await page.goto(url);
        await page.waitForSelector('#grid');
        assert.equal(await page.inputValue('#paid'),'');
        await page.fill('#paid','2512.47');
        await page.fill('#query','73721');
        await page.locator('#matches button').filter({hasText:/knee MRI/i}).first().click();
        assert.equal(await page.innerText('#owe'),expected);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
        if (wa) {
          await page.selectOption('#site',{index:1});
          assert.ok(await page.isVisible('#owe'));
        }
        if (matched) {
          await page.fill('#query','90837');
          await page.locator('#matches button').first().click();
          await page.fill('#groupSearch','Saged 72758');
          await page.selectOption('#site',{index:1});
          assert.equal(await page.inputValue('#price'),'160.02');
          assert.match(await page.innerText('#source'),/Saged Psychotherapy.*Ambetter.*90837.*Product match/);
          assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        } else if (!wa) {
          await page.selectOption('#site',{index:1});
          assert.equal(await page.inputValue('#price'),'393.05');
          assert.match(await page.innerText('#source'),/CHI HEALTH GOOD SAMARITAN.*Blue Cross Nebraska/);
          await page.fill('#query','95806');
          await page.locator('#matches button').first().click();
          assert.ok(await page.isHidden('#siteField'));
          await page.fill('#query','90834');
          await page.locator('#matches button').first().click();
          await page.fill('#groupSearch','3915 Kearney');
          await page.selectOption('#site',{index:1});
          assert.match(await page.innerText('#source'),/A NEW DAY COUNSELING CENTER.*[\s\S]*3915 N AVE/);
          assert.equal(await page.getAttribute('#source a','href'),'tel:+13082369105');
          await page.fill('#groupSearch','ARISE MENTAL');
          assert.equal(await page.locator('#source a').count(), 0);
          await page.selectOption('#site',{index:1});
          assert.match(await page.innerText('#source'),/Blue Cross Nebraska.*Fee schedule/);
        }
        await page.fill('#qty','2');
        await page.fill('#paid','99999');
        assert.equal(await page.innerText('#owe'),'$0.00');
      }
    }
    await page.reload();
    await page.waitForSelector('#grid');
    assert.equal(await page.locator('#plans option').count(),3);
    await page.click('#manage summary');
    page.once('dialog', dialog=>dialog.accept());
    await page.click('#remove');
    await page.waitForFunction(()=>document.querySelector('#plans').length===2);
    await page.setInputFiles('#importFile', quotes[2].file);
    await page.waitForFunction(()=>document.querySelector('#plans').length===3);
    await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
    const issues = await page.evaluate(async () => (await axe.run({runOnly:{type:'tag',
      values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>[v.id,v.nodes[0].target]));
    assert.deepEqual(issues,[]);
    assert.deepEqual(errors,[]);
    // A separate app profile may not inherit the browser's saved plans.
    const other = await browser.newContext({viewport:{width:320,height:700}});
    const phone = await other.newPage();
    phone.setDefaultTimeout(8000);
    await phone.goto(origin + '/offline/');
    await phone.waitForSelector('#importFile');
    await phone.setInputFiles('#importFile', quotes[0].file);
    await phone.waitForSelector('#message:text("Plan imported")');
    await other.setOffline(true);
    await phone.reload();
    await phone.waitForSelector('#grid');
    assert.match(await phone.innerText('#identity'), /King County/);
    assert.ok(await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await other.close();
    console.log('Offline file, saved plans, reimports and calculator parity passed');
  } catch (e) {
    console.error(errors, (await page.locator('#offlineStatus, #message, #warning').allTextContents()).slice(0,4));
    throw e;
  } finally {
    await browser.close();
    await fs.rm(dir,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
