# BenefitPredict Washington (WA) MCP & LLM Integration

Connect an AI assistant — **locally for full privacy** or by pasting `https://benefitpredict.org/wa/llms.txt` directly into any web AI chat — to BenefitPredict's Washington State health plan and negotiated care cost data.

Zero hosting cost and zero external npm dependencies (uses Node.js 22+ built-ins and `site/wa/king/engine.js` directly).

## What an LLM can do (Washington State)

- **Pick a WA health plan:** Compare 2027 & 2026 marketplace plans in any of Washington's 39 counties, calculate estimated federal APTC tax credits, Silver CSR tiers, Cascade Care Savings, and Apple Health eligibility, rank plans by total yearly cost (premiums + expected care), check prescription drug coverage (tiers, PA/ST/QL), and compare Apple Health managed care plans.
- **Estimate care costs under a plan:** Calculate estimated out-of-pocket costs ("before your EOB") for medical services, prescriptions, or CPT/HCPCS/MS-DRG billing codes accounting for your deductible and OOP progress, find local clinic negotiated prices, and compare hospital price transparency files.

## Run locally for full privacy (with a local LLM + `--offline` data)

When you run the server in `--offline` mode with local WA data and pair it with a **local LLM** (Ollama, LM Studio, Open WebUI, Jan, Goose, etc.), neither your prompts nor any data fetches leave your computer.

> **Privacy note on default local mode (without `--offline`):** Calculations still run locally and your household income, ages, and medications are never sent to BenefitPredict, but on-demand fetches of public county JSON or billing-code shard files from `data.benefitpredict.org` can reveal which county or code shard was requested.

### 1. Local MCP stdio mode (Claude Desktop, Cursor, Goose, LM Studio)

```bash
node mcp/wa-server.mjs --stdio
```

For completely offline execution (zero outbound network requests), hydrate the WA site dataset once and pass `--offline`:

```bash
python3 scripts/wa_site_r2.py hydrate
node mcp/wa-server.mjs --stdio --offline --data-dir build/wa-site-r2/WA
```

`wa_site_r2.py hydrate` populates the WA site dataset (plans, subsidies, services, drugs, clinics, hospitals, Apple Health). Arbitrary billing-code lookup (`lookup_billing_code`) uses the separate WA code-price dataset; pass `--codes-dir <path>` (or `BP_WA_CODES_DIR`) as well if you need offline billing-code lookups.

### 2. Local Streamable HTTP MCP + JSON API mode (Open WebUI, local apps, curl)

```bash
node mcp/wa-server.mjs --http --port 8787
```

Endpoints exposed:
- `POST http://127.0.0.1:8787/mcp` — MCP Streamable HTTP (JSON-RPC 2.0)
- `GET  http://127.0.0.1:8787/api/tools` — Tool catalog & JSON Schemas
- `POST http://127.0.0.1:8787/api/tool/{name}` — Direct plain-JSON tool execution
- `GET  http://127.0.0.1:8787/health` — Health check

Example `curl` call:

```bash
curl -X POST http://127.0.0.1:8787/api/tool/rank_wa_plans \
  -H 'content-type: application/json' \
  -d '{"county":"King","ages":[35],"income":55000,"care":[{"id":"pcp","qty":2},{"id":"therapy","qty":12}],"limit":5}'
```

## Available WA Tools (12)

| Tool | Purpose |
| --- | --- |
| `list_wa_counties` | List all 39 WA counties or map a WA ZIP code to its county & cities |
| `check_financial_help` | Estimate WA FPL %, benchmark Silver premium, APTC, CSR, Cascade Care Savings & Apple Health eligibility |
| `list_wa_plans` | List 2027/2026 WA marketplace plans in a county with net premiums and key benefits |
| `rank_wa_plans` | Rank WA plans by total yearly cost (premiums + expected care) |
| `get_plan_details` | Full benefit breakdown, virtual care, and CMS star/survey ratings for one WA plan |
| `check_drug_coverage` | Check formulary tier, PA/ST/QL, and coverage across WA plans for a prescription |
| `compare_apple_health` | Compare WA Apple Health (Medicaid) plans, extra benefits, PA rules, and PDL |
| `search_care_and_drugs` | Search WA services, drugs, and the published billing code index |
| `estimate_care_cost` | Estimate out-of-pocket cost for services/drugs under a WA plan given deductible/OOP progress |
| `lookup_billing_code` | Look up WA negotiated rates for a CPT/HCPCS/MS-DRG code (+ optional plan OOP estimate) |
| `find_clinic_prices` | Find local WA clinics and negotiated prices for a service |
| `compare_hospital_prices` | Search published WA hospital price transparency files |

## Hosted Cloudflare Worker (optional)

`mcp/worker.mjs` and `mcp/wrangler.toml` expose the exact same `/mcp`, `/api/tools`, and `/api/tool/{name}` endpoints on Cloudflare Workers reading directly from public R2 (`data.benefitpredict.org`), with observability logging disabled (`enabled = false`). Deploy only with owner approval.

## Notices

- Estimates only. Verify plan details, networks, and savings at [Washington Healthplanfinder](https://www.wahealthplanfinder.org/).
- CPT is a registered trademark of the American Medical Association. Only CPT code numbers are published; AMA descriptor text and CDT dental codes are excluded.
