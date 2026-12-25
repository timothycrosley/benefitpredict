// Visible New York public facility search only. No hidden endpoints.
const fs = require('node:fs');
const {chromium} = require('playwright');

(async () => {
    const browser = await chromium.launch({args: ["--renderer-process-limit=1"]});
    try {
        const page = await browser.newPage();
        page.setDefaultTimeout(12000);
        const origin = "https://pndslookup.health.ny.gov/";
        const query = "Brookdale Hospital";
        await page.goto(origin, {waitUntil: "domcontentloaded"});
        await page.getByRole("button", {name: "Search by facility to find a Health Plan"}).click();
        await page.getByRole("textbox", {name: "ABC Facility"}).fill(query);
        await page.getByRole("combobox", {name:"County"}).selectOption({label:"Kings"});
        await page.getByText("Advanced Search", {exact:true}).click();
        await page.getByRole("combobox", {name:"Type of Facility"}).selectOption({label:"Hospital"});
        await page.getByRole("button", {name:"Search",exact:true}).click();
        const links = page.getByText(/Click to show Health Plan \/ location information/i);
        await links.first().waitFor();
        const refreshed = (await page.locator("body").innerText()).match(/Last Refreshed:\s*(\d+\/\d+\/\d+)/)[1];
        const observations = [];
        const names = (await page.getByRole("row").allInnerTexts()).filter(t=>t.includes("Services provided at this facility"));
        if (names.length !== await links.count()) throw Error("Check results");
        for (const [idx, link] of (await links.all()).entries()) {
            const title = names[idx].trim().replace(/\s+/g," ");
            if (!title.includes("11212") || !title.includes("1 BROOKDALE")) continue;
            await link.click();
            const cell = link.locator("xpath=ancestor::td[1]");
            await cell.getByText("Products this facility participates with.",{exact:false}).first().waitFor();
            const lines = (await cell.innerText()).split("\n").map(x=>x.trim()).filter(Boolean);
            const labels = lines.filter(x=> /EmblemHealth|MetroPlus/i.test(x) && /individual|QHP/i.test(x));
            observations.push({title,labels});
        }
        const data = {query,origin,refreshed,facility:"Hospital",market:"all",observations};
        console.log(data,observations.flatMap(x=>x.labels));
        if (observations.length) fs.writeFileSync(process.argv[2],JSON.stringify(data,null,2)+"\n",{flag:"wx"});
    } finally {
        await browser.close();
    }
})().catch(e=>{console.error(e.message);process.exitCode=1;});
