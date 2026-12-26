const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const root=process.argv[2];
const checks=JSON.parse(execFileSync('.venv/bin/python',['-B','-c',`
import json,sys,duckdb
from pathlib import Path
from benefitpredict import Dataset
d=Dataset(Path(sys.argv[1])/sys.argv[2])
samples=[]
for i,(county,) in enumerate(duckdb.execute("select distinct county from read_parquet(?) order by 1",[str(d.path/'individual.parquet')]).fetchall()):
 age=[0,14,15,21,40,55,63,64,78][i%9]
 for flag in ([True,False] if d.state=='PA' else [i%2==0]):
  rows=list(d.individual_premiums(year=2027,county=county,age=age,tobacco=flag))
  samples.append([county,flag,rows[0]['age_band'],[[r['plan_id'],r['gross_cents'],r['standard_terms'] is not None] for r in rows]])
print(json.dumps(samples))
`,root,process.argv[3]||'NM'],{env:{...process.env,PYTHONPATH:'src'}}));
(async()=>{
 const browser=await chromium.launch();
 try{
 const p=await browser.newPage({offline:true,viewport:{width:390,height:840}});
 const errors=[];p.on('pageerror',e=>errors.push(String(e)));p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
 await p.goto(pathToFileURL(root+'/index.html').href);
 for(const [county,flag,band,expected] of checks){
  if(process.argv[3]==='PA')await p.selectOption('#tobacco',flag?'yes':'no');
  await p.selectOption('#county',county);await p.selectOption('#age',band);
  const actual=await p.locator('article').evaluateAll(nodes=>nodes.map(n=>[n.querySelector(':scope > small').textContent.split(' ')[0],Number(n.querySelector('strong').textContent.replace(/[^0-9]/g,'')),!!n.querySelector('details')]));
  assert.deepEqual(actual,expected);
  if(expected.some(r=>r[2]))await p.locator('summary').first().click();
  else assert.equal(await p.locator('summary').count(),0);
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 await p.selectOption('#metal','Silver');
 assert.ok(await p.locator('article').count()>0);
 assert.ok(await p.locator('article header small').evaluateAll(nodes=>nodes.every(n=>n.textContent.endsWith('Silver'))));
 assert.deepEqual(errors,[]);
 console.log(checks.length,checks.reduce((n,x)=>n+x[3].length,0));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
