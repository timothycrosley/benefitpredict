// Compare browser prices to the locally verified network shards.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const zlib = require("node:zlib");
const read = path=>JSON.parse(zlib.gunzipSync(fs.readFileSync("build/rc/us-workplace/candidate/web/"+path+".json.gz")));
const base = "http://127.0.0.1:"+(process.env.RC_PORT||8137);
const index = read("index");
const dollars = cents=>new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(cents/100);
(async()=>{
  const browser=await chromium.launch();
  try {
    assert.equal(Object.keys(index.states).length,51);
    for (const width of [375,1280]) {
      const page=await browser.newPage({viewport:{width,height:850}});
      const errors=[],requests=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>requests.push(r.url().replace(/(\.(?:js|css))\?v=[a-f0-9]{10}$/, "$1")));
      await page.goto(base+"/us/workplace/");
      await page.waitForSelector("#network-field input:enabled[type=search]");
      for(const [state,network,code] of [["WA","Core","99213"],["TX","Choice-Plus","99214"],["NY","Select-Plus","99213"]]) {
        await page.fill("#network-field input[type=search]",network.replaceAll("-"," "));
        await page.press("#network-field input[type=search]","Enter");
        await page.selectOption("#state",state);
        assert.equal(await page.locator("article").count(),0);
        await page.selectOption("#code",code);
        await page.click("#submit");
        await page.waitForSelector("article");
        const allowed=1<<index.networks.indexOf(network);
        const providers=read(state+"/providers");
        const matches=read(state+"/"+code).filter(row=>row[1]&allowed).sort((a,b)=>a[3]-b[3]);
        const [pid,,,cents]=matches[0];
        assert.equal(await page.locator("article h3").first().textContent(),providers[pid][0]);
        assert.equal(await page.locator("article strong").first().textContent(),dollars(cents));
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
        await page.fill("#filter","nosuchclinic987");
        assert.equal(await page.locator("article").count(),0);
        await page.fill("#filter",providers[pid][2]);
        assert.ok(await page.locator("article").count());
        await page.fill("#filter","");
        if (state==="WA") {
          await page.click("#benefits summary");
          await page.selectOption("#rule","percent");
          await page.fill("#deductible","1");
          await page.fill("#percent","20");
          const owed=page.locator("article").first().locator("p").last();
          assert.equal(await owed.textContent(),"Est. you pay "+dollars(Math.min(100,cents)+Math.round(Math.max(0,cents-100)*.2)));
          await page.fill("#cap","0");
          assert.equal(await owed.textContent(),"Est. you pay $0.00");
          await page.fill("#cap","");
          await page.fill("#percent","101");
          assert.equal(await page.getByText(/Est. you pay/).count(),0);
          await page.selectOption("#rule","fixed");
          await page.fill("#copay","37.14");
          assert.equal(await owed.textContent(),"Est. you pay "+dollars(Math.min(3714,cents)));
        }
        console.log(width,state,network,code,matches.length);
      }
      await page.fill("#network-field input[type=search]","Choice Plus");
      await page.press("#network-field input[type=search]","Enter");
      await page.selectOption("#state","OH");
      await page.selectOption("#code","71046");
      await page.click("#submit");
      await page.waitForSelector("#review");
      assert.equal(await page.locator(".warning").count(),0);
      await page.check("#unusual");
      assert.equal(await page.locator("article strong").first().textContent(),"$0.31");
      assert.ok(await page.locator("article").first().locator(".warning").count());
      await page.reload();
      await page.waitForSelector("#network-field input:enabled[type=search]");
      assert.equal(await page.inputValue("#copay"),"37.14");
      await page.click("footer summary");
      await page.uncheck("#remember");
      assert.equal(await page.evaluate(()=>localStorage.getItem("benefitpredict.workplace.v1")),null);
      assert.ok(requests.every(url=>url.startsWith(base+"/")&&!/nosuchclinic|37\.14|\?/.test(url)));
      assert.deepEqual(errors,[]);
      await page.close();
    }
  } finally { await browser.close(); }
})();
