/**
 * Universal Washington data loader for BenefitPredict's WA LLM/MCP server.
 * Works in both Node.js (local filesystem or R2 HTTPS) and Cloudflare Workers (R2 HTTPS).
 * Uses only standard Web APIs (fetch, DecompressionStream) plus optional dynamic node:fs in Node.
 */

import { WA_DATA } from "../site/wa/data-base.js";
import { RELEASE as CODE_RELEASE } from "../site/wa/king/code-lookup.js";

export const WA_COUNTIES = [
  "Adams", "Asotin", "Benton", "Chelan", "Clallam", "Clark", "Columbia",
  "Cowlitz", "Douglas", "Ferry", "Franklin", "Garfield", "Grant",
  "Grays Harbor", "Island", "Jefferson", "King", "Kitsap", "Kittitas",
  "Klickitat", "Lewis", "Lincoln", "Mason", "Okanogan", "Pacific",
  "Pend Oreille", "Pierce", "San Juan", "Skagit", "Skamania", "Snohomish",
  "Spokane", "Stevens", "Thurston", "Wahkiakum", "Walla Walla", "Whatcom",
  "Whitman", "Yakima",
];

const COUNTY_BY_NORM = new Map();
for (const name of WA_COUNTIES) {
  const slug = name.toLowerCase().replaceAll(" ", "-");
  COUNTY_BY_NORM.set(name.toLowerCase(), { name, slug });
  COUNTY_BY_NORM.set(slug, { name, slug });
  COUNTY_BY_NORM.set(`${name.toLowerCase()} county`, { name, slug });
  COUNTY_BY_NORM.set(`${slug}-county`, { name, slug });
}

export function normalizeCounty(input) {
  if (!input) return null;
  const key = String(input).trim().toLowerCase().replace(/\s+/g, " ");
  return COUNTY_BY_NORM.get(key) || null;
}

export function countySlug(name) {
  return String(name).trim().toLowerCase().replace(/\s+/g, "-");
}

async function decodeGzipBytes(bytes) {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  if (arr.length >= 2 && arr[0] === 0x1f && arr[1] === 0x8b) {
    const stream = new Blob([arr]).stream().pipeThrough(new DecompressionStream("gzip"));
    const text = await new Response(stream).text();
    return JSON.parse(text);
  }
  return JSON.parse(new TextDecoder().decode(arr));
}

async function tryReadLocal(dir, relPath, { gzip = false } = {}) {
  if (!dir || typeof process === "undefined" || !process.versions?.node) return null;
  const fs = await import("node:fs/promises");
  const path = await import("node:path");
  const full = path.join(dir, relPath);
  try {
    const buf = await fs.readFile(full);
    return gzip ? decodeGzipBytes(buf) : JSON.parse(buf.toString("utf8"));
  } catch (err) {
    if (err?.code === "ENOENT") return null;
    throw err;
  }
}

export function createWaDataStore({
  siteBase = WA_DATA.base,
  codeBase = CODE_RELEASE.base,
  dataDir = null,
  codesDir = null,
  fetchImpl = fetch,
  offlineOnly = false,
} = {}) {
  const cache = new Map();

  async function loadSiteJson(relPath) {
    const clean = relPath.replace(/^\/+/, "");
    const key = `site:${clean}`;
    if (cache.has(key)) return cache.get(key);

    const promise = (async () => {
      if (dataDir) {
        const local = await tryReadLocal(dataDir, clean, { gzip: false });
        if (local !== null) return local;
      }
      if (offlineOnly) {
        throw new Error(`Offline mode: WA file not found locally (${clean})`);
      }
      const res = await fetchImpl(`${siteBase}${clean}`);
      if (!res.ok) throw new Error(`Failed to fetch WA data ${clean}: HTTP ${res.status}`);
      return res.json();
    })().catch((err) => {
      cache.delete(key);
      throw err;
    });

    cache.set(key, promise);
    return promise;
  }

  async function loadCodeJson(relPath) {
    const clean = relPath.replace(/^\/+/, "").replace(/\.json\.gz$/, "");
    const file = `${clean}.json.gz`;
    const key = `code:${file}`;
    if (cache.has(key)) return cache.get(key);

    const promise = (async () => {
      if (codesDir) {
        const local = await tryReadLocal(codesDir, file, { gzip: true });
        if (local !== null) return local;
      }
      if (offlineOnly) {
        throw new Error(`Offline mode: WA code file not found locally (${file})`);
      }
      const res = await fetchImpl(`${codeBase}${file}`);
      if (!res.ok) throw new Error(`Failed to fetch WA code data ${file}: HTTP ${res.status}`);
      const buf = await res.arrayBuffer();
      return decodeGzipBytes(buf);
    })().catch((err) => {
      cache.delete(key);
      throw err;
    });

    cache.set(key, promise);
    return promise;
  }

  function resolveCountyOrThrow(countyInput) {
    const c = normalizeCounty(countyInput);
    if (!c) {
      throw new Error(
        `Unknown Washington county "${countyInput}". Use list_wa_counties or pass a WA county name such as "King", "Spokane", or "Pierce".`,
      );
    }
    return c;
  }

  return {
    siteVersion: WA_DATA.version,
    codeVersion: CODE_RELEASE.version,
    siteBase,
    codeBase,
    offlineOnly,
    counties: WA_COUNTIES,
    resolveCounty: resolveCountyOrThrow,
    loadSiteJson,
    loadCodeJson,
    clearCache: () => cache.clear(),
    countyPlans: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/plans.json`),
    countyServices: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/services.json`),
    countyMeta: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/meta.json`),
    countyClinics: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/clinics.json`),
    countyClinicPrices: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/clinic-prices.json`),
    countyHospitalPrices: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/hospital-prices.json`),
    countyMarketplace: (county) => loadSiteJson(`${resolveCountyOrThrow(county).slug}/data/marketplace.json`),
    zipCounties: () => loadSiteJson("data/zip-counties.json"),
    zipCities: () => loadSiteJson("data/zip-cities.json"),
    appleHealthPlans: () => loadSiteJson("apple-health/plans.json"),
    appleHealthPdl: () => loadSiteJson("apple-health/pdl.json"),
    codeIndex: () => loadCodeJson("index"),
  };
}
