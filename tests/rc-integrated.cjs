// With the pinned workplace, care and county mirrors on the local preview.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const origin=process.env.TEST_ORIGIN||"http://127.0.0.1:8123";
(async()=>{
 const browser=await chromium.launch();
 try {
  for(const width of [390,1280]) {
    const page=await browser.newPage({viewport:{width,height:850},reducedMotion:"reduce"});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.goto(origin+"/id/ada/");
    await page.click("#person-coverage [data-cov=workplace]");
    await page.waitForSelector(".work-overview [role=combobox]:enabled");
    assert.equal(await page.innerText("#modes [aria-pressed=true]"),"Insurance");
    assert.ok(await page.isHidden("#year-slot"));
    const left=await page.locator(".work-benefits").boundingBox();
    const right=await page.locator(".work-overview").boundingBox();
    if(width>900) {
      assert.equal(left.y,right.y);
      assert.ok(left.width>500 && right.x>=left.x+left.width);
    } else assert.ok(right.y+right.height<=left.y);
    const input=page.locator(".work-overview [role=combobox]");
    await input.fill("cigna national oap");
    await input.press("Enter");
    for (const [name,value] of [["copay","20"],["monthly","100"]]) {
      const field=page.locator(".work-benefits [name="+name+"]");
      await field.fill(value);
      await field.press("Tab");
    }
    await page.click('[data-work-mode="estimate"]');
    assert.ok(await page.isHidden(".work-network"));
    await page.selectOption(".work-care [data-care]","pcp");
    await page.locator("[data-person-year]").filter({hasText:"$1,220.00"}).waitFor();
    assert.match(await page.innerText(".work-care"),/Network median/);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
    await page.click('[data-work-mode="results"]');
    await page.click("#add-person");
    await page.waitForSelector('#planResults');
    assert.ok(await page.isHidden(".work-benefits"));
    await page.locator("#people-tabs .person-tab").first().click();
    await page.waitForSelector(".work-benefits");
    assert.equal(await page.inputValue(".work-benefits [name=copay]"),"20");
    assert.match(await page.innerText(".wp-selected"),/NATIONAL OAP/);
    await page.click("#person-coverage [data-cov=market]");
    await page.waitForSelector("#planResults");
    assert.deepEqual(errors,[]);
    console.log("Ada workplace benefits, pricing and household switching",width);
    await page.close();
  }
  for(const [width,route] of [[390,"/"],[1280,"/"],[390,"/tx/harris/"],[390,"/wa/king/"],[390,"/wa/pierce/"]]) {
    const page=await browser.newPage({viewport:{width,height:850},reducedMotion:"reduce"});
    page.setDefaultTimeout(10000);
    const errors=[],requests=[];
    page.on("pageerror",e=>errors.push(e.message));
    page.on("request",r=>requests.push(r.url()));
    console.log("Testing",route,width);
    await page.goto(origin+route);
    const home=route==="/",wa=route.startsWith("/wa/");
    const state=wa?"WA":"TX";
    const frame=page.frameLocator("#workplace-search iframe");
    if(home){
      await page.waitForSelector("#plot:visible");
      const sample=async text=>page.locator("#sample").filter({hasText:text}).waitFor();
      await sample("1,459,657,391 rates");
      await page.fill("#procedure","73721");
      await page.press("#procedure","Enter");
      await sample("209,302 rates");
      assert.match(await page.innerText("#scope-note"),/unusual reported/);
      await page.selectOption("#order","high");
      await page.click("#providers button:first-child");
      assert.equal(await page.innerText("#rate-price"),"$29,112.31");
      assert.equal(await page.innerText("#rate-heading"),"Cadillac Family Practice + 11 others · Billing group");
      assert.match(await page.innerText("#rate-source"),/Unusually high · 72.9×/);
      assert.match(await page.innerText("#rate-source"),/does not identify which practice/);
      await page.click("#dismiss");
      await page.fill("#procedure","0208U");
      await page.press("#procedure","Enter");
      await sample("195 rates");
      await page.fill("#procedure","99213");
      await page.press("#procedure","Enter");
      await sample("2,267,939 rates");
      await page.selectOption("#map-state","TX");
      await sample("333,890 rates");
      await page.selectOption("#map-county","48201");
      await sample("62,441 rates");
      await page.selectOption("#coverage-scope","market");
      await sample("5,723 rates");
      await page.selectOption("#coverage-scope","work");
      await sample("56,718 rates");
      await page.click("#network-scope");
      await page.fill("#network-search","bcbs");
      await page.locator("#network-results button").filter({hasText:"Harris County · 18,078 billing locations"}).first().waitFor();
      await page.fill("#network-search","cigna national oap");
      await page.locator("#network-results button").filter({hasText:/NATIONAL OAPWorkplace/}).first().click();
      await sample("23 rates");
      await page.click("#providers button:first-child");
      assert.match(await page.innerText("#rate-source"),/Cigna · NATIONAL OAP/);
      assert.equal(await page.locator("#workplace-search").count(),0);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
    }else{
      await page.click("#person-coverage [data-cov=workplace]");
      if(wa) await page.click('[data-mode="plan"]');
      assert.ok(await page.isHidden("#coverage-tools"));
      assert.ok(await page.isHidden("#medicaidPlans"));
      const root=page.locator(wa?"#wp-networks":"[data-network-picker]").first();
      assert.equal(await root.locator("select").count(),0);
      const search=root.getByRole("combobox",{name:"Workplace network"});
      await search.fill("bcbs");
      const nearest=root.getByRole("option").first();
      const place=wa ? (route.includes("king") ? "King County · 5,701" : "Pierce County · 1,700") : "Harris County · 18,078";
      assert.ok((await nearest.innerText()).includes(place),await nearest.innerText());
      assert.match(await nearest.innerText(),wa ? /Regence BlueShield of Washington/ : /BCBSTX Blue Choice PPO/);
      await search.fill("no-such-network");
      assert.match(await root.innerText(),/No matching networks/);
      await search.fill("cigna oap national");
      const chip=root.getByRole("button",{name:"Aetna"});
      await chip.click();
      assert.equal(await root.getByRole("option").count(),0);
      await root.getByRole("button",{name:"Cigna"}).click();
      assert.match(await root.getByRole("option").first().innerText(),/NATIONAL OAP/);
      await chip.click();
      await search.press("ArrowDown");
      await search.press("Enter");
      if (wa) {
        assert.equal((await page.innerText('[data-mode="plan"]')).trim(),"Insurance");
        await page.fill("#wp-copay","20");
        await page.click('[data-mode="have"]');
        assert.ok(await page.isHidden("#workplace-bar"));
        assert.ok(await page.isHidden("#county-tools"));
        assert.equal(await page.locator("#have [name=network],#rc-fetch-rate").count(),0);
        await page.waitForSelector("#eob .owe strong");
        assert.equal(await page.innerText("#eob .owe strong"),"$20.00");
        await page.waitForSelector("#wp-offices article");
        await page.fill("#wp-offices input","nosuchclinic");
        assert.equal(await page.locator("#wp-offices article").count(),0);
        await page.click('[data-mode="plan"]');
        assert.match(await page.innerText("#rc-selected"),/NATIONAL OAP/);
        if (route==="/wa/king/") {
          await page.click("#rc-clear");
          await search.fill("choice pos");
          await root.getByRole("option",{name:/Aetna Choice POS II/}).click();
          await page.click('[data-mode="have"]');
          await page.fill("#have-q","99213");
          await page.click('#have-picker [data-r2-code="99213"]');
          await page.waitForSelector('#eob:has-text("99213") .owe strong');
          await page.fill("#wp-offices input","22nd street mri");
          const group=page.locator("#wp-offices article").first();
          assert.equal(await group.locator("strong").innerText(),"22nd Street MRI Facility + 103 others · Billing group");
          await page.fill("#wp-offices input","NYU Dental Faculty Practice");
          assert.equal(await group.locator("strong").innerText(),"NYU Dental Faculty Practice - SP + 103 others · Billing group");
          await group.locator("summary").click();
          await group.locator("li").first().waitFor();
          assert.equal(await group.locator("li").count(),104);
          await page.click('[data-mode="plan"]');
        }
        await page.click('[data-mode="find"]');
        assert.ok(await page.isHidden("#county-tools"));
        await page.click("#person-coverage [data-cov=market]");
        assert.equal(await page.locator('#coverage-tools, #medicaidPlans, #publicGuide').count(),0);
      } else {
        await page.click("[data-workplace-prices]");
        await frame.locator("#billing:visible").waitFor();
        await page.waitForFunction(()=>document.querySelector("#workplace-search iframe").contentDocument.querySelector("#network").value==="NATIONAL OAP");
        assert.equal(await frame.locator("#state").inputValue(),state);
        await frame.locator("#billing").fill("99213");
        await frame.locator("#submit").click();
        await frame.locator("#prices article").first().waitFor();
        await frame.locator("#filter").fill("nosuchclinic");
        assert.equal(await frame.locator("#prices article").count(),0);
        await page.click("#workplace-search button");
      }
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
    }
    if (route==="/tx/harris/") {
      await page.goto(origin);
      await page.waitForSelector('#sample:text("Choose a service")');
      assert.equal(await page.inputValue("#coverage-scope"),"work");
      await page.click('#popular button[value="99213"]');
      await page.waitForSelector('#sample:text("23 rates")');
      assert.match(await page.innerText('#sample'),/Cigna · NATIONAL OAP/);
    }
    assert.deepEqual(errors,[]);
    assert(requests.some(s=>s.includes("/releases/workplace-")&&s.includes("/part-")));
    assert(!requests.some(s=>s.includes("nosuchclinic")||s.includes("ratecommons.org")||s.includes("NATIONAL%20OAP")));
    await page.close();
  }
 } finally {await browser.close();}
})()
