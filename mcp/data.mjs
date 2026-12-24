import { workplaceClient } from "../site/us/workplace/data.js";
// One immutable release graph per process. Public paths are selected only
// from reviewed inventories, never from a caller's location or search string.
import states from "../site/us/data/states.json" with { type: "json" };
import { BUNDLE, marketplaceRelease, verified, procedureRows } from "../site/app/releases.js";
import { createWaDataStore } from "./wa-data.mjs";
import { WA_DATA } from "../site/wa/data-base.js";
import { RELEASE } from "../site/wa/king/code-lookup.js";
import { hasSupplement } from "../site/us/compare.mjs";

export const STATES = Object.keys(states).sort();
export const ORIGIN = "https://data.benefitpredict.org/";
export const STATIC = "us-static-d63b1f08d0350a1c124aa1690d0f02ce0eb3e40eaf85833e67628941d56f0d5f";
const local = import.meta.url?.startsWith("file:");

function safe(key) {
  if (
    !/^[a-zA-Z0-9._-]+(?:\/[a-zA-Z0-9._-]+)*$/.test(key) ||
    key.split("/").some((k) => k === "." || k === "..")
  )
    throw Error("Invalid public release path");
  return key;
}

export function marketYears(state) {
  if (!Object.hasOwn(states, state)) throw Error("Unknown state. Use a two-letter US code or DC.");
  return state === "WA" || hasSupplement(state) ? [2027, 2026] : [states[state][1]];
}

export function createStore({
  dataDir,
  codesDir,
  releaseDir,
  offlineOnly = false,
  fetchImpl = fetch,
  siteBase = WA_DATA.base,
  codeBase = RELEASE.base,
  waStore,
  siteReader,
} = {}) {
  async function remote(url, options) {
    if (offlineOnly)
      throw Error("Offline mode: missing public file. Run the download command for this market.");
    const response = await fetchImpl(url, {
      ...options,
      redirect: "error",
      referrerPolicy: "no-referrer",
      credentials: "omit",
    });
    if (!response.ok) throw Error("Public data unavailable (HTTP " + response.status + ").");
    return response;
  }
  async function read(url, options) {
    if (!url.startsWith(ORIGIN + "releases/")) throw Error("Unexpected public origin");
    const key = safe(url.slice(ORIGIN.length));
    if (local && releaseDir) {
      const fs = await import("node:fs/promises");
      const path = await import("node:path");
      try {
        return new Response(await fs.readFile(path.join(releaseDir, key)));
      } catch (error) {
        if (error.code !== "ENOENT") throw error;
      }
    }
    return remote(url, options);
  }
  async function asset(key) {
    safe(key);
    if (siteReader) return siteReader(key);
    if (local) {
      const fs = await import("node:fs/promises");
      return new Response(await fs.readFile(new URL("../site/" + key, import.meta.url)));
    }
    return /^us\/(data|prices|rx)\//.test(key)
      ? read(ORIGIN + "releases/" + STATIC + "/" + key)
      : remote("https://benefitpredict.org/" + key);
  }
  const wa =
    waStore ||
    createWaDataStore({
      dataDir,
      codesDir,
      siteBase,
      codeBase,
      offlineOnly: offlineOnly && !releaseDir,
      fetchImpl: read,
    });
  const markets = new Map();
  function release(state) {
    // Never share a mutable selected market across concurrent callers.
    if (!markets.has(state)) {
      if (markets.size >= 2) markets.delete(markets.keys().next().value);
      const client = marketplaceRelease(read);
      const directory = new Map();
      const info = () => client.index(state);
      async function get(name, digest) {
        const { entry } = await client.manifest(state);
        return verified(await read(ORIGIN + entry.prices.slice(0, -10) + name + ".json.gz"), digest);
      }
      async function table(name) {
        if (!directory.has(name)) {
          const [n, hash] = (await info()).tables[name];
          const rows = await get(name, hash);
          if (!Array.isArray(rows) || rows.length !== n) throw Error("Incomplete " + name + " table");
          directory.set(name, rows);
        }
        return directory.get(name);
      }
      markets.set(state, {
        catalog: () => client.catalog(state),
        index: info,
        table,
        rows: (index, code) => procedureRows(index, code, get),
      });
    }
    return markets.get(state);
  }
  let geography;
  async function counties(state) {
    if (!geography) {
      const text = await (await asset("zip-areas.txt")).text();
      geography = text
        .trim()
        .split("\n")
        .map((line) => {
          const [route, label, zips, fips] = line.split("|");
          const [region, slug] = route.split("/");
          return {
            state: region.toUpperCase(),
            slug,
            name: region === "wa" ? label.replace(/ County$/, "") : label,
            fips,
            zips: zips.split(" "),
          };
        });
    }
    return geography.filter((c) => c.state === state);
  }
  async function resolve(state, input) {
    const key = String(input || "")
      .trim()
      .toLowerCase()
      .replace(/\s+/g, " ");
    const matches = (await counties(state)).filter((c) =>
      [
        c.slug,
        c.fips,
        c.name.toLowerCase(),
        c.name.toLowerCase().replace(/ (county|parish|borough|census area|municipality)$/, ""),
        c.slug.replaceAll("-", " "),
        c.slug + "-county",
        c.name.toLowerCase() + " county",
      ].includes(key),
    );
    if (matches.length !== 1)
      throw Error(
        "Unknown or ambiguous county for " + state + ". Use list_counties and its five-digit FIPS.",
      );
    return matches[0];
  }
  return {
    wa,
    workplace: workplaceClient(read),
    bundle: BUNDLE,
    release,
    counties,
    resolve,
    offlineOnly,
    siteVersion: wa.siteVersion,
    codeVersion: wa.codeVersion,
    json: async (key) => (await asset("us/" + key + ".json")).json(),
  };
}
