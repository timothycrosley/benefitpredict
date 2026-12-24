# BenefitPredict JavaScript and TypeScript candidate

Query plans and practice prices across all 50 states and DC in the staged
package. The [guide](https://benefitpredict.org/javascript/#data) also
provides the data reader separately for users of earlier releases.

```js
import { marketInfo, countyData } from "benefitpredict/data";
const { years, counties, codes } = await marketInfo("DC");
const book = await countyData({state: "DC", county: "11001", year: 2026, code: "99213"});
console.log(book.plans.length, book.prices.length);
```

Use `downloadMarket` and `localPlans` for pricing engine inputs.

```js
import { downloadMarket, localPlans } from "benefitpredict";
const market = await downloadMarket("WA", { county: "King" });
const { plans } = localPlans(market, { county: "King", year: 2027 });
for (const plan of plans) console.log(plan.name, plan.prices?.pcp?.allowed_cents);
```

ESM release candidate, version 0.2.0-rc.1. Calculations run
in an isolated Rust WebAssembly instance. No install scripts, runtime package
dependencies, account, comparison server, automatic persistence, or telemetry.

## Install and try it

From a checkout with Node 22+, npm, Cargo and the wasm32-unknown-unknown
standard library (for rustup, run `rustup target add wasm32-unknown-unknown`):

```sh
node engine/js/build.mjs
archive="$PWD/build/engine-wasm/benefitpredict-0.2.0-rc.1.tgz"
cd "$(mktemp -d)"
npm init -y
npm install --ignore-scripts "$archive"
```

Use the tarball in a separate consumer project. In an ESM application:

```ts
import { BenefitPredict } from "benefitpredict";

const wa = await BenefitPredict.load("WA");
const quotes = wa.rankPlans({
  county: "King", year: 2027, ages: [34, 36, 5], income: 85000,
  care: { primaryCare: 4, specialist: 2 },
});
const complete = quotes.filter(q => q.status === "complete");
```

Loading WA explicitly retrieves the pinned public manifest and all 39 counties'
plan and service releases. Pass `{ county: "King" }` to limit the WA download
to one county. National releases use state-level plan, catalog and network
files even if a county is specified. Allow for sizable state downloads.
Downloaded bytes are SHA-256 checked against pinned manifests before decoding.
The WA release is wa-site-2026.12.21.1 and the national bundle is
marketplace-bundle-2026.12.20.7a76eb3e1b14a81b. The returned revision is the
Washington release name or national bundle digest. Retain it with results.
BenefitPredict supplies marketplace estimates only. Check current prices,
eligibility, coverage and network participation with the exchange and insurer.

### Units, estimates and batches

Pass uppercase state codes, county names or five-digit FIPS strings, an explicit
year (2026 or 2027 as available), five-digit `zip` strings where required and
integer ages. Annual income is dollars, with at most two decimal places.
Omitting income or passing null requests gross premiums. Zero is distinct.
Use the bundled 0.2.0 WASM module. A mismatched engine version fails validation.
Reduce batch size if households × plans × (1 + expanded claims) exceeds 100,000.
Prior balances, allowed amounts and normalized output money are integer cents.
Quantities on objects follow insertion order. Use an ordered event array to
represent a specific sequence, repeat a service later or specify a member.
`primaryCare` is an alias for `pcp`. Member indices start at zero.

```ts
const location = { county: "King", year: 2027 } as const;
const care = [{ service: "specialist", member: 0, allowedCents: 17400,
                provenance: { source: "hypothetical scenario" } }];
const quote = wa.estimate({ ...location, planId: quotes[0].id, ages: [35], care });
const ranked = wa.simulate({
  ...location, care, households: [{ ages: [35] }, { ages: [41, 37] }],
});
```

The WA loader attaches typical network amounts for published in-person visits
(`pcp`, `specialist`, `urgent`, `pt`, `chiro`, `acupuncture`) only where the
county release reports non-estimated observations for that network. Each
occurrence uses the full visit amount, including multi-code visit bundles. Inspect the breakdown provenance. These are service estimates,
not individual provider quotes. A supplied allowed amount takes precedence.
Coded events and other services, including national care, require an explicit
amount or an unambiguous plan price keyed by service or code at the wire layer.
A price alone does not establish benefits. For a confirmed covered WA insulin
fill pass an explicit tier and allowed price, for example
`{ service: "rx2", insulin: true, allowedCents: 18000 }`. Each occurrence is a
single fill. The engine does not infer insulin status, tier or coverage from
a label, ingredient or code. Unsupported assistance, missing
prices and unknown rules can leave a quote incomplete. Inspect `status` and
`issues` before using totals. A null amount is unavailable. The engine evaluates
the whole local market before selecting one plan for `estimate`.

`simulate` returns an array of rankings in household order. `batches` is a
synchronous generator over arrays of rankings sharing the same county, year,
ZIP and care. It accepts an iterable of households and a `batchSize` of 1–256
(default 32). Smaller chunks limit peak memory for long event lists and large
markets. A failed chunk throws and previous yielded chunks remain available.
Use a Web Worker to keep large comparisons off the UI thread.

### Data and offline operation

```js
import { createEngine, downloadMarket, BenefitPredict } from "benefitpredict";
import { readFile, writeFile } from "node:fs/promises";

// Connected preparation, once. Use an application-owned cache directory.
const market = await downloadMarket("WA", { county: "King" });
await writeFile("king.json", JSON.stringify(market), { flag: "wx" });

// Later, with only the installed package and local public snapshot.
const local = new BenefitPredict(await createEngine(), JSON.parse(await readFile("king.json", "utf8")));
const results = local.rankPlans({ county: "53033", year: 2027, ages: [40] });
```

The SDK caches successful default module compilation in memory and the active
normalized county in each instance. `snapshot()` returns a copy of public market
data. Only load trusted snapshots. Hash checks apply to release downloads, not
caller-supplied books or local files. For a browser, cache the package modules,
WASM and snapshot explicitly in application-managed storage. Supply
`BenefitPredict.load("WA", { market, wasm: bytes })` to avoid all fetches.
Only download public data during preparation. Never include household fields in
URLs or persist inputs and quotes with the public cache. The optional download
`fetch` and `signal` options support offline release mirrors and cancellation.

Use HTTPS or localhost with current ESM, WebAssembly, Web Crypto, structuredClone,
DecompressionStream and fetch support. Tested locally with Node 22 and Chromium.
Serve .mjs with JavaScript MIME type and .wasm as application/wasm. Keep the WASM
beside wasm.mjs or provide a trusted URL, Uint8Array, ArrayBuffer or compiled
WebAssembly.Module to `createEngine`. String URLs resolve relative to wasm.mjs.
Bundlers must copy the WASM asset or explicitly initialize from bytes. Browser
file URLs are unsupported. Sites with strict CSP must allow WebAssembly execution.

### Integrating an existing catalog

- `fromWashington({ county, book, revision, services })` takes a WA county
  plans.json object and optional services.json service array. Its snapshot shape
  is `{ state: "WA", revision, books: { [fips]: book }, services: { [fips]: services } }`.
- `fromNational({ book, revision, links })` takes the public state catalog and
  optional plans.json.gz rows. The snapshot is `{ state, revision, book, links }`.
  Ratings use county or catalog area overrides, ZIP then ZIP prefix. Matched
  network evidence requires matching county, year, catalog, ordinal and plan ID.
- `localPlans(market, { county, year, zip })` yields the common market fields
  and normalized plans for a v1 request. Source detail fields retain their
  original units. Use `engine.run("rank_plans", { ...local, household: { ages: [40] } })`
  with a complete market. The low-level contract uses snake_case and cents.
  `execute({ schema_version: 1, operation, input })` returns a response envelope.
  `run` unwraps results and throws EngineError on contract failures. Invalid
  initialization, traps or malformed responses throw distinct errors. No
  automatic JavaScript fallback. See index.d.mts and engine/spec/wire.md.

## Verify from the checkout

```sh
node engine/js/build.mjs
node engine/js/tests/install.mjs
node engine/js/tests/catalogs.mjs
node engine/js/tests/size.mjs
```

The install check requires TypeScript 5.9 on PATH, Playwright and Chromium.
It creates a fresh temporary project, uses offline npm installation, typechecks
and runs the examples and compares all offline Chromium results with Node.
Use `node node.mjs dc-market.json` in the printed project to replay the offline
example, or serve that project locally and open browser.html. The catalog
check needs the approved WA mirror under build/wa-site-r2. The size check
records nine fresh Node runs in build/engine-wasm/size.json, excluding process
launch and data downloads. Use `node engine/js/runner.mjs` for v1 JSON Lines
conformance against the staged module. Rebuild after Rust changes.

For a WA hospital component use `{ service: "imaging", allowedCents: 12000, facilityCents: 94000 }`. The filed hospital rule applies when available. Otherwise the professional charge precedes the separate fee. Do not include the same fee again. A confirmed exclusion with a cash option can use `{ service: "rx1", uncovered: true, allowedCents: 20000, cashCents: 3200 }`. Its charge leaves both ledgers unchanged.
