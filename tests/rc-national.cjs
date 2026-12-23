// Run with the compact national pilot and the loopback preview server.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const base = "http://127.0.0.1:"+(process.env.RC_PORT||8137);
const cases = [
  ["cigna","NATIONAL OAP","WA"],
  ["bcbs","Premera Blue Cross (BlueCard)","WA"],
  ["aetna","Aetna Choice POS II","TX"],
  ["uhc","UnitedHealthcare Choice Plus","NY"],
];
(async()=>{
  const browser=await chromium.launch();
  try {
    for(const width of [375,1280]) {
      const page=await browser.newPage({viewport:{width,height:880}});
      const errors=[],requests=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>requests.push(r.url()));
      page.setDefaultTimeout(25000);
      await page.goto(base+"/us/workplace/");
      await page.waitForSelector("#submit:enabled");
      for(const [payer,network,state] of cases) {
        if(process.argv.length>2&&!process.argv.includes(payer)) continue;
        await page.selectOption("#payer",payer);
        await page.waitForSelector("#network:enabled");
        if(await page.isVisible("#networkFilter")) await page.fill("#networkFilter",network.split(" ")[0]);
        await page.selectOption("#network",network);
        await page.selectOption("#state",state);
        await page.fill("#billing","99213");
        const response=page.waitForResponse(r=>r.url().includes("/expanded/"+payer+"/"+state+"/99213/"));
        await page.click("#submit");
        const [sources,links,terms,prices]=await (await page.request.get((await response).url())).json();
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
          assert.equal(await page.locator("article h3").first().textContent(),row[0]);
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
