// Open the Nevada DOI public SilverSummit report, then only its published detail links.
// Each duplicate is independently checked. Keep record numbers and approved term hashes.
// Never record page sessions, navigation checksums, cookies or applicant information.
const { chromium } = require("playwright");
const fs = require("node:fs");

const source =
  "https://di.nv.gov/nv/r/doi/insurance-rates/health-insurance-rates";
const carrier = "SilverSummit Healthplan, Inc.";
const assert = require("node:assert/strict");
async function main() {
  const browser = await chromium.launch({
    args: ["--renderer-process-limit=1"],
  });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(20000);
    const resp = await page.goto(source, { waitUntil: "domcontentloaded" });
    console.log("response", resp.status(), await page.title());
    for (const [key, value] of Object.entries({
      PLAN_YEAR: "1/1/2027",
      ONEXCHANGE: "Yes",
      INS_TYPE: "Individual",
      CARRIER: carrier,
      AGE: "21",
    })) {
      await page.selectOption("#P2_" + key, value);
    }
    const search = page
      .getByRole("button", { name: "Search", exact: true })
      .first();
    await Promise.all([
      page.waitForNavigation({ waitUntil: "domcontentloaded" }),
      search.click(),
    ]);
    const report = page.locator("#xlsx_ir");
    const rows = report.locator("table tbody tr td:first-child a");
    await rows
      .first()
      .waitFor({ timeout: 9000 })
      .catch(() => {});
    for (const [key, value] of Object.entries({
      PLAN_YEAR: "1/1/2027",
      ONEXCHANGE: "Yes",
      INS_TYPE: "Individual",
      CARRIER: carrier,
      AGE: "21",
    })) {
      assert.equal(await page.inputValue("#P2_" + key), value);
    }
    console.log("report", await rows.count());

    assert.equal(await page.inputValue("#P2_COUNTY"), "All");
    if ((await rows.count()) === 50)
      await page.selectOption("#xlsx_row_select", { label: "All" });
    await rows.nth(611).waitFor({ state: "attached" });
    assert.equal(await rows.count(), 612);
    const targets = JSON.parse(
      fs.readFileSync("build/discovery-nv/review/exceptions.json", "utf8"),
    ).exceptions;
    const nv = JSON.parse(fs.readFileSync("site/us/data/NV.json", "utf8"));
    const all = await report.locator("table tbody tr").evaluateAll((els) =>
      els.map((e) => {
        const cells = [...e.cells].map((c) => c.innerText);
        return { cells, link: e.cells[0]?.querySelector("a")?.href };
      }),
    );
    console.log(
      "carrier",
      all
        .filter((e) => e.cells.length === 1)
        .map((e) => e.cells[0])
        .slice(0, 3),
    );
    const battle = all.filter((e) => e.cells[0].includes("Battle Born"));
    console.log("battle", battle.length, battle[0].cells, [
      ...new Set(battle.map((r) => r.cells[4])),
    ]);
    const toRead = targets.flatMap((row) =>
      battle
        .filter(
          (r) =>
            r.cells[4] === nv[row.county][0].replace(/ County$/, "") &&
            r.cells[0] === row.name,
        )
        .map((r) => ({ record: r, target: row })),
    );
    console.log("targets", toRead.length);
    const details = await browser.newPage();
    details.setDefaultTimeout(15000);

    const crypto = require("node:crypto");
    const digest = (data) =>
      crypto.createHash("sha256").update(data).digest("hex");
    const stem = new URL("health-rates-details", source).href;
    const name = process.argv[2] || "build/discovery-nvdoi/age21.json";
    assert(
      name.startsWith("build/discovery-nvdoi/") &&
        !name.includes("..") &&
        !fs.existsSync(name),
    );
    assert.deepEqual(
      all.filter((e) => e.cells.length === 1).map((e) => e.cells[0]),
      ["Carrier: " + carrier],
    );
    assert.equal(toRead.length, 42);
    const controls = {
      plan_year: "2027",
      on_exchange: "Yes",
      market: "Individual",
      carrier,
      age: 21,
      county: "All",
    };
    const proof = {
      source,
      controls,
      checked: new Date().toISOString().slice(0, 10),
      rows: 612,
      exceptions: [],
    };
    for (const {
      record: { cells, link },
      target,
    } of toRead) {
      const info = new URL(link),
        id = info.searchParams.get("p3_id"),
        linkedPlan = info.searchParams.get("p3_plan_id");
      assert.equal(info.origin + info.pathname, stem);
      assert(/^\d+$/.test(id));
      assert.equal(linkedPlan, "");
      const [plan, metal, on, hsa, county, partial, price, ded, rx] = cells;
      assert.equal(on, "Yes");
      assert.equal(partial, "");
      const response = await details.goto(link, {
        waitUntil: "domcontentloaded",
      });
      assert.equal(response.status(), 200);
      const actual = await details.inputValue("#P3_PLAN_ID");
      const body = (await details.locator("body").innerText()).replace(
        /\s+/g,
        " ",
      );
      const phrases = [
        carrier + " " + plan + " Plan Year: 2027 Market Segment: Individual",
        `Medical Deductible: ${ded} Metal Tier: ${metal} Exchange: Yes Drug Deductible: ${rx}`,
        `Rate Status: Approved County: ${county} Health Savings: ${hsa} Approved Cost: ${price} Age: 21`,
      ];
      for (const phrase of phrases)
        if (!body.includes(phrase)) {
          console.log(
            "Check terms",
            phrase,
            body.slice(body.indexOf(carrier), body.indexOf(carrier) + 410),
          );
          throw new Error("Approval text changed");
        }
      assert(/^45142NV\d{7}$/.test(actual));
      proof.exceptions.push({
        county: target.county,
        cells,
        detail_page: stem,
        record: id,
        linked_plan: linkedPlan || null,
        reported_plan: actual,
        approval_sha256: digest(phrases.join("\n")),
      });
      console.log(target.county, plan.split(" ").at(-1), id, actual);
      await details.waitForTimeout(450);
    }
    fs.writeFileSync(name, JSON.stringify(proof, null, 2) + "\n", {
      flag: "wx",
    });
    console.log(
      "Checked",
      proof.exceptions.length,
      digest(fs.readFileSync(name)),
    );
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e.message.replace(/\?[^\s]*/g, ""));
  process.exitCode = 1;
});
