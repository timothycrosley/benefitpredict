/**
 * Dependency-free Model Context Protocol (MCP) JSON-RPC 2.0 + Streamable HTTP
 * and RateCommons-style JSON Tool API handler for BenefitPredict WA.
 *
 * Endpoints:
 *   POST /mcp              - MCP Streamable HTTP (JSON-RPC 2.0)
 *   GET  /mcp              - MCP server discovery info
 *   GET  /api/tools        - List all WA tools + JSON Schemas
 *   POST /api/tool/:name   - Execute a single WA tool with JSON body
 *   GET  /health           - Health check
 *   GET  /                 - Server info & links
 */

export const SERVER_INFO = {
  name: "benefitpredict-wa",
  version: "0.1.0",
};

export const SUPPORTED_PROTOCOL_VERSIONS = ["2025-03-26", "2024-11-05"];

export const CORS_HEADERS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, POST, DELETE, OPTIONS",
  "access-control-allow-headers": "content-type, accept, mcp-session-id, mcp-protocol-version",
  "access-control-expose-headers": "mcp-session-id, mcp-protocol-version",
};

function jsonResponse(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
      ...extraHeaders,
    },
  });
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
          serverInfo: SERVER_INFO,
          instructions:
            "BenefitPredict Washington (WA) health plan and care cost assistant. Use these tools to compare 2027/2026 WA marketplace plans, calculate subsidies/Cascade Care Savings, compare Apple Health plans, and estimate out-of-pocket medical and prescription costs using published WA negotiated rates. Always remind users that results are estimates only and to confirm with Washington Healthplanfinder or their insurer. CPT is a registered trademark of the American Medical Association.",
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
 */
export async function handleHttpRequest(request, toolset, store) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const method = request.method.toUpperCase();

  if (method === "OPTIONS") {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }

  if (path === "/health" && method === "GET") {
    return jsonResponse({
      ok: true,
      service: SERVER_INFO.name,
      version: SERVER_INFO.version,
      state: "WA",
      tools: toolset.tools.length,
      site_release: store?.siteVersion || null,
      code_release: store?.codeVersion || null,
    });
  }

  if (path === "/" && method === "GET") {
    return jsonResponse({
      ok: true,
      name: "BenefitPredict Washington (WA) MCP & JSON Tool API",
      version: SERVER_INFO.version,
      state: "WA",
      auth_required: false,
      endpoints: {
        mcp: "/mcp",
        tools_list: "/api/tools",
        tool_call: "/api/tool/{name}",
        health: "/health",
      },
      docs: "https://benefitpredict.org/wa/ai/",
      privacy: "No account or API key required. For full privacy, run this server locally with a local LLM.",
      tools: toolset.tools.map((t) => t.name),
    });
  }

  // RateCommons-style JSON Tool API: GET /api/tools
  if (path === "/api/tools" && method === "GET") {
    return jsonResponse({
      ok: true,
      state: "WA",
      count: toolset.tools.length,
      tools: toolset.listSchemas(),
    });
  }

  // RateCommons-style JSON Tool API: POST /api/tool/{name}
  if (path.startsWith("/api/tool/") && method === "POST") {
    const name = decodeURIComponent(path.slice("/api/tool/".length));
    let args = {};
    try {
      const text = await request.text();
      args = text.trim() ? JSON.parse(text) : {};
    } catch {
      return jsonResponse({ ok: false, error: "Invalid JSON request body." }, 400);
    }
    try {
      const result = await toolset.call(name, args);
      return jsonResponse({ ok: true, tool: name, result });
    } catch (err) {
      const msg = err?.message || String(err);
      const status = msg.startsWith("Unknown tool") ? 404 : 400;
      return jsonResponse({ ok: false, tool: name, error: msg }, status);
    }
  }

  // MCP Streamable HTTP endpoint: /mcp
  if (path === "/mcp") {
    if (method === "GET") {
      return jsonResponse({
        ok: true,
        protocol: "mcp",
        transport: "streamable-http",
        serverInfo: SERVER_INFO,
        protocolVersions: SUPPORTED_PROTOCOL_VERSIONS,
        tools: toolset.tools.length,
        note: "Send JSON-RPC 2.0 POST requests to /mcp, or use GET /api/tools and POST /api/tool/{name} for plain JSON.",
      });
    }
    if (method === "DELETE") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }
    if (method === "POST") {
      let payload;
      try {
        payload = await request.json();
      } catch {
        return jsonResponse(rpcError(null, -32700, "Parse error: invalid JSON"), 400);
      }

      if (Array.isArray(payload)) {
        const responses = [];
        for (const msg of payload) {
          const res = await handleJsonRpcMessage(msg, toolset);
          if (res !== null) responses.push(res);
        }
        if (!responses.length) return new Response(null, { status: 202, headers: CORS_HEADERS });
        return jsonResponse(responses, 200);
      }

      const res = await handleJsonRpcMessage(payload, toolset);
      if (res === null) return new Response(null, { status: 202, headers: CORS_HEADERS });
      return jsonResponse(res, 200);
    }
  }

  return jsonResponse({ ok: false, error: `Not found: ${method} ${path}` }, 404);
}
