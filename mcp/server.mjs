#!/usr/bin/env node
/**
 * BenefitPredict nationwide MCP & JSON Tool Server (Node.js 22+, zero npm dependencies).
 *
 * Run locally for 100% private use with local LLMs (Ollama, LM Studio, Open WebUI, Jan, Goose)
 * or desktop MCP clients (Claude Desktop, Cursor, Claude Code):
 *
 *   node mcp/server.mjs --stdio                          # MCP stdio transport (default)
 *   node mcp/server.mjs --http --port 8787               # Streamable HTTP /mcp + /api/tools
 *   node mcp/server.mjs --stdio --offline --data-dir build/wa-site-r2/WA
 */

import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

import { createStore } from "./data.mjs";
import { createTools } from "./tools.mjs";
import { MAX_BODY_BYTES, handleHttpRequest, handleJsonRpcMessage } from "./protocol.mjs";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

function parseCliArgs(argv) {
  const opts = {
    mode: "stdio",
    host: "127.0.0.1",
    port: 8787,
    releaseDir: process.env.BP_RELEASE_DIR || null,
    dataDir: process.env.BP_WA_DATA_DIR || null,
    codesDir: process.env.BP_WA_CODES_DIR || null,
    offlineOnly: process.env.BP_OFFLINE === "1",
    help: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--http") opts.mode = "http";
    else if (a === "--stdio") opts.mode = "stdio";
    else if (a === "--candidate-engine") opts.candidate = opts.offlineOnly = true;
    else if (a === "--offline") opts.offlineOnly = true;
    else if (a === "--host" && argv[i + 1]) opts.host = argv[++i];
    else if (a === "--port" && argv[i + 1]) opts.port = Number(argv[++i]);
    else if (a === "--release-dir" && argv[i + 1]) opts.releaseDir = argv[++i];
    else if (a === "--data-dir" && argv[i + 1]) opts.dataDir = argv[++i];
    else if (a === "--codes-dir" && argv[i + 1]) opts.codesDir = argv[++i];
    else if (a === "-h" || a === "--help") opts.help = true;
    else throw Error("Unknown option or missing value: " + a);
  }

  // Auto-detect local hydrated WA data if present
  if (!opts.dataDir && !opts.releaseDir) {
    const candidates = [path.join(REPO_ROOT, "build/wa-site-r2/WA"), path.join(REPO_ROOT, "site/wa")];
    for (const dir of candidates) {
      if (fs.existsSync(path.join(dir, "king/data/plans.json"))) {
        opts.dataDir = dir;
        break;
      }
    }
  }
  return opts;
}

function printHelp() {
  process.stderr.write(
    `BenefitPredict nationwide MCP & JSON Tool Server\n\n` +
      `Usage:\n` +
      `  node mcp/server.mjs [--stdio | --http] [options]\n\n` +
      `Options:\n` +
      `  --stdio             Run MCP over stdin/stdout (default; ideal for Claude Desktop, Cursor, Goose, LM Studio)\n` +
      `  --http              Run Streamable HTTP MCP (/mcp) + JSON API (/api/tools, /api/tool/:name)\n` +
      `  --host <host>       HTTP bind address (default: 127.0.0.1)\n` +
      `  --port <port>       HTTP port (default: 8787)\n` +
      `  --release-dir <path>  Nationwide release cache populated by download.mjs\n` +
      `  --data-dir <path>   Local WA site data directory (auto-detects build/wa-site-r2/WA if present)\n` +
      `  --codes-dir <path>  Local WA code-price release directory (optional)\n` +
      `  --candidate-engine    Add experimental local WASM comparisons (implies --offline)\n` +
      `  --offline           Never make outbound HTTPS requests (requires local data)\n`,
  );
}

async function runStdio(toolset) {
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of rl) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    let msg;
    try {
      msg = JSON.parse(trimmed);
    } catch {
      process.stdout.write(
        JSON.stringify({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } }) + "\n",
      );
      continue;
    }
    const reply = await handleJsonRpcMessage(msg, toolset);
    if (reply !== null) {
      process.stdout.write(JSON.stringify(reply) + "\n");
    }
  }
}

export function createNodeHttpServer(toolset, store, { maxBodyBytes = MAX_BODY_BYTES } = {}) {
  return http.createServer(async (req, res) => {
    try {
      const origin = `http://${req.headers.host || "127.0.0.1"}`;
      const chunks = [];
      let received = 0;
      let tooLarge = false;
      for await (const chunk of req) {
        received += chunk.length;
        if (received > maxBodyBytes) {
          tooLarge = true;
          break;
        }
        chunks.push(chunk);
      }
      if (tooLarge) {
        res.statusCode = 413;
        res.setHeader("content-type", "application/json; charset=utf-8");
        res.end(JSON.stringify({ ok: false, error: `Request body exceeds ${maxBodyBytes} byte limit.` }));
        return;
      }
      const bodyBuf = Buffer.concat(chunks);
      const init = {
        method: req.method,
        headers: req.headers,
      };
      if (req.method !== "GET" && req.method !== "HEAD" && bodyBuf.length) {
        init.body = bodyBuf;
      }
      const webReq = new Request(new URL(req.url || "/", origin), init);
      const webRes = await handleHttpRequest(webReq, toolset, store, { mode: "local", maxBodyBytes });

      res.statusCode = webRes.status;
      webRes.headers.forEach((v, k) => res.setHeader(k, v));
      const outBuf = Buffer.from(await webRes.arrayBuffer());
      res.end(outBuf);
    } catch (err) {
      res.statusCode = 500;
      res.setHeader("content-type", "application/json; charset=utf-8");
      res.end(JSON.stringify({ ok: false, error: err?.message || "Internal server error" }));
    }
  });
}

export async function main(legacy = false) {
  const opts = parseCliArgs(process.argv.slice(2));
  if (opts.help) {
    printHelp();
    process.exit(0);
  }

  const store = createStore({
    releaseDir: opts.releaseDir,
    dataDir: opts.dataDir,
    codesDir: opts.codesDir,
    offlineOnly: opts.offlineOnly,
  });
  if (opts.candidate && opts.mode === "http" && !["127.0.0.1", "::1"].includes(opts.host))
    throw Error("Use loopback HTTP or stdio for candidate comparisons");
  const candidate = opts.candidate
    ? await (await import("../engine/mcp/candidate.mjs")).createCandidate(store)
    : undefined;
  const toolset = createTools(store, { legacy, candidate });

  if (opts.mode === "stdio") {
    await runStdio(toolset);
    return;
  }

  const server = createNodeHttpServer(toolset, store);
  server.listen(opts.port, opts.host, () => {
    process.stderr.write(
      `BenefitPredict MCP server listening on http://${opts.host}:${opts.port}\n` +
        `  MCP endpoint : http://${opts.host}:${opts.port}/mcp\n` +
        `  JSON tools   : http://${opts.host}:${opts.port}/api/tools\n` +
        `  Local data   : ${opts.dataDir || "none (fetching public R2)"}${opts.offlineOnly ? " [offline-only]" : ""}\n`,
    );
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((err) => {
    process.stderr.write(`Fatal: ${err?.stack || err}\n`);
    process.exit(1);
  });
}
