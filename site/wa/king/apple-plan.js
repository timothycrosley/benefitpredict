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
