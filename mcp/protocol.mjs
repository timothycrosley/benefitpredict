/**
 * Dependency-free Model Context Protocol (MCP) JSON-RPC 2.0 + Streamable HTTP
 * and RateCommons-style JSON Tool API handler for BenefitPredict.
 *
 * Endpoints:
 *   POST /mcp              - MCP Streamable HTTP (JSON-RPC 2.0)
 *   GET  /mcp              - MCP server discovery info
 *   GET  /api/tools        - List all tools + JSON Schemas
 *   POST /api/tool/:name   - Execute one tool with JSON body
 *   GET  /health           - Health check
 *   GET  /                 - Server info & links
 */

export const SERVER_INFO = {
  name: "benefitpredict",
  version: "1.0.0",
};

export const SUPPORTED_PROTOCOL_VERSIONS = ["2025-03-26", "2024-11-05"];

export const MAX_BODY_BYTES = 64 * 1024;

const LOCAL_ORIGIN_RE = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i;

export function isAllowedLocalOrigin(origin) {
  return typeof origin === "string" && LOCAL_ORIGIN_RE.test(origin);
}

function corsHeadersFor(request, mode) {
  const base = {
    "access-control-allow-methods": "GET, POST, DELETE, OPTIONS",
    "access-control-allow-headers": "content-type, accept, mcp-session-id, mcp-protocol-version",
    "access-control-expose-headers": "mcp-session-id, mcp-protocol-version",
  };
  if (mode === "public") {
    return { "access-control-allow-origin": "*", ...base };
  }
  const origin = request.headers.get("origin");
  if (origin && isAllowedLocalOrigin(origin)) {
    return { "access-control-allow-origin": origin, vary: "Origin", ...base };
  }
  return { vary: "Origin", ...base };
}

function jsonResponse(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      ...extraHeaders,
    },
  });
}

async function readBoundedText(request, maxBytes) {
  const lenHeader = request.headers.get("content-length");
  if (lenHeader != null) {
    const declared = Number(lenHeader);
    if (Number.isFinite(declared) && declared > maxBytes) {
      return { tooLarge: true, text: "" };
    }
  }
  const buf = await request.arrayBuffer();
  if (buf.byteLength > maxBytes) {
    return { tooLarge: true, text: "" };
  }
  return { tooLarge: false, text: new TextDecoder().decode(buf) };
}

function rpcOk(id, result) {
  return { jsonrpc: "2.0", id, result };
}

function rpcError(id, code, message, data) {
  const err = { code, message };
  if (data !== undefined) err.data = data;
  return { jsonrpc: "2.0", id: id ?? null, error: err };
}

/**
 * Handle a single MCP JSON-RPC 2.0 message object.
 * Returns a JSON-RPC response object, or `null` for notifications (which expect no reply).
 */
export async function handleJsonRpcMessage(msg, toolset) {
  if (!msg || typeof msg !== "object" || msg.jsonrpc !== "2.0" || typeof msg.method !== "string") {
    return rpcError(msg?.id ?? null, -32600, "Invalid Request");
  }

  const { id, method, params } = msg;
  const isNotification = id === undefined;

  if (method === "notifications/initialized" || method === "notifications/cancelled") {
    return null;
  }

  if (method === "ping") {
    return isNotification ? null : rpcOk(id, {});
  }

  if (method === "initialize") {
    const requested = params?.protocolVersion;
    const protocolVersion = SUPPORTED_PROTOCOL_VERSIONS.includes(requested)
      ? requested
      : SUPPORTED_PROTOCOL_VERSIONS[0];
    return isNotification
      ? null
      : rpcOk(id, {
          protocolVersion,
          capabilities: {
            tools: { listChanged: false },
          },
          serverInfo: toolset.legacy ? { ...SERVER_INFO, name: "benefitpredict-wa" } : SERVER_INFO,
          instructions:
            (toolset.legacy
              ? "Use list_wa_counties to start in Washington. "
              : "Use list_counties with a two-letter state or DC first. ") +
            "Confirm county, year and ZIP where necessary. Compare only locally available plans, costs and Medicaid options. Label historical and inferred evidence. Missing prices are unknown. Do not solicit identifying details. Estimates require confirmation with the plan or exchange.",
        });
  }

  if (method === "tools/list") {
    return isNotification ? null : rpcOk(id, { tools: toolset.listSchemas() });
  }

  if (method === "resources/list") {
    return isNotification ? null : rpcOk(id, { resources: [] });
  }

  if (method === "prompts/list") {
    return isNotification ? null : rpcOk(id, { prompts: [] });
  }

  if (method === "tools/call") {
    const name = params?.name;
    const args = params?.arguments || {};
    if (typeof name !== "string" || !name) {
      return isNotification ? null : rpcError(id, -32602, "Missing tool name in params.name");
    }
    try {
      const data = await toolset.call(name, args);
      return isNotification
        ? null
        : rpcOk(id, {
            content: [{ type: "text", text: JSON.stringify(data, null, 2) }],
            structuredContent: data,
            isError: false,
          });
    } catch (err) {
      return isNotification
        ? null
        : rpcOk(id, {
            content: [{ type: "text", text: `Error: ${err?.message || String(err)}` }],
            isError: true,
          });
    }
  }

  return isNotification ? null : rpcError(id, -32601, `Method not found: ${method}`);
}

/**
 * Standard Web Fetch Request -> Response HTTP handler for both Node HTTP and Cloudflare Workers.
 *
 * Security policy:
 *   mode = "local" (default): validates Origin header against loopback hosts only (403 on untrusted
 *     origins) and never sends Access-Control-Allow-Origin: *.
 *   mode = "public" (Cloudflare Worker): allows cross-origin requests with Access-Control-Allow-Origin: *.
 */
export async function handleHttpRequest(request, toolset, store, options = {}) {
  const mode = options.mode === "public" ? "public" : "local";
  const maxBodyBytes =
    Number.isInteger(options.maxBodyBytes) && options.maxBodyBytes > 0
      ? options.maxBodyBytes
      : MAX_BODY_BYTES;

  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const method = request.method.toUpperCase();
  const origin = request.headers.get("origin");

  if (mode === "local" && origin && !isAllowedLocalOrigin(origin)) {
    return jsonResponse(
      { ok: false, error: `Forbidden Origin "${origin}". Local MCP server only accepts loopback origins.` },
      403,
      { vary: "Origin" },
    );
  }

  const cors = corsHeadersFor(request, mode);

  if (method === "OPTIONS") {
    return new Response(null, { status: 204, headers: cors });
  }

  if (path === "/health" && method === "GET") {
    return jsonResponse(
      {
        ok: true,
        service: toolset.legacy ? "benefitpredict-wa" : SERVER_INFO.name,
        version: SERVER_INFO.version,
        state: toolset.legacy ? "WA" : undefined,
        states: toolset.states,
        tools: toolset.tools.length,
        marketplace_bundle: store?.bundle,
        site_release: store?.siteVersion || null,
        code_release: store?.codeVersion || null,
      },
      200,
      cors,
    );
  }

  if (path === "/" && method === "GET") {
    return jsonResponse(
      {
        ok: true,
        name: "BenefitPredict nationwide MCP & JSON Tool API",
        version: SERVER_INFO.version,
        state: toolset.legacy ? "WA" : undefined,
        states: toolset.states,
        auth_required: false,
        endpoints: {
          mcp: "/mcp",
          tools_list: "/api/tools",
          tool_call: "/api/tool/{name}",
          health: "/health",
        },
        docs: "https://benefitpredict.org/ai/",
        privacy:
          "No account or API key required. For full privacy, run this server locally with --offline data and a local LLM.",
        tools: toolset.tools.map((t) => t.name),
      },
      200,
      cors,
    );
  }

  // RateCommons-style JSON Tool API: GET /api/tools
  if (path === "/api/tools" && method === "GET") {
    return jsonResponse(
      {
        ok: true,
        state: toolset.legacy ? "WA" : undefined,
        states: toolset.states,
        count: toolset.tools.length,
        tools: toolset.listSchemas(),
      },
      200,
      cors,
    );
  }

  // RateCommons-style JSON Tool API: POST /api/tool/{name}
  if (path.startsWith("/api/tool/") && method === "POST") {
    const name = decodeURIComponent(path.slice("/api/tool/".length));
    const { tooLarge, text } = await readBoundedText(request, maxBodyBytes);
    if (tooLarge) {
      return jsonResponse(
        { ok: false, error: `Request body exceeds ${maxBodyBytes} byte limit.` },
        413,
        cors,
      );
    }
    let args = {};
    try {
      args = text.trim() ? JSON.parse(text) : {};
    } catch {
      return jsonResponse({ ok: false, error: "Invalid JSON request body." }, 400, cors);
    }
    try {
      const result = await toolset.call(name, args);
      return jsonResponse({ ok: true, tool: name, result }, 200, cors);
    } catch (err) {
      const msg = err?.message || String(err);
      const status = msg.startsWith("Unknown tool") ? 404 : 400;
      return jsonResponse({ ok: false, tool: name, error: msg }, status, cors);
    }
  }

  // MCP Streamable HTTP endpoint: /mcp (2025-03-26 spec: GET returns SSE or 405)
  if (path === "/mcp") {
    if (method === "GET") {
      return jsonResponse(
        {
          ok: false,
          error:
            "Method Not Allowed. Server-initiated SSE streams are not enabled; send JSON-RPC 2.0 POST requests to /mcp.",
        },
        405,
        { ...cors, allow: "POST, DELETE, OPTIONS" },
      );
    }
    if (method === "DELETE") {
      return new Response(null, { status: 204, headers: cors });
    }
    if (method === "POST") {
      const { tooLarge, text } = await readBoundedText(request, maxBodyBytes);
      if (tooLarge) {
        return jsonResponse(
          rpcError(null, -32600, `Request body exceeds ${maxBodyBytes} byte limit.`),
          413,
          cors,
        );
      }
      let payload;
      try {
        payload = JSON.parse(text);
      } catch {
        return jsonResponse(rpcError(null, -32700, "Parse error: invalid JSON"), 400, cors);
      }

      if (Array.isArray(payload)) {
        const responses = [];
        for (const msg of payload) {
          const res = await handleJsonRpcMessage(msg, toolset);
          if (res !== null) responses.push(res);
        }
        if (!responses.length) return new Response(null, { status: 202, headers: cors });
        return jsonResponse(responses, 200, cors);
      }

      const res = await handleJsonRpcMessage(payload, toolset);
      if (res === null) return new Response(null, { status: 202, headers: cors });
      return jsonResponse(res, 200, cors);
    }
  }

  return jsonResponse({ ok: false, error: `Not found: ${method} ${path}` }, 404, cors);
}
