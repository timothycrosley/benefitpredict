// On-demand billing code lookup from the published WA R2 release (wa-2026.12.16.2).
// Pure helpers and renderers are exported so unit tests can run them in Node.
export const RELEASE = {
  version: "wa-2026.12.16.2",
  base: "https://data.benefitpredict.org/releases/wa-2026.12.16.2/WA/",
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

/** Lazily fetch and cache WA release files from R2 (with local /releases/ fallback in dev). */
export function createCodeReader({ fetchImpl = fetch, local = false } = {}) {
  let indexPromise = null;
  const countyPlans = new Map();
  const parts = new Map();

  async function read(name) {
    const urls = local
      ? [`/releases/${RELEASE.version}/WA/${name}.json.gz`, `${RELEASE.base}${name}.json.gz`]
      : [`${RELEASE.base}${name}.json.gz`];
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

  async function lookup(county, planId, year, code) {
    const slug = county.toLowerCase().replaceAll(" ", "-");
    indexPromise ??= read("index").catch(err => { indexPromise = null; throw err; });
    const index = await indexPromise;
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
    indexPromise ??= read("index").catch(err => { indexPromise = null; throw err; });
    const index = await indexPromise;
    const groupKey = index.codes?.[code];
    if (!groupKey) return { code, found: false, reason: "unknown-code" };
    const group = index.groups[groupKey];
    const partKey = `${slug}/${group.part}`;
    if (!parts.has(partKey)) {
      parts.set(partKey, read(partKey).catch(err => { parts.delete(partKey); throw err; }));
    }
    const part = await parts.get(partKey);
    const prices = (part[code] || []).map(r => r[5][0] / 100).sort((a, b) => a - b);
    if (!prices.length) return { code, group: group.name, found: false, reason: "no-prices" };
    return {
      code, group: group.name, found: true, count: prices.length,
      typical: prices[Math.floor(prices.length / 2)], low: prices[0], high: prices.at(-1),
    };
  }

  return { lookup, lookupCounty };
}

export const BENEFIT_CHOICES = [
  "pcp", "specialist", "mental", "urgent", "er", "lab", "xray", "imaging",
  "pt", "chiro", "acupuncture", "dme", "surgery", "facility", "inpatient",
];

export function renderCodeEob({ code, state, localLabel, planName, year, design, progress, rowNames, E, explain, claimTable, usd, usd0 }) {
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
        <small>${esc(place)}</small>
        <small>${esc(row.basis)}${row.mode ? " · " + esc(row.mode) : ""}${row.prices.length > 1 ? ` · up to ${usd(row.maxPrice)}` : ""}</small>
      </button></li>`;
    }).join("")}</ul>
    ${shown.length > limit ? `<button type="button" class="link" data-code-more>Show more (${(shown.length - limit).toLocaleString("en-US")} left)</button>` : ""}
    ${shown.length ? "" : `<p class="small muted">No providers match “${esc(state.query)}”.</p>`}
  </div>`;
}
