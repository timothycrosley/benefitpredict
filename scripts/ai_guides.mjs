// Render static, crawlable instructions directly from the public tool contracts.
// Run node scripts/ai_guides.mjs after a release or schema change.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { createHash } from "node:crypto";
import { createStore, marketYears, STATES, ORIGIN, STATIC } from "../mcp/data.mjs";
import { contracts } from "../mcp/contracts.mjs";
import states from "../site/us/data/states.json" with { type: "json" };
import { BUNDLE, PIN } from "../site/app/releases.js";
import { WA_DATA } from "../site/wa/data-base.js";
import { RELEASE } from "../site/wa/king/code-lookup.js";
import { guides } from "../site/app/guides.js";

const check = process.argv.includes("--check");
const site = "https://benefitpredict.org";
const github = "https://github.com/timothycrosley/benefitpredict";
const rates = "https://huggingface.co/datasets/benefitpredict/rates";
const tools = contracts();
const text = (path) => readFileSync(path, "utf8");
const version = (path) => createHash("sha256").update(text(path)).digest("hex").slice(0, 10);
const template = text("scripts/ai-guide.html");
const store = createStore({ offlineOnly: true });
const route = (state) => (state ? "/" + state.toLowerCase() + "/" : "/");
const url = (state) => site + route(state);
const esc = (s) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const markets = [...STATES].sort((a, b) => states[a][0].localeCompare(states[b][0]));
const countyExamples = { WA: "53033", TX: "48201", CA: "06037", FL: "12086", NY: "36061" };
function output(path, body) {
  const file = "site" + path;
  if (check) {
    if (text(file) !== body) throw Error(file + " is stale. Run node scripts/ai_guides.mjs");
  } else {
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, body);
  }
}

function evidence(state) {
  if (!state)
    return `## State and DC guides

${markets.map((c) => "- [" + states[c][0] + " (" + c + ")](" + url(c) + "llms.txt) — " + marketYears(c).join(", ")).join("\n")}

Choose the guide for the user's market before reading raw files. The data layouts differ. Local tools handle both layouts.`;
  if (state === "WA")
    return `## Washington public data

Use the slug from the county directory for {county}. Read the manifest at ${WA_DATA.base}manifest.json.
${text("scripts/ai-wa-files.txt").replaceAll("@SITE@", WA_DATA.base).replaceAll("@CODE@", RELEASE.base).trim()}

Confirm the plan year and match the exact plan network to each provider rate. Prices in the code partitions are cents.
For Apple Health, Cascade Care Savings and federal assistance use the published 2027 rules in ${site}/wa/king/engine.js and check_financial_help.
Confirm eligibility and enrollment at https://www.wahealthplanfinder.org/. Existing mcp/wa-server.mjs configurations still work.`;

  return `## Public data for ${state}

- Release index: ${ORIGIN}${BUNDLE}
- SHA-256 of the index: ${PIN}
- Public file origin: ${ORIGIN}
- Local Medicaid directory: ${rates}/resolve/main/medicaid/directory.json
${guides[state] ? "- Program handbook references: " + new URL(guides[state], site + "/app/guides.js").href : "- No published local handbook comparison. Check the official state program."}
- Formulary base: ${ORIGIN}releases/${STATIC}/us/rx/
- Calculation code: ${site}/us/compare.mjs

1. Use states.${state} in the release index. Resolve its catalog and prices and the root catalog against the public file origin. Check the SHA-256 of each file before decompression. The root catalog index supplies the state catalog digest. The state entry supplies the price index digest.
2. In the state catalog read counties[FIPS] as [label, rating area, file key]. Select catalogs["${state}/" + file key] for base_year or catalogs["${state}27/" + FIPS] for a published 2027 supplement. Confirm year, ZIP rating area and plan.zips. Use the exact case-sensitive plan ID. Monthly rates are cents.
3. Read plans.json.gz and providers.json.gz beside the state price index. Verify each against its tables entry. parts[code] gives the row count and block number. Read part-{number}.json.gz, verify against blocks[number] and select only that exact code. Use the index columns to decode each row.
4. Join the plan by county, year, catalog and plan ID. Join rates by network and county, then providers by county and provider ID. Preserve the evidence level, date, basis, role, modifier and scope. Divide cents by 100. Do not pool unlike billing units. An inferred rate needs confirmation.
5. For prescriptions use the plan-to-formulary map ${state}.json under the formulary base${marketYears(state).length > 1 ? " for 2026 or 2027/" + state + ".json for 2027" : ""}. Read {formulary key}.json beside that map and products.json from the base. Confirm exact product and strength, tier, restrictions and year. Partial or missing records leave coverage unknown.`;
}
function guide(state, title, sample, coverage, bulk) {
  const market = sample.state;
  return `# BenefitPredict — ${title}${state ? " (" + state + ")" : ""} health plans and care costs

${coverage}
- Calculator: ${url(state)}
- Setup and examples: ${url(state)}ai/
- National directory: ${site}/llms.txt
- Public Parquet files: ${bulk}
- County directory: ${site}/zip-areas.txt (state/slug|label|ZIPs|FIPS). Keep leading zeros. Confirm county for shared ZIPs.

## Use the local MCP server

From a checkout of ${github} run node mcp/server.mjs --stdio with Node.js 22.12+.
For HTTP run node mcp/server.mjs --http and use http://127.0.0.1:8787/mcp or GET /api/tools and POST /api/tool/{name}.
For offline use run node mcp/download.mjs --state ${market} --release-dir build/mcp first, then node mcp/server.mjs --offline --release-dir build/mcp.
Cloud assistants can see prompts and returned results. Do not send personal information to public URLs or put it in query strings. Use a fully local client, model and offline server for private work.

Start with list_counties ${JSON.stringify({ state: market })}.
Example list_plans arguments for a fictional shopper: ${JSON.stringify({ ...sample, ages: [40], limit: 3 })}
The homepage price explorer combines Marketplace and workplace prices. Filter by coverage, location, insurer and network. For workplace coverage use workplace_networks ${JSON.stringify({state:market,payer:"cigna",query:"OAP"})} then workplace_prices with that state, payer, exact returned network and code. Use provider or ZIP to narrow results. Prices are in cents per unit from October 2026 RateCommons files. Multiple contracts can share a network. Confirm provider participation. For offline workplace use run node mcp/download.mjs --state ${market} --release-dir build/mcp --workplace separately.
For Marketplace requests use the selected state and county in subsequent calls. Use returned IDs, preserve case and ask for missing location details. Do not reuse a prior market's plan or drug IDs.

${tools.map((t) => "- " + t.id + " (" + t.inputSchema.required.join(", ") + ") — " + t.description).join("\n")}

${evidence(state)}

## How to report results

Cite the market, county, plan year, source and evidence type. Label historical data, benchmarks and estimates. Missing or unverifiable prices are unknown, never zero. Keep cash prices separate from negotiated rates. Avoid inferring complete procedure costs from one billing unit. Confirm eligibility, prescriptions, benefits and network status with the exchange, program or insurer.
CPT is a registered trademark of the American Medical Association. BenefitPredict publishes code numbers only. CDT dental codes are excluded.
`;
}
function snippet(id, value) {
  return `<div class="ai-code-wrap"><pre class="ai-code" id="code-${id}">${esc(value)}</pre><button type="button" class="ai-copy" data-copy-target="code-${id}" aria-label="Copy ${id}">Copy</button></div>`;
}
const server = "/path/to/benefitpredict/mcp/server.mjs";
const config = JSON.stringify(
  { mcpServers: { benefitpredict: { command: "node", args: [server, "--stdio"] } } },
  null,
  2,
);
for (const state of [null, ...markets]) {
  const example = state || "TX";
  const title = state ? states[state][0] : "US";
  const counties = await store.counties(example);
  const c = counties.find((c) => c.fips === countyExamples[example]) || counties[0];
  const [year] = marketYears(example);
  const sample = { state: example, county: c.fips, year, zip: example === "CA" ? "90601" : c.zips[0] };
  const location = (example === "WA" ? c.name + " County" : c.name) + ", " + example;
  const program = example === "WA" ? "Apple Health (Medicaid)" : "Medicaid";
  const coverage =
    (state
      ? title +
        " (" +
        state +
        ") has " +
        (counties.length === 1 ? "one coverage area" : counties.length + " county areas") +
        ". Available Marketplace plan years include " +
        marketYears(state).join(" and ") +
        ". "
      : "Choose a state or DC above. Examples use Harris County, TX. ") +
    (!state || marketYears(state).includes(2026) ? "2026 plans are historical. " : "") +
    "Prices, savings rules, formularies and program details vary by market." +
    (state === "WA"
      ? " Washington also includes Apple Health, Cascade Care Savings and hospital cash prices."
      : "");
  const bulk = state ? rates + "/tree/main/" + state : rates;
  const file = url(state) + "llms.txt";
  const prompts = (items) =>
    items
      .map(
        (q) =>
          `<li><span>${esc(q)}</span><button type="button" class="ai-copy-inline" data-copy="${esc("Read " + file + ". " + q + " Cite your sources and flag any missing evidence.")}">Copy prompt</button></li>`,
      )
      .join("\n");
  const curl = (name, args) =>
    "curl -H 'Content-Type: application/json' -d '" +
    JSON.stringify(args) +
    "' http://127.0.0.1:8787/api/tool/" +
    name;
  const fields = {
    title,
    url: url(state),
    route: route(state),
    css: version("site/ai/ai.css"),
    js: version("site/ai/ai.js"),
    coverage,
    bulk,
    markets: [null, ...markets]
      .map(
        (m) =>
          `<option value="${route(m)}ai/"${state === m ? " selected" : ""}>${m ? states[m][0] : "All markets"}</option>`,
      )
      .join(""),
    guide: snippet("guide", file),
    prompt: snippet(
      "prompt",
      "Read " +
        file +
        ". Which plan years and public sources are available for " +
        location +
        "? Flag any gaps.",
    ),
    clone: snippet("clone", "git clone " + github + ".git\ncd benefitpredict"),
    http: snippet("http", "node mcp/server.mjs --http --port 8787"),
    offlineHint:
      state === "WA"
        ? "Add <code>--county King</code> to limit the Washington download to one county."
        : "Some statewide releases are large.",
    offline: snippet(
      "offline",
      "node mcp/download.mjs --state " +
        example +
        " --release-dir build/mcp\nnode mcp/server.mjs --stdio --offline --release-dir build/mcp",
    ),
    desktop: snippet("desktop", config),
    cursor: snippet("cursor", config),
    cli: snippet("cli", "claude mcp add benefitpredict -- node " + server + " --stdio"),
    curl: snippet(
      "curl",
      curl("list_counties", { state: example }) +
        "\n\n" +
        curl("rank_plans", { ...sample, ages: [35], limit: 5 }),
    ),
    plans: prompts([
      "For a fictional 35-year-old in " +
        location +
        ", compare " +
        year +
        " premiums and explain which savings can be estimated.",
      "Which Silver plans in " +
        location +
        " list metformin? Check the strength and prior authorization rules.",
      "Compare " + program + " options in " + location + ". Which handbooks cover imaging authorization?",
    ]),
    costs: prompts([
      "For a sample plan in " +
        location +
        ", how would paying $900 toward the deductible affect a knee MRI estimate?",
      "Compare local provider rates for code 73721 in " +
        location +
        ". Keep billing settings and networks separate.",
      "Check hospital prices for code 45378 in " + location + ". Identify any cash prices separately.",
    ]),
    tools: tools
      .map((t) => `<tr><td><code>${t.id}</code></td><td>${esc(t.description)}</td></tr>`)
      .join("\n"),
    exchange:
      state === "WA"
        ? '<a href="https://www.wahealthplanfinder.org/">Washington Healthplanfinder</a>'
        : "your exchange",
  };
  output(
    route(state) + "ai/index.html",
    template.replace(/\{\{(\w+)\}\}/g, (_, key) => {
      if (!Object.hasOwn(fields, key)) throw Error("Missing guide field " + key);
      return fields[key];
    }),
  );
  output(route(state) + "llms.txt", guide(state, title, sample, coverage, bulk));
}
console.log("Nationwide index and " + STATES.length + " AI guides " + (check ? "verified" : "generated"));
