# BenefitPredict nationwide MCP and JSON API

One local server exposes 14 tools for all 50 states and DC. See the [national AI directory](https://benefitpredict.org/llms.txt) and [connection examples](https://benefitpredict.org/ai/). State guides and tool schemas come from the same registry.

## Start locally

Use a full Git checkout and Node.js 22.12 or newer. No npm install, API key or account is required. Run one command from the repository root.

```sh
node mcp/server.mjs --stdio
node mcp/server.mjs --http --port 8787
```

A stdio client such as Claude Desktop, Cursor, LM Studio or Goose can launch the process directly. Replace the absolute path.

```json
{
  "mcpServers": {
    "benefitpredict": {
      "command": "node",
      "args": ["/absolute/path/to/benefitpredict/mcp/server.mjs", "--stdio"]
    }
  }
}
```

With HTTP, point a Streamable HTTP client to `http://127.0.0.1:8787/mcp`. Keep the loopback binding. The local server has no authentication. For plain JSON, `GET /health` reports releases and `GET /api/tools` returns all schemas. Use `POST /api/tool/{name}` for a direct call.

```sh
curl -H 'Content-Type: application/json' -d '{"state":"WA","zip":"98101"}' http://127.0.0.1:8787/api/tool/list_counties
curl -H 'Content-Type: application/json' -d '{"state":"TX","county":"48201","year":2027,"ages":[35],"limit":3}' http://127.0.0.1:8787/api/tool/rank_plans
curl -H 'Content-Type: application/json' -d '{"state":"DC","county":"11001"}' http://127.0.0.1:8787/api/tool/compare_medicaid
```

## Privacy and offline data

The default server calculates locally and retrieves published data on demand. Requests can reveal your IP, market, county or a block of codes. The server does not add household inputs, plan IDs or search strings to requests. A cloud assistant can see everything you tell it and the tool results. For private work use a local model and client with network features disabled and prefetch public inputs first.

```sh
node mcp/download.mjs --state TX --release-dir build/mcp
node mcp/download.mjs --state WA --county King --release-dir build/mcp
node mcp/server.mjs --stdio --offline --release-dir build/mcp
```

Repeat the download per market. Omit `--county` for all of Washington. Other markets use statewide bundles. Allow space for large statewide pricing files. Desktop clients need absolute paths. `BP_RELEASE_DIR` and `BP_OFFLINE=1` also work. The server refuses network requests in offline mode. A missing price file can leave the search index unavailable or a lookup incomplete. Refresh downloads after checking out new release pins.

The checkout contains public ZIPs, example prices, drug data, standards and program guides. The downloader checks the same Marketplace bundle and file hashes as the site. Washington uses the manifest tree digest for service books and a pinned index for code prices. The WA code publisher has no individual county partition hashes. The downloader checks gzip integrity, parses each partition and checks index membership. Keep local copies trusted.

## Shared tools

Pass a two-letter `state` and use `list_counties` to choose the county and available years. Except for that first tool, pass `county` as a name, slug or five-digit FIPS string. Keep leading zeros and case in identifiers. Use `zip` where rating areas or service areas require it.

| Tool | Purpose |
| --- | --- |
| `list_counties` | Counties, ZIP matches and available years |
| `check_financial_help` | Market-specific 2027 savings and public assistance screening |
| `list_plans` | Local offers, premiums and filters |
| `rank_plans` | Premiums and modeled cost sharing for a household care basket |
| `get_plan_details` | Filed benefits and available references |
| `search_care_and_drugs` | Service IDs, products and published billing codes |
| `estimate_care_cost` | Plan-specific patient costs with deductible and out-of-pocket progress |
| `lookup_billing_code` | Price distributions by network and billing unit |
| `find_clinic_prices` | Practices with published prices |
| `compare_hospital_prices` | Hospital disclosures and inpatient rate evidence where available |
| `check_drug_coverage` | Formulary tiers and restrictions |
| `compare_medicaid` | Local program options, Apple Health and handbook evidence |

Only use IDs returned for the selected market. Confirm year, service, network, formulation, allowed amount and benefit category before using a price. Use `ages` for Marketplace shoppers and `household_size` for the tax household. Specific options such as Cascade Care, state assistance, town-level rosters, hospital cash prices, settings, price ranges and substitutions depend on the local rules and evidence. Historical 2026 offers use full premiums. Missing terms, unpriced plans and absent evidence must stay unknown. Results are estimates. Check benefits, eligibility and participation with the insurer, program or exchange.

## Compatibility and maintenance

The original `node mcp/wa-server.mjs` command uses the shared registry with a WA default and preserves the legacy advertised names. The new server accepts `list_wa_counties`, `list_wa_plans`, `rank_wa_plans` and `compare_apple_health` as Washington aliases. Existing `--data-dir` and `--codes-dir` options and `BP_WA_DATA_DIR` and `BP_WA_CODES_DIR` remain available for local WA files. The optional Worker entry point uses the same registry. GitHub Pages hosts only the guides and website. It does not deploy a remote MCP endpoint.

Run `node scripts/ai_guides.mjs` after updating the registry or data pins. Use `node scripts/ai_guides.mjs --check` to verify generated pages, then `node --test tests/*mcp.test.mjs` with the WA site cache hydrated. The national CI fixture uses real county catalogs with controlled network and provider rows.

CPT is a registered trademark of the American Medical Association. Only code numbers are published. AMA descriptors and CDT dental codes are excluded.

### Workplace network lookup

Use the national server for all states including Washington. The legacy Washington tool list is unchanged.
Call `workplace_networks` with `{"state":"WA","payer":"cigna","query":"OAP"}` and then
`workplace_prices` with `{"state":"WA","payer":"cigna","network":"NATIONAL OAP","code":"99213","limit":5}`.
Payers are `aetna`, `bcbs`, `uhc` and `cigna`. A network is a national label. Confirm prices for the requested
state, office, billing terms and source filing. Use `offset` for subsequent results. Each price includes up to
three example filings. A `file_id` restricts results to that filing. Prices in cents can include unusual amounts.
The October 2026 browser files are independent of the Marketplace store and household benefit inputs.

To prepare the workplace tools offline, run `node mcp/download.mjs --state WA --release-dir build/mcp --workplace`
in addition to the usual Marketplace command. This downloads all four October carriers for one state
and checks the stored gzip bytes against the pinned manifest. Use the same directory for `--offline`.
