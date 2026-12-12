// Collect the public finder results in a fresh scratch directory.
// No member accounts, personal addresses, or prescriptions are used.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const folder = process.argv[2];
const smoke = process.argv.includes("--sample");
const save = (name, result) => fs.writeFileSync(path.join(folder, name + ".json"), JSON.stringify(result));
const areas = "98101 98004 98032 98115 98052 98033 98022 98065 98038 98133 98003 98166 98118 98117 98002 98027 98011";
const searches = list => smoke ? ["98101"] : list.split(" ");
const byPath = suffix => r => new URL(r.url()).pathname.endsWith(suffix) && r.status() === 200;

async function regence(page) {
  await page.goto("https://www.shop.regence.com/individual/pharmacy", {waitUntil: "domcontentloaded"});
  const input = page.locator("#pac-input");
  for (const zip of searches(areas + " 98103 98125 98199 98116 98104 98188 98058 98055 98074 98007 98040 98034 98072 98070 98019 98045 98014 98028 98092")) {
    await input.fill(zip);
    const place = page.locator(".pac-item").filter({hasText:zip}).filter({hasText:/, WA/}).first();
    await place.waitFor();
    const [response] = await Promise.all([page.waitForResponse(byPath("/api/prime")), place.click()]);
    const rows = (await response.json()).data.rxPlanPharmaciesNearMe;
    if (!rows?.length) throw Error("No Regence results for " + zip);
    save("reg-" + zip, rows);
    await page.waitForTimeout(1200);
  }
}

async function bridge(page, zips = searches(areas)) {
  for (const zip of zips) {
    await page.goto("https://www.myprime.com/v/BSH/COMMERCIAL/BSHEF4T/en/find-pharmacy.html", {waitUntil:"domcontentloaded"});
    const input = page.locator("#pharmacies-search-query");
    await input.waitFor();
    await page.waitForTimeout(3500);
    await input.pressSequentially(zip, {delay:100});
    await page.waitForTimeout(1500);
    const [resp] = await Promise.all([
      page.waitForResponse(byPath("/memberportal-common/pharmacy")),
      (async () => {
        await page.keyboard.press("ArrowDown");
        await page.keyboard.press("Enter");
        await page.waitForTimeout(1500);
        const submit = page.locator("#pharmacy-search-submit");
        if (await submit.isVisible() && await submit.isEnabled()) await submit.click({timeout:2000}).catch(() => {});
      })()
    ]);
    const result = await resp.json();
    if (!result.data.pharmacy.length) throw Error("No BridgeSpan results for " + zip);
    save("bridge-" + zip, result);
  }
}

async function optum(page, zips = searches("98101 98004 98003 98133 98052 98027 98002 98032 98022 98070"), cities = {}) {
  for (const zip of zips) {
    await page.goto("https://welcome.optumrx.com/rxexternal/external-pharmacy-locator?infoid=IEXNTWK&type=ClientPharmacy&var=IEXNTWK", {waitUntil:"domcontentloaded"});
    const input = page.locator("input[id^=address]:not([name=pharmacyName])").first();
    const term = cities[zip] || ({"98032": "Kent, WA", "98027": "Issaquah, WA", "98101": "98101"})[zip] || zip + " WA";
    await input.pressSequentially(term,{delay:80});
    await page.waitForTimeout(1500);
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    let next = page.getByRole("button", {name:"Search",exact:true});
    for (let i=1; i<=50; i++) {
      const [resp] = await Promise.all([page.waitForResponse(byPath("/pharmacy/pharmacy-search")), next.click()]);
      const {pharmacies,pagination} = (await resp.json()).data.pharmaciesData;
      if (pagination.pageNumber !== i || pagination.totalPages > 50) throw Error("Review Optum pagination");
      save("uhc-" + zip + "-" + i, pharmacies.filter(s => s.state === "WA" && s.isInNetwork === true)
        .map(({npi,zip,addressLine1})=>({npi,zip,addressLine1})));
      if (smoke || i === pagination.totalPages) break;
      next = page.getByRole("button", {name:/next page/i}).first();
      await page.waitForTimeout(1200);
    }
  }
}

module.exports = {bridge, optum};
if (require.main === module) (async () => {
  if (fs.readdirSync(folder).length) throw Error("Use an empty directory for a fresh snapshot");
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH});
  try {
    for (const run of [regence, bridge, optum]) {
      const page = await browser.newPage();
      console.log("Searching", run.name);
      await run(page);
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
