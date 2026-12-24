import { appendNames, providerLabel } from "../../us/workplace/providers.js?v=9ac71c2867";
/**
 * Workplace / employer health plan search and WA negotiated rate lookup via RateCommons.
 * Pure helpers + lightweight live fetch with in-memory caching. Tested in tests/ratecommons.test.mjs.
 */
export const RATECOMMONS_API = "https://www.ratecommons.org/api/tool";
export const RATECOMMONS_HOME = "https://www.ratecommons.org";

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const PAYER_NAMES = {
  aetna: "Aetna",
  anthem: "Anthem",
  bcbs: "Blue Cross Blue Shield",
  cigna: "Cigna",
  uhc: "UnitedHealthcare",
};

export function payerName(id) {
  const key = String(id || "").toLowerCase();
  return PAYER_NAMES[key] || (id ? String(id) : "Employer plan");
}

const rateCache = new Map();

export function clearRateCache() {
  rateCache.clear();
}

/** Search employer plans and insurer networks from RateCommons `find_plans`. */
export async function findWorkplacePlans(query, { payer = "all", fetchImpl = fetch } = {}) {
  const q = String(query || "").trim();
  if (q.length < 2) return { ok: true, plans: [], error: "" };
  try {
    const res = await fetchImpl(`${RATECOMMONS_API}/find_plans`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ query: q, payer }),
    });
    if (!res.ok) return { ok: false, plans: [], error: `RateCommons returned HTTP ${res.status}.` };
    const data = await res.json();
    if (!data?.ok || !Array.isArray(data.rows)) {
      return { ok: false, plans: [], error: data?.error || "Unexpected response from RateCommons." };
    }
    const seen = new Set();
    const plans = [];
    for (const row of data.rows) {
      const product = row.product || row.label || "Network";
      const label = row.label || product;
      const key = `${row.payer}:${label}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const matching = Array.isArray(row.matching_plans) ? row.matching_plans : [];
      plans.push({
        id: key,
        payer: row.payer || "",
        payerName: payerName(row.payer),
        product,
        label,
        nPlans: Number(row.n_plans) || 0,
        matchingPlans: matching.slice(0, 3),
        networkQuery: product && !/\(other\)$/i.test(product) ? product : q,
        query: q,
      });
    }
    return { ok: true, plans: plans.slice(0, 15), error: "" };
  } catch (err) {
    return { ok: false, plans: [], error: err?.message || "Couldn't reach RateCommons right now." };
  }
}

/** Fetch WA negotiated rate distribution for a CPT/HCPCS code under a RateCommons payer/network. */
export async function fetchWorkplaceRate(code, { payer, network = "", state = "WA", fetchImpl = fetch } = {}) {
  const cleanCode = String(code || "").trim().toUpperCase();
  if (!cleanCode || !payer) return { ok: false, rate: null, error: "" };
  const cacheKey = `${state}:${payer}:${network}:${cleanCode}`;
  if (rateCache.has(cacheKey)) return rateCache.get(cacheKey);

  const query = async (netParam) => {
    const res = await fetchImpl(`${RATECOMMONS_API}/market_distribution`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ code: cleanCode, state, payer, network: netParam, place: "office" }),
    });
    if (!res.ok) throw new Error(`RateCommons returned HTTP ${res.status}`);
    const data = await res.json();
    const row = Array.isArray(data?.rows) ? data.rows.find((r) => Number.isFinite(Number(r?.median))) : null;
    return row || null;
  };

  try {
    let fallback = false;
    let row = await query(network);
    if (!row && network) {
      row = await query("");
      fallback = Boolean(row);
    }
    if (!row) {
      const empty = { ok: true, rate: null, error: "" };
      rateCache.set(cacheKey, empty);
      return empty;
    }
    const result = {
      ok: true,
      rate: {
        code: cleanCode,
        payer: row.payer || payer,
        median: Number(row.median),
        p25: Number.isFinite(Number(row.p25)) ? Number(row.p25) : null,
        p75: Number.isFinite(Number(row.p75)) ? Number(row.p75) : null,
        min: Number.isFinite(Number(row.min)) ? Number(row.min) : null,
        max: Number.isFinite(Number(row.max)) ? Number(row.max) : null,
        providerGroups: Number(row.provider_groups) || 0,
        medicare: Number.isFinite(Number(row.medicare)) ? Number(row.medicare) : null,
        fallback,
      },
      error: "",
    };
    rateCache.set(cacheKey, result);
    return result;
  } catch (err) {
    return { ok: false, rate: null, error: err?.message || "Couldn't load RateCommons prices." };
  }
}

/** Build an engine-compatible cost-sharing design from optional user-entered workplace plan benefits. */
export function workplaceDesign(benefits = {}) {
  const hasDed = benefits.deductible !== "" && benefits.deductible != null && Number.isFinite(Number(benefits.deductible));
  const hasCoins = benefits.coinsurance !== "" && benefits.coinsurance != null && Number.isFinite(Number(benefits.coinsurance));
  const hasOop = benefits.oopMax !== "" && benefits.oopMax != null && Number.isFinite(Number(benefits.oopMax));
  const hasCopay = benefits.copay !== "" && benefits.copay != null && Number.isFinite(Number(benefits.copay));
  if ((!hasCopay || Number(benefits.copay) < 0) && (!hasDed || !hasCoins)) return null;

  const deductible = hasDed ? Math.max(0, Number(benefits.deductible)) : 0;
  const coins = hasCoins ? Math.min(100, Math.max(0, Number(benefits.coinsurance))) / 100 : null;
  const oop_max = hasOop ? Math.max(deductible, Number(benefits.oopMax)) : Infinity;
  const rule = hasCopay && Number(benefits.copay) >= 0
    ? { copay: Number(benefits.copay), ded: false }
    : { coins, ded: deductible > 0 };
  return {
    deductible,
    oop_max,
    rules: { service: rule },
  };
}

/** Estimate out-of-pocket share for a negotiated rate using optional workplace plan benefits. */
export function estimateWorkplaceCost(price, benefits, progress, E) {
  const design = workplaceDesign(benefits);
  if (!design || !Number.isFinite(price) || price <= 0) return null;
  const year = E.newYear(design, {
    paid: Math.max(0, Number(progress?.paid) || 0),
    met: progress?.met === "" || progress?.met == null ? null : Math.max(0, Number(progress.met) || 0),
  });
  const claim = E.claim(design, year, "service", price);
  return { design, claim, year };
}

/** Render an EOB-style card for a workplace plan backed by RateCommons data. */
export function renderWorkplaceEob({ plan, item, code, rateState, benefits, progress, E, usd, usd0, cashHtml = "" }) {
  const title = item ? item.name : (code ? `Billing code ${code}` : "Selected service");
  const planTitle = plan ? `${plan.payerName} · ${plan.product || plan.label}` : "Workplace plan";
  const matched = plan?.matchingPlans?.length ? `<p class="small muted">Matched employer plan: ${esc(plan.matchingPlans[0])}</p>` : "";

  if (!plan) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>Workplace insurance</p></div><span class="stamp">Select a plan</span></header>
      <p>Choose your workplace network in Insurance. Prices for your services will appear here automatically.</p>
    </article>`;
  }
  if (!code) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">Workplace plan</span></header>
      ${matched}
      <p>Choose a medical service or search a billing code to see Washington negotiated prices for ${esc(plan.payerName)}.</p>
      ${cashHtml}
    </article>`;
  }
  if (rateState?.loading) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">Loading…</span></header>
      <p class="small muted">Loading Washington network prices for ${esc(code)}…</p>
    </article>`;
  }
  if (rateState?.error) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">Rate lookup unavailable</span></header>
      <p class="note">${esc(rateState.error)} <button type="button" class="link" data-rc-retry>Try again</button></p>
      ${cashHtml}
    </article>`;
  }
  const rate = rateState?.rate;
  if (!rate) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">No office estimate</span></header>
      ${matched}
      <p>No standard Washington office rate was published for code <code>${esc(code)}</code> under ${esc(plan.payerName)}. Confirm the negotiated rate with your insurer or provider.</p>
      ${cashHtml}
    </article>`;
  }

  const basis = rate.basis==="fee schedule" ? "fee schedule" : "negotiated rate";
  const est = estimateWorkplaceCost(rate.median, benefits, progress, E);
  const spread = rate.p25 != null && rate.p75 != null ? `${usd0(rate.p25)}–${usd0(rate.p75)}` : null;
  const summaryBlock = est
    ? `<p class="owe"><span>You could owe (est.)</span><strong>${usd(est.claim.owe)}</strong></p>
       <table class="lines"><caption>Estimated breakdown on median WA ${basis} (${usd(rate.median)})</caption><tbody>
         <tr><th scope="row">Typical ${basis} (code ${esc(code)})</th><td>${usd(rate.median)}</td></tr>
         ${est.claim.deductible ? `<tr><th scope="row">Toward your deductible</th><td>${usd(est.claim.deductible)}</td></tr>` : ""}
         ${est.claim.copay ? `<tr><th scope="row">Copay</th><td>${usd(est.claim.copay)}</td></tr>` : ""}
         ${est.claim.coinsurance ? `<tr><th scope="row">Coinsurance</th><td>${usd(est.claim.coinsurance)}</td></tr>` : ""}
         <tr><th scope="row">Plan pays</th><td>${usd(est.claim.planPays)}</td></tr>
         <tr class="total"><th scope="row">Your estimated share</th><td>${usd(est.claim.owe)}</td></tr>
       </tbody></table>`
    : `<p class="owe"><span>Typical WA ${basis}</span><strong>${usd(rate.median)}</strong></p>
       <p class="small">Enter your plan's deductible, coinsurance, or copay under Workplace plan benefits to estimate your out-of-pocket share of this amount.</p>`;

  return `<article class="eob">
    <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)} · Code ${esc(code)}</p></div><span class="stamp">WA network estimate</span></header>
    ${matched}
    ${summaryBlock}
    <p class="small">${spread ? `Middle 50% of WA provider groups: <b>${spread}</b>` : ""}${rate.providerGroups ? `${spread ? " · " : ""}${rate.providerGroups.toLocaleString("en-US")} provider groups` : ""}${rate.medicare ? ` · Medicare reference ${usd(rate.medicare)}` : ""}.</p>
    ${rate.fallback ? `<p class="small muted">Showing statewide ${esc(plan.payerName)} rates because this specific sub-network didn't return separate rows for code ${esc(code)}.</p>` : ""}
    ${cashHtml}
    <p class="small muted">Workplace amounts from <a href="${RATECOMMONS_HOME}" target="_blank" rel="noopener noreferrer">RateCommons</a> (insurer Transparency in Coverage files). Confirm your exact benefits in your employer's Summary of Benefits and Coverage (SBC).</p>
  </article>`;
}

/** Render the secondary location/guidance panel for a workplace plan. */
export function renderWorkplaceWhere({ plan, code }) {
  if (!plan) return "";
  return `<div class="panel">
    <h2>Finding in-network care</h2>
    <p>Your workplace plan uses <b>${esc(plan.payerName)}</b> (${esc(plan.product || plan.label)}). Check the plan’s directory before booking. Network labels can cover several contracts.</p>
    <div id="wp-offices"></div>
    <p class="small muted">Source · <a href="${RATECOMMONS_HOME}" target="_blank" rel="noopener noreferrer">RateCommons</a>${code ? ` · Billing code ${esc(code)}` : ""}</p>
  </div>`;
}

// Show the selected network's actual locations and billing terms, including
// facility charges that cannot be priced as an ordinary office visit.
export function drawWorkplaceOffices(root, {providers,records,terms}, usd) {
  const formats = new Map(terms.map(([id,...terms])=>[id,terms]));
  root.innerHTML = `<h3>Provider prices in Washington</h3>
    <p class="small">Amounts before benefits. A rate can cover only one part of your visit. Confirm the location, billing terms and network with the provider.</p>
    <label>Provider, city or ZIP<input type="search" autocomplete="off" placeholder="Filter provider prices"></label>
    <p role="status" class="small"></p><div></div><button type="button" class="btn secondary">Show more prices</button>`;
  const input = root.querySelector("input"), list = root.querySelector("div");
  const status = root.querySelector("[role=status]"), more = root.querySelector("button");
  let limit = 10;
  function draw() {
    const query = input.value.trim().toLowerCase();
    const cards = [], groups = [];
    let matches = 0;
    for (const [pid,,format,cents] of records) {
      const provider = providers[pid];
      if (query && !provider.join(" ").toLowerCase().includes(query)) continue;
      if (++matches>limit) continue;
      const [name,city,zip] = provider;
      const [basis,role,setting,mods,pos] = formats.get(format);
      const detail = [basis,role,setting,mods && "Modifier "+mods,pos && "Place of service "+pos].filter(Boolean);
      const display = providerLabel(name,query);
      groups.push(display);
      cards.push(`<article><strong>${esc(display.title)}</strong><p>${esc(city)} · ${esc(zip)}</p>
        <b>${usd(cents/100)}</b><p class="small">${esc(detail.join(" · "))}</p></article>`);
    }
    list.innerHTML = cards.join("");
    groups.forEach((group,i)=>appendNames(list.children[i],group));
    status.textContent = matches ? `Showing ${cards.length} of ${matches.toLocaleString("en-US")} prices` : "No matching providers";
    more.hidden = matches<=limit;
  }
  input.oninput = ()=>{limit=10;draw();};
  more.onclick = ()=>{limit+=20;draw();};
  draw();
}
