const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch();
 try{
  for(const width of [375,1280]){
   const page=await browser.newPage({viewport:{width,height:780},offline:true});
   const problems=[];
   page.on('pageerror',e=>problems.push(String(e)));
   page.on('request',r=>{if(!r.url().startsWith('file:'))problems.push(r.url())});
   await page.goto(pathToFileURL(process.argv[2]).href);
   const counts=await page.evaluate(()=>{
    const all=s=>Array.from(document.getElementById(s).options,o=>o.value);
    const choose=(s,k)=>{const e=document.getElementById(s);e.value=k;e.dispatchEvent(new Event('change'))};
    let plans=0,pairs=0,codes=0,rows=0;
    for(const plan of all('plan')){
      choose('plan',plan);plans++;
      for(const county of all('county')){
        choose('county',county);pairs++;
        for(const code of all('code')){
          choose('code',code);codes++;
          const expected=data.rows.filter(r=>r[0]===plan&&r[1]===county&&r[2]===code).map(r=>r[6]).sort((a,b)=>a-b);
          const amounts=Array.from(document.querySelectorAll('article strong'),e=>Number(e.textContent.replace(/[^0-9]/g,'')));
          if(!amounts.length || JSON.stringify(expected)!==JSON.stringify(amounts))throw Error([plan,county,code]);
          rows+=amounts.length;
        }
      }
    }
    return [plans,pairs,codes,rows];
   });
   assert.deepEqual(counts,[10,174,564,2454]);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.goto(pathToFileURL(process.argv[3]).href);
   await page.fill('input','10004');
   assert.equal(await page.locator('article strong').first().textContent(),'$1,107.44');
   await page.fill('input','00000');
   assert.equal(await page.locator('article').count(),0);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert.deepEqual(problems,[]);
   console.log(width,counts);
   await page.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
