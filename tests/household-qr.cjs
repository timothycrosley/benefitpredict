const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const url = (process.env.TEST_ORIGIN || 'http://127.0.0.1:8123') + '/wa/king/';
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const whole=process.argv.includes('--whole');
    const desktop=await browser.newPage({reducedMotion:whole?'no-preference':'reduce'});
    desktop.setDefaultTimeout(12000);
    await desktop.goto(url);
    await desktop.waitForSelector('.best h2',{timeout:30000});
    await desktop.fill('#person-name','Avery');
    await desktop.click('[data-mode=have]');
    await desktop.click('[data-confirm-plan]');
    if (whole) {
      await desktop.click('#add-person');
      await desktop.fill('#person-name','Morgan');
      await desktop.click('[data-mode=have]');
      await desktop.click('[data-confirm-plan]');
      await desktop.locator('.person-tab').first().click();
    }
    await desktop.click('[data-mode=plan]');
    if (whole) {
      await desktop.goto(new URL('/',url).href);
      await desktop.click('#household-menu summary');
      await desktop.getByRole('link',{name:'Get on your phone'}).click();
    } else {
      await desktop.click('#household-offline');
      await desktop.click('[data-phone]');
    }
    const code=desktop.locator('#qr-send canvas');
    const link=await code.evaluate(async c=>{
      const {default:decode}=await import('./vendor/qr/decode.js');
      return decode(c.getContext('2d').getImageData(0,0,c.width,c.height));
    });
    assert.equal(link,url+'setup.html?scan');
    const phone=await browser.newPage({viewport:{width:390,height:830}});
    phone.setDefaultTimeout(7000);
    const requests=[];
    phone.on('request',r=>requests.push(r.url()));
    phone.on('pageerror',e=>console.error(e.message));
    await phone.addInitScript(()=>{
      const canvas=document.createElement('canvas');
      canvas.width=canvas.height=800;
      const ctx=canvas.getContext('2d');
      ctx.fillStyle='white';
      ctx.fillRect(0,0,800,800);
      window.display=async src=>{
        const image=new Image();
        image.src=src;
        await image.decode();
        ctx.drawImage(image,50,50,700,700);
      };
      navigator.mediaDevices.getUserMedia=async()=>window.stream=canvas.captureStream(10);
    });
    await phone.goto(link);
    await phone.click('text=Start scanner');
    await phone.waitForSelector('video:visible');
    const send=async()=>phone.evaluate(src=>window.display(src),'data:image/png;base64,'+(await code.screenshot()).toString('base64'));
    await desktop.click(whole?'[data-qr-all]':'[data-qr-one]');
    await desktop.waitForSelector('[data-count]');
    const count=Number((await desktop.innerText('[data-count]')).match(/of (\d+)/)[1]);
    assert.ok(count>=2);
    if (whole) {
      const limit=Date.now()+15000;
      while (!(await phone.innerText('#setup-status')).includes('All data received')) {
        assert.ok(Date.now()<limit,'Automatic sequence timed out');
        await send();
        await new Promise(resolve=>setTimeout(resolve,200));
      }
    } else for(let i=1;i<=count;i++) {
      await desktop.click('[data-next]');
      await send();
      await phone.waitForSelector('#setup-status:has-text("'+(i===count?'All data received':'Scanned '+i+' of')+'")');
    }
    assert.equal(await phone.locator('link[rel=manifest]').count(),0);
    await desktop.click('[data-key]');
    await send();
    await phone.waitForSelector('#setup-steps:visible',{timeout:16000});
    assert.equal(await phone.evaluate(()=>window.stream.active),false);
    const key='benefitpredict.wa.king.v2';
    assert.equal(await phone.evaluate(k=>localStorage.getItem(k),key),null);
    const launch=await phone.evaluate(async()=>(await (await fetch(document.querySelector('link[rel=manifest]').href)).json()).start_url);
    const cookies=await phone.context().cookies();
    assert.equal(cookies.length,1);
    assert.ok(!launch.includes(cookies[0].value));
    assert.ok(requests.every(u=>!u.includes('Avery') && !u.includes('install=') && !u.includes(cookies[0].value)));
    await desktop.click('[data-finish]');
    const app=await browser.newPage();
    await app.context().addCookies(cookies);
    await app.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
    await app.goto(launch);
    await app.waitForSelector('#care-person:has-text("Avery")');
    assert.equal(app.url(),url+'?care');
    assert.equal((await app.context().cookies()).length,0);
    assert.deepEqual(await app.evaluate(k=>JSON.parse(localStorage.getItem(k)).people.map(p=>p.name),key),whole?['Avery','Morgan']:['Avery']);
    console.log('QR scan, '+(whole?'automatic':'out-of-order')+' '+count+' frames, separate key and standalone restore passed.');
  } finally {await browser.close();}
})();
