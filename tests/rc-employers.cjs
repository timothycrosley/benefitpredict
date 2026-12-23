// Run against scripts.wa_ratecommons_preview after building rc_employers.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const zlib = require("node:zlib");
const read = path => JSON.parse(zlib.gunzipSync(fs.readFileSync("build/rc/"+path+".json.gz")));
const december = fs.existsSync("build/rc/sync/candidate/plans.json.gz");
const plans = read(december ? "sync/candidate/plans" : "employers/plans");

(async()=>{
  const browser = await chromium.launch();
  try {
    for(const width of [375,1280]) {
      const page = await browser.newPage({viewport:{width,height:850}});
      page.setDefaultTimeout(20000);
      const errors=[],requests=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>requests.push(r.url()));
      await page.goto("http://127.0.0.1:"+(process.env.RC_PORT||8137)+"/wa/workplace/providers.html");
      for(const [employer,payer,product] of [
        ["Boeing","aetna","Health Network Only"], ["Costco","aetna","Choice POS II"],
        ["Starbucks","cigna","Local Plus"], ["Amazon","aetna","AHF Choice POS II"],
        ...(december ? [["Microsoft Corporation","bcbs-dec","Your Choice NGF"],
          ["Chief Seattle Club","uhc-dec","United-Healthcare-POS"],
          ["The Kroger Co","anthem-dec","SELECTNETWORK PPO PRODUCT"]] : [])
      ]) {
        const [sources,records] = plans[payer];
        const record = records.find(([s,n])=>s.replaceAll("-"," ").toLowerCase().includes(employer.toLowerCase()) && n.includes(product));
        const allowed = new Set(record[3].map(i=>sources[i]));
        const data = name=>read(payer.endsWith("-dec") ? "sync/candidate/web/"+payer+"/"+name : "provider/candidate/r2/releases/wa-workplace-providers-2026.10.1/WA/"+payer+"/"+name);
        const nets = data("networks").filter(r=>allowed.has(r[1]));
        const [masks,rows] = data("99213");
        const providers = data("providers");
        await page.fill("#employer",employer);
        await page.locator("#plans button").filter({hasText:product}).first().click();
        if(payer.endsWith("-dec")) {
          assert.equal(await page.inputValue("#payer"),payer);
          const hint = await page.textContent("#hint");
          assert.match(hint,{"uhc-dec":/January 1, 2027/,"bcbs-dec":/December 2/,"anthem-dec":/November 10/}[payer]);
        }
        if(!await page.inputValue("#code")) {
          await page.fill("#code","99213");
          await page.click("form button");
        }
        await page.waitForSelector("#network");
        const options = await page.locator("#network option").evaluateAll(os=>os.map(o=>o.value).filter(Boolean));
        const expected = new Map();
        for(const [id] of nets) {
          const matches = rows.filter(([r,p])=>providers[p][0]==="King" &&
            (BigInt("0x"+masks[r]) & (1n<<BigInt(id))));
          if(matches.length) expected.set(String(id),matches);
        }
        assert.deepEqual(options.sort(),[...expected.keys()].sort());
        assert.ok(options.length);
        if(allowed.size>1) {
          assert.equal(await page.locator("article").count(),0);
          await page.click("#compareFiles");
          const shown = await page.locator("article details p").allTextContents();
          assert.ok(shown.length);
          assert.ok(shown.every(line=>nets.some(n=>line===n[1].slice(0,8)+" · "+n[3])));
          await page.selectOption("#network",options[0]);
        }
        const cheapest = expected.get(options[0]).sort((a,b)=>a[5]-b[5])[0];
        assert.equal(await page.locator("article h3").first().textContent(),providers[cheapest[1]][1]);
        assert.equal(await page.locator("article strong").first().textContent(),"$"+(cheapest[5]/100).toFixed(2));
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
        console.log(width,employer,options.length,"linked files with prices");
      }
      await page.fill("#employer","NoSuchSponsor987");
      await page.waitForSelector("#hint:text('No linked employer')");
      assert.equal(await page.locator("article").count(),0);
      assert.equal(await page.isVisible("form"),false);
      await page.click("#clearPlan");
      assert.ok(await page.isVisible("#payer"));
      assert.ok(requests.every(u=>u.startsWith("http://127.0.0.1:"+(process.env.RC_PORT||8137)+"/") &&
        !/boeing|costco|amazon|microsoft|kroger|seattle|starbucks|nosuchsponsor/i.test(u)));
      assert.deepEqual(errors,[]);
      await page.close();
    }
  } finally {await browser.close();}
})();
