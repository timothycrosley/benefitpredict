const {chromium} = require('playwright');
const {execFileSync} = require('node:child_process');
const {pathToFileURL} = require('node:url');
const assert = require('node:assert/strict');
const [html, folder] = process.argv.slice(2);
const samples=JSON.parse(execFileSync('.venv/bin/python',['-B','-c',`
import json,duckdb,sys
from pathlib import Path
from benefitpredict import Dataset
out=[]
for st in json.loads((Path(sys.argv[1])/'manifest.json').read_text())['states']:
 d=Dataset(Path(sys.argv[1])/st)
 for county,pid,code in duckdb.execute("""select county,plan_id,code from read_parquet(?)
  qualify row_number() over(partition by billing_class,basis,network order by county,plan_id,code)=1""",[str(d.path/'participation.parquet')]).fetchall():
    rows=list(d.corroborated_prices(code,county=county,plan_id=pid,year=2027))
    out.append([st,county,pid,code,[[r['provider'],r['city'],r['cents'],r['basis'],r['source_sha'],r['disclosure_level']] for r in rows]])
    assert not list(d.corroborated_prices(code,county=county,plan_id=pid,year=2026))
print(json.dumps(out))
`,folder],{env:{...process.env,PYTHONPATH:'src'}}));
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({offline:true,viewport:{width:390,height:860}});
  const errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  page.on('request',r=>{if(!r.url().startsWith('file:')) errors.push(r.url())});
  await page.goto(pathToFileURL(html).href);
  for(const [s,c,p,k,expected] of samples){
   await page.selectOption('#state',s);
   await page.selectOption('#county',c);
   await page.waitForFunction(()=>!document.getElementById('status').textContent.startsWith('Loading'));
   assert.ok(await page.locator('#plan option').count(),s+' '+c+' '+p+' '+await page.locator('#status').textContent());
   await page.selectOption('#plan',p);
   await page.selectOption('#code',k);
   const label=await page.locator('article small').first().textContent();
   assert.ok(label.startsWith(expected[0][5]==='product'?'Product rate inferred':'Direct plan ID'));
   const actual=await page.locator('article').evaluateAll(articles=>articles.map(a=>[
      a.querySelector('h2').textContent,...a.querySelector('div').textContent.split(' · ').slice(0,2),
      a.querySelector('b').textContent,a.querySelector('details').textContent.slice(-64)]));
   assert.deepEqual(actual,expected.map(([provider,city,n,basis,sha])=>[provider,city,basis,new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n/100),sha]));
   assert.equal(await page.locator('article details').filter({hasText:'Disclosed expiration 9999-'}).count(),0);
   await page.locator('summary').first().click();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   console.log(s,c,p,k,actual.length);
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
