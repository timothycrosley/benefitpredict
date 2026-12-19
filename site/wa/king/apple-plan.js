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
  const value = estimatePerks(plan.id, { ages: [30], pregnant: false });
  const extras = (data.extras[plan.id] || []).filter(e => e.cat !== "rewards");
  return `<div class="apple-plan small">
    <p><b>No premiums, copays or deductibles</b> for covered services. ${cite(data, data.costs.sources)}</p>
    <p>Est. perks &amp; rewards: <b>up to ~${value.total.toLocaleString("en-US", {style:"currency", currency:"USD", maximumFractionDigits:0})}/yr</b> (1 adult; includes activities and plan extras such as ${esc(value.lines.slice(1, 3).map(l => l.label).join(", ") || "healthy rewards")}).</p>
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
export function appleEstimate(data, county, id, it, { pdl = null, pdlState = pdl ? "ready" : "loading", fullPrice = null } = {}) {
  const plan = applePlan(data, county, id);
  if (!plan) return "";
  const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
  const rows = [];
  let owe = 0, amountText = null;
  if (it.group === "rx") {
    if (pdlState === "error") {
      amountText = "Unknown";
      rows.push(`<p class="note">HCA’s drug list couldn’t load, so coverage and cost are unknown. <button type="button" class="link" data-retry-pdl>Try again</button></p>`);
    } else if (pdlState !== "ready" || !pdl) {
      amountText = "…";
      rows.push(`<p class="small muted">Checking HCA’s drug list…</p>`);
    } else {
      const hit = pdl.curated?.[it.id];
      if (!hit) {
        amountText = "Check with plan";
        rows.push(`<p class="note">This drug isn’t matched in HCA’s drug list. Ask the pharmacy or plan whether it’s covered.</p>`);
      } else {
        const [cls, label, text] = DRUG[hit[0]] || DRUG.d;
        if (hit[0] === "n") {
          owe = fullPrice ?? 0;
          if (!fullPrice) amountText = "Full price";
        }
        rows.push(`<p><span class="pa ${cls}">${esc(label)}</span> ${esc(hit[1])}. ${hit[0] === "n"
          ? `Apple Health doesn’t cover it${fullPrice ? `, so you could pay about ${usd(fullPrice)}` : ""}. Ask your prescriber about a covered alternative.`
          : esc(text)} <a class="cite small" href="${esc(pdl.source)}" target="_blank" rel="noreferrer">HCA drug list · ${esc(pdl.effective)}</a></p>`);
      }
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
    <p class="owe"><span>You could owe</span><strong>${amountText ?? usd(owe)}</strong></p>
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

// Estimated annual dollar value of published rewards and plan-specific extras.
// Published dollar amounts use the plan/HCA figure; non-dollar perks (such as Costco Gold Star membership
// or free eyeglasses) use conservative retail estimates, labeled "(est.)" in the itemized breakdown.
const PERK_VALUES = {
  cc: [
    { label: "Healthy activity rewards", amount: 200, per: "member" },
    { label: "Harvest Bucks (fruits & vegetables)", amount: 100, per: "family" },
    { label: "Eyeglasses or contacts (age 21+)", amount: 100, per: "adult21" },
    { label: "Boys & Girls Club membership (ages 6–18)", amount: 50, per: "kid6_18", est: true },
    { label: "Annual sports physical (ages 6–18)", amount: 40, per: "kid6_18", est: true },
    { label: "Car seat, stroller, or pack 'n play", amount: 120, per: "pregnant", est: true },
  ],
  chpw: [
    { label: "Healthy activity gift cards", amount: 200, per: "member" },
    { label: "Free eyeglasses (age 21+)", amount: 75, per: "adult21", est: true },
    { label: "Boys & Girls Club membership (ages 6–18)", amount: 50, per: "kid6_18", est: true },
    { label: "Annual sports physical (ages 6–18)", amount: 40, per: "kid6_18", est: true },
    { label: "Baby item gift cards", amount: 150, per: "pregnant" },
  ],
  molina: [
    { label: "Molina healthy rewards", amount: 200, per: "member" },
    { label: "Free Zenni eyeglasses (age 21+)", amount: 50, per: "adult21", est: true },
    { label: "Boys & Girls Club membership (ages 6–18)", amount: 50, per: "kid6_18", est: true },
    { label: "Annual sports physical (ages 6–18)", amount: 40, per: "kid6_18", est: true },
  ],
  uhc: [
    { label: "UCard healthy activity rewards", amount: 200, per: "member" },
    { label: "Eyeglasses ($100 every 2 years, age 21+)", amount: 50, per: "adult21" },
    { label: "Boys & Girls Club membership (ages 6–18)", amount: 50, per: "kid6_18", est: true },
    { label: "Baby items UCard reward", amount: 100, per: "pregnant" },
  ],
  wellpoint: [
    { label: "Healthy activity rewards", amount: 200, per: "member" },
    { label: "Costco Gold Star membership", amount: 65, per: "family", est: true },
    { label: "ORCA LIFT, gas, or ferry card", amount: 50, per: "family" },
    { label: "Eyeglasses (ages 21–64)", amount: 100, per: "adult21_64" },
    { label: "Licensed childcare gift card (ages 5–10)", amount: 200, per: "kid5_10" },
    { label: "Swim lessons (ages 18 & under)", amount: 120, per: "kid0_18" },
    { label: "Boys & Girls Club, 4-H, or YMCA (ages 5–17)", amount: 50, per: "kid5_17", est: true },
    { label: "Annual sports physical (ages 7–18)", amount: 40, per: "kid7_18", est: true },
    { label: "Baby item gift card", amount: 100, per: "pregnant" },
    { label: "Free diapers (3, 6, 9 & 12 mo visits)", amount: 160, per: "pregnant", est: true },
    { label: "2 items from Baby on the Way catalog", amount: 80, per: "pregnant", est: true },
  ],
};

function perkCount(per, ages, pregnant) {
  switch (per) {
    case "family": return ages.length ? 1 : 0;
    case "member": return ages.length;
    case "adult21": return ages.filter(a => a >= 21).length;
    case "adult21_64": return ages.filter(a => a >= 21 && a <= 64).length;
    case "kid0_18": return ages.filter(a => a <= 18).length;
    case "kid5_10": return ages.filter(a => a >= 5 && a <= 10).length;
    case "kid5_17": return ages.filter(a => a >= 5 && a <= 17).length;
    case "kid6_18": return ages.filter(a => a >= 6 && a <= 18).length;
    case "kid7_18": return ages.filter(a => a >= 7 && a <= 18).length;
    case "pregnant": return pregnant ? 1 : 0;
    default: return 0;
  }
}

export function estimatePerks(planId, { ages = [], pregnant = false, careCounts = {} } = {}) {
  const lines = [];
  for (const perk of PERK_VALUES[planId] || []) {
    const count = perkCount(perk.per, ages, pregnant);
    if (!count) continue;
    lines.push({ label: perk.label, total: perk.amount * count, count, est: Boolean(perk.est) });
  }
  const acu = Number(careCounts.acupuncture) || 0;
  const chiro = Number(careCounts.chiro) || 0;
  if (planId === "chpw" && acu + chiro > 0) {
    const visits = Math.min(20, acu + chiro);
    lines.push({ label: `Acupuncture / chiropractic (${visits} of 20 covered visits)`, total: visits * 75, count: visits, est: true });
  } else if (planId === "wellpoint" && acu > 0) {
    const visits = Math.min(7, acu);
    lines.push({ label: `Acupuncture (${visits} of 7 covered visits)`, total: visits * 75, count: visits, est: true });
  }
  return { total: lines.reduce((sum, l) => sum + l.total, 0), lines };
}

/** Apple Health plan list shown in Compare plans when everyone qualifies or the Apple Health group is selected. */
export function appleCompareView(data, county, { groups, help, careItems = [], careCounts = {}, pdl = null, pregnant = false, showMarketplaceLink = false, keptDoctors = [], keptPharmacies = [], keptPlaces = null, providerOneMeta = null }) {
  const plans = applePlans(data, county);
  if (!plans.length) return "";
  const usd0 = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  const kidsCount = groups.apple.filter(a => a < 19).length;
  const monthly = kidsMonthlyPremium(data, help.fpl, kidsCount);
  const yearly = monthly * 12;
  const paServices = [...new Set(careItems.map(paService).filter(Boolean))];
  const guides = [...new Map(careItems.map(it => [it.id, itemGuide(data, it.id)]).filter(([, g]) => g).map(([, g]) => [g.title, g])).values()];
  const rxItems = careItems.filter(it => it.group === "rx");
  const rxNotCovered = rxItems.filter(it => pdl?.curated?.[it.id]?.[0] === "n");
  const rxPa = rxItems.filter(it => pdl?.curated?.[it.id]?.[0] === "p");
  const rxPlanDecides = rxItems.filter(it => pdl?.curated?.[it.id]?.[0] === "d");
  const places = Array.isArray(keptPlaces) ? keptPlaces : [
    ...keptDoctors.map(name => ({ kind: "doctor", name, accepted: null })),
    ...keptPharmacies.map(name => ({ kind: "pharmacy", name, accepted: null })),
  ];
  const hasKept = places.length > 0;
  const p1Matched = places.filter(p => p.accepted === true);
  const p1Practice = places.filter(p => p.accepted === "practice");
  const p1Missing = places.filter(p => p.accepted === false);

  const ranked = plans.map(plan => ({
    plan,
    perks: estimatePerks(plan.id, { ages: groups.apple, pregnant, careCounts }),
    extras: (data.extras[plan.id] || []).filter(e => e.cat !== "rewards"),
  })).sort((a, b) => b.perks.total - a.perks.total || b.extras.length - a.extras.length || a.plan.name.localeCompare(b.plan.name));

  const topPerks = ranked[0]?.perks.total || 0;
  const cards = ranked.map(({ plan, perks, extras }) => {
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
      if (!hit) return `<li><span class="pa pa-unknown">Check HCA drug list</span> <b>${esc(it.name)}</b></li>`;
      const [cls, label] = DRUG[hit[0]] || DRUG.d;
      return `<li><span class="pa ${cls}">${esc(label)}</span> <b>${esc(it.name)}</b> (${esc(hit[1])})</li>`;
    });
    const p1Badge = !hasKept ? "" : providerOneMeta
      ? (p1Missing.length === 0 && p1Practice.length === 0
        ? `<span class="tag">✓ ${p1Matched.length}/${places.length} enrolled in Apple Health (ProviderOne)</span>`
        : p1Missing.length === 0 && p1Practice.length > 0
          ? `<span class="tag">${p1Matched.length} NPI + ${p1Practice.length} practice match${p1Practice.length === 1 ? "" : "es"} (ProviderOne)</span>`
          : `<span class="tag warn">${p1Matched.length}/${places.length} confirmed in Apple Health (ProviderOne)</span>`)
      : `<span class="tag">Verify ${places.length} saved place${places.length === 1 ? "" : "s"} in Medicaid directory</span>`;
    const rxBadges = [
      rxNotCovered.length ? `<span class="tag unlisted">${rxNotCovered.length === 1 ? `${esc(rxNotCovered[0].name.split(" ")[0])} not on HCA drug list` : `${rxNotCovered.length} drugs not on HCA list`}</span>` : "",
      rxPa.length ? `<span class="tag warn">Drug prior auth · ${rxPa.length}</span>` : "",
      rxPlanDecides.length ? `<span class="tag warn">Plan decides drug · ${rxPlanDecides.length}</span>` : "",
      p1Badge,
    ].filter(Boolean).join(" ");
    const perkLines = perks.lines.map(l =>
      `<li><b>${l.est ? "~" : ""}${usd0(l.total)}</b> — ${esc(l.label)}${l.count > 1 ? ` (×${l.count})` : ""}${l.est ? ' <span class="muted">(est. retail value)</span>' : ""}</li>`);
    const keptSection = hasKept ? `<h4>Your doctors, clinics &amp; pharmacies</h4>
      <p class="small">${providerOneMeta
        ? `WA HCA ProviderOne (${esc(providerOneMeta.checked)}) checks overall Apple Health enrollment. Confirm plan-specific contracting in ${directory(plan)} or call ${phone(plan)}:`
        : `Apple Health plans use separate Medicaid networks that aren't in our commercial marketplace directories. Confirm each one directly in ${directory(plan)} or by calling ${phone(plan)}:`}</p>
      <ul class="ticks">${places.map(p => p.accepted === true
        ? `<li class="yes">${esc(p.name)} · Enrolled in WA Apple Health (ProviderOne) · confirm with ${esc(plan.name)}</li>`
        : p.accepted === "practice"
          ? `<li class="maybe">${esc(p.name)} · Practice name matches WA HCA ProviderOne (clinician NPI not directly matched) · confirm with ${esc(plan.name)}</li>`
          : p.accepted === false
            ? `<li class="maybe">${esc(p.name)} · Not found in ProviderOne snapshot · verify with ${esc(plan.name)}</li>`
            : `<li class="maybe">${esc(p.name)} · Verify in ${esc(plan.name)} Medicaid directory</li>`).join("")}</ul>` : "";

    return `<details class="plan apple-row">
      <summary>
        <div><b>${esc(plan.name)}</b><small>${esc(plan.legal)}</small>${rxBadges ? `<div style="margin-top:4px">${rxBadges}</div>` : ""}</div>
        <div class="num"><b>${usd0(yearly)}</b><small>${monthly ? `${usd0(monthly)}/mo kids premium` : "$0/mo · no copays"}</small></div>
        <div class="num"><b>~${usd0(perks.total)}</b><small>est. perks &amp; rewards/yr</small></div>
        <div class="num"><b>${extras.length}</b><small>extra benefits</small></div>
      </summary>
      <div class="plan-body">
        <p style="margin:0 0 12px"><button type="button" class="btn" data-use-apple="${esc(plan.id)}">Select this plan</button> <span class="small" style="margin-left:8px">${phone(plan)} · ${directory(plan)}</span></p>
        ${keptSection}
        ${rxLines.length ? `<h4>Your prescriptions (shared WA HCA drug list)</h4><ul class="apple-list">${rxLines.join("")}</ul>` : ""}
        <h4>Estimated perks &amp; rewards for this group (up to ~${usd0(perks.total)}/yr)</h4>
        <ul class="apple-list">${perkLines.join("")}</ul>
        <p class="small muted">Includes published reward caps plus estimated retail values for plan-specific extras (such as Costco membership or eyeglasses). Requires completing eligible activities or using the benefit.</p>
        ${paLines.length ? `<h4>Prior authorization for your care</h4><ul class="apple-list">${paLines.join("")}</ul>` : ""}
        ${guideLines.length ? `<h4>Equipment &amp; program guides</h4><ul class="apple-list">${guideLines.join("")}</ul>` : ""}
        <h4>All extra benefits</h4>
        <ul class="apple-list">${extras.map(e => `<li><b>${esc(e.name)}</b> ${esc(e.detail)} ${cite(data, e.sources)}</li>`).join("")}</ul>
      </div>
    </details>`;
  }).join("");

  const keptNotice = !hasKept ? "" : providerOneMeta
    ? `<p class="${p1Missing.length ? "note" : "later small"}"><strong>Apple Health (ProviderOne) enrollment check:</strong> ${p1Matched.length} of ${places.length} saved place${places.length === 1 ? "" : "s"} found in WA HCA ProviderOne (${esc(providerOneMeta.checked)})${p1Missing.length ? ` — not found: <b>${esc(p1Missing.map(p => p.name).join(", "))}</b>` : ""}. ProviderOne shows state Apple Health enrollment; expand any plan below to confirm plan-specific contracting.</p>`
    : `<p class="note"><strong>Your saved doctors, clinics &amp; pharmacies (${places.length}):</strong> Commercial marketplace directories don't cover Apple Health (Medicaid) networks, so we don't filter plans out here. Expand any plan below for direct Medicaid directory links to verify ${esc(places.map(p => p.name).slice(0, 3).join(", "))}${places.length > 3 ? " and others" : ""}.</p>`;
  const rxNotice = rxNotCovered.length
    ? `<p class="note unlisted"><strong>HCA drug list alert:</strong> ${esc(rxNotCovered.map(it => it.name).join(", "))} ${rxNotCovered.length === 1 ? "is" : "are"} marked <b>Not covered</b> on Washington's shared Apple Health Preferred Drug List (applies across all Apple Health plans). Ask your prescriber about a covered alternative or exception.</p>`
    : "";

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
        <div>Sorted by estimated perks &amp; rewards for this group (up to ~${usd0(topPerks)}/yr, including published rewards and estimated values for extras like Costco membership, produce vouchers and eyeglasses).</div>
      </div>
      <p style="margin:12px 0 0"><a class="btn estimate-plan" href="../apple-health/?county=${esc(county.toLowerCase().replaceAll(" ", "-"))}">Compare benefits &amp; prior authorization side by side →</a></p>
    </div>
    ${rxNotice}${keptNotice}
    ${cards}
    <div class="panel" style="margin-top:16px">
      <p>Apply for Apple Health on <a href="https://www.wahealthplanfinder.org/" target="_blank" rel="noreferrer">Washington Healthplanfinder</a>. Eligibility is confirmed when you apply.</p>
      ${showMarketplaceLink ? `<p class="small" style="margin:8px 0 0"><button type="button" class="link" data-choose-group="market">Show full-price marketplace plans instead →</button></p>` : ""}
    </div>`;
}
