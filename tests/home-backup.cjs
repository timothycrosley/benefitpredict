const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function checkBackups(browser, origin) {
  const page = await browser.newPage({viewport:{width:320,height:700}});
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', error => errors.push(error));
  const king = 'benefitpredict.wa.king.v2', davidson = 'benefitpredict.household.TN.47037';
  const household = {people:[{id:'p1', age:42, name:'Sky', progress:{paid:45}}], income:'50000'};
  const other = {people:[{age:31, name:'Pat', progressByYear:{2027:{paid:20}}},{age:3, name:'Jo'}]};
  await page.goto(origin);
  await page.evaluate(([king,davidson,household,other]) => {
    localStorage.setItem(king, JSON.stringify({...household, noFederal:true}));
    localStorage.setItem(davidson, JSON.stringify(other));
    localStorage.setItem('unrelated','private');
  }, [king,davidson,household,other]);
  await page.reload();
  const open = async () => {
    await page.click('#household-menu summary');
    await page.click('#manage-backups');
  };
  await open();
  const pending = page.waitForEvent('download');
  await page.click('#export-file');
  const download = await pending;
  const key = await page.inputValue('#backup-key');
  assert.ok(key);
  assert.match(download.suggestedFilename(), /\.bpbackup$/);
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('#backup-key').value);
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.click('#import-households');
  assert.ok(await page.isHidden('#backup-export'));
  const load = async secret => {
    await page.setInputFiles('#backup-file',await download.path());
    await page.fill('#import-key',secret);
    await page.click('#restore-file');
  };
  await load('AAAAAAAAAAAAAAAAAAAAAA==');
  const status = page.locator('#household-backup [role=status]');
  await status.filter({hasText:'Could not import'}).waitFor();
  const stored = key => page.evaluate(key => JSON.parse(localStorage.getItem(key)),key);
  assert.equal(await stored(king),null);
  // Simulate a quota error after the first write and verify rollback.
  await page.evaluate(() => {
    const original = Storage.prototype.setItem;
    let writes = 0;
    Storage.prototype.setItem = function(...args) {
      if (++writes === 2) {
        Storage.prototype.setItem = original;
        throw new DOMException('Quota exceeded', 'QuotaExceededError');
      }
      return original.apply(this,args);
    };
  });
  await load(key);
  await page.waitForSelector('#restore-file:enabled');
  assert.match(await status.innerText(), /Could not import/);
  assert.equal(await stored(king),null);
  assert.equal(await stored(davidson),null);
  await load(key);
  await page.waitForSelector('#household-backup :text("Imported 2 households")');
  assert.deepEqual(await stored(king),household);
  assert.deepEqual(await stored(davidson),other);
  assert.equal(await stored('unrelated'),null);
  assert.equal(await page.locator('#household-members a').count(),3);
  await page.keyboard.press('Escape');
  await page.click('#household-menu summary');
  assert.equal(await page.locator('#phone-setup a').count(),2);
  await page.getByRole('link',{name:/Transfer or install app .* Davidson County/}).click();
  await page.waitForSelector('#modal[open] #transfer-household[open] summary');
  assert.equal(new URL(page.url()).pathname,'/tn/davidson/');
  await page.goto(origin);
  await open();
  const pierce = 'benefitpredict.wa.pierce.v2';
  await page.evaluate(([king,pierce]) => {
    localStorage.setItem(king,JSON.stringify({people:[{age:25}]}));
    localStorage.setItem(pierce,JSON.stringify({people:[{age:38}]}));
  },[king,pierce]);
  page.once('dialog', dialog => dialog.dismiss());
  await load(key);
  await page.waitForSelector('#restore-file:enabled');
  assert.deepEqual(await stored(king),{people:[{age:25}]});
  page.once('dialog', dialog => dialog.accept());
  await page.click('#restore-file');
  await page.waitForSelector('#household-backup :text("Imported 2 households")');
  assert.deepEqual(await stored(king),household);
  assert.deepEqual(await stored(pierce),{people:[{age:38}]});
  await page.evaluate(() => localStorage.setItem('benefitpredict.no_remember','1'));
  await page.reload();
  await page.waitForSelector('#procedure:visible');
  assert.ok(await page.isHidden('#import-households'));
  assert.ok(await page.isHidden('#household-menu'));
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('Homepage household backups passed');
}

module.exports = checkBackups;
if (require.main === module) {
  (async () => {
    const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
    try { await checkBackups(browser, process.env.TEST_ORIGIN || 'http://127.0.0.1:8123'); }
    finally { await browser.close(); }
  })();
}
