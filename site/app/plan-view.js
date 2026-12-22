// Plan prices and labels are independent from their source currency units.
// All values passed here are dollars. Only the three markup slots accept
// trusted component HTML. Text from the plan or issuer must be escaped.
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumFractionDigits: 0,
});
const usd0 = value => Number.isFinite(value) ? dollars.format(value) : "Unavailable";
const escapeText = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

export function featuredPlan({
  name, reason, compare = "", ranking = "", meta = "",
  annual, months = 12, scenario = "estimated", premium, care, reward,
}) {
  const gross = premium + (care ?? 0);
  return `<div class="best-top-bar">
          ${compare}
          <div class="eyebrow">${escapeText(reason)}</div>
          ${ranking}
        </div>
        <div class="best-main">
          <div class="best-title-col">
            <h2>${escapeText(name)}</h2>
            <p class="best-meta">${meta}</p>
          </div>
          <div class="best-price-col">
            <div class="best-price-text">
              <p class="big"><strong class="annual-price">${usd0(annual)}</strong> <span>/ ${months === 12 ? "yr" : months + " mo"} · ${escapeText(scenario)}</span></p>
              <div class="best-split">
                <span class="split-prem">Premiums <b>${usd0(premium)}</b></span>
                <span class="split-care">${care == null ? "Care excluded" : `Care <b>${usd0(care)}</b>`}</span>
                ${reward > 0 ? `<span>Rewards <b>−${usd0(reward)}</b></span>` : ""}
              </div>
            </div>
            <div class="ring best-ring" aria-hidden="true" style="--portion:${gross ? premium / gross * 100 : 0}%"></div>
          </div>
        </div>`;
}

export function rangeBar({ best, expected, worst, unbounded = false }, scale, { showLabels = true } = {}) {
  if (!scale || !Number.isFinite(best) || !Number.isFinite(expected) ||
      (!unbounded && !Number.isFinite(worst)) || !(scale.span > 0)) return "";
  const pct = (v) => Math.max(0, Math.min(100, ((v - scale.min) / scale.span) * 100));
  const lo = pct(best);
  const mid = pct(expected);
  const hi = unbounded ? 100 : pct(worst);
  const width = Math.max(0.5, hi - lo);
  return `<div class="cost-range" aria-label="Cost range: least ${usd0(best)}, estimated ${usd0(expected)}, most ${unbounded ? "unbounded" : usd0(worst)}">
    <div class="range-track">
      <div class="range-rail">
        <div class="range-span${unbounded ? " unbounded" : ""}" style="left:${lo}%;width:${width}%"></div>
        <span class="range-dot dot-best" style="left:${lo}%" title="Least (premiums only): ${usd0(best)}"></span>
        <span class="range-dot ${unbounded ? "dot-unbounded" : "dot-expected"}" style="left:${mid}%" title="Estimated (premiums + your care): ${usd0(expected)}"></span>
        ${unbounded ? '<span class="range-arrow" title="Most: Unbounded (no out-of-pocket limit)">→ ∞</span>' : `<span class="range-dot dot-worst" style="left:${hi}%" title="Most (out-of-pocket max): ${usd0(worst)}"></span>`}
      </div>
    </div>
    ${showLabels ? `<div class="range-labels">
      <span class="rl-least"><i class="rl-dot dot-best" aria-hidden="true"></i> Least <b>${usd0(best)}</b></span>
      <span class="rl-est"><i class="rl-dot ${unbounded ? "dot-unbounded" : "dot-expected"}" aria-hidden="true"></i> Estimated <b>${usd0(expected)}</b></span>
      <span class="rl-most">${unbounded ? '<span class="unbounded-label">→ ∞</span> Most <span class="unbounded-label">Unbounded</span>' : `<i class="rl-dot dot-worst" aria-hidden="true"></i> Most <b>${usd0(worst)}</b>`}</span>
    </div>` : ""}
  </div>`;
}

// Slots accept markup built by the caller. The sort and count arguments
// describe the same controls whether the backing release is mutable or static.
export function planControls({ count, sort, options, actions, filters, activeFilterCount = 0, filtersOpen = false }) {
  return `<section class="plan-controls${filtersOpen ? ' is-open' : ''}" aria-label="Filter and compare plans">
    <div class="plan-controls-bar">
      <div class="plan-controls-left">
        <h2 id="count" aria-live="polite">${count} ${count === 1 ? 'plan' : 'plans'}</h2>
        <select id="sort" class="inline-sort" aria-label="Sort plans">${options.map(([value, label]) =>
          `<option value="${escapeText(value)}" ${sort === value ? "selected" : ""}>${escapeText(label)}</option>`).join('')}</select>
        <button type="button" class="filter-toggle-btn${activeFilterCount ? ' has-active' : ''}" id="toggle-filters" aria-expanded="${filtersOpen}" aria-controls="filters-drawer">Filters <span class="filter-badge"${activeFilterCount ? '' : ' hidden'}>${activeFilterCount}</span><span aria-hidden="true">${filtersOpen ? '▴' : '▾'}</span></button>
      </div>
      <div class="rank-actions">${actions}</div>
    </div>
    <div class="filters-drawer" id="filters-drawer"${filtersOpen ? '' : ' hidden'}>${filters}</div>
  </section>`;
}

export function priceLegend(scale, rewards = false) {
  return `<div class="range-scale-key"><span>Scale: <b>${usd0(scale.min)}</b></span><span class="range-legend"><span><i class="rl-dot dot-best" aria-hidden="true"></i> ${rewards ? "Least (premiums − rewards)" : "Least (premiums)"}</span><span><i class="rl-dot dot-expected" aria-hidden="true"></i> ${rewards ? "Estimated (after rewards)" : "Estimated (+ care)"}</span><span><i class="rl-dot dot-worst" aria-hidden="true"></i> ${rewards ? "Most (after rewards)" : "Most (out-of-pocket max)"}</span></span><span><b>${usd0(scale.max)}</b></span></div>`;
}

// Preserve the live selector and its event handlers across updates. Only
// service-specific balances, titles and available actions come from the caller.
export function estimatePlan(host, { select, title, balances, confirm = false, selected = false }) {
  host.innerHTML = `
    ${select ? '<div class="have-plan-picker"></div>' : `<strong>${escapeText(title)}</strong>`}
    <div class="have-plan-foot">
      <button type="button" class="link" data-track-care>Track care</button>
      <span class="small muted"></span>
      ${confirm ? '<button type="button" class="link" data-confirm-plan>Use this plan</button>' : ''}
      <button type="button" class="link" data-open-plan>${selected ? 'Plan overview &amp; spending →' : 'Shop for plans →'}</button>
    </div>`;
  if (select) {
    select.className = 'have-plan-select';
    select.setAttribute('aria-label', 'Switch plan for estimate');
    host.querySelector('.have-plan-picker').append(select);
  }
  host.querySelector('.have-plan-foot span').append(balances);
}
