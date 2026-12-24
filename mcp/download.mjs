#!/usr/bin/env node
// Prepare the immutable inputs used by server.mjs --offline. No account,
// token, private disclosures, patient input or generated site build required.
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, rename, writeFile, unlink } from "node:fs/promises";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import { get } from "node:https";
import { base as workplaceBase } from "../site/us/workplace/data.js";
import { gunzipSync } from "node:zlib";
import { createStore, marketYears, ORIGIN } from "./data.mjs";
import { BUNDLE, PIN } from "../site/app/releases.js";
import pointer from "../site/wa/data-release.json" with { type: "json" };
import { RELEASE } from "../site/wa/king/code-lookup.js";

const { values } = parseArgs({
  options: { workplace: { type: "boolean" }, state: { type: "string" }, "release-dir": { type: "string" }, county: { type: "string" } },
});
const state = values.state?.toUpperCase(),
  dir = values["release-dir"];
if (!dir || !state)
  throw Error("Usage: node mcp/download.mjs --state TX --release-dir path [--county King (WA only)] [--workplace]");
marketYears(state);
if (values.county && state !== "WA") throw Error("Marketplace releases are statewide. Omit --county.");
const digest = (buf) => createHash("sha256").update(buf).digest("hex");
let count = 0,
  bytes = 0;

async function download(key) {
  const signal = AbortSignal.timeout(120000);
  // Workplace checksums cover the stored gzip bytes. Fetch automatically
  // removes Content-Encoding, so use the raw response for these objects.
  if (key.startsWith("releases/workplace-")) {
    const response = await new Promise((resolve,reject) => {
      get(ORIGIN+key,{signal,headers:{"Accept-Encoding":"gzip"}},resolve).on("error",reject);
    });
    if (response.statusCode!==200) {
      response.resume();
      throw Error(key+" HTTP "+response.statusCode);
    }
    const chunks = [];
    for await (const chunk of response) chunks.push(chunk);
    return Buffer.concat(chunks);
  }
  const res = await fetch(ORIGIN + key, { redirect:"error", credentials:"omit", signal });
  if (!res.ok) throw Error(key + " HTTP " + res.status);
  return Buffer.from(await res.arrayBuffer());
}

async function workplace() {
  const prefix = workplaceBase.slice(ORIGIN.length);
  const [,pin] = /^releases\/workplace-([0-9a-f]{64})\/US\/$/.exec(prefix);
  const {files} = await read(prefix+"manifest.json",pin);
  const tasks = [];
  for (const payer of ["aetna","bcbs","cigna","uhc"]) {
    const root = "expanded/"+payer+"/";
    const regional = root+state+"/";
    const load = name => read(prefix+name,files[name][1]);
    await load(root+"index.json.gz");
    const index = await load(regional+"index.json.gz");
    tasks.push(()=>load(regional+"providers.json.gz"));
    for (const id of new Set(Object.values(index))) {
      if (!Number.isSafeInteger(id) || id<0) throw Error("Invalid workplace index");
      tasks.push(()=>load(regional+"part-"+id+".json.gz"));
    }
  }
  await batch(tasks);
}

async function read(key, sha, validate = () => {}) {
  if (!/^releases\/[a-zA-Z0-9._/-]+$/.test(key) || key.includes("..")) throw Error("Unexpected file name");
  if (sha !== null && !/^[a-f0-9]{64}$/.test(sha)) throw Error("Missing release digest");
  const file = join(dir, key);
  function decode(buffer) {
    if (sha && digest(buffer) !== sha) throw Error("Checksum mismatch for " + key);
    const obj = JSON.parse(key.endsWith(".gz") ? gunzipSync(buffer) : buffer);
    validate(obj);
    bytes += buffer.length;
    count++;
    return obj;
  }
  if (sha) {
    const cached = await readFile(file).catch((e) => {
      if (e.code !== "ENOENT") throw e;
    });
    if (cached && digest(cached) === sha) return decode(cached);
  }
  const buffer = await download(key);
  const data = decode(buffer);
  await mkdir(dirname(file), { recursive: true });
  const tmp = file + "." + randomUUID() + ".tmp";
  try {
    await writeFile(tmp, buffer, { flag: "wx" });
    await rename(tmp, file);
  } finally {
    await unlink(tmp).catch((e) => {
      if (e.code !== "ENOENT") throw e;
    });
  }
  return data;
}
async function batch(tasks) {
  const jobs = tasks.values();
  await Promise.all(
    Array.from({ length: 4 }, async () => {
      for (const task of jobs) await task();
    }),
  );
}
async function marketplace() {
  const root = await read(BUNDLE, PIN);
  const entry = root.states[state];
  const catalog = await read(root.catalog, root.catalog_sha256);
  await read(entry.catalog, catalog.states[state].sha256["catalog.json.gz"]);
  const index = await read(entry.prices, entry.sha256);
  if (index.state !== state || index.format !== "blocks-1") throw Error("Unknown pricing format");
  const prefix = entry.prices.slice(0, -"index.json".length);
  const files = Object.entries(index.tables).map(([name, [, sha]]) => [name, sha]);
  files.push(...index.blocks.map((sha, i) => ["part-" + i, sha]));
  await batch(
    files.map(
      ([name, sha]) =>
        () =>
          read(prefix + name + ".json.gz", sha),
    ),
  );
}

async function serviceBooks() {
  const store = createStore({ offlineOnly: true });
  const counties = values.county ? [await store.resolve(state, values.county)] : await store.counties(state);
  const site = pointer.base.slice(ORIGIN.length);
  const manifest = await read(site + "manifest.json", null, (data) => {
    const tree = createHash("sha256");
    for (const e of data.entries) tree.update(e.path + "\0").update(Buffer.from(e.sha256, "hex"));
    if (data.version !== pointer.version || tree.digest("hex") !== pointer.sha256)
      throw Error("Unexpected WA data manifest");
  });
  const files = manifest.entries.filter(
    (e) =>
      /^(data\/zip-(counties|cities)|apple-health\/(pdl|plans))\.json$/.test(e.path) ||
      (counties.some((c) => e.path.startsWith(c.slug + "/data/")) &&
        /\/(plans|services|meta|clinics|clinic-prices|marketplace|hospital-prices)\.json$/.test(e.path)),
  );
  await batch(files.map((e) => () => read(site + e.path, e.sha256)));
  const base = RELEASE.base.slice(ORIGIN.length);
  const pins = { "wa-2026.12.16.2": "0398f23c8766d3362d034cfeefa791db9eabf32d49e396fc2f294c1f10d728c9" };
  const idx = await read(base + "index.json.gz", pins[RELEASE.version]);
  const parts = new Set(["plans", ...Object.values(idx.groups).map((g) => g.part)]);
  // The WA code release has no per-part SHA inventory. Refresh each
  // partition, verify gzip integrity and validate its index membership.
  for (const { slug } of counties) {
    await batch(
      [...parts].map(
        (part) => () =>
          read(base + slug + "/" + part + ".json.gz", null, (data) => {
            if (part === "plans") {
              if (!data.providers || !data[2027]?.plans) throw Error("Missing WA county plans");
            } else
              for (const [code, rows] of Object.entries(data)) {
                if (idx.groups[idx.codes[code]]?.part !== part || !Array.isArray(rows))
                  throw Error("Invalid WA code partition");
              }
          }),
      ),
    );
  }
}
if (values.workplace) await workplace();
else if (state === "WA") await serviceBooks();
else await marketplace();
console.log(
  state +
    ": " +
    count +
    " files checked (" +
    bytes +
    " bytes). Use --offline --release-dir with this directory.",
);
