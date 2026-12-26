const {chromium}=require('playwright');
const {pathToFileURL,fileURLToPath}=require('node:url');
const fs=require('node:fs');
const assert=require('node:assert/strict');
async function testSentara(page){
 await page.fill('#planQuery','20507VA1410008');
 const drug=page.locator('#matches .formulary');
 assert.equal(await drug.count(),1);
 await drug.locator('summary').click();
 const input=drug.getByRole('searchbox',{name:'Drug name or exact RxNorm ID'});
 const result=drug.locator('.drugResults');
 assert.match(await drug.innerText(),/3,642 entries/);
 await input.fill('1045402');
 assert.match(await result.innerText(),/Dasatinib 140 Mg Oral Tablet/);
 assert.match(await result.innerText(),/SPECIALTY-DRUGS/);
 assert.match(await result.innerText(),/Prior authorization · Quantity limit/);
 assert.doesNotMatch(await result.innerText(),/Step therapy/);
 await input.fill('  TaFluProSt   0.015  ');
 assert.match(await result.innerText(),/RxNorm 1244611/);
 assert.match(await result.innerText(),/Step therapy/);
 await input.fill('1000048');
 assert.match(await result.innerText(),/No authorization, step therapy or quantity limit flagged/);
 await input.fill('oral');
 assert.equal(await result.locator(':scope > div').count(),12);
 assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
 for(const id of ['830795','848943']){
  await input.fill(id);
  assert.match(await drug.innerText(),/Conflicting tiers in the issuer file/);
  assert.equal(await result.innerText(),'');
 }
 await input.fill('999999999999');
 assert.match(await drug.innerText(),/Coverage is unknown/);
 await input.fill('');
 assert.equal(await result.innerText(),'');
 await page.fill('#planQuery','20507VA1410074');
 assert.equal(await drug.count(),1);
 await page.fill('#planQuery','24251VA0060019');
 assert.equal(await drug.count(),0);
}
async function testVirginiaKaiser(page){
 const results=page.locator('#matches');
 const prefix='95185VA053';
 const zipLists={
  '51033':'22408 22446 22535 22538 22546 22580 23015',
  '51061':'20115 20116 20117 20119 20128 20137 20138 20139 20140 20144 20181 20184 20185 20186 20187 20188 20198 22406 22556 22639 22642 22643 22720 22728 22739'
 };
 for(const [county,zips] of Object.entries(zipLists)){
  await page.selectOption('#county',county);
  await page.fill('#planQuery',prefix);
  const expected='ZIP restriction · Only within this county: '+zips;
  assert.equal(await results.locator(':scope > div').count(),12);
  assert.equal(await results.locator(':scope > div > strong').filter({hasText:expected}).count(),12);
  const details=results.locator('details');
  assert.equal(await details.count(),12);
  for(const text of await details.allTextContents())assert.ok(text.includes(expected));
  await page.fill('#planQuery',prefix+'0006');
  await results.locator('summary').click();
  const text=await details.innerText();
  for(const phrase of [expected,'$6,500 / $13,000','First 3 visits: $55','Additional visits: 35%','any combination','under age 5','self-refer','after deductible','Kaiser exchange summary · contract 95185VA0530006-01']){
   assert.ok(text.includes(phrase),phrase);
  }
  assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
  await page.fill('#planQuery',prefix+'0025');
  await results.locator('summary').click();
  assert.match(await details.innerText(),/Drug deductible · \$500 \/ not specified/);
  assert.match(await details.innerText(),/Generic Tier 1 and Preferred Brand Tier 2/);
  await page.fill('#planQuery',prefix+'0001');
  assert.equal(await results.locator(':scope > div').count(),0);
 }
 await page.fill('#planQuery',prefix);
 for(const county of ['51109','51137']){
  await page.selectOption('#county',county);
  assert.equal(await results.locator(':scope > div').count(),0);
 }
}
async function testColoradoRMHP(page){
 await page.fill('#query','CO');
 await page.locator('article button').click();
 await page.selectOption('#county','08029');
 for(const [pid,phrases] of [
   ['97879CO0350001',['Designated network deductible · $1,750 / $3,500','Other network providers deductible · $2,750 / $5,500','Designated Network: $10 copay','Network: $25 copay']],
   ['97879CO0380019',['$4,500 Individual','$9,000 Family','Tier 3 · 40% after deductible','Tier 1 and Tier 2 drugs','Medical deductible · $0 / $0']],
   ['97879CO0380029',['PCP Visits 1-3: No Charge','PCP Visits 4+: $50 copay','50% coinsurance']]
 ]){
   await page.fill('#planQuery',pid);
   assert.equal(await page.locator('#matches>div').count(),1);
   await page.click('#matches summary');
   const text=await page.locator('#matches details').innerText();
   for(const phrase of [...phrases,'2.5 times','Specialty drugs','Tier 5',pid+'-01','standard version only','after any required deductible'])assert.ok(text.includes(phrase),phrase);
   assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
 }
 await page.selectOption('#county','08001');
 assert.equal(await page.locator('#matches>div').count(),0);
 await page.click('#closeLookup');
}
async function testMaineDocuments(page){
 await page.fill('#query','ME');
 const card=page.locator('article');
 assert.equal(await card.count(),1);
 assert.match(await card.innerText(),/County availability under review/);
 assert.equal(await card.locator('meter').count(),0);
 await page.click('#openMaine');
 const panel=page.locator('#maineDocs');
 assert.match(await panel.innerText(),/County availability, ZIP eligibility, premiums and local prices remain unverified/);
 const docs=panel.locator('.document');
 assert.equal(await docs.count(),4);
 for(const [i,[suffix,id,first,second,limit]] of [
  ['173','47031',3000,6000,6000],['175','47121',4500,9000,10000],
  ['177','47241',6000,9000,10000],['181','47316',7500,12000,12000]
 ].entries()){
  const d=docs.nth(i);
  assert.equal(await d.locator('small').innerText(),'96667ME0310'+suffix+'-01');
  const pair=n=>[n,n*2].map(x=>'$'+x.toLocaleString('en-US')).join(' / ');
  assert.deepEqual(await d.locator('tbody td').allTextContents(),[pair(first),pair(limit),pair(second),pair(limit)]);
  await d.locator('summary').click();
  const detail=await d.locator('details').innerText();
  assert.match(detail,/referral is required/);
  assert.match(detail,/first office visit/);
  assert.match(detail,/copay or coinsurance may still apply/);
  if(suffix==='181')assert.match(detail,/Tier 1 and Tier 2 prescription drugs/);
  assert.equal(await d.locator('a').getAttribute('href'),'https://www.harvardpilgrim.org/plan-document/'+id+'/sbc?effective_date=2027-01-01');
  assert.ok(await panel.evaluate(n=>n.scrollWidth<=n.clientWidth));
 }
 const zero=panel.locator('.zeroVariant');
 assert.equal(await zero.count(),12);
 await zero.first().locator('summary').click();
 assert.match(await zero.first().innerText(),/Out-of-pocket limit not applicable/);
 assert.match(await zero.first().innerText(),/96667ME0310171-02/);
 await page.click('#closeMaine');
 await panel.waitFor({state:'hidden'});
 await page.fill('#query','');
}
(async()=>{
 const browser=await chromium.launch();
 try{
 for(const width of [375,1280]){
 const page=await browser.newPage({offline:true,viewport:{width,height:780}});
 const errors=[];
 page.on('pageerror',e=>errors.push(String(e)));
 page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
 await page.goto(pathToFileURL(process.argv[2]).href);
 const cards=page.locator('article');
 assert.equal(await cards.count(),51);
 await page.click('#evidence summary');
 assert.equal(await page.locator('#levels b').count(),4);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.click('#evidence summary');
 await testMaineDocuments(page);
 assert.equal(await page.locator('article button:not(#openMaine)').count(),50);
 for(const button of await page.locator('article button:not(#openMaine)').all()){
   await button.click();
   assert.deepEqual(errors,[]);
   assert.ok(await page.locator('#matches>div').count()>0);
   assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
   await page.click('#closeLookup');
 }
 for(const [st,county,plan,code,evidence] of [
  ['NH','33011','96751NH0150015','31231','Direct negotiated rate'],
  ['TX','48001','33602TX0460575','10060','Inferred product match'],
  ['AL','01097','69461AL0110004','MS-DRG-788','Inferred admission rate'],
  ['KY','21001','36239KY1210045','99283','No validated provider and setting rule'],
  ['KY','21001','36239KY1210045','99213','No matched basket price']
 ]){
  await page.fill('#query',st);
  await page.locator('article button').click();
  await page.selectOption('#county',county);
  await page.fill('#planQuery',plan);
  assert.equal(await page.locator('#basketCode option').count(),257);
  await page.selectOption('#basketCode',{label:code});
  assert.equal(await page.locator('.codeEvidence').innerText(),code+' · '+evidence);
  if(st==='NH'){
   await page.selectOption('#origin','03101');
   assert.match(await page.locator('.zipDistance').innerText(),/2.0 miles.*facility negotiated.*03102/);
   await page.selectOption('#basketCode',{label:'96136'});
   assert.equal(await page.locator('.zipDistance').count(),2);
   assert.match(await page.locator('.zipDistance').first().innerText(),/professional fee schedule/);
  }
  assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
  await page.click('#closeLookup');
 }
 await page.fill('#query','NE');
 await page.locator('article button').click();
 await page.selectOption('#county','31003');
 await page.fill('#planQuery','29678NE1450001');
 const categories=page.locator('#matches .issuerCategories');
 await categories.locator('summary').click();
 assert.equal(await categories.locator('li').count(),6);
 assert.match(await categories.innerText(),/29678NE1450001-01/);
 await page.click('#closeLookup');
 await page.fill('#query','OH');
 await page.locator('article button').click();
 await page.selectOption('#county','39017');
 for(const [pid,n] of [['10337OH0010013',4],['10337OH0010001',6]]){
  await page.fill('#planQuery',pid);
  const tiers=page.locator('#matches .tierDesign');
  await tiers.locator('summary').click();
  assert.equal(await tiers.locator('li').count(),n);
  assert.ok((await tiers.innerText()).includes(pid+'-01'));
 }
 await page.click('#closeLookup');
 await page.fill('#query','NJ');
 await page.locator('article button').click();
 await page.selectOption('#county','34001');
 await page.fill('#planQuery','37777NJ0100002');
 const nj=page.locator('#matches .retail');
 await nj.locator('summary').click();
 assert.match(await nj.innerText(),/Preferred status unknown/);
 await nj.getByText('51 of 51 reviewed sites',{exact:true}).waitFor({state:'visible'});
 await page.click('#closeLookup');
 await page.fill('#query','GA');
 await page.locator('article button').click();
 await page.selectOption('#county','13001');
 await page.fill('#planQuery','60224GA0010002');
 const retail=page.locator('#matches .retail');
 await retail.locator('summary').click();
 await retail.locator('input').fill('30012');
 assert.match(await retail.innerText(),/BEASLEY DRUG COMPANY/);
 await retail.locator('input').fill('00000');
 assert.match(await retail.innerText(),/0 of 42 reviewed sites/);
 await page.click('#closeLookup');
 for(const [st,c,p,k,z,m] of [
  ['GA','13135','70893GA0010006','12001','30011','9.6'],
  ['IN','18003','35065IN0040001','95115','46704','12.2'],
  ['TX','48157','87226TX0100009','12001','77031','14.5'],
  ['FL','12057','49004FL0010039','93000','33503','21.8']
 ]){
  await page.fill('#query',st);
  await page.locator('article button').click();
  await page.selectOption('#county',c);
  await page.fill('#planQuery',p);
  await page.selectOption('#basketCode',{label:k});
  await page.selectOption('#origin',z);
  const zip=await page.locator('.zipDistance').allInnerTexts();
  assert.ok(zip.some(v=>v.includes(m+' miles')&&v.includes('Inferred Ambetter product')),p);
  await page.click('#closeLookup');
 }
 await page.fill('#query','Indiana');
 await page.locator('article button').filter({hasText:'Browse county listings'}).first().click();
 await page.selectOption('#county','18003');
 await page.fill('#planQuery','17575IN0990001');
 await page.selectOption('#basketCode',{label:'99213'});
 await page.selectOption('#origin','46704');
 assert.match(await page.locator('.zipDistance').innerText(),/4.4 miles.*46804/);
 await page.selectOption('#origin','46804');
 assert.match(await page.locator('.zipDistance').innerText(),/Same ZIP area/);
 await page.selectOption('#county','18057');
 assert.equal(await page.locator('#origin').inputValue(),'');
 await page.selectOption('#origin','46077');
 assert.equal(await page.locator('.zipDistance').count(),0);
 await page.selectOption('#basketCode',{label:'92004'});
 assert.match(await page.locator('.zipDistance').innerText(),/8.3 miles.*46280/);
 await page.click('#closeLookup');
 await page.fill('#query','ND');
 await page.locator('article button').click();
 await page.selectOption('#county','38017');
 await page.fill('#planQuery','37160ND2410002');
 await page.selectOption('#basketCode',{label:'98941'});
 await page.selectOption('#origin','58078');
 assert.equal(await page.locator('.zipDistance').count(),5);
 assert.match(await page.locator('.zipDistance').first().innerText(),/11.8 miles.*58012/);
 assert.match(await page.locator('.zipDistance').nth(1).innerText(),/Same ZIP area.*58078/);
 await page.selectOption('#basketCode',{label:'11102'});
 assert.equal(await page.locator('.zipDistance').count(),1);
 await page.click('#closeLookup');
 for(const [state,county,pid,origin,second,third,absent] of [
  ['TX','48039','47501TX0030001','77486','15.1 miles','30.0 miles','77486'],
  ['FL','12005','44228FL0040001','32401','3.4 miles','5.6 miles','32444'],
 ]){
  await page.fill('#query',state);
  await page.locator('article button').click();
  await page.selectOption('#county',county);
  await page.fill('#planQuery',pid);
  await page.selectOption('#basketCode',{label:'99213'});
  await page.selectOption('#origin',origin);
  const distances=page.locator('.zipDistance');
  const values=await distances.allInnerTexts();
  assert.equal(values.length,3);
  for(const label of ['Same ZIP area',second,third])assert.ok(values.some(v=>v.includes(label)));
  await page.selectOption('#basketCode',{label:'10060'});
  assert.equal(await distances.count(),2);
  assert.ok((await distances.allInnerTexts()).every(v=>!v.includes(absent)));
  await page.click('#closeLookup');
 }
 await page.fill('#query','IL');
 await page.locator('article button').click();
 await page.selectOption('#county','17005');
 await page.fill('#planQuery','42529IL0070012');
 const il=page.locator('#matches .formulary');
 await il.locator('summary').click();
 assert.match(await il.innerText(),/Undated 2027 parent plan/);
 assert.match(await il.innerText(),/3,849 entries/);
 const search=il.getByRole('searchbox');
 await search.fill('1191307');
 assert.match(await il.innerText(),/Conflicting quantity limits/);
 await search.fill('2717203');
 assert.match(await il.innerText(),/Pharmacy coverage is unknown/);
 assert.equal(await il.locator('.drugResults').innerText(),'');
 await search.fill('oral');
 assert.ok(await il.locator('.drugResults>div').count()>0);
 assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
 await page.click('#closeLookup');
 await testColoradoRMHP(page);
 await page.fill('#query','KY');
 await page.locator('article button').click();
 await page.fill('#planQuery','36239KY1210045');
 await page.click('#matches summary');
 const detail=await page.locator('#matches details').innerText();
 assert.ok(detail.includes('$6,000 / $12,000')&&detail.includes('$40/visit')&&detail.includes('$80/visit'));
 await page.click('#closeLookup');
 await page.fill('#query','VA');
 await page.locator('article button').click();
 await page.selectOption('#county','51001');
 await page.fill('#planQuery','88380VA0990043');
 assert.equal(await page.locator('#matches>div').count(),1);
 assert.match(await page.locator('#matches').innerText(),/Anthem/);
 assert.match(await page.locator('#matches').innerText(),/preliminary CMS/);
 assert.ok(await page.locator('#lookup').evaluate(n=>n.scrollWidth<=n.clientWidth));
 await page.fill('#planQuery','88380VA0990043');
 await page.click('#matches summary');
 const anthem=await page.locator('#matches details').innerText();
 assert.ok(anthem.includes('preferred · 30% coinsurance')&&anthem.includes('same 5 visit limit'));
 await testSentara(page);
 await testVirginiaKaiser(page);
 await page.fill('#planQuery','unknown-identifier');
 assert.equal(await page.locator('#matches>div').count(),0);
 await page.click('#closeLookup');
 await page.locator('#lookup').waitFor({state:'hidden'});
 await page.fill('#query','');
 const links=await page.locator('a').evaluateAll(nodes=>nodes.map(n=>n.href));
 for(const url of links)assert.ok(fs.existsSync(fileURLToPath(url)));
 const available=await page.locator('article:has(a)').count();
 await page.selectOption('#order','gap');
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.selectOption('#filter','rates');
 assert.equal(await cards.count(),available);
 await page.selectOption('#filter','gaps');
 assert.equal(await cards.count(),51-available);
 await page.selectOption('#filter','rates');
 await page.fill('#query','Pennsylvania');
 assert.equal(await cards.count(),1);
 await page.locator('article a').click();
 await page.waitForSelector('article strong');
 assert.match(await page.title(),/Pennsylvania/);
 await page.goto(pathToFileURL(process.argv[2]).href);
 await page.fill('#query','LA');
 await page.getByText(/Greensburg hospital cash/).click();
 await page.fill('input','10021');
 assert.equal(await page.locator('article').count(),2);
 assert.match(await page.locator('article').first().innerText(),/Setting outpatient/);
 assert.match(await page.locator('article strong').last().innerText(),/175.00/);
 assert.deepEqual(errors,[]);console.log(width,links.length);
 await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
