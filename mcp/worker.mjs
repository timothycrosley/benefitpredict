/**
 * Cloudflare Worker entry point for BenefitPredict Washington (WA) MCP & JSON Tool API.
 * Serves:
 *   POST /mcp              - Streamable HTTP MCP server (Claude, ChatGPT, Cursor, Claude Code)
 *   GET  /api/tools        - JSON tool catalog
 *   POST /api/tool/:name   - Plain JSON tool execution
 *   GET  /health           - Health check
 *
 * Reads published immutable WA JSON/gzip datasets directly from Cloudflare R2 (data.benefitpredict.org).
 * Zero external dependencies, no accounts, no API keys, no user logging.
 */

import { createWaDataStore } from "./wa-data.mjs";
import { createWaTools } from "./wa-tools.mjs";
import { handleHttpRequest } from "./protocol.mjs";

let cached = null;

function getRuntime(env) {
  if (!cached) {
    const store = createWaDataStore({
      siteBase: env?.WA_SITE_BASE || undefined,
      codeBase: env?.WA_CODE_BASE || undefined,
    });
    const toolset = createWaTools(store);
    cached = { store, toolset };
  }
  return cached;
}

export default {
  async fetch(request, env) {
    const { store, toolset } = getRuntime(env);
    return handleHttpRequest(request, toolset, store, { mode: "public" });
  },
};
