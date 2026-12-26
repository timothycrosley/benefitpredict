const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEST_ORIGIN || 'http://127.0.0.1:8123';
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    for (const width of [360,1280]) {
      const page = await browser.newPage({viewport:{width,height:850}});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.setDefaultTimeout(10000);
      const urls=[];
      page.on('request',r=>{if(r.url().includes('/releases/additions-'))urls.push(r.url());});
      await page.route('https://data.benefitpredict.org/releases/marketplace-**',async route=>{
        const r = await page.request.get(origin+new URL(route.request().url()).pathname);
        await route.fulfill({response:r,headers:{'access-control-allow-origin':origin}});
      });
      for(const [area,label] of [['NM/35001','Additional 2027 plans'],['TX/48001','Historical prices by service']]){
        await page.goto(origin+'/us/#'+area);
        await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
        const panel = page.locator('#county-additions');
        await panel.locator(':scope > summary').click();
        await panel.getByText(label,{exact:false}).first().click();
        const search=panel.locator('input[type=search]:visible');
        await search.waitFor();
        const cards=panel.locator('details[open] > div > div > details');
        await cards.first().locator('summary').click();
        if(area.startsWith('NM')){
          await page.evaluate(async () => {
            const {schedule} = await import('/us/additions.mjs');
            for(const [bands, amounts, expected] of [
              [['21','60'],[10000,20000],'$100.00'],
              [['21','40'],[10000,15500],'$155.00'],
              [['21','40'],[10000],'unavailable'],
              [[],[],'marketplace'],
            ]) {
              const box = document.createElement('div');
              schedule(box,{age_bands:bands,monthly_cents:amounts});
              if (!box.textContent.includes(expected) || box.textContent.includes('NaN'))
                throw new Error('Unexpected premium display ' + box.textContent);
            }
          });
          const age=cards.first().locator('select');
          const out=cards.first().locator('output');
          const before=await out.textContent();
          await age.selectOption('64+');
          assert.notEqual(await out.textContent(),before);
        }else{
          assert.match(await cards.first().innerText(),/Source SHA-256/);
        }

        const violations=await page.evaluate(async()=> (await axe.run('#county-additions',{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>[v.id,v.nodes.map(n=>n.target)]));
        assert.deepEqual(violations,[]);
        assert.ok(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth+2));
        await search.fill('NO-SUCH-CODE-000');
        assert.equal(await cards.count(),0);
        await search.fill('');
        assert.ok(await cards.count()>0);
      }
      assert.ok(urls.length>=4 && urls.every(v=>!v.includes('?') && !v.includes('NO-SUCH')));
      assert.deepEqual(errors,[]);
      await page.close();
      console.log('County additions passed',width);
    }
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
