import * as E from "./engine.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
const usd0 = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

const STORE = "benefitpredict.v2";
const STARTERS = {
  "Mostly healthy": { physical: 1, pcp: 2, panel: 1, rx_sertraline: 12 },
  "Weekly therapy": { therapy: 45, pcp: 2, physical: 1, rx_escitalopram: 12 },
  "Knee injury": { specialist_new: 1, mri_knee: 1, pt_new: 1, pt: 12, injection: 1 },
  "Having a baby": { birth: 1, us_early: 1, us_20wk: 1, panel: 2, breast_pump: 1 },
  "Diabetes": { pcp: 4, a1c: 4, cgm: 12, rx_lantus: 12, rx_metformin: 12, rx_jardiance: 12 },
  "Sleep apnea": { specialist: 2, cpap_kit: 4, pcp: 1, physical: 1 },
};

/** Open enrollment runs November 1 to January 15, when most visitors are picking a plan. */
function enrolling(now = new Date()) {
  const month = now.getMonth() + 1;
  return month >= 11 || (month === 1 && now.getDate() <= 15);
}

let state = {
  mode: enrolling() ? "choose" : "have", plan: "87718WA2170015", csr: "", spent: 0, zip: "", item: "mri_knee", clinic: null, tier: {},
  ages: "40", income: "", size: 1, care: { ...STARTERS["Mostly healthy"] }, keep: null, sort: "total", metal: "", level: "mid",
};
// Things that reset on reload and never go in a shared link.
const ui = { group: { have: "", choose: "" }, query: { have: "", choose: "" }, clinicQuery: "", miles: "", moreClinics: 0, morePlans: false, keepQuery: "" };
let book, care, items, clinics, zips, meta, carrierIndex;
const priceCache = new Map();

const carrier = (id) => meta.carriers[carrierIndex[id]];
const planById = (id) => book.plans.find((p) => p.id === id);
const planLabel = (p) => `${carrier(p.carrier).name} ${p.name}`;

function save() {
  try { localStorage.setItem(STORE, JSON.stringify(state)); } catch { /* private browsing: just don't remember */ }
}

/** Only accept known keys with sane values, since links can be edited by hand. */
function restore(raw) {
  const next = { ...state };
  for (const key of Object.keys(state)) if (raw && key in raw && (raw[key] === null || typeof raw[key] === typeof state[key] || state[key] === null)) next[key] = raw[key];
  if (!planById(next.plan)) next.plan = state.plan;
  if (!items.has(next.item)) next.item = state.item;
  if (!["have", "choose"].includes(next.mode)) next.mode = "have";
  if (!["", "73", "87", "94"].includes(next.csr)) next.csr = "";
  if (!["low", "mid", "high"].includes(next.level)) next.level = "mid";
  if (!["total", "worst", "monthly"].includes(next.sort)) next.sort = "total";
  next.spent = Math.max(0, Number(next.spent) || 0);
  next.size = Math.min(12, Math.max(1, Number(next.size) || 1));
  next.care = Object.fromEntries(Object.entries(next.care || {}).filter(([id, n]) => items.has(id) && n > 0).map(([id, n]) => [id, Math.min(365, Math.round(n))]));
  next.tier = Object.fromEntries(Object.entries(next.tier || {}).filter(([id, t]) => items.has(id) && [1, 2, 3, 4].includes(t)));
  if (!Number.isInteger(next.clinic) || !clinics[next.clinic]) next.clinic = null;
  if (!Number.isInteger(next.keep) || !clinics[next.keep]) next.keep = null;
  state = next;
}

/** The service or drug, with any drug tier the person corrected. */
function item(id) {
  const it = items.get(id);
  const tier = state.tier[id];
  return tier ? { ...it, tier, benefit: `rx${tier}` } : it;
}

async function load(name) {
  const res = await fetch(`./data/${name}.json`);
  if (!res.ok) throw new Error(`${name}: ${res.status}`);
  return res.json();
}

async function clinicPrices(id) {
  if (!priceCache.has(id)) priceCache.set(id, load(`prices/${id}`).catch((err) => { priceCache.delete(id); throw err; }));
  return priceCache.get(id);
}

// ------------------------------------------------------------------------------ care picker

function drawPicker(where) {
  const root = $(`${where}-picker`);
  root.innerHTML = `
    <label for="${where}-q">${where === "have" ? "What care do you need?" : "Add care, medicine, or equipment"}</label>
    <input id="${where}-q" type="search" autocomplete="off" placeholder="Try knee MRI, therapy, CPAP, or Ozempic" />
    <div class="chips" role="group" aria-label="Type of care">
      ${Object.entries(care.groups).map(([id, name]) => `<button type="button" class="chip" data-group="${id}" aria-pressed="false">${esc(name)}</button>`).join("")}
    </div>
    <ul class="options"></ul>`;
  root.querySelector("input").addEventListener("input", (e) => { ui.query[where] = e.target.value; drawOptions(where); });
  root.addEventListener("click", (e) => {
    const group = e.target.closest("[data-group]")?.dataset.group;
    if (group) { ui.group[where] = ui.group[where] === group ? "" : group; drawOptions(where); }
    const id = e.target.closest("[data-item]")?.dataset.item;
    if (!id) return;
    if (where === "have") {
      state.item = id; state.clinic = null; ui.clinicQuery = ""; ui.moreClinics = 0;
      drawOptions(where); drawHave();
      if (matchMedia("(max-width: 900px)").matches) $("eob").scrollIntoView({ behavior: "smooth" });
    } else {
      state.care[id] = (state.care[id] || 0) + 1;
      drawOptions(where); drawChoose();
    }
  });
  drawOptions(where);
}

function search(query, group) {
  const words = query.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  return [...items.values()]
    .filter((it) => (words.length ? true : !group || it.group === group))
    .map((it) => {
      const name = it.name.toLowerCase();
      const rest = `${it.words || ""} ${(it.codes || []).join(" ")} ${care.groups[it.group]}`.toLowerCase();
      let score = 0;
      for (const w of words) {
        const at = new RegExp(`(^|[^a-z0-9])${w}`);
        const points = at.test(name) ? 3 : at.test(rest) ? 1 : 0;
        if (!points) return null;
        score += points;
      }
      return { it, score };
    })
    .filter(Boolean)
    .sort((a, b) => b.score - a.score)
    .map(({ it }) => it);
}

function drawOptions(where) {
  const root = $(`${where}-picker`);
  const query = ui.query[where].trim();
  const group = ui.group[where];
  for (const b of root.querySelectorAll("[data-group]")) b.setAttribute("aria-pressed", String(!query && b.dataset.group === group));
  const list = root.querySelector(".options");
  const found = query || group ? search(query, group) : [];
  const picked = (id) => (where === "have" ? state.item === id : Boolean(state.care[id]));
  list.innerHTML = found.length
    ? found.map((it) => `<li><button type="button" data-item="${it.id}" aria-pressed="${picked(it.id)}">${esc(it.name)}</button></li>`).join("")
    : query ? `<li class="muted small">Nothing matches “${esc(query)}” yet. Try a simpler word, or browse a category above.</li>` : "";
}

// ------------------------------------------------------------------------------ I have a plan

const ROW_NAMES = {
  pcp: "primary care visit", specialist: "specialist visit", mental: "mental health visit", virtual: "virtual visit", urgent: "urgent care visit",
  er: "emergency room visit", lab: "lab test", xray: "imaging and diagnostic test", imaging: "advanced imaging", pt: "physical therapy", chiro: "chiropractic",
  acupuncture: "acupuncture", allergy: "allergy care", dme: "medical equipment", surgery: "outpatient procedure", facility: "surgery facility",
  maternity: "maternity care", inpatient: "hospital stay", rx1: "generic drug", rx2: "preferred brand drug", rx3: "non-preferred drug", rx4: "specialty drug",
};

function describeRule(rule) {
  const share = "copay" in rule ? (rule.copay ? `${usd0(rule.copay)} copay` : "no charge") : rule.coins ? `${Math.round(rule.coins * 100)}% of the price` : "no charge";
  return rule.ded ? `${share} after the deductible` : share;
}

function explain(c, design) {
  const rule = design.rules[c.row];
  const what = ROW_NAMES[c.row];
  const ded = usd0(c.row.startsWith("rx") && design.rx_deductible ? design.rx_deductible : design.deductible);
  switch (c.why) {
    case "preventive": return "Preventive care is free in network. If the visit turns into treating a problem, that part can be billed.";
    case "first": return `This uses one of your plan's first low-cost visits. After those, the usual ${what} share is ${describeRule(rule)}.`;
    case "insulin": return "Insulin is capped at $35 for a 30-day supply, with no deductible.";
    case "limit": return "You've reached your out-of-pocket limit for the year, so your plan covers the rest.";
    case "copay": if (c.row === "inpatient") return `The hospital copay is ${usd0(rule.copay)} a day. You don't need to meet the deductible first.`;
      return c.copay === c.allowed && c.allowed ? `The price is below your ${usd0(rule.copay)} copay, so you pay the price.` : `Your plan charges a flat ${what} copay. You don't need to meet the deductible first.`;
    case "coinsurance": return `You pay ${Math.round(rule.coins * 100)}% of the price. You don't need to meet the deductible first.`;
    case "deductible": return `You haven't met your ${ded} deductible, so you pay the full negotiated price.`;
    case "split": return `Part of this finishes your ${ded} deductible. The rest is shared: ${describeRule({ ...rule, ded: false })}.`;
    default: return `Your deductible is met, so you pay ${describeRule({ ...rule, ded: false })}.`;
  }
}

function claimTable(c, design, title) {
  const row = (cls, name, amount) => `<tr class="${cls}"><th scope="row">${name}</th><td>${amount}</td></tr>`;
  const rule = design.rules[c.row];
  return `<table class="lines">${title ? `<caption>${esc(title)}</caption>` : ""}<tbody>
    ${row("", "Negotiated price", usd(c.allowed))}
    ${row("", "Your plan pays", c.planPays ? `−${usd(c.planPays)}` : usd(0))}
    ${c.deductible ? row("sub", "Goes to your deductible", usd(c.deductible)) : ""}
    ${c.copay ? row("sub", "Copay", usd(c.copay)) : ""}
    ${c.coinsurance ? row("sub", `Coinsurance (${Math.round(rule.coins * 100)}%)`, usd(c.coinsurance)) : ""}
    ${title ? row("total", "You owe", usd(c.owe)) : ""}
  </tbody></table>`;
}

function myPlan() {
  const plan = planById(state.plan);
  const design = E.designFor(plan, book.designs, state.csr || null);
  return { plan, design };
}

/** The claims for the chosen care at a given price, from where the person stands today. */
function predict(it, price, plan, design) {
  const year = E.newYear(design, { deductible: state.spent });
  const free = it.benefit === "virtual" && plan.free_virtual;
  const claims = E.visit(design, year, free ? { ...it, preventive: true } : it, price, it.facility ? care.facility[it.facility].typical : 0);
  return { claims, year, free, owe: E.sum(claims, "owe") };
}

let drawToken = 0;

async function drawHave() {
  save();
  const token = ++drawToken;
  const { plan, design } = myPlan();
  const it = item(state.item);
  $("csr-field").hidden = plan.csr !== "standard";
  $("spent").max = design.deductible;

  let table = null;
  let failed = false;
  if (it.clinics) {
    try { table = await clinicPrices(it.id); } catch { failed = true; }
    if (token !== drawToken) return; // something newer is already drawing
  }
  const column = carrierIndex[plan.carrier] + 1;
  const mine = (table || []).filter((r) => r[column]);
  const chosen = mine.find((r) => r[0] === state.clinic);
  if (!chosen) state.clinic = null;
  drawEob(it, plan, design, chosen);
  if (it.group === "rx") drawPharmacy(it, plan, design);
  else drawClinics(it, plan, design, mine, column, failed);
}

function drawEob(it, plan, design, chosen) {
  const price = chosen ? chosen[carrierIndex[plan.carrier] + 1] : E.priceFor(it, plan.carrier);
  const { claims, year, free } = predict(it, price, plan, design);
  const owe = E.sum(claims, "owe");
  const estimate = typeof it.price === "object" ? it.price[plan.carrier] : null;
  const titles = claims.length > 1 ? ["Doctor's bill", care.facility[it.facility].label] : [""];
  const place = chosen ? clinics[chosen[0]].n : it.group === "rx" ? "Estimated pharmacy price" : "Typical King County price";
  const codes = (it.codes || []).join(", ");

  const notes = [];
  if (plan.csr === "unknown") notes.push("If your income qualifies you for Silver savings, this plan will cost less than shown.");
  if (design.stale) notes.push(design.stale);
  if (claims.some((c) => design.assumed?.includes(c.row))) notes.push(`This plan's benefit summary doesn't spell out its ${ROW_NAMES[it.benefit]} share, so we used the closest match. Confirm it with ${carrier(plan.carrier).name}.`);
  if (!chosen && estimate?.est) notes.push(`${carrier(plan.carrier).name} hasn't published enough local prices for this, so the price is the middle of what other insurers pay.`);
  if (it.facility) {
    const f = care.facility[it.facility];
    notes.push(it.facility === "er"
      ? `The price combines the doctor with a typical hospital fee (${usd0(f.low)}–${usd0(f.high)}). Tests and scans add more.`
      : `The ${f.label.toLowerCase()} varies widely (${usd0(f.low)}–${usd0(f.high)}). Ask the facility for its price.`);
  }

  const used = Math.min(year.deductible, design.deductible);
  $("eob").innerHTML = `<article class="eob">
    <header><div><h2>${esc(it.name)}</h2><p>${esc(place)}<br />${esc(planLabel(plan))}</p></div><span class="stamp">Estimate, not a bill</span></header>
    ${claims.map((c, i) => claimTable(c, design, titles[i])).join("")}
    <p class="owe"><span>You'd owe</span><strong>${usd(owe)}</strong></p>
    ${free ? `<p>${esc(carrier(plan.carrier).name)}'s own virtual care service is free on this plan.</p>` : [...new Set(claims.map((c) => explain(c, design)))].map((t) => `<p>${esc(t)}</p>`).join("")}
    ${design.deductible ? `<p class="small muted" style="margin:14px 0 0">Deductible after this: ${usd0(used)} of ${usd0(design.deductible)}</p><div class="meter"><i style="width:${(used / design.deductible) * 100}%"></i></div>` : ""}
    ${[it.note, design.tip && ["lab", "xray", "imaging", "rx1"].includes(it.benefit) ? design.tip : ""].filter(Boolean).map((n) => `<p class="small">${esc(n)}</p>`).join("")}
    ${notes.map((n) => `<p class="note">${esc(n)}</p>`).join("")}
    <details><summary>What to ask before you go</summary><ul class="ask">
      ${it.group === "rx"
        ? `<li>Ask ${esc(carrier(plan.carrier).name)} which tier this drug is on and whether it needs prior authorization.</li><li>Ask the pharmacist for the price with and without insurance.</li>`
        : `<li>“Are you in network for ${esc(planLabel(plan))}?” The clinic and the person treating you both need to be.</li>
           <li>“Will you bill code ${esc(codes)}?” Different codes mean a different bill.</li>
           <li>“Is there a separate facility fee?” Hospital-owned clinics often add one.</li>
           <li>Ask ${esc(carrier(plan.carrier).name)} whether you need prior authorization.</li>`}
    </ul></details>
    <p class="small" style="margin:12px 0 0"><a href="${esc(design.source)}">Official benefit summary</a>${design.source.includes(plan.id) || plan.design === plan.id ? "" : " (standard design, the same at every insurer)"}</p>
  </article>`;
}

/** The clinic site closest to the person: { miles, city }. */
function nearest(clinic) {
  const from = zips[state.zip];
  if (!from || !clinic.z) return null;
  return Object.entries(clinic.z)
    .filter(([zip]) => zips[zip])
    .map(([zip, city]) => ({ miles: E.miles(from, zips[zip]), city }))
    .sort((a, b) => a.miles - b.miles)[0] || null;
}

function drawClinics(it, plan, design, mine, column, failed) {
  const root = $("where");
  const name = carrier(plan.carrier).name;
  const find = `<a href="${esc(carrier(plan.carrier).find)}">${esc(name)}'s directory</a>`;
  if (failed) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>Clinic prices didn't load. Check your connection and <button type="button" class="link" data-retry>try again</button>.</p></div>`;
    return;
  }
  if (!it.clinics) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>${it.benefit === "er" ? "The nearest one. Afterward, if a bill is higher than your in-network share, dispute it: Washington law bans surprise ER bills." : it.benefit === "virtual" ? `Start from the ${esc(name)} app or website to get its virtual care price.` : `Your cost is much the same at any in-network location. Find one in ${find}.`}</p></div>`;
    return;
  }
  if (!mine.length) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>${esc(name)} hasn't published King County prices for this. Find an in-network clinic in ${find}, then ask for its price.</p></div>`;
    return;
  }

  const query = ui.clinicQuery.toLowerCase();
  const limit = Number(ui.miles) || Infinity;
  const rows = mine
    .map(([i, ...prices]) => ({ i, clinic: clinics[i], price: prices[column - 1], site: nearest(clinics[i]) }))
    .map((r) => ({ ...r, far: r.site?.miles ?? null }))
    .map((r) => ({ ...r, owe: predict(it, r.price, plan, design).owe }))
    .sort((a, b) => a.owe - b.owe || a.price - b.price || (a.far ?? 999) - (b.far ?? 999));
  const near = rows.filter((r) => limit === Infinity || r.clinic.ships || (r.far !== null && r.far <= limit));
  const shown = near.filter((r) => !query || `${r.clinic.n} ${r.clinic.c || ""}`.toLowerCase().includes(query));
  const spread = near.length ? near.at(-1).owe - near[0].owe : 0;
  const headline = !near.length ? "No priced clinics that close. Try a wider distance."
    : spread < 1 ? `You'd owe about ${usd(near[0].owe)} at any of these, so choose by location and quality.`
    : `You'd owe ${usd0(near[0].owe)} to ${usd0(near.at(-1).owe)}, depending on where you go.`;

  const active = document.activeElement?.id;
  const caret = document.activeElement?.selectionStart;
  root.innerHTML = `<div class="panel">
    <h2>${it.group === "dme" ? "Who charges least for it" : "Who charges least"}</h2>
    <p>${headline}</p>
    <div class="filters">
      <div><label for="clinic-q">Find a ${it.group === "dme" ? "supplier" : "clinic"}</label><input id="clinic-q" type="search" autocomplete="off" value="${esc(ui.clinicQuery)}" placeholder="Name or city" /></div>
      <div><label for="miles">Distance</label><select id="miles" ${zips[state.zip] ? "" : "disabled"}>
        ${[["", "Any"], ["5", "5 miles"], ["10", "10 miles"], ["25", "25 miles"]].map(([v, t]) => `<option value="${v}" ${ui.miles === v ? "selected" : ""}>${t}</option>`).join("")}
      </select></div>
    </div>
    ${zips[state.zip] ? "" : `<p class="hint">Enter a King County ZIP code above to sort by distance.</p>`}
    <ul class="rows">${shown.slice(0, 12 + ui.moreClinics).map((r) => {
      const c = r.clinic;
      const place = c.ships ? "Ships to you" : [r.site?.city || c.c, r.far !== null ? `${r.far < 1 ? "under 1" : Math.round(r.far)} mi` : ""].filter(Boolean).join(" · ");
      return `<li><button type="button" class="clinic" data-clinic="${r.i}" aria-pressed="${state.clinic === r.i}"><b>${esc(c.n)}</b><span class="amt">${usd(r.owe)}</span><small>${esc(place)}</small><small>${Math.abs(r.owe - r.price) < 0.01 ? "full price" : `price ${usd(r.price)}`}</small></button></li>`;
    }).join("")}</ul>
    ${shown.length ? "" : near.length ? `<p>No match for “${esc(ui.clinicQuery)}”. It may be out of network, or ${esc(name)} may not list its price.</p>` : ""}
    ${shown.length > 12 + ui.moreClinics ? `<button type="button" class="link" data-more>Show more (${(shown.length - 12 - ui.moreClinics).toLocaleString("en-US")} left)</button>` : ""}
    <p class="small muted" style="margin:10px 0 0">A listed price isn't proof a clinic is taking patients or is in your exact network. Confirm in ${find}.</p>
  </div>`;
  if (active === "clinic-q") { $("clinic-q").focus(); $("clinic-q").setSelectionRange(caret, caret); }
}

function drawPharmacy(it, plan, design) {
  const { owe } = predict(it, it.price, plan, design);
  const saves = it.cash ? owe - it.cash : 0;
  $("where").innerHTML = `<div class="panel">
    <h2>Cheapest way to fill it</h2>
    <ul class="rows">
      <li><div class="clinic"><b>With your plan, in-network pharmacy</b><span class="amt">${usd(owe)}</span><small>${esc(describeRule(it.insulin ? { copay: E.INSULIN_CAP, ded: false } : it.preventive ? { copay: 0, ded: false } : design.rules[it.benefit]))}</small><small>30 days</small></div></li>
      ${it.cash ? `<li><div class="clinic"><b><a href="${esc(it.cash_url)}">Cost Plus Drugs</a>, paying cash</b><span class="amt">${usd(it.cash)}</span><small>By mail, shipping included. Doesn't count toward your deductible.</small><small>30 days</small></div></li>` : ""}
    </ul>
    <p>${saves >= 2 ? `Paying cash saves about ${usd(saves)} a fill.` : saves > -2 && it.cash ? "The two cost about the same." : it.cash ? "Your plan is the better deal." : "No cash alternative on file for this one. Ask the pharmacist for a discount-card price."}</p>
    <label for="tier">Drug tier on your plan</label>
    <select id="tier">${[1, 2, 3, 4].map((t) => `<option value="${t}" ${it.tier === t ? "selected" : ""}>Tier ${t}: ${ROW_NAMES[`rx${t}`]} (${describeRule(design.rules[`rx${t}`])})</option>`).join("")}</select>
    <p class="hint">We assume the usual tier. Your plan's drug list may differ.</p>
    <p class="small muted" style="margin-top:14px">Insurers haven't published usable pharmacy prices, so we can't rank pharmacies. The plan price is the national average pharmacy cost plus a $10 dispensing fee.</p>
  </div>`;
}

// ------------------------------------------------------------------------------ I'm choosing a plan

const parseAges = () => state.ages.split(/[^0-9]+/).filter(Boolean).map(Number).filter((a) => a <= 120).slice(0, 12);

function drawCart() {
  const list = Object.entries(state.care);
  $("cart").innerHTML = list.length
    ? list.map(([id, qty]) => `<li><span>${esc(items.get(id).name)}</span><span class="step"><button type="button" data-step="-1" data-id="${id}" aria-label="One fewer: ${esc(items.get(id).name)}">−</button><output aria-label="Times a year">${qty}</output><button type="button" data-step="1" data-id="${id}" aria-label="One more: ${esc(items.get(id).name)}">+</button></span></li>`).join("")
    : `<li class="muted">No care added. Plans are ranked by premium alone.</li>`;
}

function drawKeep() {
  const root = $("keep");
  if (state.keep !== null) {
    root.innerHTML = `<p>Showing only insurers that list <strong>${esc(clinics[state.keep].n)}</strong>.</p><button type="button" class="link" data-keep="">Remove</button>`;
    return;
  }
  if (!root.querySelector("input")) root.innerHTML = `<label for="keep-q">Doctor's group, clinic, or hospital</label><input id="keep-q" type="search" autocomplete="off" placeholder="Swedish, Polyclinic, ZoomCare" /><ul class="options"></ul>`;
  const q = ui.keepQuery.trim().toLowerCase();
  const found = q.length < 3 ? [] : clinics.map((c, i) => ({ c, i })).filter(({ c }) => c.n.toLowerCase().includes(q)).slice(0, 20);
  root.querySelector(".options").innerHTML = found.map(({ c, i }) => `<li><button type="button" data-keep="${i}">${esc(c.n)}${c.c ? ` <span class="muted">${esc(c.c)}</span>` : ""}</button></li>`).join("") || (q.length < 3 ? "" : `<li class="muted small">No clinic by that name. Try the name on your bill.</li>`);
}

function helpLine(help) {
  if (help.fpl === null) return "";
  if (help.medicaid) return `<p class="note">At this income you likely qualify for free or very low-cost coverage through <a href="https://www.wahealthplanfinder.org">Washington Apple Health (Medicaid)</a>. The prices below are without financial help.</p>`;
  const parts = [];
  if (help.credit) parts.push(`an estimated ${usd0(help.credit)} monthly tax credit`);
  if (help.stateAid) parts.push(`up to ${usd0(help.stateAid)} a month from Cascade Care Savings on eligible plans`);
  const csr = help.csr ? ` You also qualify for Silver ${help.csr} savings, which lower the deductible and copays on Silver plans only.` : "";
  if (parts.length) return `<p>Includes ${parts.join(" and ")}.${csr}</p>`;
  return `<p>${help.fpl > 400 ? "This income is above the limit for tax credits, so these are full prices." : "At this income and age, the benchmark plan is already considered affordable, so there's no tax credit."}</p>`;
}

function drawChoose() {
  save();
  drawCart();
  const root = $("plans");
  const ages = parseAges();
  if (!ages.length) { root.innerHTML = `<div class="panel"><h2>Enter at least one age</h2><p>Premiums depend on the age of everyone you're covering.</p></div>`; return; }
  const basket = Object.entries(state.care).map(([id, qty]) => ({ item: item(id), qty }));
  const income = state.income === "" ? null : Number(state.income);
  const { help, rows: all } = E.rankPlans(book, basket, { ages, income, size: state.size }, { fees: care.facility, level: state.level });
  const keep = state.keep === null ? ~0 : clinics[state.keep].in;
  const rows = all
    .filter((r) => (!state.metal || r.plan.metal === state.metal) && keep & (1 << carrierIndex[r.plan.carrier]))
    .sort((a, b) => a[state.sort] - b[state.sort] || a.total - b.total);

  const head = `<div class="toolbar">
      <label>Sort by <select id="sort">${[["total", "Expected cost"], ["worst", "Worst-case cost"], ["monthly", "Monthly premium"]].map(([v, t]) => `<option value="${v}" ${state.sort === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Level <select id="metal">${[["", "All"], ["Bronze", "Bronze"], ["Silver", "Silver"], ["Gold", "Gold"]].map(([v, t]) => `<option value="${v}" ${state.metal === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Clinics <select id="level">${[["low", "Low-priced"], ["mid", "Typical"], ["high", "High-priced"]].map(([v, t]) => `<option value="${v}" ${state.level === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    </div>`;
  if (!rows.length) { root.innerHTML = `${head}<div class="panel"><h2>No plans match</h2><p>${state.keep !== null ? "None of these insurers list that clinic. Remove it or change the level." : "Change the level to see more plans."}</p></div>`; return; }

  const best = rows[0];
  const worstChoice = rows.reduce((a, b) => (b.total > a.total ? b : a));
  const reason = { total: "costs least for the year you described", worst: "costs least if you have a very bad year", monthly: "has the lowest monthly premium" }[state.sort];
  const family = ages.length > 1 && basket.length ? `<p class="small muted">Care is priced as if one person uses it all. Spread across a family, you may owe more because each person has their own deductible.</p>` : "";
  const shown = ui.morePlans ? rows : rows.slice(0, 8);

  root.innerHTML = `<div class="panel best">
      <h2>${esc(planLabel(best.plan))} ${reason}</h2>
      <p class="big">${usd0(best.total)} <span>for all of 2027</span></p>
      <p>${usd0(best.monthly)} a month in premiums, plus about ${usd0(best.care)} for care.${rows.length > 1 ? ` The most expensive match costs ${usd0(worstChoice.total - best.total)} more.` : ""}</p>
      ${helpLine(help)}${family}
    </div>${head}
    ${shown.map(planRow).join("")}
    ${rows.length > shown.length ? `<button type="button" class="link" data-all>Show all ${plural(rows.length, "plan")}</button>` : ""}
    <p class="small muted">Worst case is a year of premiums plus the plan's out-of-pocket limit: the most you'd pay for in-network care.</p>
    <div class="panel" style="margin-top:16px"><p>Ready to enroll? Final prices and sign-up are on <a href="https://www.wahealthplanfinder.org">Washington Healthplanfinder</a>.</p><button type="button" class="link" id="share">Copy a link to this comparison</button> <span id="share-done" role="status" class="small muted"></span></div>`;
}

function planRow(r) {
  const { plan, design, run } = r;
  const tags = [plan.metal, plan.hsa && "HSA-eligible"].filter(Boolean).join(" · ");
  const fig = (label, n, cls = "") => `<div class="fig ${cls}"><small>${label}</small>${usd0(n)}</div>`;
  const notes = [design.stale, plan.csr === "unknown" && r.design === book.designs[plan.design] && state.income !== "" ? "If your income qualifies for Silver savings, this plan's costs would be lower than shown." : ""].filter(Boolean);
  return `<details class="plan"><summary>
      <div><b>${esc(planLabel(plan))}</b><br /><span class="small muted">${esc(tags)}</span></div>
      ${fig("Premium/mo", r.monthly)}${fig("Your care", r.care)}${fig("Year total", r.total, "total")}${fig("Worst case", r.worst)}
    </summary><div class="body">
      <p class="small">Deductible ${usd0(design.deductible)}${design.rx_deductible ? ` (plus ${usd0(design.rx_deductible)} for drugs)` : ""} · Out-of-pocket limit ${usd0(design.oop_max)} · <a href="${esc(design.source)}">Benefit summary</a></p>
      ${run.lines.length ? `<table class="lines"><tbody>${run.lines.map((l) => `<tr><th scope="row">${esc(l.item.name)} <span class="muted">×${l.qty}</span></th><td>${usd(l.owe)}</td></tr>`).join("")}<tr class="total"><th scope="row">Your share of care</th><td>${usd(run.owe)}</td></tr></tbody></table>` : ""}
      ${notes.map((n) => `<p class="note" style="margin-top:10px">${esc(n)}</p>`).join("")}
      <p style="margin:14px 0 0"><button type="button" class="btn" data-use="${plan.id}">See bills and clinics on this plan</button></p>
    </div></details>`;
}

// ------------------------------------------------------------------------------ page

function drawAbout() {
  const day = new Date(`${meta.built}T12:00`).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  $("about").innerHTML = `<ul>
    <li><strong>Clinic prices</strong> come from the rate files insurers must publish by federal law. We matched them to ${plural(meta.clinics, "King County clinic")} and suppliers, giving ${meta.prices.toLocaleString("en-US")} prices as of ${day}.</li>
    <li><strong>Plans and premiums</strong> are the ${meta.plans} King County plans and 2027 rates approved by the <a href="https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums">state insurance commissioner</a>.</li>
    <li><strong>Your share</strong> follows each plan's official benefit summary: deductible, copays, coinsurance, and yearly limit.</li>
    <li><strong>Tax credits</strong> use the 2027 IRS table. Healthplanfinder makes the final decision.</li>
  </ul>
  <h3>Where it can be wrong</h3>
  <ul>
    <li>Real visits can include extra codes, such as a lab test or a longer appointment.</li>
    <li>Hospital fees for emergencies, births, and procedures are county-wide estimates, not one hospital's price.</li>
    <li>Data is thin for some insurers. UnitedHealthcare and CHPW publish few local prices, so more of their estimates borrow from other insurers.</li>
    <li>Out-of-network care isn't covered by these plans except in emergencies, and isn't estimated here.</li>
  </ul>`;
}

function drawMode() {
  for (const b of document.querySelectorAll("[data-mode]")) b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode));
  $("have").hidden = state.mode !== "have";
  $("choose").hidden = state.mode !== "choose";
  if (state.mode === "have") drawHave(); else { drawKeep(); drawChoose(); }
}

function fillInputs() {
  $("plan").innerHTML = meta.carriers.map((c) => `<optgroup label="${esc(c.full)}">${book.plans.filter((p) => p.carrier === c.id).sort((a, b) => a.name.localeCompare(b.name)).map((p) => `<option value="${p.id}">${esc(c.name)} ${esc(p.name)}</option>`).join("")}</optgroup>`).join("");
  $("plan").value = state.plan;
  $("csr").value = state.csr;
  $("spent").value = state.spent || "";
  $("zip").value = state.zip;
  $("ages").value = state.ages;
  $("income").value = state.income;
  $("size").value = state.size;
}

function wire() {
  document.querySelector(".modes").addEventListener("click", (e) => {
    const mode = e.target.closest("[data-mode]")?.dataset.mode;
    if (mode) { state.mode = mode; drawMode(); }
  });
  $("plan").addEventListener("change", (e) => { state.plan = e.target.value; if (planById(state.plan).csr !== "standard") { state.csr = ""; $("csr").value = ""; } drawHave(); });
  $("csr").addEventListener("change", (e) => { state.csr = e.target.value; drawHave(); });
  $("spent").addEventListener("input", (e) => { state.spent = Math.max(0, Number(e.target.value) || 0); drawHave(); });
  $("zip").addEventListener("input", (e) => { state.zip = e.target.value.trim(); if (!zips[state.zip]) ui.miles = ""; drawHave(); });
  $("where").addEventListener("input", (e) => { if (e.target.id === "clinic-q") { ui.clinicQuery = e.target.value; ui.moreClinics = 0; drawHave(); } });
  $("where").addEventListener("change", (e) => {
    if (e.target.id === "miles") { ui.miles = e.target.value; drawHave(); }
    if (e.target.id === "tier") { state.tier[state.item] = Number(e.target.value); drawHave().then(() => $("tier").focus()); }
  });
  $("where").addEventListener("click", (e) => {
    const id = e.target.closest("[data-clinic]")?.dataset.clinic;
    if (id) { const i = Number(id); state.clinic = state.clinic === i ? null : i; drawHave().then(() => document.querySelector(`[data-clinic="${i}"]`)?.focus()); }
    if (e.target.closest("[data-more]")) { ui.moreClinics += 24; drawHave(); }
    if (e.target.closest("[data-retry]")) drawHave();
  });

  $("ages").addEventListener("input", (e) => {
    state.ages = e.target.value;
    const n = parseAges().length;
    if (n > state.size) { state.size = n; $("size").value = n; }
    drawChoose();
  });
  $("income").addEventListener("input", (e) => { state.income = e.target.value; drawChoose(); });
  $("size").addEventListener("input", (e) => { state.size = Math.min(12, Math.max(1, Number(e.target.value) || 1)); drawChoose(); });
  $("starters").innerHTML = [...Object.keys(STARTERS), "Clear"].map((n) => `<button type="button" class="chip" data-starter="${n}">${n}</button>`).join("");
  $("starters").addEventListener("click", (e) => {
    const name = e.target.closest("[data-starter]")?.dataset.starter;
    if (name) { state.care = { ...(STARTERS[name] || {}) }; drawOptions("choose"); drawChoose(); }
  });
  $("cart").addEventListener("click", (e) => {
    const b = e.target.closest("[data-step]");
    if (!b) return;
    const { id, step } = b.dataset;
    const qty = Math.min(365, (state.care[id] || 0) + Number(step));
    if (qty > 0) state.care[id] = qty; else delete state.care[id];
    drawOptions("choose"); drawChoose();
    $("cart").querySelector(`[data-id="${id}"][data-step="${step}"]`)?.focus();
  });
  $("keep").addEventListener("input", (e) => { ui.keepQuery = e.target.value; drawKeep(); });
  $("keep").addEventListener("click", (e) => {
    const b = e.target.closest("[data-keep]");
    if (!b) return;
    state.keep = b.dataset.keep === "" ? null : Number(b.dataset.keep);
    ui.keepQuery = ""; $("keep").innerHTML = ""; drawKeep(); drawChoose();
  });
  $("plans").addEventListener("change", (e) => { if (["sort", "metal", "level"].includes(e.target.id)) { const { id } = e.target; state[id] = e.target.value; drawChoose(); $(id).focus(); } });
  $("plans").addEventListener("click", async (e) => {
    const use = e.target.closest("[data-use]")?.dataset.use;
    if (use) {
      const { csr } = E.financialHelp(book.plans, { ages: parseAges(), income: state.income === "" ? null : Number(state.income), size: state.size });
      state.plan = use; state.csr = (planById(use).csr === "standard" && csr) || ""; state.clinic = null; state.mode = "have"; state.spent = 0;
      const first = Object.keys(state.care)[0];
      if (first) state.item = first;
      fillInputs(); drawOptions("have"); drawMode(); scrollTo({ top: 0, behavior: "smooth" });
    }
    if (e.target.closest("[data-all]")) { ui.morePlans = true; drawChoose(); }
    if (e.target.id === "share") {
      const { mode, ages, income, size, care: list, keep, sort, metal, level } = state;
      const link = `${location.href.split("#")[0]}#${encodeURIComponent(JSON.stringify({ mode, ages, income, size, care: list, keep, sort, metal, level }))}`;
      try { await navigator.clipboard.writeText(link); $("share-done").textContent = "Copied. The link includes the ages, income, and care you entered."; } catch { location.hash = link.split("#")[1]; $("share-done").textContent = "Copy the address from your browser's address bar."; }
    }
  });
}

try {
  let clinicRows;
  [book, care, clinicRows, zips, meta] = await Promise.all(["plans", "services", "clinics", "zips", "meta"].map(load));
  clinics = clinicRows;
  carrierIndex = Object.fromEntries(meta.carriers.map((c, i) => [c.id, i]));
  items = new Map([...care.services, ...care.drugs].map((it) => [it.id, it]));
  let raw = null;
  try { raw = location.hash.length > 1 ? JSON.parse(decodeURIComponent(location.hash.slice(1))) : JSON.parse(localStorage.getItem(STORE)); } catch { /* a broken link or blocked storage just means defaults */ }
  restore(raw);
  ui.group.have = items.get(state.item).group;
  $("status").hidden = true;
  fillInputs(); drawPicker("have"); drawPicker("choose"); drawAbout(); wire(); drawMode();
} catch (err) {
  console.error(err);
  $("status").textContent = "Prices didn't load. Check your connection and reload the page.";
}
