const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const url = (process.env.TEST_ORIGIN || 'http://127.0.0.1:8123') + '/wa/king/';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const page = await browser.newPage({viewport:{width:390,height:850}});
    page.setDefaultTimeout(15000);
    await page.clock.setFixedTime(new Date('2026-12-12T20:00:00Z'));
    await page.goto(url);
    await page.waitForSelector('.best h2',{timeout:30000});
    await page.click('[data-mode=have]');
    const choose = async () => {
      await page.selectOption('#quick-plan','12435WA0010001');
      await page.fill('#have-q','Ezetimibe');
      await page.click('#have-picker [data-item=rx_ezetimibe]');
      await page.waitForSelector('#pay-cash');
    };
    await choose();
    const prompt=await page.innerText('.cash-choice');
    assert.match(prompt,/what I’d pay in cash if my plan doesn’t approve this/);
    assert.match(prompt,/Prior authorization required/);
    assert.doesNotMatch(prompt,/save/i);
    await page.click('#pay-cash');
    assert.match(await page.innerText('#eob'),/\$11\.20/);
    assert.equal(await page.innerText('.cash-choice'),prompt);
    assert.ok(await page.isVisible('[data-confirm-plan]'));
    await page.selectOption('#quick-plan','18581WA0140001');
    await page.waitForSelector('#pay-cash',{state:'detached'});
    await page.selectOption('#quick-plan','12435WA0010001');
    await page.waitForSelector('#pay-cash:checked');
    await page.reload();
    await page.waitForSelector('#pay-cash:checked');
    await page.click('#pay-cash');
    await page.waitForSelector('#eob .approval');
    assert.equal(await page.isChecked('#pay-cash'),false);
    await page.click('#privacy');
    await page.uncheck('#remember');
    await page.keyboard.press('Escape');
    await choose();
    await page.click('#pay-cash');
    assert.match(await page.innerText('.cash-choice'),/This session only/);
    assert.equal(await page.evaluate(()=>localStorage.getItem('benefitpredict.wa.king.v2')),null);
    console.log('Website cash estimates, plan switching, persistence and privacy opt-out passed.');
  } finally {await browser.close();}
})();
