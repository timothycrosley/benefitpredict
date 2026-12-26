const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const root=process.argv[2];
const check=JSON.parse(execFileSync('.venv/bin/python',['-B','-c',`
import json,sys,duckdb
from pathlib import Path
from benefitpredict import Dataset
d=Dataset(Path(sys.argv[1])/'CA')
rows=duckdb.execute("""select county,plan_id,area,min(zips),list(monthly_cents order by age_band) from read_parquet(?) group by all order by county,plan_id,area""",[str(d.path/'individual.parquet')]).fetchall()
samples=[]
for i,(c,z) in enumerate(sorted({(c,zips[0]) for c,p,a,zips,b in rows if c=='06037'}|{(c,min(z for cc,_,_,zz,_ in rows if cc==c for z in zz)) for c in set(r[0] for r in rows)})):
 age=[0,15,21,40,64][i%5]
 result=list(d.individual_premiums(county=c,age=age,year=2027,zip5=z))
 samples.append([c,z,result[0]['age_band'],[[r["plan_id"],r["gross_cents"]] for r in result]])
print(json.dumps([rows,samples]))
`,root],{env:{...process.env,PYTHONPATH:'src'},maxBuffer:4000000}));
(async()=>{
 const browser=await chromium.launch();
 try{
 const p=await browser.newPage({offline:true,viewport:{width:375,height:812}});
 const errors=[];p.on('pageerror',e=>errors.push(String(e)));p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
 await p.goto(pathToFileURL(root+'/index.html').href);
 const actual=await p.evaluate(()=>Object.keys(data).sort().flatMap(c=>data[c][2].map(r=>[c,r[0],r[4],r[6],r[5]]).sort((a,b)=>(a[1]+a[2]).localeCompare(b[1]+b[2]))));
 assert.equal(actual.length,1251);
 actual.forEach((row,i)=>assert.deepEqual(row,check[0][i]));
 let n=0;
 for(const [c,z,band,result] of check[1]){
  await p.selectOption('#county',c);assert.equal(await p.locator('article').count(),0);
  await p.selectOption('#zip',z);await p.selectOption('#age',band);
  const rows=await p.locator('article').evaluateAll(nodes=>nodes.map(n=>[n.querySelector(':scope > small').textContent.split(' ')[0],Number(n.querySelector('strong').textContent.replace(/[^0-9]/g,''))]));
  assert.deepEqual(rows,result);n+=rows.length;
  await p.locator('summary').first().click();assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 assert.deepEqual(errors,[]);console.log(check[1].length,n);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
