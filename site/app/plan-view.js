// Plan prices and labels are independent from their source currency units.
// All values passed here are dollars. Only the markup slots accept
// trusted component HTML. Text from the plan or issuer must be escaped.
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumFractionDigits: 0,
});
const usd0 = value => Number.isFinite(value) ? dollars.format(value) : "Unavailable";
const escapeText = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

export function rankingOptions({ fit = false, rewards = false, monthly = 'monthly' } = {}) {
  return [
    ['total', 'Estimated cost'], ...(fit ? [['fit', 'Most matches']] : []),
    ['best', rewards ? 'Lowest net annual cost' : 'Lowest annual premium'],
    ['worst', 'Lowest maximum'], [monthly, 'Monthly premium'],
    ['ded', 'Medical deductible'], ['max', 'Out-of-pocket limit'],
  ];
}

// Sorting may emphasize an endpoint, but the center marker always stays
// at the user's actual estimate. The ring must explain the emphasized total.
export function featuredCosts({ sort, range, estimated, premium, care, maximum, rewards }) {
  const reason = {
    total: 'Lowest estimated cost among plans', fit: 'Most matches',
    best: rewards ? 'Lowest net annual cost among plans (least)' : 'Lowest annual premium among plans (least)',
    worst: 'Lowest maximum cost among plans', monthly: 'Lowest monthly premium among plans',
    ded: 'Lowest medical deductible among plans', max: 'Lowest out-of-pocket limit among plans',
  }[sort];
  const endpoint = sort === 'worst' || sort === 'best';
  const annual = endpoint ? range[sort] : estimated;
  const shownCare = sort === 'best' ? 0 : sort === 'worst' ? maximum : care;
  const scenario = sort === 'best' ? (rewards ? 'least (premiums minus rewards)' : 'least (premiums only)') :
    sort === 'worst' ? (rewards ? 'most (after rewards)' : 'most') :
    care == null ? 'premiums only' : rewards ? 'estimated (after rewards)' : 'estimated';
  const reward = Math.max(0, Math.round((premium + (shownCare ?? 0) - annual) * 100) / 100);
  return { annual, scenario, premium, reward, reason, care: shownCare };
}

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

// All endpoints are annual dollars for the same covered people and period.
// The caller supplies the net estimate and the applicable benefit limit.
// Rewards cannot reduce costs below zero. A missing cap is never infinity.
export function planRange({ premium, expected, limit, reward = 0, excluded = 0, premiumsOnly = false }) {
  const net = amount => Math.max(0, Math.round((amount - reward) * 100) / 100);
  const known = Number.isFinite(premium);
  const best = known ? net(premium) : null;
  const middle = known && !premiumsOnly && Number.isFinite(expected) ? expected : null;
  const ceiling = known && Number.isFinite(limit) && Number.isFinite(excluded)
    ? net(premium + limit + excluded) : null;
  const outside = ceiling != null && middle != null && middle > ceiling;
  return {
    best, expected: middle, worst: outside ? null : ceiling, premiumsOnly,
    reason: outside ? 'The estimate includes costs beyond the reported covered-care limit.' : '',
  };
}

export function costScale(ranges) {
  const values = ranges.flatMap(r => [r.best, r.expected, r.worst]).filter(Number.isFinite);
  if (!values.length) return null;
  const min = Math.min(0, ...values);
  const max = Math.max(...values) + 1000;
  return { min, max, span: max - min };
}

export function rangeBar({ best, expected, worst, unbounded = false, premiumsOnly = false, reason = '', careOnly = false }, scale, { showLabels = true } = {}) {
  if (!Number.isFinite(best)) return '<span class="range-missing small">Annual range needs a premium quote.</span>';
  if (!scale || !(scale.span > 0)) return '';
  const pct = v => Math.max(0, Math.min(100, ((v - scale.min) / scale.span) * 100));
  const lo = pct(best);
  const mid = Number.isFinite(expected) ? pct(expected) : null;
  const hi = unbounded ? 100 : Number.isFinite(worst) ? pct(worst) : null;
  const context = careOnly ? '<div class="range-note small">Care costs only · add a premium quote for annual totals</div>' : '';
  const estimate = mid == null ? (premiumsOnly ? 'Care excluded' : 'Care unavailable') : usd0(expected);
  const ceiling = unbounded ? 'Unbounded' : hi == null ? 'Limit unknown' : usd0(worst);
  // Express gaps in units of the live track width. CSS can stack nearby
  // markers on resize without shifting any marker along the price axis.
  const gap = (a, b) => a == null || b == null ? '100cqi' : Math.abs(a - b) + 'cqi';
  const gaps = `--low-gap:${gap(lo, mid ?? hi)};--high-gap:${gap(mid, hi)}`;
  const marker = (name, value, title) => value == null ? '' :
    `<span class="range-dot dot-${name}" style="left:${value}%" title="${title}"></span>`;
  const span = hi == null ? '' : `<div class="range-span${unbounded ? ' unbounded' : ''}" style="left:${lo}%;width:${Math.max(0, hi - lo)}%"></div>`;
  return `<div class="cost-range" role="group" aria-label="${careOnly ? 'Care costs only' : 'Cost range'}: least ${usd0(best)}, estimated ${estimate}, most ${ceiling}">
    ${context}<div class="range-track" style="${gaps}">
      <div class="range-rail">
        ${span}
        ${marker('best', lo, 'Least: ' + usd0(best))}
        ${marker(unbounded ? 'unbounded' : 'expected', mid, 'Estimated: ' + estimate)}
        ${unbounded ? '<span class="range-arrow" title="Most: Unbounded (no out-of-pocket limit)">→ ∞</span>' : marker('worst', hi, 'Most: ' + ceiling)}
      </div>
    </div>
    ${showLabels ? `<div class="range-labels">
      <span class="rl-least"><i class="rl-dot dot-best" aria-hidden="true"></i> Least <b>${usd0(best)}</b></span>
      <span class="rl-est">${mid == null ? '' : `<i class="rl-dot ${unbounded ? 'dot-unbounded' : 'dot-expected'}" aria-hidden="true"></i>`} Estimated <b>${estimate}</b></span>
      <span class="rl-most">${unbounded ? '<span class="unbounded-label">→ ∞</span> Most <span class="unbounded-label">Unbounded</span>' : `${hi == null ? '' : '<i class="rl-dot dot-worst" aria-hidden="true"></i>'} Most <b>${ceiling}</b>`}</span>
    </div>${reason ? `<small>${escapeText(reason)}</small>` : ''}` : ''}
  </div>`;
}

// Show a separate care-only axis when premiums are missing. Its baseline
// describes a year with no paid visits, never an estimated premium.
export function comparisonRange({ premium, care, limit, ...inputs }) {
  if (!Number.isFinite(premium) && !inputs.premiumsOnly &&
      (Number.isFinite(care) || Number.isFinite(limit))) {
    const valid = Number.isFinite(limit) && (!Number.isFinite(care) || limit >= care);
    return { best: 0, expected: Number.isFinite(care) ? care : null, worst: valid ? limit : null, careOnly: true };
  }
  return planRange({ premium, limit, ...inputs });
}

export function comparisonScales(ranges) {
  const annual = costScale(ranges.filter(r => !r.careOnly));
  const care = costScale(ranges.filter(r => r.careOnly));
  return {
    annual,
    legend: rewards => priceLegend(annual, rewards) + (care ? priceLegend(care, false, true) : ''),
    bar: range => rangeBar(range, range.careOnly ? care : annual),
  };
}

// Rebuild the quote rows on one scale after every change. Inputs, source
// citations and warnings stay in their original panels.
export function drawQuoteRanges(container, rows) {
  for (const old of container.querySelectorAll('.quote-range')) old.remove();
  const scales = comparisonScales(rows.map(row => row.range));
  const key = scales.legend(false);
  if (key) {
    const legend = document.createElement('section');
    legend.className = 'quote-range quote-legend';
    legend.setAttribute('aria-label', 'Price scale');
    legend.innerHTML = key;
    container.prepend(legend);
  }
  for (const { output, range, basis } of rows) {
    const panel = document.createElement('div');
    panel.className = 'quote-range';
    panel.innerHTML = scales.bar(range);
    if (basis) {
      const label = document.createElement('small');
      label.textContent = basis;
      panel.prepend(label);
    }
    output.after(panel);
  }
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

export function priceLegend(scale, rewards = false, careOnly = false) {
  if (!scale) return "";
  return `<div class="range-scale-key"><span>Scale: <b>${usd0(scale.min)}</b></span><span class="range-legend"><span><i class="rl-dot dot-best" aria-hidden="true"></i> ${careOnly ? "Least (no paid care)" : rewards ? "Least (premiums − rewards)" : "Least (premiums)"}</span><span><i class="rl-dot dot-expected" aria-hidden="true"></i> ${careOnly ? "Estimated care" : rewards ? "Estimated (after rewards)" : "Estimated (+ care)"}</span><span><i class="rl-dot dot-worst" aria-hidden="true"></i> ${rewards ? "Most (after rewards)" : "Most (out-of-pocket max)"}</span></span><span><b>${usd0(scale.max)}</b></span></div>`;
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

// Both adapters render the same expandable result, including the right-hand
// price columns. Only component markup can enter the slots. Text from a
// release goes through escapeText or textContent.
export function planListing({
  name, meta, labels = '', monthly, care, annual, range, compare = '', action = '', body = '',
  annualOnly = false, sortMonthly = false,
}) {
  const figure = (label, price, active = false) =>
    `<div class="fig${active ? ' total' : ''}"><small>${label}</small>${price}</div>`;
  return `<article class="plan-wrap">
    ${compare}
    ${action}
    <details class="plan"><summary>
      <div><b>${escapeText(name)}</b><br /><span class="small muted">${meta}</span>${labels}</div>
      ${figure('Premium/mo', monthly == null ? 'Quote needed' : usd0(monthly), sortMonthly)}
      ${annualOnly ? figure('Annual', usd0(annual)) : figure('Your care', usd0(care))}
      ${range ? `<div class="plan-range-row">${range}</div>` : ''}
    </summary><div class="body">${body}</div></details></article>`;
}

export function claimHeader(title = 'Estimated cost', context = []) {
  return `<header><div>
    <h2 id="billHeading">${escapeText(title)}</h2>
    <p id="billContext">${context.map(escapeText).join('<br>')}</p>
  </div><span class="stamp">Estimate, not a bill</span></header>`;
}

// Both ledgers subtract the insurer payment. Keep zero unsigned.
export function planShare(payment, format) {
  return ['Estimated plan share', (payment > 0 ? '-' : '') + format(payment)];
}

// Values have already been calculated by the benefit engine. Keep wrapping,
// signs and order identical for a single service and multi-claim estimates.
export function claimLines({ title, lines }) {
  return `<table class="lines">${title ? `<caption>${escapeText(title)}</caption>` : ''}<tbody>
    ${lines.filter(Boolean).map(([name, value, kind = '']) =>
      `<tr class="billLine ${kind}"><th scope="row">${escapeText(name)}</th><td><strong>${escapeText(value)}</strong></td></tr>`
    ).join('')}
  </tbody></table>`;
}

export function amountOwed(value) {
  return `<p class="owe billLine"><span>You could owe</span><strong>${escapeText(value)}</strong></p>`;
}

export function priorityOptions(options, { note, open = false } = {}) {
  if (!options.length) return '';
  return `<details class="priorities" id="priorities"${open ? ' open' : ''}>
    <summary>Compare priorities</summary>
    <div class="priorities-grid">${options.map(({ key, label, value, name }) =>
      `<button type="button" data-priority="${escapeText(key)}"><span>${escapeText(label)} · ${escapeText(value)}</span>${escapeText(name)}</button>`
    ).join('')}</div>
    ${note ? `<p class="hint">${escapeText(note)}</p>` : ''}
    <p class="hint">Uses the current filters. Select a priority to reorder the list.</p>
  </details>`;
}
