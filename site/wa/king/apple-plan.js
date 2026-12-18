// Apple Health (Medicaid) as a plan choice in Estimate care costs. Pure render functions so tests can run them in Node.
// Data: ../apple-health/data/plans.json (reviewed plans, costs, rewards, prior authorization, item guides)
// and ../apple-health/data/pdl.json (HCA's Preferred Drug List summary, loaded only for prescriptions).
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const PREFIX = "ah:";

export const appleValue = (id) => PREFIX + id;
export const appleId = (value) => String(value).startsWith(PREFIX) ? String(value).slice(PREFIX.length) : "";

export function applePlans(data, county) {
  const region = data?.regions.find(r => r.id === data.counties[county]);
  return region ? data.plans.filter(p => region.plans.includes(p.id)) : [];
}

export const applePlan = (data, county, id) => applePlans(data, county).find(p => p.id === id) || null;

/** One extra group in the plan dropdown. Marketplace options are unchanged. */
export function appleOptions(data, county) {
  const plans = applePlans(data, county);
  if (!plans.length) return "";
  return `<optgroup label="Apple Health (Medicaid)" data-apple>${plans.map(p =>
    `<option value="${appleValue(p.id)}">Apple Health · ${esc(p.name)}</option>`).join("")}</optgroup>`;
}

function asOf(src) {
  const [y, m, d] = src.date.split("-").map(Number);
  const when = d ? `${MONTHS[m-1]} ${d}, ${y}` : `${MONTHS[m-1]} ${y}`;
  return {published:"Published ", effective:"Effective ", retrieved:"Checked "}[src.kind] + when;
}

export function cite(data, ids) {
  return ids.map(id => {
    const src = data.sources[id];
    if (!src || !/^https:\/\//.test(src.url)) return "";
    return `<a class="cite small" href="${esc(src.url)}" target="_blank" rel="noreferrer" title="${esc(src.title)}">${esc(src.short)} · ${esc(asOf(src))}</a>`;
  }).filter(Boolean).join(" ");
}

const link = (url, label) => /^(https:|tel:)/.test(url) ? `<a href="${esc(url)}"${url.startsWith("https:") ? ' target="_blank" rel="noreferrer"' : ""}>${esc(label)}</a>` : "";
const phone = (plan) => link("tel:+1" + plan.phone.replace(/\D/g, "").replace(/^1/, ""), plan.phone);
const directory = (plan) => link(plan.directory, `${plan.name} provider search ↗`);
const compareLink = (county) => `<a href="../apple-health/?county=${esc(county.toLowerCase().replaceAll(" ", "-"))}">Compare Apple Health plans →</a>`;

/** Plan summary shown under the dropdown: costs, rewards, contacts and where the full comparison lives. */
export function applePanel(data, county, id) {
  const plan = applePlan(data, county, id);
  if (!plan) return "";
  const reward = data.rewards[plan.id];
  const extras = (data.extras[plan.id] || []).filter(e => e.cat !== "rewards");
  return `<div class="apple-plan small">
    <p><b>No premiums, copays or deductibles</b> for covered services. ${cite(data, data.costs.sources)}</p>
    ${reward ? `<p>Rewards: up to ${reward.yearly.toLocaleString("en-US", {style:"currency", currency:"USD", maximumFractionDigits:0})} a year for activities such as screenings${reward.pregnancy ? `, plus a $${reward.pregnancy} pregnancy gift card` : ""}. Paid as gift cards or store credit, not cash off a bill. ${cite(data, reward.sources)}</p>` : ""}
    <p>${phone(plan)} · ${directory(plan)}</p>
    ${extras.length ? `<details><summary>Extra benefits (${extras.length})</summary><ul>${extras.map(e => `<li><b>${esc(e.name)}</b> ${esc(e.detail)} ${cite(data, e.sources)}</li>`).join("")}</ul></details>` : ""}
    <details><summary>Children's premiums</summary><p>${esc(data.costs.kids.detail)} ${cite(data, data.costs.kids.sources)}</p></details>
    <p>${compareLink(county)}</p>
  </div>`;
}

/** Which reviewed prior authorization row matches an estimator service, if any. */
export function paService(it) {
  if (it.group === "rx" || ["cgm", "breast_pump"].includes(it.id)) return null;
  if (it.benefit === "er") return "emergency";
  if (it.benefit === "urgent") return "urgent";
  if (it.group === "doctor") return "office";
  if (it.group === "mental") return "counseling";
  if (/^(mri|ct)_/.test(it.id)) return "imaging";
  if (["pt", "pt_new"].includes(it.id)) return "therapy";
  if (it.id.startsWith("sleep_")) return "sleep";
  if (it.group === "dme") return "dme";
  if (["birth", "csection"].includes(it.id)) return "inpatient";
  return null;
}

export function itemGuide(data, id) {
  return Object.entries(data.itemHelp).find(([key, help]) => (help.items || [key]).includes(id))?.[1] || null;
}

const DRUG = {
  c: ["pa-not-required", "Covered", "HCA’s drug list covers it with no prior authorization."],
  p: ["pa-required", "Prior authorization", "Your prescriber must get approval first. This estimate assumes approval."],
  n: ["pa-required", "Not covered", ""],
  v: ["pa-some", "Varies by strength or form", "Some versions need approval or aren’t covered. Check the exact product."],
  d: ["pa-unknown", "Plan decides", "HCA leaves this to the plan. Ask the plan."],
};

/** What someone on this Apple Health plan could owe for one service or drug, and what to check first. */
export function appleEstimate(data, county, id, it, { pdl = null, fullPrice = null } = {}) {
  const plan = applePlan(data, county, id);
  if (!plan) return "";
  const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
  const rows = [];
  let owe = 0, unknown = false;
  if (it.group === "rx") {
    const hit = pdl?.curated?.[it.id];
    if (!hit) {
      unknown = !pdl;
      rows.push(pdl ? `<p class="note">This drug isn’t matched in HCA’s drug list. Ask the pharmacy or plan whether it’s covered.</p>`
        : `<p class="small muted">Checking HCA’s drug list…</p>`);
    } else {
      const [cls, label, text] = DRUG[hit[0]] || DRUG.d;
      if (hit[0] === "n") owe = fullPrice ?? 0;
      rows.push(`<p><span class="pa ${cls}">${esc(label)}</span> ${esc(hit[1])}. ${hit[0] === "n"
        ? `Apple Health doesn’t cover it${fullPrice ? `, so you could pay about ${usd(fullPrice)}` : ""}. Ask your prescriber about a covered alternative.`
        : esc(text)} <a class="cite small" href="${esc(pdl.source)}" target="_blank" rel="noreferrer">HCA drug list · ${esc(pdl.effective)}</a></p>`);
    }
  }
  const service = paService(it);
  const cell = service && data.priorAuth[service]?.[plan.id];
  if (cell) {
    const name = data.services.find(s => s.id === service)?.name || "";
    rows.push(`<p><span class="pa pa-${esc(cell.status)}">${esc(data.statuses[cell.status])}</span> <b>${esc(name)}:</b> ${esc(cell.detail)} ${cite(data, [cell.source])}</p>`);
  }
  const guide = itemGuide(data, it.id);
  if (guide) {
    const own = guide.plans[plan.id];
    rows.push(`<details open><summary>${esc(guide.title)}</summary><p>${esc(guide.all.detail)} ${cite(data, guide.all.sources)}</p>
      ${own ? `<p>${esc(own.detail)} ${(own.links || []).map(l => link(l.url, l.label)).filter(Boolean).join(" · ")} ${cite(data, own.sources)}</p>` : ""}</details>`);
  }
  return `<article class="eob">
    <header><div><h2>${esc(it.name)}</h2><p>Apple Health · ${esc(plan.name)}</p></div><span class="stamp">Estimate, not a bill</span></header>
    <p class="owe"><span>You could owe</span><strong>${unknown ? "…" : usd(owe)}</strong></p>
    <p>${esc(data.costs.detail)} ${cite(data, data.costs.sources)}</p>
    ${rows.join("")}
    ${!service && it.group !== "rx" && !guide ? `<p class="small">Check with ${esc(plan.name)} that this service is covered and whether it needs approval.</p>` : ""}
    <p class="small">Use a provider in ${esc(plan.name)}’s network: ${directory(plan)} · ${phone(plan)}</p>
    <p class="small muted" style="margin:12px 0 0">Coverage depends on eligibility and medical need. Rules reviewed ${esc(asOf({date: data.reviewed, kind: "retrieved"}).replace("Checked ", ""))}. ${compareLink(county)}</p>
  </article>`;
}

/** Marketplace clinic prices don't apply to Apple Health, so point to the plan's own directory instead. */
export function appleWhere(data, county, id) {
  const plan = applePlan(data, county, id);
  if (!plan) return "";
  return `<div class="panel"><h2>Where to go</h2><p>Prices on this site are commercial rates and don’t apply to Apple Health. Find a provider who takes ${esc(plan.name)}: ${directory(plan)}, or call ${phone(plan)}.</p></div>`;
}

/** Split a household into the group likely eligible for Apple Health and the group for the Marketplace. */
export function coverageGroups(help, everyone) {
  if (!help || help.fpl === null || help.medicareCheck) return { apple: [], market: everyone, allApple: false };
  if (help.nobodyLeft || (help.medicaid && !help.noFederal && !help.seniorCheck)) {
    return { apple: [...everyone], market: [], allApple: true };
  }
  const remaining = [...help.ages];
  const apple = [];
  for (const age of everyone) {
    const i = remaining.indexOf(age);
    if (i >= 0) remaining.splice(i, 1);
    else apple.push(age);
  }
  return { apple, market: [...help.ages], allApple: false };
}

export function formatAges(ages) {
  if (!ages.length) return "";
  return (ages.length === 1 ? "Age " : "Ages ") + ages.join(", ");
}

export function kidsMonthlyPremium(data, fpl, kidsCount) {
  if (!kidsCount || fpl == null || fpl <= data.costs.kids.freeLimit) return 0;
  const tier = data.costs.kids.tiers.find(t => fpl <= t.limit);
  return tier ? Math.min(tier.familyMax, kidsCount * tier.perChild) : 0;
}

/** Switcher placed above the lowest-cost plan when a household has both Marketplace and Apple Health groups. */
export function groupSwitcher(groups, active) {
  if (!groups.apple.length || !groups.market.length) return "";
  return `<div class="group-switch" role="group" aria-label="Coverage group">
    <button type="button" data-choose-group="market" aria-pressed="${active === "market"}">
      <strong>Marketplace</strong>
      <span>${esc(formatAges(groups.market))}</span>
    </button>
    <button type="button" data-choose-group="apple" aria-pressed="${active === "apple"}">
      <strong>Apple Health (Medicaid)</strong>
      <span>${esc(formatAges(groups.apple))}</span>
    </button>
  </div>`;
}

/** Apple Health plan list shown in Compare plans when everyone qualifies or the Apple Health group is selected. */
export function appleCompareView(data, county, { groups, help, careItems = [], pdl = null, pregnant = false, showMarketplaceLink = false }) {
  const plans = applePlans(data, county);
  if (!plans.length) return "";
  const usd0 = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  const kidsCount = groups.apple.filter(a => a < 19).length;
  const monthly = kidsMonthlyPremium(data, help.fpl, kidsCount);
  const yearly = monthly * 12;
  const paServices = [...new Set(careItems.map(paService).filter(Boolean))];
  const guides = [...new Map(careItems.map(it => [it.id, itemGuide(data, it.id)]).filter(([, g]) => g).map(([, g]) => [g.title, g])).values()];
  const rxItems = careItems.filter(it => it.group === "rx");

  const cards = plans.map(plan => {
    const reward = data.rewards[plan.id];
    const extraReward = pregnant && reward?.pregnancy ? ` + $${reward.pregnancy} pregnancy gift card` : "";
    const extras = (data.extras[plan.id] || []).filter(e => e.cat !== "rewards");
    const paLines = paServices.map(sid => {
      const cell = data.priorAuth[sid]?.[plan.id];
      const name = data.services.find(s => s.id === sid)?.name;
      return cell && name ? `<li><span class="pa pa-${esc(cell.status)}">${esc(data.statuses[cell.status])}</span> <b>${esc(name)}:</b> ${esc(cell.detail)} ${cite(data, [cell.source])}</li>` : "";
    }).filter(Boolean);
    const guideLines = guides.map(g => {
      const own = g.plans[plan.id];
      return `<li><b>${esc(g.title)}:</b> ${esc(own ? own.detail : g.all.detail)} ${own?.links ? own.links.map(l => link(l.url, l.label)).filter(Boolean).join(" · ") : ""} ${cite(data, own ? own.sources : g.all.sources)}</li>`;
    });
    const rxLines = rxItems.map(it => {
      const hit = pdl?.curated?.[it.id];
      if (!hit) return "";
      const [cls, label] = DRUG[hit[0]] || DRUG.d;
      return `<li><span class="pa ${cls}">${esc(label)}</span> <b>${esc(it.name)}</b> (${esc(hit[1])})</li>`;
    }).filter(Boolean);

    return `<details class="plan apple-row">
      <summary>
        <div><b>${esc(plan.name)}</b><small>${esc(plan.legal)}</small></div>
        <div class="num"><b>${usd0(yearly)}</b><small>${monthly ? `${usd0(monthly)}/mo kids premium` : "$0/mo · no copays"}</small></div>
        <div class="num"><b>${reward ? `Up to ${usd0(reward.yearly)}` : "—"}</b><small>rewards/yr${esc(extraReward)}</small></div>
        <div class="num"><b>${extras.length}</b><small>extra benefits</small></div>
      </summary>
      <div class="plan-body">
        <p class="small">${phone(plan)} · ${directory(plan)} · <button type="button" class="link" data-use-apple="${esc(plan.id)}">Estimate care costs with this plan →</button></p>
        ${paLines.length ? `<h4>Prior authorization for your care</h4><ul class="apple-list">${paLines.join("")}</ul>` : ""}
        ${rxLines.length ? `<h4>Your prescriptions (HCA drug list)</h4><ul class="apple-list">${rxLines.join("")}</ul>` : ""}
        ${guideLines.length ? `<h4>Equipment &amp; program guides</h4><ul class="apple-list">${guideLines.join("")}</ul>` : ""}
        <h4>Extra benefits</h4>
        <ul class="apple-list">${extras.map(e => `<li><b>${esc(e.name)}</b> ${esc(e.detail)} ${cite(data, e.sources)}</li>`).join("")}</ul>
      </div>
    </details>`;
  }).join("");

  return `<div class="panel best">
      <div class="overview">
        <div>
          <div class="eyebrow">Apple Health (Medicaid) · ${esc(formatAges(groups.apple))}</div>
          <h2>${plans.length} Apple Health plans in ${esc(county)} County</h2>
          <p class="big">${usd0(yearly)} <span>/ year${monthly ? ` (${usd0(monthly)}/mo for children)` : " · no premiums, copays or deductibles"}</span></p>
        </div>
      </div>
      <div class="overview-foot">
        <div>${esc(data.costs.detail)} ${cite(data, data.costs.sources)}</div>
        ${monthly ? `<div>${esc(data.costs.kids.detail)} ${cite(data, data.costs.kids.sources)}</div>` : ""}
        <div>${esc(data.rewardNote)}</div>
      </div>
      <p style="margin:12px 0 0"><a class="btn estimate-plan" href="../apple-health/?county=${esc(county.toLowerCase().replaceAll(" ", "-"))}">Compare benefits &amp; prior authorization side by side →</a></p>
    </div>
    ${cards}
    <div class="panel" style="margin-top:16px">
      <p>Apply for Apple Health on <a href="https://www.wahealthplanfinder.org/" target="_blank" rel="noreferrer">Washington Healthplanfinder</a>. Eligibility is confirmed when you apply.</p>
      ${showMarketplaceLink ? `<p class="small" style="margin:8px 0 0"><button type="button" class="link" data-choose-group="market">Show full-price marketplace plans instead →</button></p>` : ""}
    </div>`;
}
