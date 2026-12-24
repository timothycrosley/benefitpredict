// Run with the compact national pilot and the loopback preview server.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { gunzipSync } = require("node:zlib");
const read = path => JSON.parse(gunzipSync(readFileSync("build/rc/static-workplace/"+path+".json.gz")));
const base = "http://127.0.0.1:"+(process.env.RC_PORT||8137);
const cases = [
  ["cigna","NATIONAL OAP","WA"],
  ["bcbs","Premera Blue Cross (BlueCard)","WA"],
  ["aetna","Aetna Choice POS II","TX"],
  ["uhc","UnitedHealthcare Choice Plus","NY"],
];
(async()=>{
  const {providerLabel}=await import("../site/us/workplace/providers.js");
  const {decode} = await import("../site/us/workplace/blocks.js");
  for (const [payer,network,state] of cases) {
    if(process.argv.length>2&&!process.argv.includes(payer)) continue;
    const root = "r2/us/workplace/data/expanded/"+payer+"/";
    const [,names,files,terms] = read(root+"index");
    const index = read(root+state+"/index"), offices = read(root+state+"/providers");
    for (const code of ["99213","80053","MS-DRG-470","J1100"]) {
      const reference = read("work/reference/"+[payer,state,code].join("-"));
      if (!Object.hasOwn(index,code)) {
        assert.deepEqual(reference,[]);
        continue;
      }
      const slice = read(root+state+"/part-"+index[code])[code];
      const result = decode(slice,files[names.indexOf(network)]);
      const [sources=[],links={},formats=[],rows=[]] = reference;
      assert.deepEqual(result.sources,sources);
      assert.deepEqual(terms.filter(t=>result.formats.has(t[0])),formats.sort((a,b)=>a[0]-b[0]));
      assert.equal(result.records.length,rows.length);
      for (const [i,[pid,[id],fmt,cents]] of result.records.entries()) {
        const row = rows[i];
        assert.deepEqual([...offices[pid],fmt,cents],row.slice(0,5));
        assert.equal(result.links[id].toString(16),links[row[5][0]]);
      }
      console.log("Verified",payer,state,code,rows.length);
    }
  }
  const browser=await chromium.launch();
  try {
    for(const width of [375,1280]) {
      const page=await browser.newPage({viewport:{width,height:880}});
      const errors=[],requests=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>requests.push(r.url().replace(/(\.(?:js|css))\?v=[a-f0-9]{10}$/, "$1")));
      page.setDefaultTimeout(25000);
      await page.goto(base+"/us/workplace/");
      await page.waitForSelector("#network-field input:enabled[type=search]");
      for(const [payer,network,state] of cases) {
        if(process.argv.length>2&&!process.argv.includes(payer)) continue;
        const search=page.getByRole("combobox",{name:"Workplace network"});
        await search.fill(payer+" "+network);
        await page.getByRole("option").filter({hasText:network}).first().click();
        assert.equal(await page.inputValue("#network"),network);
        await page.selectOption("#state",state);
        await page.fill("#billing","99213");
        const response=page.waitForResponse(r=>r.url().includes("/expanded/"+payer+"/"+state+"/part-"));
        await page.click("#submit");
        assert.equal((await response).headers()["content-encoding"],"gzip");
        const [sources,links,terms,prices]=read("work/reference/"+payer+"-"+state+"-99213");
        await page.waitForSelector("article strong");
        assert.ok(terms.length && prices.length);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
        if (await page.isVisible("#review")) await page.check("#unusual");
        const price=page.locator("article strong").first();
        const money=n=>new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(n/100);
        assert.equal(await price.textContent(),money(prices[0][4]));
        if (sources.length>1) {
          const [id,name,hash]=sources.at(-1);
          await page.selectOption("#source",String(id));
          const row=prices.find(r=>r[5].some(n=>BigInt("0x"+links[n]) & (1n<<BigInt(id-1))));
          assert.equal(await price.textContent(),money(row[4]));
          assert.equal(await page.locator("article h3").first().textContent(),providerLabel(row[0]).title);
          await page.locator("article summary").first().click();
          await page.locator("article details").first().getByText(hash.slice(0,8),{exact:false}).waitFor();
          assert.ok((await page.locator("article details").first().textContent()).includes(name));
        }
        await page.fill("#billing","D0120");
        await page.click("#submit");
        assert.equal(await page.locator("article").count(),0);
        assert.match(await page.textContent("#status"),/No qualifying/);
        console.log(width,payer,state,sources.length,prices.length);
      }
      assert.deepEqual(errors,[]);
      assert.ok(requests.every(url=>url.startsWith(base+"/")&&!url.includes("?")));
      await page.close();
    }
  } finally { await browser.close(); }
})();
