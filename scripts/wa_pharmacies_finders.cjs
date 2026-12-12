// Largest pharmacy clusters plus outlying communities in counties served by each carrier.
// These are search leads only. A match never adds coverage to a specific plan.
const {chromium} = require("playwright");
const {bridge, optum} = require("./collect_finders.cjs");
const cities = {
  "98382":"Sequim, Washington, USA", "99163":"Pullman, Washington, USA",
  "99344":"Othello, Washington, USA", "98520":"Aberdeen, WA", "98926":"Ellensburg, WA",
  "99122":"Davenport, Washington, USA", "98402":"Tacoma, WA", "99216":"Spokane Valley, WA",
  "98597":"Yelm, WA", "98901":"Yakima, Washington, USA", "98944":"Sunnyside, WA"
};
const searches = [
  [bridge, "99336 99352 98660 98684 99328 99301 98310 98370 98620 98402 98372 98335 98273 98221 98201 98036 98270 98272 99201 99216 98501 98597 99362 98901 98944"],
  [optum, "99344 99169 98362 98382 98520 98368 98926 99122 98584 98402 98372 98335 99201 99216 98501 98597 99163 98901 98944"]
];
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH});
  try {
    await Promise.all(searches.map(async ([search, zips]) => {
      for (const zip of zips.split(" ")) {
        const page = await browser.newPage();
        try {
          await search(page, [zip], search === optum ? cities : undefined);
          console.log(search.name, zip, "ok");
        } catch(e) {
          console.warn(search.name, zip, e.message.split("\n")[0]);
        } finally {
          await page.close();
        }
      }
    }));
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
