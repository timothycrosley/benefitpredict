// On-demand billing code lookup from the published WA R2 release (wa-2026.12.16.2).
// Pure helpers and renderers are exported so unit tests can run them in Node.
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

/** Search the loaded R2 index by billing code or BenefitPredict's safe generic group name. */
export function searchIndex(index, query, { limit = 15, excludeCodes = new Set() } = {}) {
  const raw = String(query || "").trim();
  if (!index || raw.length < 2) return [];
  const codeQuery = parseCodeQuery(raw);
  const words = raw.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  if (!words.length && !codeQuery) return [];
  const exact = [], prefix = [], textMatches = [];
  for (const [code, groupKey] of Object.entries(index.codes || {})) {
    if (excludeCodes.has(code)) continue;
    const name = index.groups?.[groupKey]?.name || "";
    const lowerCode = code.toLowerCase();
    const lowerName = name.toLowerCase();
    if (codeQuery && code === codeQuery) {
      exact.push({ code, name, groupKey });
    } else if (words.length === 1 && lowerCode.startsWith(words[0])) {
      prefix.push({ code, name, groupKey });
    } else if (words.every(w => lowerName.includes(w) || lowerCode.includes(w))) {
      textMatches.push({ code, name, groupKey });
    }
  }
  return [...exact, ...prefix, ...textMatches].slice(0, limit);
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
    indexPromise ??= read("index").then(idx => { loadedIndex = idx; return idx; }, err => { indexPromise = null; throw err; });
    return indexPromise;
  }

  function getIndex() { return loadedIndex; }

  async function lookup(county, planId, year, code) {
    const slug = county.toLowerCase().replaceAll(" ", "-");
    const index = await loadIndex();
    const groupKey = index.codes?.[code];
    if (!groupKey) return { code, found: false, reason: "unknown-code" };
    const group = index.groups[groupKey];

    if (!countyPlans.has(slug)) {
      countyPlans.set(slug, read(`${slug}/plans`).catch(err => { countyPlans.delete(slug); throw err; }));
    }
    const book = await countyPlans.get(slug);
    const planEntry = (book[String(year)]?.plans || []).find(p => p.id === planId);
    const network = planEntry?.network;
    if (!network || !index.networks?.[network]) {
      return { code, group: group.name, found: false, reason: "no-network" };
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
      return { code, group: group.name, network, meta: index.networks[network], found: false, reason: "no-prices" };
    }
    const mids = rows.map(r => r.minPrice);
    const typical = mids[Math.floor(mids.length / 2)];
    return {
      code, group: group.name, network, meta: index.networks[network], found: true,
      rows, typical, low: mids[0], high: mids.at(-1),
    };
  }

  async function lookupCounty(county, code) {
    const slug = county.toLowerCase().replaceAll(" ", "-");
    const index = await loadIndex();
    const groupKey = index.codes?.[code];
    if (!groupKey) return { code, found: false, reason: "unknown-code" };
    const group = index.groups[groupKey];
    const partKey = `${slug}/${group.part}`;
    if (!parts.has(partKey)) {
      parts.set(partKey, read(partKey).catch(err => { parts.delete(partKey); throw err; }));
    }
    const part = await parts.get(partKey);
    const rows = part[code] || [];
    const prices = rows.map(r => r[5][0] / 100).sort((a, b) => a - b);
    if (!prices.length) return { code, group: group.name, found: false, reason: "no-prices" };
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
      code, group: group.name, found: true, count: prices.length,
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

  return { loadIndex, getIndex, lookup, lookupCounty, lookupCash };
}

export const BENEFIT_CHOICES = [
  "pcp", "specialist", "mental", "urgent", "er", "lab", "xray", "imaging",
  "pt", "chiro", "acupuncture", "dme", "surgery", "facility", "inpatient",
];

export function renderCodeEob({ code, state, localLabel, planName, year, design, progress, rowNames, E, explain, claimTable, usd, usd0, cashHtml = null }) {
  if (state.loading) {
    return `<article class="eob"><header><div><h2>Billing code ${esc(code)}</h2><p>${esc(planName)}, ${year}</p></div><span class="stamp">Loading…</span></header><p class="small muted">Looking up published ${esc(localLabel)} prices for code ${esc(code)}…</p></article>`;
  }
  if (state.error) {
    return `<article class="eob"><header><div><h2>Billing code ${esc(code)}</h2><p>${esc(planName)}, ${year}</p></div><span class="stamp">Unavailable</span></header><p class="note">Couldn’t load prices for code ${esc(code)}. Check your connection and <button type="button" class="link" data-r2-code="${esc(code)}">try again</button>.</p></article>`;
  }
  const r = state.result;
  if (!r?.found) {
    const msg = r?.reason === "unknown-code"
      ? `No published Washington rates were found for billing code ${esc(code)}.`
      : r?.reason === "no-network"
        ? `No code-level rate file is published for this plan’s network in ${esc(localLabel)}.`
        : `No ${esc(localLabel)} prices matched billing code ${esc(code)} on this plan’s network.`;
    return `<article class="eob"><header><div><h2>Billing code ${esc(code)}</h2><p>${esc(planName)}, ${year}</p></div><span class="stamp">No local rates</span></header><p class="note">${msg}</p></article>`;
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

  return `<article class="eob">
    <header><div><h2>Billing code ${esc(code)}</h2><p>${esc(r.group)} · ${esc(place)}<br />${esc(planName)}, ${year}</p></div><span class="stamp">Estimate, not a bill</span></header>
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

export function renderCodeClinics({ code, state, localLabel, usd }) {
  if (state.loading || state.error || !state.result?.found) return "";
  const r = state.result;
  const q = (state.query || "").toLowerCase();
  const shown = r.rows.filter(row => !q || `${row.name} ${row.city}`.toLowerCase().includes(q));
  const limit = 12 + (state.more || 0);
  return `<div class="panel">
    <h2>Local prices for billing code ${esc(code)}</h2>
    <p>Negotiated prices run from ${usd(r.low)} to ${usd(r.high)} across ${r.rows.length.toLocaleString("en-US")} local billing group${r.rows.length === 1 ? "" : "s"}.</p>
    <div class="filters"><div><label for="code-clinic-q">Find a provider</label><input id="code-clinic-q" type="search" autocomplete="off" value="${esc(state.query || "")}" placeholder="Name or city" /></div></div>
    <p class="hint">Select a provider to update the estimate above. Select it again to use the typical ${esc(localLabel)} price.</p>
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
