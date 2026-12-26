// On-demand billing code lookup from the published WA R2 release (wa-2026.12.16.2).
// Pure helpers and renderers are exported so unit tests can run them in Node.
import { contrastCompatible, extractContrastQualifier, fuzzyTokenMatch, searchText } from "./care-search.js?v=a5c820fc0e";
import { PROCEDURE_VOCAB, getProcedureInfo } from "./procedure-vocab.js?v=aaef42116a";

export { getProcedureInfo };

export const RELEASE = {
  version: "wa-2026.12.16.2",
  base: "https://data.benefitpredict.org/releases/wa-2026.12.16.2/WA/",
  cashVersion: "wa-cash-2026.12.21.2",
  cashBase: "https://data.benefitpredict.org/releases/wa-cash-2026.12.21.2/WA/",
  dataset: "https://huggingface.co/datasets/benefitpredict/rates",
};

const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

/** Normalize a billing code query (CPT, HCPCS excluding CDT D-codes, or MS-DRG). */
export function parseCodeQuery(text) {
  const clean = String(text || "").trim().toUpperCase();
  if (!clean) return "";
  if (/^D\d{4}$/.test(clean)) return ""; // Exclude CDT dental codes
  if (/^\d{5}$/.test(clean) || /^\d{4}[A-Z]$/.test(clean) || /^[A-CE-Z]\d{4}$/.test(clean)) return clean;
  const drg = clean.match(/^(?:MS-DRG-)?(\d{3})$/);
  return drg ? `MS-DRG-${drg[1]}` : "";
}

/** Suggest a default benefit row for an arbitrary billing code; user can change it in the UI. */
export function guessBenefitRow(code) {
  if (code.startsWith("MS-DRG-")) return "inpatient";
  if (/^[ELK]\d{4}$/.test(code) || /^A[4-9]\d{3}$/.test(code)) return "dme";
  const n = Number(code);
  if (!Number.isInteger(n)) return "specialist";
  if (n >= 99281 && n <= 99285) return "er";
  if (n >= 99202 && n <= 99215) return "pcp";
  if (n >= 90785 && n <= 90899) return "mental";
  if (n >= 97810 && n <= 97814) return "acupuncture";
  if (n >= 98940 && n <= 98943) return "chiro";
  if (n >= 97010 && n <= 97799) return "pt";
  if (n >= 80000 && n <= 89999) return "lab";
  if (n >= 70000 && n <= 79999) {
    const prefix = Math.floor(n / 100);
    return [704, 705, 712, 715, 721, 732, 737, 741, 788].includes(prefix) ? "imaging" : "xray";
  }
  if (n >= 10000 && n <= 69999) return "surgery";
  return "specialist";
}

async function decodeGzipJson(res) {
  const blob = await res.blob();
  const head = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
  return head[0] === 0x1f && head[1] === 0x8b
    ? new Response(blob.stream().pipeThrough(new DecompressionStream("gzip"))).json()
    : JSON.parse(await blob.text());
}

const LAB_GENERAL_WORDS = new Set(["test", "tests", "testing", "lab", "labs", "check", "panel", "bloodwork"]);
const PREFIX_STOP_WORDS = new Set(["with", "from", "into", "over", "only", "most", "some", "less", "more"]);

function genericContrastCompatible(queryContrast, groupName) {
  if (!queryContrast) return true;
  const g = searchText(groupName).replace(/[^a-z0-9]+/g, " ").trim();
  const hasBoth = /\b(?:with and without|without and with)\s+contrast\b/.test(g);
  const hasWithout = !hasBoth && /\bwithout\s+contrast\b/.test(g);
  const hasWith = !hasBoth && /\bwith\s+contrast\b/.test(g);
  if (queryContrast === "with") return !hasWithout;
  if (queryContrast === "without") return !hasWith && !hasBoth;
  if (queryContrast === "with_and_without") return hasBoth;
  return true;
}

/** True when a billing code is priced per quantity/unit (e.g. per 1 mg, per 15-min unit) rather than per visit/month. */
export function isQuantityUnitCode(infoOrRes) {
  const unit = infoOrRes?.billingUnit || infoOrRes?.unit || "";
  return Boolean(unit && unit !== "per month");
}

/** Search the loaded R2 index (or static vocabulary when allowWithoutIndex is true) using progressive tiers. */
export function searchIndex(index, query, { limit = 15, excludeCodes = new Set(), includeGeneric = true, allowWithoutIndex = false, includeUnpublished = allowWithoutIndex } = {}) {
  const raw = String(query || "").trim();
  const hasIndex = Boolean(index && index.codes);
  if ((!hasIndex && !allowWithoutIndex) || raw.length < 2) return [];
  const codeQuery = parseCodeQuery(raw);
  const normQuery = searchText(raw)
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .replace(/\b(?:no|non)\s+contrast\b|\bnoncontrast\b/g, "without contrast");
  const queryContrast = extractContrastQualifier(normQuery);
  const words = normQuery.split(" ").filter(Boolean);
  if (!words.length && !codeQuery) return [];
  const hasNonLabWord = words.some(w => !LAB_GENERAL_WORDS.has(w));
  const rawLower = raw.toLowerCase();
  const codesMap = index?.codes || {};

  const directMap = new Map();
  const relatedMap = new Map();
  const fuzzyMap = new Map();
  const genericMap = new Map();

  const record = (map, entry) => {
    const prev = map.get(entry.code);
    if (!prev || entry.score > prev.score) map.set(entry.code, entry);
  };

  const hasPrefix = (w, tokens) => w.length >= 4 && !PREFIX_STOP_WORDS.has(w) && tokens.some(t => t.startsWith(w));
  const hasStrictFuzzy = (w, tokens) => w.length >= 5 && fuzzyTokenMatch(w, tokens.filter(t => t.length >= 5));

  // 1. Progressive search over BenefitPredict's independently authored patient vocabulary.
  for (const item of PROCEDURE_VOCAB) {
    if (!contrastCompatible(queryContrast, item.contrast || "")) continue;
    const available = item.codes.filter(
      c => (!hasIndex || includeUnpublished || Object.hasOwn(codesMap, c)) && !excludeCodes.has(c)
    );
    if (!available.length) continue;

    const nameNorm = searchText(item.name).replace(/[^a-z0-9]+/g, " ").trim();
    const aliasNorms = (item.aliases || []).map(a => searchText(a).replace(/[^a-z0-9]+/g, " ").trim());
    const relNorms = (item.related || []).map(r => searchText(r).replace(/[^a-z0-9]+/g, " ").trim());
    const nameTokens = nameNorm.split(" ").filter(Boolean);
    const primaryTokens = [nameNorm, ...aliasNorms].join(" ").split(" ").filter(Boolean);
    const primarySet = new Set(primaryTokens);
    if (item.cat === "Lab tests" && hasNonLabWord) {
      for (const gw of LAB_GENERAL_WORDS) primarySet.add(gw);
    }
    const relTokens = relNorms.join(" ").split(" ").filter(Boolean);
    const relSet = new Set(relTokens);

    let score = 0;
    let bucket = "direct";
    let matchedCodes = available;

    if (codeQuery && available.includes(codeQuery)) {
      score = 100;
      matchedCodes = [codeQuery];
    } else if (words.length === 1 && rawLower.length >= 3 && available.some(c => c.toLowerCase().startsWith(rawLower))) {
      score = 96;
      matchedCodes = available.filter(c => c.toLowerCase().startsWith(rawLower));
    } else if (normQuery && normQuery === nameNorm) {
      score = 92;
    } else if (normQuery && aliasNorms.includes(normQuery)) {
      score = 88;
    } else if (words.length && words.every(w => primarySet.has(w))) {
      const nameWordHits = words.filter(w => nameTokens.includes(w)).length;
      score = Math.min(84, 70 + nameWordHits * 3 + (nameNorm.startsWith(normQuery) ? 5 : 0));
    } else if (words.length && words.every(w => primarySet.has(w) || hasPrefix(w, primaryTokens))) {
      const nameWordHits = words.filter(w => nameTokens.includes(w) || hasPrefix(w, nameTokens)).length;
      score = Math.min(65, 50 + nameWordHits * 3);
    } else if (words.length && relSet.size && words.every(w => primarySet.has(w) || relSet.has(w))) {
      score = 30;
      bucket = "related";
    } else if (words.length && words.every(w => primarySet.has(w) || hasPrefix(w, primaryTokens) || hasStrictFuzzy(w, primaryTokens))) {
      score = 20;
      bucket = "fuzzy";
    }

    if (score > 0) {
      const targetMap = bucket === "direct" ? directMap : bucket === "related" ? relatedMap : fuzzyMap;
      for (const code of matchedCodes) {
        const inIndex = hasIndex ? Object.hasOwn(codesMap, code) : null;
        const groupKey = inIndex ? codesMap[code] : "";
        record(targetMap, {
          code,
          name: item.name,
          summary: item.summary,
          category: item.cat,
          billingUnit: item.unit || "",
          priceScope: item.scope || "",
          caution: item.caution || "",
          priority: item.pri || 0,
          groupKey,
          inIndex,
          priceStatus: !hasIndex ? "unknown" : inIndex ? "published" : "not-published",
          source: "vocab",
          related: bucket === "related",
          score,
        });
      }
    }
  }

  // 2. Search raw R2 index codes (exact/prefix always; generic group text ONLY for codes without authored vocabulary).
  if (hasIndex) for (const [code, groupKey] of Object.entries(codesMap)) {
    if (excludeCodes.has(code)) continue;
    const info = getProcedureInfo(code);
    const groupName = index.groups?.[groupKey]?.name || "";
    const lowerCode = code.toLowerCase();
    const lowerGroup = groupName.toLowerCase();
    let score = 0;
    let targetMap = directMap;
    if (codeQuery && code === codeQuery) {
      score = 100;
    } else if (words.length === 1 && rawLower.length >= 3 && lowerCode.startsWith(rawLower)) {
      score = 92;
    } else if (
      !info
      && includeGeneric
      && genericContrastCompatible(queryContrast, groupName)
      && words.every(w => lowerGroup.includes(w) || lowerCode.includes(w))
    ) {
      score = 10;
      targetMap = genericMap;
    }
    if (score > 0) {
      record(targetMap, {
        code,
        name: info ? info.name : groupName,
        summary: info ? info.summary : "",
        category: info ? info.cat : "",
        billingUnit: info?.unit || "",
        priceScope: info?.scope || "",
        caution: info?.caution || "",
        priority: info?.pri || 0,
        groupKey,
        inIndex: true,
        priceStatus: "published",
        source: info ? "vocab" : "group",
        related: false,
        score,
      });
    }
  }

  const sortRows = (map) => [...map.values()].sort(
    (a, b) => b.score - a.score || (b.priority || 0) - (a.priority || 0) || a.name.localeCompare(b.name) || a.code.localeCompare(b.code)
  );

  const direct = sortRows(directMap);
  const seen = new Set(direct.map(r => r.code));
  const related = sortRows(relatedMap).filter(r => !seen.has(r.code));
  for (const r of related) seen.add(r.code);

  // Only surface fuzzy typo matches when direct + related hits are insufficient.
  const fuzzy = (direct.length < 2 && related.length === 0)
    ? sortRows(fuzzyMap).filter(r => !seen.has(r.code))
    : [];
  for (const r of fuzzy) seen.add(r.code);

  const generic = sortRows(genericMap).filter(r => !seen.has(r.code));
  return [...direct, ...related, ...fuzzy, ...generic].slice(0, limit);
}

/** Lazily fetch and cache WA release files from R2 (with local /releases/ fallback in dev). */
/** Map a billing code into one of 16 privacy-preserving shards (part-a .. part-p). */
export function cashPart(code) {
  let h = 0;
  for (let i = 0; i < code.length; i++) h = (Math.imul(h, 31) + code.charCodeAt(i)) >>> 0;
  return "part-" + "abcdefghijklmnop"[h % 16];
}

export function createCodeReader({ fetchImpl = fetch, local = false } = {}) {
  let indexPromise = null;
  let loadedIndex = null;
  let indexState = "idle";
  const countyPlans = new Map();
  const parts = new Map();

  async function read(name, { version = RELEASE.version, base = RELEASE.base } = {}) {
    const urls = local
      ? [`/releases/${version}/WA/${name}.json.gz`, `${base}${name}.json.gz`]
      : [`${base}${name}.json.gz`];
    let lastErr;
    for (const url of urls) {
      try {
        const res = await fetchImpl(url);
        if (!res.ok) throw new Error(`${name}: ${res.status}`);
        return await decodeGzipJson(res);
      } catch (err) { lastErr = err; }
    }
    throw lastErr;
  }

  function loadIndex() {
    if (!indexPromise) {
      indexState = "loading";
      indexPromise = read("index").then(
        idx => { loadedIndex = idx; indexState = "loaded"; return idx; },
        err => { indexPromise = null; indexState = "error"; throw err; },
      );
    }
    return indexPromise;
  }

  function getIndex() { return loadedIndex; }
  function getIndexState() { return indexState; }

  async function lookup(county, planId, year, code) {
    const slug = county.toLowerCase().replaceAll(" ", "-");
    const index = await loadIndex();
    const info = getProcedureInfo(code);
    const service = info?.name || "";
    const summary = info?.summary || "";
    const billingUnit = info?.unit || "";
    const priceScope = info?.scope || "";
    const caution = info?.caution || "";
    const groupKey = index.codes?.[code];
    if (!groupKey) return { code, service, summary, billingUnit, priceScope, caution, found: false, reason: "unknown-code" };
    const group = index.groups[groupKey];

    if (!countyPlans.has(slug)) {
      countyPlans.set(slug, read(`${slug}/plans`).catch(err => { countyPlans.delete(slug); throw err; }));
    }
    const book = await countyPlans.get(slug);
    const planEntry = (book[String(year)]?.plans || []).find(p => p.id === planId);
    const network = planEntry?.network;
    if (!network || !index.networks?.[network]) {
      return { code, service, summary, billingUnit, priceScope, caution, group: group.name, found: false, reason: "no-network" };
    }

    const partKey = `${slug}/${group.part}`;
    if (!parts.has(partKey)) {
      parts.set(partKey, read(partKey).catch(err => { parts.delete(partKey); throw err; }));
    }
    const part = await parts.get(partKey);
    const raw = (part[code] || []).filter(r => r[1] === network);
    const rows = raw.map(([pid, net, basis, role, mode, cents]) => {
      const [name, city, offices] = book.providers[pid] || ["Provider", "", 1];
      const prices = cents.map(c => c / 100);
      const minPrice = prices[0];
      const maxPrice = prices.at(-1);
      return {
        pid, name, city, offices: offices || 1, network: net, basis, role, mode, prices, minPrice, maxPrice,
        spread: prices.length > 1 && maxPrice > 1.3 * minPrice,
        referral: Boolean(book.referrals?.[pid]?.includes(net)),
      };
    }).sort((a, b) => a.minPrice - b.minPrice || a.name.localeCompare(b.name));

    if (!rows.length) {
      return { code, service, summary, billingUnit, priceScope, caution, group: group.name, network, meta: index.networks[network], found: false, reason: "no-prices" };
    }
    const mids = rows.map(r => r.minPrice);
    const typical = mids[Math.floor(mids.length / 2)];
    return {
      code, service, summary, billingUnit, priceScope, caution, group: group.name, network, meta: index.networks[network], found: true,
      rows, typical, low: mids[0], high: mids.at(-1),
    };
  }

  async function lookupCounty(county, code) {
    const slug = county.toLowerCase().replaceAll(" ", "-");
    const index = await loadIndex();
    const info = getProcedureInfo(code);
    const service = info?.name || "";
    const summary = info?.summary || "";
    const billingUnit = info?.unit || "";
    const priceScope = info?.scope || "";
    const caution = info?.caution || "";
    const groupKey = index.codes?.[code];
    if (!groupKey) return { code, service, summary, billingUnit, priceScope, caution, found: false, reason: "unknown-code" };
    const group = index.groups[groupKey];
    const partKey = `${slug}/${group.part}`;
    if (!parts.has(partKey)) {
      parts.set(partKey, read(partKey).catch(err => { parts.delete(partKey); throw err; }));
    }
    const part = await parts.get(partKey);
    const rows = part[code] || [];
    const prices = rows.map(r => r[5][0] / 100).sort((a, b) => a - b);
    if (!prices.length) return { code, service, summary, billingUnit, priceScope, caution, group: group.name, found: false, reason: "no-prices" };
    if (!countyPlans.has(slug)) {
      countyPlans.set(slug, read(`${slug}/plans`).catch(err => { countyPlans.delete(slug); throw err; }));
    }
    const book = await countyPlans.get(slug).catch(() => null);
    // Build per-network price summaries (mid/low/high/n) so Compare plans can price each insurer accurately.
    const byNet = new Map();
    for (const r of rows) {
      const p = r[5][0] / 100;
      if (!byNet.has(r[1])) byNet.set(r[1], []);
      byNet.get(r[1]).push(p);
    }
    const networks = {};
    for (const [net, vals] of byNet) {
      vals.sort((a, b) => a - b);
      networks[net] = { mid: vals[Math.floor(vals.length / 2)], low: vals[0], high: vals.at(-1), n: vals.length };
    }
    const planNetworks = {};
    for (const yr of Object.keys(book || {}).filter(k => /^\d{4}$/.test(k))) {
      for (const p of book[yr].plans || []) if (p.network) planNetworks[p.id] = p.network;
    }
    return {
      code, service, summary, billingUnit, priceScope, caution, group: group.name, found: true, count: prices.length,
      typical: prices[Math.floor(prices.length / 2)], low: prices[0], high: prices.at(-1),
      networks, planNetworks,
    };
  }

  const cashParts = new Map();
  async function lookupCash(code) {
    const part = cashPart(code);
    if (!cashParts.has(part)) {
      cashParts.set(
        part,
        read(`cash/${part}`, { version: RELEASE.cashVersion, base: RELEASE.cashBase }).catch(() => null),
      );
    }
    const shard = await cashParts.get(part);
    const counties = shard?.[code];
    return counties ? { code, counties } : null;
  }

  return { loadIndex, getIndex, getIndexState, lookup, lookupCounty, lookupCash };
}

export const BENEFIT_CHOICES = [
  "pcp", "specialist", "mental", "urgent", "er", "lab", "xray", "imaging",
  "pt", "chiro", "acupuncture", "dme", "surgery", "facility", "inpatient",
];

export function renderCodeEob({ code, state, localLabel, planName, year, design, progress, rowNames, E, explain, claimTable, usd, usd0, cashHtml = null }) {
  const info = getProcedureInfo(code);
  const title = state.result?.service || info?.name || "";
  const summary = state.result?.summary || info?.summary || "";
  const billingUnit = info?.unit || "";
  const priceScope = info?.scope || "";
  const caution = info?.caution || "";
  const heading = title ? esc(title) : `Billing code ${esc(code)}`;
  if (state.loading) {
    return `<article class="eob"><header><div><h2>${heading}</h2><p>${title ? `Billing code ${esc(code)} · ` : ""}${esc(planName)}, ${year}</p></div><span class="stamp">Loading…</span></header><p class="small muted">Looking up published ${esc(localLabel)} prices for code ${esc(code)}…</p></article>`;
  }
  if (state.error) {
    return `<article class="eob"><header><div><h2>${heading}</h2><p>${title ? `Billing code ${esc(code)} · ` : ""}${esc(planName)}, ${year}</p></div><span class="stamp">Unavailable</span></header><p class="note">Couldn’t load prices for code ${esc(code)}. Check your connection and <button type="button" class="link" data-r2-code="${esc(code)}">try again</button>.</p></article>`;
  }
  const r = state.result;
  if (!r?.found) {
    const msg = r?.reason === "unknown-code"
      ? `No published Washington rates were found for billing code ${esc(code)}.`
      : r?.reason === "no-network"
        ? `No code-level rate file is published for this plan’s network in ${esc(localLabel)}.`
        : `No ${esc(localLabel)} prices matched billing code ${esc(code)} on this plan’s network.`;
    return `<article class="eob"><header><div><h2>${heading}</h2><p>${title ? `Billing code ${esc(code)} · ` : ""}${esc(planName)}, ${year}</p></div><span class="stamp">No local rates</span></header>${summary ? `<p class="small muted">${esc(summary)}</p>` : ""}<p class="note">${msg}</p></article>`;
  }

  const chosen = state.pid !== null ? r.rows.find(row => row.pid === state.pid) : null;
  const price = chosen ? chosen.minPrice : r.typical;
  const rowKey = design.rules[state.benefitRow] ? state.benefitRow : "specialist";
  const yr = E.newYear(design, progress);
  const claim = E.claim(design, yr, rowKey, price);
  const place = chosen ? `${chosen.name}${chosen.city ? " · " + chosen.city : ""}` : `Typical ${localLabel} price (${r.rows.length.toLocaleString("en-US")} local groups)`;
  const options = BENEFIT_CHOICES.filter(k => design.rules[k]).map(k =>
    `<option value="${k}" ${k === rowKey ? "selected" : ""}>${esc(rowNames[k] || k)}</option>`).join("");
  const used = Math.min(yr.deductible, design.deductible);
  const unitBits = [billingUnit, priceScope].filter(Boolean).join(" · ");
  const subhead = title
    ? `Billing code ${esc(code)}${unitBits ? ` · ${esc(unitBits)}` : ""} · ${esc(place)}`
    : `${esc(r.group)} · ${esc(place)}`;

  return `<article class="eob">
    <header><div><h2>${heading}</h2><p>${subhead}<br />${esc(planName)}, ${year}</p></div><span class="stamp">Estimate, not a bill</span></header>
    ${summary ? `<p class="small muted" style="margin:6px 0 0">${esc(summary)}</p>` : ""}
    ${caution ? `<p class="note" style="margin:8px 0 0">${esc(caution)}</p>` : ""}
    <div class="field" style="margin:10px 0"><label for="code-benefit">How your plan bills this code</label><select id="code-benefit">${options}</select></div>
    ${claimTable(claim, design, "", false)}
    <p class="owe"><span>You could owe</span><strong>${usd(claim.owe)}</strong></p>
    ${typeof cashHtml === "function" ? cashHtml(claim.owe) : (cashHtml || "")}
    <p>${esc(explain(claim, design, false))}</p>
    ${chosen?.prices.length > 1 ? `<p class="small">This provider lists ${chosen.prices.length} negotiated rates for ${esc(code)} (${usd(chosen.minPrice)}–${usd(chosen.maxPrice)}). Estimate uses the lowest listed rate.</p>` : ""}
    ${design.deductible ? `<p class="small muted" style="margin:14px 0 0">Deductible after this: ${usd0(used)} of ${usd0(design.deductible)}</p><div class="meter"><i style="width:${(used / design.deductible) * 100}%"></i></div>` : ""}
    <p class="small muted" style="margin:0">Out-of-pocket limit after this: ${usd0(yr.oop)} of ${usd0(design.oop_max)}</p><div class="meter"><i style="width:${(yr.oop / design.oop_max) * 100}%"></i></div>
    <p class="small muted" style="margin:12px 0 0">Negotiated rates come from ${esc(r.network)}’s latest public disclosure (${esc(r.meta?.date || "date not given")}). Other codes, facility fees, modifiers and network status can change the bill. CPT is a registered trademark of the American Medical Association. <a href="${RELEASE.dataset}" target="_blank" rel="noreferrer">Dataset ↗</a></p>
  </article>`;
}

export function renderCodeClinics({ code, state, localLabel, usd, practiceEstimates = false }) {
  if (state.loading || state.error || !state.result?.found) return "";
  const r = state.result;
  const title = r.service || getProcedureInfo(code)?.name || "";
  const q = (state.query || "").toLowerCase();
  const shown = r.rows.filter(row => !q || `${row.name} ${row.city}`.toLowerCase().includes(q));
  const limit = 12 + (state.more || 0);
  return `<div class="panel">
    <h2>Local prices for ${title ? `${esc(title)} (${esc(code)})` : `billing code ${esc(code)}`}</h2>
    <p>${practiceEstimates ? "Practice estimates" : "Negotiated prices"} run from ${usd(r.low)} to ${usd(r.high)} across ${r.rows.length.toLocaleString("en-US")} local billing group${r.rows.length === 1 ? "" : "s"}.</p>
    <div class="filters"><div><label for="code-clinic-q">Find a provider</label><input id="code-clinic-q" type="search" autocomplete="off" value="${esc(state.query || "")}" placeholder="Name or city" /></div></div>
    <p class="hint">${r.evidence ? "Select a billing group, check its pricing basis and choose the applicable amount." : `Select a provider to update the estimate above. Select it again to use the typical ${esc(localLabel)} price.`}</p>
    <ul class="rows">${shown.slice(0, limit).map(row => {
      const place = row.offices > 1 ? `${row.city} · ${row.offices} locations` : row.city;
      const tags = [
        row.spread ? `<span class="tag">30%+ spread</span>` : "",
        row.referral ? `<span class="tag">Referral</span>` : "",
      ].join("");
      return `<li><button type="button" class="clinic" data-code-pid="${row.pid}" aria-pressed="${state.pid === row.pid}">
        <b>${esc(row.name)}${tags ? " " + tags : ""}</b>
        <span class="amt">${usd(row.minPrice)}</span>
        <span class="clinic-meta"><small>${esc(place)}</small>
        <small>${esc(row.basis)}${row.mode ? " · " + esc(row.mode) : ""}${row.prices.length > 1 ? ` · up to ${usd(row.maxPrice)}` : ""}</small></span>
      </button></li>`;
    }).join("")}</ul>
    ${shown.length > limit ? `<button type="button" class="link" data-code-more>Show more (${(shown.length - limit).toLocaleString("en-US")} left)</button>` : ""}
    ${shown.length ? "" : `<p class="small muted">No providers match “${esc(state.query)}”.</p>`}
  </div>`;
}
