// Reuse the site's own brand assets for its social preview.
const {chromium} = require("playwright");
const {resolve} = require("node:path");
const {pathToFileURL} = require("node:url");
const root = resolve(__dirname,"../site/wa/king");
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:630}});
    await page.goto(pathToFileURL(resolve(root,"terms.html")).href);
    await page.setContent(`<!doctype html><html><head><style>
    body { box-sizing:border-box; height:100vh; margin:0; padding:65px; color:#0d413e; background:#e3f4ef url("./sound.svg") no-repeat right bottom / 1050px; font:32px system-ui }
    header { display:flex; align-items:center; gap:15px; font-weight:700; letter-spacing:-1px; }
    span { margin-left:auto; font:700 22px system-ui; letter-spacing:2px; text-transform:uppercase; color:#076f64 }
    h1 { font:normal 104px Georgia,serif; letter-spacing:-5px; margin:55px 0 14px }
    </style></head><body><header><img width="52" src="./mark.svg">BenefitPredict<span>King County, WA</span></header>
    <h1>What could care cost?</h1>Compare plans and estimate bills.</body></html>`);
    await page.screenshot({path:resolve(root,"preview.png")});
  } finally { await browser.close(); }
})();
