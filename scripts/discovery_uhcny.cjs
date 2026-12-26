// Public NYS facility search. Retain only visible issuer, location and service evidence.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {chromium} = require("playwright");
const origin = "https://pndslookup.health.ny.gov/";

async function search(page, query, county, zip, street) {
    const res = await page.goto(origin, {waitUntil:"domcontentloaded",timeout:18000});
    assert.equal(res.status(), 200);
    await page.getByRole("button",{name:"Search by facility to find a Health Plan"}).click();
    await page.getByRole("textbox",{name:"ABC Facility"}).fill(query);
    await page.getByRole("combobox",{name:"County"}).selectOption({label:county});
    await page.getByRole("button",{name:"Search",exact:true}).click();
    const rows = page.getByRole("row");
    await rows.nth(1).waitFor();
    const names = (await rows.allInnerTexts()).filter(t=>t.includes("Services provided at this facility"));
    const links = page.getByText(/Click to show Health Plan \/ location information/i);
    assert.equal(names.length,await links.count());
    const refreshed=(await page.locator("body").innerText()).match(/Last Refreshed:\s*(\d+\/\d+\/\d+)/)[1];
    const checked=[];
    for (const [index,name] of names.entries()) {
        if (!name.includes(zip) || !name.includes(street) || !name.split('\t')[0].includes('HOSPITAL')) continue;
        await links.nth(index).click();
        const cell=links.nth(index).locator('xpath=ancestor::td[1]');
        await cell.getByText("Products this facility participates with.",{exact:false}).filter({visible:true}).first().waitFor({timeout:2000}).catch(()=>{});
        checked.push(name.trim().replace(/\s+/g,' '));
        const product=cell.getByText(/United Healthcare - Individual Marketplace QHP/i).filter({visible:true});
        const results=[];
        for(const item of await product.all()) {
            const box = await item.evaluate(el=>{
                for(let parent=el; parent && parent.tagName!=="TD"; parent=parent.parentElement) {
                    const lines=parent.innerText.trim().split("\n").map(t=>t.trim()).filter(Boolean);
                    if (lines[0]?.startsWith("UnitedHealthcare of New York Inc.") &&
                            lines.includes("Products this facility participates with.")) {
                        return lines.slice(0,lines.indexOf("Type of Facility:")).filter(t=>t!=="report an error");
                    }
                }
                return null;
            });
            if(box && box.some(s=>s.includes(zip)) && box.some(s=>s.includes(street)))results.push({box,reported:await item.innerText(),item});
        }
        if(!results.length)continue;
        // Collapse only exact duplicate location, product and submission date.
        assert.equal(new Set(results.map(r=>JSON.stringify([r.box,r.reported]))).size,1);
        const {item,box,reported}=results.at(-1);
        await item.locator("..").getByRole("link",{name:"Services"}).click();
        const heading = "Services reported by this health plan at this location.";
        await page.getByText(heading,{exact:true}).filter({visible:true}).first().waitFor();
        const inpatient=await page.getByText("Hospital Inpatient",{exact:true}).filter({visible:true}).count();
        return {query,county,zip,origin,source:page.url(),refreshed,checked,
            location:box,reported,matching_displays:results.length,service:inpatient===1?"Hospital Inpatient":"unverified"};
    }
    throw new Error("Check aliases "+JSON.stringify(checked));
}

(async()=>{
    const folder=process.argv[2];
    assert(folder && fs.statSync(folder).isDirectory());
    const browser = await chromium.launch({args:["--renderer-process-limit=1"]});
    try {
        const page = await browser.newPage({viewport:{width:1480,height:1000}});
        page.setDefaultTimeout(8500);
        for(const args of [["Huntington Hospital","Suffolk","11743","270 PARK"],["Francis Hospital","Nassau","11576","100 PORT"],["Joseph Hospital","Nassau","11714","4295 HEMPSTEAD"]]) {
            const path=folder+"/"+args[2]+".json";
            if (fs.existsSync(path)) continue;
            try {
                const result=await search(page,...args);
                console.log(result);
                fs.writeFileSync(path,JSON.stringify(result,null,2)+"\n",{flag:"wx"});
            } catch(err) {
                console.log(args[0],err.message.slice(0,360));
                process.exitCode=1;
            }
        }
    } finally {
        await browser.close();
    }
})().catch(err=>{ console.error(err.message); process.exitCode=1; });
