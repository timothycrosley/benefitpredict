// Validate every browser schedule against Parquet, then exercise mobile controls offline.
const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const root=process.argv[2];
const summary=JSON.parse(fs.readFileSync(root+'/summary.json'));
(async()=>{
 const browser=await chromium.launch();
 try{
 for(const [state,[,count]] of Object.entries(summary)){
  const base=root+'/'+state;
  const p=await browser.newPage({offline:true,viewport:{width:390,height:844}});
  const errors=[];
  p.on('pageerror',e=>errors.push(String(e)));
  p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
  await p.goto(pathToFileURL(base+'/index.html').href);
  const actual=await p.evaluate(()=>Object.keys(data).sort().flatMap(c=>data[c][2].map(r=>[c,r[0],r[5],r[6],r[7],details[r[0]].id]).sort((a,b)=>a[1].localeCompare(b[1]))));
  const {full,samples}=JSON.parse(execFileSync('.venv/bin/python',['-B','-c',`
import sys,json,duckdb
from pathlib import Path
from benefitpredict import Dataset
d=Dataset(Path(sys.argv[1])/sys.argv[2])
with duckdb.connect(config={"threads":1}) as db:
 full=db.execute("""select county,plan_id,list(monthly_cents order by age_band),list(tobacco_monthly_cents order by age_band),min(zip_restrictions),plan_id||'-01'
 from read_parquet(?) group by county,plan_id order by county,plan_id""",[str(d.path/'individual.parquet')]).fetchall()
samples=[]
for c,age,flag in [(full[0][0],14,False),(full[len(full)//2][0],41,True),(full[-1][0],67,True)]:
 rows=list(d.individual_premiums(county=c,age=age,year=2027,tobacco=flag))
 samples.append([c,rows[0]['age_band'],flag,[[r["plan_id"],r["gross_cents"]] for r in rows]])
print(json.dumps({"full":full,"samples":samples},separators=(',',':')))
`,base,state],{env:{...process.env,PYTHONPATH:'src'},maxBuffer:25000000}));
  assert.equal(actual.length,count);
  for(let i=0;i<count;i++)assert.deepEqual(actual[i],full[i]);
  let displayed=0;
  for(const [county,age,tobacco,expected] of samples){
   await p.selectOption('#county',county);await p.selectOption('#age',age);await p.selectOption('#tobacco',tobacco?'yes':'no');
   const rows=await p.locator('article').evaluateAll(nodes=>nodes.map(n=>[n.querySelector(':scope > small').textContent.split(' ')[0],Number(n.querySelector('strong').textContent.replace(/[^0-9]/g,''))]));
   assert.deepEqual(rows,expected);displayed+=rows.length;
   await p.locator('summary').first().click();
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  assert.deepEqual(errors,[]);await p.close();
  console.log(state,count,displayed);
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
