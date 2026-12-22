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
      <p>Search for your employer or insurer network above to load Washington negotiated rates from <a href="${RATECOMMONS_HOME}" target="_blank" rel="noopener noreferrer">RateCommons</a>.</p>
    </article>`;
  }
  if (!code) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">Workplace plan</span></header>
      ${matched}
      <p>RateCommons negotiated rates are looked up by medical billing code (CPT/HCPCS). Choose a medical service or search a billing code to see Washington negotiated prices for ${esc(plan.payerName)}.</p>
      ${cashHtml}
    </article>`;
  }
  if (rateState?.loading) {
    return `<article class="eob">
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">Loading…</span></header>
      <p class="small muted">Looking up Washington negotiated rates for code ${esc(code)} via RateCommons…</p>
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
      <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)}</p></div><span class="stamp">No WA rate found</span></header>
      ${matched}
      <p>RateCommons didn't return a Washington office rate for code <code>${esc(code)}</code> under ${esc(plan.payerName)}. Confirm the negotiated rate with your insurer or provider.</p>
      ${cashHtml}
    </article>`;
  }

  const est = estimateWorkplaceCost(rate.median, benefits, progress, E);
  const spread = rate.p25 != null && rate.p75 != null ? `${usd0(rate.p25)}–${usd0(rate.p75)}` : null;
  const summaryBlock = est
    ? `<p class="owe"><span>You could owe (est.)</span><strong>${usd(est.claim.owe)}</strong></p>
       <table class="lines"><caption>Estimated breakdown on median WA negotiated rate (${usd(rate.median)})</caption><tbody>
         <tr><th scope="row">Typical negotiated rate (code ${esc(code)})</th><td>${usd(rate.median)}</td></tr>
         ${est.claim.deductible ? `<tr><th scope="row">Toward your deductible</th><td>${usd(est.claim.deductible)}</td></tr>` : ""}
         ${est.claim.copay ? `<tr><th scope="row">Copay</th><td>${usd(est.claim.copay)}</td></tr>` : ""}
         ${est.claim.coinsurance ? `<tr><th scope="row">Coinsurance</th><td>${usd(est.claim.coinsurance)}</td></tr>` : ""}
         <tr><th scope="row">Plan pays</th><td>${usd(est.claim.planPays)}</td></tr>
         <tr class="total"><th scope="row">Your estimated share</th><td>${usd(est.claim.owe)}</td></tr>
       </tbody></table>`
    : `<p class="owe"><span>Typical WA negotiated rate</span><strong>${usd(rate.median)}</strong></p>
       <p class="small">Enter your plan's deductible, coinsurance, or copay under Workplace plan benefits to estimate your out-of-pocket share of this negotiated rate.</p>`;

  return `<article class="eob">
    <header><div><h2>${esc(title)}</h2><p>${esc(planTitle)} · Code ${esc(code)}</p></div><span class="stamp">RateCommons WA estimate</span></header>
    ${matched}
    ${summaryBlock}
    <p class="small">${spread ? `Middle 50% of WA provider groups: <b>${spread}</b>` : ""}${rate.providerGroups ? `${spread ? " · " : ""}${rate.providerGroups.toLocaleString("en-US")} provider groups` : ""}${rate.medicare ? ` · Medicare reference ${usd(rate.medicare)}` : ""}.</p>
    ${rate.fallback ? `<p class="small muted">Showing statewide ${esc(plan.payerName)} rates because this specific sub-network didn't return separate rows for code ${esc(code)}.</p>` : ""}
    ${cashHtml}
    <p class="small muted">Negotiated rates from <a href="${RATECOMMONS_HOME}" target="_blank" rel="noopener noreferrer">RateCommons</a> (insurer Transparency in Coverage files). Confirm your exact benefits in your employer's Summary of Benefits and Coverage (SBC).</p>
  </article>`;
}

/** Render the secondary location/guidance panel for a workplace plan. */
export function renderWorkplaceWhere({ plan, code }) {
  if (!plan) return "";
  return `<div class="panel">
    <h2>Finding in-network care</h2>
    <p>Your workplace plan uses <b>${esc(plan.payerName)}</b> (${esc(plan.product || plan.label)}). Local clinic listings on BenefitPredict currently cover Washington individual marketplace networks, so check your employer plan's provider directory before booking.</p>
    <p class="small muted">Rate data source: <a href="${RATECOMMONS_HOME}" target="_blank" rel="noopener noreferrer">RateCommons</a>${code ? ` · CPT/HCPCS ${esc(code)}` : ""}.</p>
  </div>`;
}
