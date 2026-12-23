/**
 * Cloudflare Worker entry point for BenefitPredict nationwide MCP & JSON Tool API.
 * Serves:
 *   POST /mcp              - Streamable HTTP MCP server (Claude, ChatGPT, Cursor, Claude Code)
 *   GET  /api/tools        - JSON tool catalog
 *   POST /api/tool/:name   - Plain JSON tool execution
 *   GET  /health           - Health check
 *
 * Reads published immutable nationwide JSON/gzip datasets directly from Cloudflare R2 (data.benefitpredict.org).
 * Zero external dependencies, no accounts, no API keys, no user logging.
 */

import { createStore } from "./data.mjs";
import { createTools } from "./tools.mjs";
import { handleHttpRequest } from "./protocol.mjs";

let cached = null;

function getRuntime(env) {
  if (!cached) {
    const store = createStore({
      siteBase: env?.WA_SITE_BASE || undefined,
      codeBase: env?.WA_CODE_BASE || undefined,
    });
    const toolset = createTools(store);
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
