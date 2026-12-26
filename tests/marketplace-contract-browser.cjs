'use strict';
const {chromium} = require('playwright');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
const file=pathToFileURL(process.argv[2]).href;
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  const page=await browser.newPage({viewport:{width:1280,height:840}});
  const blocked=[],errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route('**/*',r=>{if (r.request().url()===file) return r.continue();
   blocked.push(r.request().url());return r.abort()});
  await page.goto(file);
  await page.waitForSelector('#comparison',{timeout:10000});
  const values=id=>page.locator('#'+id+' option').evaluateAll(os=>os.map(o=>o.value));
  const states=await values('state');
  assert.equal(states.length,23);
  let panels=0;
  for(const state of states){
   await page.selectOption('#state',state);
   for(const idx of await values('panel')){
    await page.selectOption('#panel',idx);
    await page.waitForFunction(i=>typeof active!=='undefined' && active===panels[i] && !document.querySelector('#comparison').hidden,idx,{timeout:6000});
    assert((await page.locator('#results article').count())>0);
    assert.equal(await page.locator('#modifier').inputValue(),'');
    assert.equal((await page.locator('#sha').textContent()).length,64);
    panels++;
   }
  }
  assert.equal(panels,27);
  await page.selectOption('#state','AL');
  await page.waitForSelector('#comparison');
  await page.selectOption('#county','01001');
  await page.selectOption('#plan','53932AL0100003');
  await page.selectOption('#code','99203');
  const prices=()=>page.locator('#results .price').evaluateAll(os=>os.map(o=>Math.round(100*Number(o.textContent.replace(/[$,]/g,'')))).sort((a,b)=>a-b));
  assert.deepEqual(await prices(),[9172,9600,...Array(14).fill(10790),11006,12164,13300]);
  await page.selectOption('#modifier','25');
  assert.deepEqual(await prices(),[...Array(4).fill(9172),...Array(15).fill(10790)]);
  assert(!(await values('modifier')).includes('95'));
  await page.selectOption('#modifier','*');
  await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
  for(const width of [1280,360]){
   await page.setViewportSize({width,height:850});
   const issues=await page.evaluate(async()=>({overflow:document.documentElement.scrollWidth-innerWidth,
    violations:(await window.axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>v.id)}));
   assert.deepEqual(issues,{overflow:0,violations:[]});
  }
  assert.deepEqual(blocked,[]);assert.deepEqual(errors,[]);
  console.log({panels,states:states.length,blocked,errors});
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
