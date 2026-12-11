import * as E from "./engine.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
const usd0 = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

const STORE = "benefitpredict.v2";
const STARTERS = {
  "Mostly healthy": { physical: 1, pcp: 2, panel: 1, rx_generic: 12 },
  "Weekly therapy": { therapy: 45, pcp: 2, physical: 1 },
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
  byVideo: true, blueCard: false,  mode: enrolling() ? "choose" : "have", year: new Date().getFullYear() < 2027 ? 2026 : 2027, mine: {}, zip: "", item: "mri_knee", clinic: null, tier: {},
  ages: "40", income: "", size: 1, care: { ...STARTERS["Mostly healthy"] }, keep: [], sort: "total", metal: "", level: "mid",
};
// Things that reset on reload and never go in a shared link.
const ui = { group: { have: "", choose: "" }, query: { have: "", choose: "" }, clinicQuery: "", miles: "", moreClinics: 0, morePlans: false, keepQuery: "", keepAll: true, noFederal: false, pregnant: false, pregnantAge: null, pregnancyEnded: false };
let books, book, care, items, clinics, clinicByName, zips, meta, carrierIndex;
let doctors = null; // loaded the first time someone looks for one
const priceCache = new Map();

/** Which network's prices and doctors apply. Most insurers have one; Ambetter's Cascade Select plans differ. */
const net = (plan) => plan.net || plan.carrier;
const carrier = (id) => meta.carriers[carrierIndex[id]];
const planById = (id, year = 2027) => books[year].plans.find((p) => p.id === id);

/** Plan, savings level and spending so far are remembered separately for each year. */
const DEFAULT_PLAN = "87718WA2170015";
const mine = (year = state.year) => ({ plan: DEFAULT_PLAN, csr: "", paid: 0, met: null, ...state.mine[year] });
function setMine(change, year = state.year) { state.mine[year] = { ...mine(year), ...change }; }
const planLabel = (p) => `${carrier(p.carrier).name} ${p.name}`;

function save() {
  try { localStorage.setItem(STORE, JSON.stringify(state)); } catch { /* private browsing: just don't remember */ }
}

/** Only accept known keys with sane values, since links can be edited by hand. */
function restore(raw) {
  const next = { ...state };
  for (const key of Object.keys(state)) if (raw && key in raw && (raw[key] === null || typeof raw[key] === typeof state[key] || state[key] === null)) next[key] = raw[key];
  if (raw && typeof raw.plan === "string" && !raw.mine) next.mine = { 2027: { plan: raw.plan, csr: raw.csr, spent: raw.spent } }; // saved before 2026 was added
  next.year = next.year === 2026 ? 2026 : 2027;
  const dollars = (n) => Math.min(99999, Math.max(0, Number(n) || 0));
  next.mine = Object.fromEntries([2026, 2027].filter((y) => planById(next.mine?.[y]?.plan, y)).map((y) => {
    const m = next.mine[y];
    // Older saves kept the deductible ("spent") and out-of-pocket ("oop") amounts apart.
    const paid = Math.max(dollars(m.paid), dollars(m.spent), dollars(m.oop));
    const met = m.met ?? (dollars(m.spent) && dollars(m.oop) > dollars(m.spent) ? m.spent : null);
    return [y, { plan: m.plan, csr: ["73", "87", "94"].includes(m.csr) ? m.csr : "", paid, met: met === null ? null : Math.min(paid, dollars(met)) }];
  }));
  if (!items.has(next.item)) next.item = state.item;
  if (!["have", "choose"].includes(next.mode)) next.mode = "have";
  if (!["low", "mid", "high"].includes(next.level)) next.level = "mid";
  next.byVideo = next.byVideo !== false;
  next.blueCard = next.blueCard === true;
  if (!["total", "best", "worst", "monthly"].includes(next.sort)) next.sort = "total";
  next.size = Math.min(12, Math.max(1, Number(next.size) || 1));
  next.care = Object.fromEntries(Object.entries(next.care || {}).filter(([id, n]) => items.has(id) && n > 0).map(([id, n]) => [id, Math.min(365, Math.round(n))]));
  // The old "Mostly healthy" example assumed an antidepressant; swap it for the generic placeholder.
  if (JSON.stringify(next.care) === '{"physical":1,"pcp":2,"panel":1,"rx_sertraline":12}') next.care = { ...STARTERS["Mostly healthy"] };
  next.tier = Object.fromEntries(Object.entries(next.tier || {}).filter(([id, t]) => items.has(id) && [1, 2, 3, 4].includes(t)));
  // Saved by name, not position: positions change whenever the data is rebuilt.
  if (!clinicByName.has(next.clinic)) next.clinic = null;
  next.keep = (Array.isArray(next.keep) ? next.keep : []).filter((k) => (typeof k?.npi === "string" && typeof k.name === "string" && Number.isInteger(k.in)) || clinicByName.has(k?.clinic));
  state = next;
}

/** The service or drug, with any drug tier the person corrected. */
function item(id) {
  const it = items.get(id);
  const tier = state.tier[id];
  return tier ? { ...it, tier, benefit: `rx${tier}`, tierSet: true } : it;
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
      drawOptions(where); drawChoose(); flash([id]);
      root.querySelector(`[data-item="${id}"]`)?.focus();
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
    ? found.map((it) => `<li><button type="button" data-item="${it.id}" aria-pressed="${picked(it.id)}"><span>${esc(it.name)}</span>${where === "choose" ? `<span class="mark">${state.care[it.id] ? `✓ ${state.care[it.id]}` : "+ Add"}</span>` : ""}</button></li>`).join("")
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

function explain(c, design, rx = false) {
  const rule = design.rules[c.row];
  const what = ROW_NAMES[c.row];
  const ded = usd0(c.row.startsWith("rx") && design.rx_deductible ? design.rx_deductible : design.deductible);
  switch (c.why) {
    case "uncovered": return "This isn't on your plan's drug list, so you'd pay the full price. It wouldn't count toward your deductible or out-of-pocket limit.";
    case "preventive": return rx ? "Your plan covers this as preventive care, at no cost to you." : "Preventive care is free in network. If the visit turns into treating a problem, that part can be billed.";
    case "first": {
      const offer = design.first.find((f) => f.rows.includes(c.row));
      const kinds = new Intl.ListFormat("en", { type: "disjunction" }).format(offer.rows.map((row) => ROW_NAMES[row].replace(/ visit$/, "")));
      const { paid, met } = mine();
      const later = E.claim({ ...design, first: [] }, E.newYear(design, { paid, deductible: met }), c.row, c.allowed).owe;
      return `Your plan ${offer.copay ? `charges only ${usd0(offer.copay)} each for` : "makes"} the first ${offer.count} ${kinds} visits each year${offer.copay ? "" : " free"}, in person included. If you've already used those, you'd owe ${usd(later)} for this visit.`;
    }
    case "insulin": return "Insulin is capped at $35 for a 30-day supply, with no deductible.";
    case "limit": return "You've reached your out-of-pocket limit for the year, so your plan covers the rest.";
    case "copay": if (c.row === "inpatient") return `The hospital copay is ${usd0(rule.copay)} a day. You don't need to meet the deductible first.`;
      return c.copay === c.allowed && c.allowed && c.copay < rule.copay ? `The price is below your ${usd0(rule.copay)} copay, so you pay the price.` : `Your plan charges a flat ${what} copay. You don't need to meet the deductible first.`;
    case "coinsurance": return `You pay ${Math.round(rule.coins * 100)}% of the price. You don't need to meet the deductible first.`;
    case "deductible": return `You haven't met your ${ded} deductible, so you pay the full negotiated price.`;
    case "split": return `Part of this finishes your ${ded} deductible. The rest is shared: ${describeRule({ ...rule, ded: false })}.`;
    default: return rule.copay > c.copay && c.copay === c.allowed
      ? `Your deductible is met. The ${what} copay is up to ${usd0(rule.copay)}, but never more than the price.`
      : `Your deductible is met, so you pay ${"copay" in rule && rule.copay ? "a " : ""}${describeRule({ ...rule, ded: false })}.`;
  }
}

function claimTable(c, design, title) {
  const row = (cls, name, amount) => `<tr class="${cls}"><th scope="row">${name}</th><td>${amount}</td></tr>`;
  const rule = design.rules[c.row];
  return `<table class="lines">${title ? `<caption>${esc(title)}</caption>` : ""}<tbody>
    ${row("", c.why === "uncovered" ? "Pharmacy price" : "Negotiated price", usd(c.allowed))}
    ${row("", "Your plan pays", c.planPays ? `−${usd(c.planPays)}` : usd(0))}
    ${c.deductible ? row("sub", "Goes to your deductible", usd(c.deductible)) : ""}
    ${c.copay ? row("sub", "Copay", usd(c.copay)) : ""}
    ${c.coinsurance ? row("sub", `Coinsurance (${Math.round(rule.coins * 100)}%)`, usd(c.coinsurance)) : ""}
    ${title ? row("total", "You owe", usd(c.owe)) : ""}
  </tbody></table>`;
}

function myPlan(year = state.year) {
  const { plan: id, csr } = mine(year);
  const plan = planById(id, year);
  const design = E.designFor(plan, books[year].designs, csr || null);
  return { plan, design };
}

/** The claims for the chosen care at a given price, from where the person stands today. */
function predict(it, price, plan, design, { paid, met } = mine(), hospitalPrice = 0) {
  const year = E.newYear(design, { paid, deductible: met });
  const used = E.asListed(plan, E.byVideo(plan, it, false));
  const free = Boolean(used.free);
  const claims = E.visit(design, year, used, price, it.facility ? care.facility[it.facility].typical : 0, hospitalPrice);
  return { claims, year, free, owe: E.sum(claims, "owe") };
}

let drawToken = 0;

async function drawHave() {
  save();
  const token = ++drawToken;
  const { plan, design } = myPlan();
  const it = item(state.item);
  $("csr-field").hidden = plan.csr !== "standard";
  drawStanding(design);

  let table = null;
  let failed = false;
  if (it.clinics) {
    try { table = await clinicPrices(it.id); } catch { failed = true; }
    if (token !== drawToken) return; // something newer is already drawing
  }
  const mine = (table || []).map((r) => ({ i: r[0], ...rateFor(r, net(plan)) })).filter((r) => r.price);
  const chosen = mine.find((r) => clinics[r.i].n === state.clinic);
  if (!chosen) state.clinic = null;
  drawEob(it, plan, design, chosen);
  if (it.group === "rx") drawPharmacy(it, plan, design);
  else drawClinics(it, plan, design, mine, failed);
}

/** Show how the one number someone typed counts toward both the deductible and the yearly limit. */
function drawStanding(design) {
  const { paid, met } = mine();
  const now = E.newYear(design, { paid, deductible: met });
  const bar = (label, value, max) => `<div><p class="small">${label}: <b>${usd0(value)}</b> of ${usd0(max)}${value >= max ? " ✓" : ""}</p><div class="meter"><i style="width:${(value / max) * 100}%"></i></div></div>`;
  $("standing").innerHTML = `${design.deductible ? bar("Deductible", now.deductible, design.deductible) : ""}${bar("Out-of-pocket limit", now.oop, design.oop_max)}
    ${now.oop >= design.oop_max ? `<p class="done">You've reached your limit. Covered in-network care is free for the rest of ${state.year}.</p>` : ""}`;
}

/** The extra a hospital's own fee would cost on this plan, from its cheaper to its pricier end. */
function hospitalExtra(it, price, plan, design) {
  if (!it.hospital) return null;
  const clinic = predict(it, price, plan, design).owe;
  const at = (level) => Math.max(0, predict(it, price, plan, design, mine(), it.hospital[level]).owe - clinic);
  const [low, typical, high] = ["low", "typical", "high"].map(at);
  return { low, typical, high, text: high - low < 5 ? `about ${usd0(typical)}` : `about ${usd0(low)} to ${usd0(high)}` };
}

/** Who the video price applies to: any in-network provider, or only the plan's own service. */
const videoWith = ({ virtual: v }) => v.any_provider
  ? `<a href="${esc(v.source)}">any in-network provider</a> who offers video, including ${esc(v.by)}`
  : `visits through <a href="${esc(v.source)}">${esc(v.by)}</a> only, not your own doctor or therapist`;

/** What this visit costs by video, or null if that isn't cheaper than `owe`. */
function videoCost(it, plan, design, price, owe) {
  const video = E.byVideo(plan, it, true);
  if (!video.video) return null;
  const cost = E.sum(E.visit(design, E.newYear(design, { paid: mine().paid, deductible: mine().met }), video, price), "owe");
  return cost < owe - 0.5 ? cost : null;
}

function drawEob(it, plan, design, chosen) {
  const price = chosen ? chosen.price : E.priceFor(it, net(plan));
  const atHospital = Boolean(chosen && clinics[chosen.i].h);
  const extra = hospitalExtra(it, price, plan, design);
  const { claims, year, free } = predict(it, price, plan, design, mine(), atHospital && it.hospital ? it.hospital.typical : 0);
  const owe = E.sum(claims, "owe");
  const estimate = typeof it.price === "object" ? it.price[net(plan)] : null;
  const titles = claims.length > 1 ? ["Doctor's bill", it.facility ? care.facility[it.facility].label : "Hospital facility fee (typical)"] : [""];
  const place = chosen ? state.clinic : it.group === "rx" ? "Estimated pharmacy price" : "Typical King County price";
  const codes = (it.codes || []).join(", ");

  const notes = [];
  if (plan.csr === "unknown") notes.push("If your income qualifies you for Silver savings, this plan will cost less than shown.");
  if (design.stale) notes.push(design.stale);
  if (claims.some((c) => design.assumed?.includes(c.row))) notes.push(`This plan's benefit summary doesn't spell out its ${ROW_NAMES[it.benefit]} share, so we used the closest match. Confirm it with ${carrier(plan.carrier).name}.`);
  if (!chosen && estimate?.est) notes.push(`${carrier(plan.carrier).name} hasn't published enough local prices for this, so the price is the middle of what other insurers pay.`);
  if (chosen?.blueCard) notes.push(covers(clinics[chosen.i].in, plan.carrier) === "direct"
    ? "This group is in Regence's network, but Regence has only a BlueCard price for this care. Ask for the price, and whether the person you'd see is in Individual Connect."
    : blueCardNote(it));
  if (chosen?.est) notes.push(`This clinic is in ${carrier(plan.carrier).name}'s network, but its price there isn't published. This estimate is ${chosen.est.from === "BlueCard" ? "its BlueCard price, the best match we have" : "the middle of what other insurers pay the same clinic"}. Published prices there run from ${usd0(chosen.est.low)} to ${usd0(chosen.est.high)}, so ask before you go.`);
  const video = videoCost(it, plan, design, price, owe);
  if (atHospital && extra?.high >= 1) notes.unshift(`This is a hospital system. At the hospital or a hospital-owned site, expect a separate facility fee: ${extra.text} more for you. Ask if a freestanding site would avoid it.`);
  else if (atHospital && it.benefit === "lab") notes.unshift("This is a hospital system. Hospital labs often charge several times more than Labcorp or Quest, and some plans add a facility fee.");
  else if (atHospital && ["pcp", "specialist", "mental", "pt", "allergy"].includes(it.benefit)) notes.unshift("This is a hospital system. Some hospital-owned clinics add a facility fee to a visit. Ask before you book.");
  else if (!chosen && extra?.high >= 1) notes.unshift(`Having this done at a hospital usually adds a facility fee: ${extra.text} more on your plan. This price is for a freestanding clinic.`);
  if (it.facility) {
    const f = care.facility[it.facility];
    notes.push(it.facility === "er"
      ? `The price combines the doctor with a typical hospital fee (${usd0(f.low)}–${usd0(f.high)}). Tests and scans add more.`
      : `The ${f.label.toLowerCase()} varies widely (${usd0(f.low)}–${usd0(f.high)}). Ask the facility for its price.`);
  }

  const used = Math.min(year.deductible, design.deductible);
  $("eob").innerHTML = `<article class="eob">
    <header><div><h2>${esc(it.name)}</h2><p>${esc(place)}<br />${esc(planLabel(plan))}, ${state.year}</p></div><span class="stamp">Estimate, not a bill</span></header>
    ${claims.map((c, i) => claimTable(c, design, titles[i])).join("")}
    ${video === null ? `<p class="owe"><span>You'd owe</span><strong>${usd(owe)}</strong></p>` : `<div class="either">
      <p class="owe"><span>You'd owe in person</span><strong>${usd(owe)}</strong></p>
      <p class="owe video"><span>You'd owe by video</span><strong>${usd(video)}</strong></p>
    </div>
    <p>The video price is for ${videoWith(plan)}. Everything else on this page is for an in-person visit.</p>`}
    ${free ? `<p>${esc(carrier(plan.carrier).name)}'s own virtual care service is free on this plan.</p>` : [...new Set(claims.map((c) => explain(c, design, it.group === "rx")))].map((t) => `<p>${esc(t)}</p>`).join("")}
    ${it.group === "rx" ? drugStatus(it, plan, design) : ""}
    ${design.deductible ? `<p class="small muted" style="margin:14px 0 0">Deductible after this: ${usd0(used)} of ${usd0(design.deductible)}</p><div class="meter"><i style="width:${(used / design.deductible) * 100}%"></i></div>` : ""}
    <p class="small muted" style="margin:0">Out-of-pocket limit after this: ${usd0(year.oop)} of ${usd0(design.oop_max)}</p><div class="meter"><i style="width:${(year.oop / design.oop_max) * 100}%"></i></div>
    ${nextYear(it, owe, video !== null)}
    ${[it.note, design.tip && ["lab", "xray", "imaging", "rx1"].includes(it.benefit) ? design.tip : ""].filter(Boolean).map((n) => `<p class="small">${esc(n)}</p>`).join("")}
    ${notes.map((n) => `<p class="note">${esc(n)}</p>`).join("")}
    <details><summary>What to ask before you go</summary><ul class="ask">
      ${it.group === "rx"
        ? `<li>Ask ${esc(carrier(plan.carrier).name)} whether your exact drug, strength, and quantity are covered, and at which tier.</li><li>Ask the pharmacist for the price with and without insurance.</li>`
        : `<li>“Are you in network for ${esc(planLabel(plan))}?” The clinic and the person treating you both need to be.</li>
           <li>“Will you bill code ${esc(codes)}?” Different codes mean a different bill.</li>
           <li>“Is there a separate facility fee?” Hospital-owned clinics often add one.</li>
           <li>Ask ${esc(carrier(plan.carrier).name)} whether you need prior authorization.</li>`}
    </ul></details>
    <p class="small" style="margin:12px 0 0"><a href="${esc(plan.source || design.source)}">Official benefit summary</a>${plan.source || design.source.includes(plan.id) || plan.design === plan.id ? "" : " (standard design, the same at every insurer)"} · <a href="https://github.com/timothycrosley/benefitpredict/issues/new?template=wrong-estimate.yml">Report a problem</a></p>
  </article>`;
}

/** The year-end question: is this cheaper now, or after the deductible starts over? */
function nextYear(it, owe, inPerson = false) {
  if (state.year !== 2026) return "";
  const reset = "Your deductible and out-of-pocket limit start over on January 1, 2027.";
  if (!state.mine[2027]) return `<p class="small">${reset} <button type="button" class="link" data-year="2027">Pick your 2027 plan</button> to compare.</p>`;
  const { plan, design } = myPlan(2027);
  const later = E.sum(predict(it, E.priceFor(it, net(plan)), plan, design, { paid: 0, met: null }).claims, "owe");
  const gap = later - owe;
  return `<div class="later"><p><b>If you wait until January:</b> about ${usd(later)}${inPerson ? " in person" : ""} on ${esc(planLabel(plan))}${gap > 1 ? `, ${usd(gap)} more than now` : gap < -1 ? `, ${usd(-gap)} less than now` : ", about the same"}.</p><p class="small muted">${reset} The January figure uses that plan's typical price.</p></div>`;
}

const blueCardNote = (it) => it.group === "dme"
  ? "Regence's price file reaches this supplier only through BlueCard. The local suppliers we checked were in network, but a mail-order one wasn't. Look yours up in Regence's directory before you order."
  : "This provider isn't on Regence's list for Individual Connect, only BlueCard, which is for other counties. Expect it to be out of network here unless Regence's directory lists it.";

/** Say plainly when a hospital system someone looks for isn't in their insurer's network. */
function offNetwork(carrierId, query) {
  const off = meta.off_network[carrierId];
  if (!off) return "";
  const { name } = carrier(carrierId);
  const q = query.trim().toLowerCase();
  const hit = q.length > 1 ? off.systems.find((sys, i) => sys.toLowerCase().startsWith(q) || new RegExp(off.match[i], "i").test(q) || q.split(/\W+/)[0] === sys.toLowerCase().split(" ")[0]) : null;
  const list = `<a href="${esc(off.source)}">${esc(name)}'s hospital list</a>`;
  return hit ? `<p class="note"><b>${esc(hit)} isn't on ${list}</b> for this plan, so expect it to be out of network, which these plans don't cover except in emergencies.</p>`
    : `<p class="small muted">Left out because they aren't on ${list}: ${esc(off.systems.join(", "))}.</p>`;
}

// Networks that share a file, so one company's price isn't counted twice.
const SAME_FILE = { "ambetter-select": "ambetter", bridgespan: "regence" };

/**
 * What an insurer pays this clinic, as { price, blueCard, est }. Some insurers list a group in their network but
 * leave out its prices; those get an estimate, where `est` is { from, low, high }.
 *
 * For Regence that's the group's BlueCard price: with no Regence price published, BlueCard may be what it pays.
 * At big groups with both prices published it's also closer than the middle of other insurers (6% off against 11%).
 * Mental health can run high, but those groups have a Regence price of their own, so they may not be comparable.
 */
function rateFor(row, network) {
  const at = (id) => row[carrierIndex[id] + 1];
  if (at(network)) return { price: at(network) };
  const card = row.at(-1);
  if (clinics[row[0]].u & (1 << carrierIndex[network])) {
    const others = meta.carriers.filter((c) => !(SAME_FILE[c.id] && at(SAME_FILE[c.id]))).map((c) => at(c.id)).filter(Boolean).sort((a, b) => a - b);
    const regence = network === "regence" || network === "bridgespan";
    const range = [...others, ...(regence && card ? [card] : [])];
    const est = { low: Math.min(...range), high: Math.max(...range) };
    if (regence && card) return { price: card, est: { ...est, from: "BlueCard" } };
    const mid = others.length / 2;
    if (others.length >= 3) return { price: Math.round(50 * (others[Math.floor(mid)] + others[Math.ceil(mid) - 1])) / 100, est: { ...est, from: "others" } };
  }
  return network === "regence" ? { price: card, blueCard: true } : { price: 0 };
}

/** "direct", "referral", "bluecard", or null: how an insurer covers a clinic or doctor. `bits` has one bit per insurer. */
function covers(bits, carrierId) {
  if (bits & (1 << carrierIndex[carrierId])) return "direct";
  if (carrierId === "kaiser" && bits & (1 << (meta.carriers.length + 1))) return "referral";
  return carrierId === "regence" && bits & (1 << meta.carriers.length) ? "bluecard" : null;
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

function drawClinics(it, plan, design, priced, failed) {
  const root = $("where");
  const name = carrier(plan.carrier).name;
  const cards = priced.filter((r) => r.blueCard).length;
  if (!state.blueCard) priced = priced.filter((r) => !r.blueCard);
  const cardToggle = cards ? `<label class="check"><input id="bluecard" type="checkbox" ${state.blueCard ? "checked" : ""} /> Also show ${plural(cards, "BlueCard provider")}${it.group === "dme" ? ". The local suppliers we checked were in network, but confirm yours" : ", likely out of network"}</label>` : "";
  const find = `<a href="${esc(carrier(plan.carrier).find)}">${esc(name)}'s directory</a>`;
  if (failed) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>Clinic prices didn't load. Check your connection and <button type="button" class="link" data-retry>try again</button>.</p></div>`;
    return;
  }
  if (!it.clinics) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>${it.benefit === "er" ? "The nearest one. Afterward, if a bill is higher than your in-network share, dispute it: Washington law bans surprise ER bills." : it.benefit === "virtual" ? `Start from the ${esc(name)} app or website to get its virtual care price.` : `Your cost is much the same at any in-network location. Find one in ${find}.`}</p></div>`;
    return;
  }
  if (!priced.length) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>${esc(name)} hasn't published King County prices for this. Find an in-network clinic in ${find}, then ask for its price.</p>${cardToggle}</div>`;
    return;
  }

  const query = ui.clinicQuery.toLowerCase();
  const limit = Number(ui.miles) || Infinity;
  const rows = priced
    .map((r) => ({ ...r, clinic: clinics[r.i], site: nearest(clinics[r.i]), yours: isKept(clinics[r.i].n) }))
    .map((r) => ({ ...r, far: r.site?.miles ?? null }))
    .map((r) => {
      const fee = r.clinic.h && it.hospital ? it.hospital.typical : 0;
      const owe = predict(it, r.price, plan, design, mine(), fee).owe;
      return { ...r, owe, fee: fee ? owe - predict(it, r.price, plan, design).owe : 0 };
    })
    .sort((a, b) => a.owe - b.owe || a.price - b.price || (a.far ?? 999) - (b.far ?? 999));
  const near = rows.filter((r) => limit === Infinity || r.clinic.ships || (r.far !== null && r.far <= limit));
  const matches = near.filter((r) => !query || `${r.clinic.n} ${r.clinic.c || ""}`.toLowerCase().includes(query));
  const shown = [...matches.filter((r) => r.yours), ...matches.filter((r) => !r.yours)];
  const spread = near.length ? near.at(-1).owe - near[0].owe : 0;
  const headline = !near.length ? "No priced clinics that close. Try a wider distance."
    : near.at(-1).owe === 0 ? "You'd owe nothing at any of these, so choose by location and quality."
    : spread < 1 ? `You'd owe about ${usd(near[0].owe)} at any of these, so choose by location and quality.`
    : `You'd owe ${usd0(near[0].owe)} to ${usd0(near.at(-1).owe)}${E.byVideo(plan, it, true).video ? " in person" : ""}, depending on where you go.`;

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
      return `<li><button type="button" class="clinic" data-clinic="${r.i}" aria-pressed="${state.clinic === c.n}"><b>${esc(c.n)}${r.yours ? ` <span class="tag">Yours</span>` : ""}${r.blueCard ? ` <span class="tag">BlueCard</span>` : ""}${r.est ? ` <span class="tag">Estimated</span>` : ""}${plan.carrier === "kaiser" && !covers(c.in, "kaiser")?.startsWith("direct") ? ` <span class="tag">Referral</span>` : ""}${c.h ? ` <span class="tag warn">Hospital</span>` : ""}</b><span class="amt">${usd(r.owe)}</span><small>${esc(place)}</small><small>${r.fee >= 1 ? `with ~${usd0(r.fee)} hospital fee` : Math.abs(r.owe - r.price) < 0.01 ? "full price" : `price ${usd(r.price)}`}</small></button></li>`;
    }).join("")}</ul>
    ${shown.length ? "" : near.length ? `<p>No match for “${esc(ui.clinicQuery)}”. It may be out of network, or ${esc(name)} may not list its price.</p>` : ""}
    ${offNetwork(plan.carrier, ui.clinicQuery)}${cardToggle}
    ${shown.length > 12 + ui.moreClinics ? `<button type="button" class="link" data-more>Show more (${(shown.length - 12 - ui.moreClinics).toLocaleString("en-US")} left)</button>` : ""}
    ${shown.some((r) => r.blueCard) ? `<p class="small muted" style="margin:10px 0 0"><span class="tag">BlueCard</span> ${blueCardNote(it)} See <a href="https://beonbrand.getbynder.com/m/272d1ebeceedbf3c/original/2026-WA-Network-Map-and-Fact-Sheet-IAFN-ICON-Digital.pdf">Regence's county list</a>.</p>` : ""}
    ${plan.carrier === "kaiser" ? `<p class="note">Kaiser mostly uses its own clinics and covers outside specialists only with a referral. Start with Kaiser; don't book a place tagged Referral on your own.</p>` : ""}
    <p class="small muted" style="margin:10px 0 0">A listed price isn't proof a clinic is taking patients or is in your exact network. Confirm in ${find}.</p>
  </div>`;
  if (active === "clinic-q") { $("clinic-q").focus(); $("clinic-q").setSelectionRange(caret, caret); }
}

const listLink = (plan, text) => `<a href="${esc(care.lists[plan.drugs])}">${esc(text)}</a>`;

/** What the plan's own drug list says about a medicine, and how its brand or generic twin compares. */
function drugStatus(it, plan, design) {
  const found = E.coverage(plan, it);
  if (!found) return "";
  const { name } = carrier(plan.carrier);
  const full = usd(Math.min(it.price, it.cash ?? it.price));
  const line = (cls, title, text) => `<li class="${cls}"><b>${title}</b> ${text}</li>`;
  const out = [];
  if (found.out) out.push(line("no", "Not on this plan's drug list.", `You'd pay full price, about ${full}, unless ${esc(name)} approves an exception. Your prescriber can ask for one.`));
  else if (found.medical) out.push(line("maybe", "Covered as medical care, not at the pharmacy.", "It's usually given in a clinic, so your cost follows those rules. This estimate may be off."));
  else if (found.other) out.push(line("maybe", "Listed only in other strengths or forms.", "Ask your prescriber which one the plan covers. This estimate uses the usual tier."));
  else if (found.unsure) out.push(line("maybe", "We couldn't confirm this one.", "The drug list mentions it, but not clearly. Check before you fill it. This estimate uses the usual tier."));
  else {
    out.push(line("yes", found.tier ? `On the drug list, tier ${found.tier}` : "On the drug list, at no cost", found.tier ? `(${ROW_NAMES[`rx${found.tier}`]}).` : "as preventive care."));
    if (found.pa) out.push(line("maybe", "Prior authorization required.", `${esc(name)} covers this for some people, but your prescriber has to get approval first. If it's denied, you'd pay about ${full}.`));
    if (found.st) out.push(line("maybe", "Step therapy.", "You have to try another medicine first, unless the plan makes an exception."));
    if (found.ql) out.push(line("", "Quantity limit.", found.limit ? `The plan covers up to ${esc(found.limit.toLowerCase())}.` : "The plan caps how much it covers at a time."));
  }
  const stale = plan.drugs === "molina@2027" ? " Molina hadn't posted its 2027 list, so this is from October 2026." : "";
  let compare = "";
  if (it.twin) {
    const pair = [it, item(it.twin)].sort((a, b) => (a.kind === "brand") - (b.kind === "brand"));
    compare = `<table class="lines"><caption>Generic or brand</caption><tbody>${pair.map((d) => {
      const c = E.coverage(plan, d);
      const tags = c.out ? ["Not on list"] : [c.pa && "Prior auth", c.st && "Step therapy"].filter(Boolean);
      return `<tr><th scope="row">${d.id === it.id ? esc(d.name) : `<button type="button" class="link" data-item="${d.id}">${esc(d.name)}</button>`}${tags.map((t) => ` <span class="tag">${t}</span>`).join("")}</th><td>${usd(predict(d, d.price, plan, design).owe)}</td></tr>`;
    }).join("")}</tbody></table>`;
  }
  return `<ul class="ticks drug">${out.join("")}</ul>${compare}<p class="small muted">From ${listLink(plan, `${name}'s drug list`)}.${esc(stale)} Lists can change during the year.</p>`;
}

function drawPharmacy(it, plan, design) {
  const listed = E.asListed(plan, it);
  const { owe } = predict(it, it.price, plan, design);
  const saves = it.cash ? owe - it.cash : 0;
  $("where").innerHTML = `<div class="panel">
    <h2>Cheapest way to fill it</h2>
    <ul class="rows">
      <li><div class="clinic"><b>With your plan, in-network pharmacy</b><span class="amt">${usd(owe)}</span><small>${esc(listed.uncovered ? "not on the drug list" : describeRule(it.insulin ? { copay: E.INSULIN_CAP, ded: false } : listed.preventive ? { copay: 0, ded: false } : design.rules[listed.benefit]))}</small><small>30 days</small></div></li>
      ${it.cash ? `<li><div class="clinic"><b><a href="${esc(it.cash_url)}">Cost Plus Drugs</a>, paying cash</b><span class="amt">${usd(it.cash)}</span><small>By mail, shipping included. Doesn't count toward your deductible.</small><small>30 days</small></div></li>` : ""}
    </ul>
    <p>${saves >= 2 ? `Paying cash saves about ${usd(saves)} a fill.` : saves > -2 && it.cash ? "The two cost about the same." : it.cash ? "Your plan is the better deal." : it.any_generic ? "Pick your exact medicine to compare a cash price." : "No cash alternative on file for this one. Ask the pharmacist for a discount-card price."}</p>
    ${it.any_generic ? "" : `<label for="tier">Told something different? Set the tier</label>
    <select id="tier"><option value="">Use the plan's drug list</option>${[1, 2, 3, 4].map((t) => `<option value="${t}" ${it.tierSet && it.tier === t ? "selected" : ""}>Tier ${t}: ${ROW_NAMES[`rx${t}`]} (${describeRule(design.rules[`rx${t}`])})</option>`).join("")}</select>`}
    <p class="small muted" style="margin-top:14px">Insurers haven't published usable pharmacy prices, so we can't rank pharmacies. ${it.any_generic ? "" : "The plan price is the national average pharmacy cost plus a $10 dispensing fee."}</p>
  </div>`;
}

// ------------------------------------------------------------------------------ I'm choosing a plan

/** Care Apple Health would cover for someone who is or was recently pregnant. */
const PREGNANCY_CARE = new Set(["birth", "csection", "us_early", "us_20wk", "breast_pump"]);

/** Age of the adult who is or was recently pregnant, or null. With several adults, the person picks which one. */
function pregnantAdult() {
  if (!ui.pregnant) return null;
  const adults = parseAges().filter((a) => a >= 19);
  return adults.includes(ui.pregnantAge) ? ui.pregnantAge : adults[0] ?? null;
}

function drawPregnant() {
  const adults = [...new Set(parseAges().filter((a) => a >= 19))];
  $("pregnant-more").hidden = !ui.pregnant;
  $("pregnant-who").hidden = adults.length < 2;
  $("pregnant-hint").hidden = !ui.pregnancyEnded;
  $("pregnant-age").innerHTML = adults.map((a) => `<option ${a === pregnantAdult() ? "selected" : ""}>${a}</option>`).join("");
}

const household = () => ({ ages: parseAges(), income: state.income === "" ? null : Number(state.income), size: state.size, noFederal: ui.noFederal, pregnantAge: pregnantAdult(), pregnancyEnded: ui.pregnancyEnded });

const parseAges = () => state.ages.split(/[^0-9]+/).filter(Boolean).map(Number).filter((a) => a <= 120).slice(0, 12);

const starterOn = (name) => Object.keys(STARTERS[name]).every((id) => state.care[id]);

/** Examples stack: turning one off leaves anything another active example still needs. */
function toggleStarter(name) {
  const bundle = STARTERS[name];
  if (!starterOn(name)) {
    for (const [id, qty] of Object.entries(bundle)) state.care[id] = Math.max(state.care[id] || 0, qty);
    return Object.keys(bundle);
  }
  const others = Object.keys(STARTERS).filter((n) => n !== name && starterOn(n));
  for (const id of Object.keys(bundle)) {
    const needed = Math.max(0, ...others.map((n) => STARTERS[n][id] || 0));
    if (needed) state.care[id] = needed; else delete state.care[id];
  }
  return [];
}

/** Briefly light up the lines that just changed, so a tap visibly lands somewhere. */
function flash(ids) {
  for (const id of ids) $("cart").querySelector(`[data-line="${id}"]`)?.classList.add("flash");
}

function drawCart() {
  const list = Object.entries(state.care);
  $("care-count").textContent = list.length || "";
  for (const b of $("starters").querySelectorAll("[data-starter]")) b.setAttribute("aria-pressed", String(starterOn(b.dataset.starter)));
  $("cart").innerHTML = list.length
    ? list.map(([id, qty]) => `<li data-line="${id}"><span>${esc(items.get(id).name)}</span><span class="step"><button type="button" data-step="-1" data-id="${id}" aria-label="One fewer: ${esc(items.get(id).name)}">−</button><output aria-label="Times a year">${qty}</output><button type="button" data-step="1" data-id="${id}" aria-label="One more: ${esc(items.get(id).name)}">+</button></span></li>`).join("")
    : `<li class="muted">No care added. Plans are ranked by premium alone.</li>`;
}

const keepName = (k) => k.name || k.clinic;
const sameKeep = (a, b) => (a.npi ? a.npi === b.npi : !b.npi && a.clinic === b.clinic);
const isKept = (clinicName) => state.keep.some((k) => k.clinic === clinicName);

function toggleKeep(entry) {
  const at = state.keep.findIndex((k) => sameKeep(k, entry));
  if (at >= 0) state.keep.splice(at, 1); else state.keep.push(entry);
}

/** The doctor list is large, so fetch it only when someone starts looking. A failure retries on the next keystroke. */
let loadingDoctors = null;
function loadDoctors() {
  if (doctors || loadingDoctors) return;
  loadingDoctors = load("doctors").then((d) => { doctors = d; drawKeep(); }, () => {}).finally(() => { loadingDoctors = null; });
}

function drawKeep() {
  const root = $("keep");
  if (!root.querySelector("input")) {
    root.innerHTML = `<ul class="kept"></ul><label for="keep-q">Add a doctor, clinic, or hospital</label>
      <input id="keep-q" type="search" autocomplete="off" placeholder="Swedish, Polyclinic, or a doctor's name" /><ul class="options"></ul>
      <label class="check" id="keep-all-row"><input id="keep-all" type="checkbox" ${ui.keepAll ? "checked" : ""} /> Only show plans that cover all of them</label>`;
  }
  root.querySelector(".kept").innerHTML = state.keep.map((k, i) => `<li><span>✓ ${esc(keepName(k))}</span><button type="button" class="link" data-drop="${i}" aria-label="Remove ${esc(keepName(k))}">Remove</button></li>`).join("");
  $("keep-all-row").hidden = !state.keep.length;

  const words = ui.keepQuery.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const ready = words.join("").length >= 3;
  const hit = (text) => words.every((w) => text.toLowerCase().includes(w));
  const places = ready ? clinics.map((c, i) => ({ c, i })).filter(({ c }) => hit(c.n)).slice(0, 12) : [];
  const people = ready && doctors ? doctors.doctors.filter((d) => hit(d[1])).slice(0, 25) : [];
  const option = (data, on, name, detail) => `<li><button type="button" ${data} aria-pressed="${on}"><span>${esc(name)}${detail ? `<br /><small class="muted">${esc(detail)}</small>` : ""}</span><span class="mark">${on ? "✓ Added" : "+ Add"}</span></button></li>`;
  root.querySelector(".options").innerHTML = places.map(({ c, i }) => option(`data-keep="${i}"`, isKept(c.n), c.n, c.c)).join("")
    + people.map((d) => option(`data-keep data-npi="${d[0]}"`, state.keep.some((k) => k.npi === d[0]), d[1], doctors.places[d[2]])).join("")
    || (ready ? `<li class="muted small">${doctors ? "No match. Try just a last name, or the name on your bill." : "Looking up doctors…"}</li>` : "");
}

function helpLine(help, skip = []) {
  if (help.fpl === null) return ui.pregnant ? `<p class="note">Add your income above. People who are pregnant, or were in the past 12 months, can get free Apple Health at higher incomes than other adults.</p>` : "";
  const kids = help.kids ? `<p class="note">At this income, ${help.kids === 1 ? "your child" : `your ${help.kids} children`} under 19 likely qualif${help.kids === 1 ? "ies" : "y"} for <a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/children">Apple Health for Kids</a>, which is free or has a small monthly premium. ${help.nobodyLeft ? "The prices below are without financial help" : `These prices cover only the ${help.ages.length === 1 ? "adult" : "adults"}${help.pregnant ? ` who need${help.ages.length === 1 ? "s" : ""} a plan` : ""}`}.</p>` : "";
  const ended = ui.pregnancyEnded;
  const link = `<a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/pregnant-individuals">${ended ? "After-Pregnancy Coverage" : "Apple Health for pregnant individuals"}</a>`;
  const who = ended ? "The adult who was recently pregnant" : "The pregnant adult";
  const covers = ended
    ? "free Apple Health until 12 months after the month the pregnancy ended, even if they didn't have it while pregnant, whatever their immigration status. Apply any time before then. They'll need other coverage once it ends."
    : "free coverage for the pregnancy and 12 months after, whatever their immigration status, with no work rules. Apply any time.";
  const pregnant = help.pregnant ? `<p class="note"><b>${who} likely qualifies for ${link}:</b> ${covers} ${!help.nobodyLeft ? `These prices leave them out${skip.length ? ", along with the pregnancy care in your list" : ""}.` : "Check that before buying a plan. The prices below are without financial help."}</p>`
    : ui.pregnant && pregnantAdult() !== null ? `<p class="small">This income looks too high for ${link} (the limit is 215% of the poverty level${ended ? "" : ", counting the baby"}).</p>` : "";
  if (help.nobodyLeft) return pregnant + kids;
  return pregnant + kids + adultHelp(help);
}

function adultHelp(help) {
  if (help.noFederal) {
    const check = help.medicaid ? `<p class="note">At this income, check <a href="https://www.wahealthplanfinder.org">Washington Apple Health</a> first. If you qualify for it, you can't use these state savings.</p>` : "";
    return check + (help.stateAid
      ? `<p>Includes up to ${usd0(help.stateAid)} a month in state Cascade Care Savings on Cascade plans, Bronze included. No federal credits.</p>`
      : `<p>State Cascade Care Savings stop at 250% of the poverty level, so these are full prices.</p>`);
  }
  if (help.medicaid) {
    const adults = `<a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/individual-adults">Apple Health for Adults</a>`;
    const rules = `<a href="https://www.hca.wa.gov/assets/free-or-low-cost/hr1-work-requirements-and-renewals-fact-sheet.pdf">Work rules</a>`;
    return parseAges().some((a) => a < 14)
      ? `<p class="note">At this income you likely qualify for free coverage through ${adults}. ${rules} start January 1, 2027, but parents and caretakers of a child under 14 are exempt. The prices below are without financial help.</p>`
      : `<p class="note">At this income you may qualify for free coverage through ${adults}. ${rules} start January 1, 2027: most adults need at least $580 a month in household income, or 80 hours a month of work, school, or volunteering. Many people are exempt, including for health or disability. The prices below are without financial help.</p>`;
  }
  const parts = [];
  if (help.credit) parts.push(`an estimated ${usd0(help.credit)} monthly tax credit`);
  if (help.stateAid) parts.push(`up to ${usd0(help.stateAid)} a month in state Cascade Care Savings, on Cascade Silver and Gold plans only`);
  const csr = help.csr ? ` You also qualify for Silver ${help.csr} savings, which lower the deductible and copays on Silver plans only.` : "";
  if (parts.length) return `<p>Includes ${parts.join(" and ")}.${csr}</p>`;
  return `<p>${help.fpl > 400 ? "This income is above the limit for tax credits, so these are full prices." : "At this income and age, the benchmark plan is already considered affordable, so there's no tax credit."}</p>`;
}

function drawChoose() {
  save();
  drawCart();
  ui.peek = "";
  drawPregnant();
  const root = $("plans");
  const ages = parseAges();
  if (!ages.length) { root.innerHTML = `<div class="panel"><h2>Enter at least one age</h2><p>Premiums depend on the age of everyone you're covering.</p></div>`; return; }
  // Apple Health would pay for the pregnancy, so leave that care out of everyone else's plan.
  const covered = E.financialHelp(book.plans, household());
  const skip = covered.pregnant && !covered.nobodyLeft ? Object.keys(state.care).filter((id) => PREGNANCY_CARE.has(id)) : [];
  const basket = Object.entries(state.care).filter(([id]) => !skip.includes(id)).map(([id, qty]) => ({ item: item(id), qty }));
  const { help, rows: all } = E.rankPlans(book, basket, household(), { fees: care.facility, level: state.level, video: state.byVideo });
  const kept = state.keep.map((k) => ({ name: keepName(k), bits: k.npi ? k.in : clinics[clinicByName.get(k.clinic)].in }));
  const inLevel = all
    .filter((r) => !state.metal || r.plan.metal === state.metal)
    .map((r) => ({ ...r, help, kept: kept.map((k) => ({ ...k, how: covers(k.bits, net(r.plan)) })) }))
    .map((r) => ({ ...r, missing: r.kept.filter((k) => k.how !== "direct").length }));
  const keepsAll = inLevel.filter((r) => !r.missing);
  const fewest = Math.min(...inLevel.map((r) => r.missing));
  const rows = (!ui.keepAll ? inLevel : keepsAll.length ? keepsAll : inLevel.filter((r) => r.missing === fewest))
    .sort((a, b) => a[state.sort] - b[state.sort] || a.total - b.total);

  const head = `<div class="toolbar">
      <label>Sort by <select id="sort">${[["total", "Expected cost"], ["best", "Best-case cost"], ["worst", "Worst-case cost"], ["monthly", "Monthly premium"]].map(([v, t]) => `<option value="${v}" ${state.sort === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Level <select id="metal">${[["", "All"], ["Bronze", "Bronze"], ["Silver", "Silver"], ["Gold", "Gold"]].map(([v, t]) => `<option value="${v}" ${state.metal === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Clinics <select id="level">${[["low", "Low-priced"], ["mid", "Typical"], ["high", "High-priced"]].map(([v, t]) => `<option value="${v}" ${state.level === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    </div>`;
  if (!rows.length) { root.innerHTML = `${head}<div class="panel"><h2>No plans match</h2><p>Change the level to see more plans.</p></div>`; return; }

  const best = rows[0];
  const sortKey = state.sort === "monthly" ? "total" : state.sort;
  const reason = { total: "costs least for the year you described", best: "costs least if you use the lowest-priced clinics", worst: "costs least if you have a very bad year", monthly: "has the lowest monthly premium" }[state.sort];
  const family = ages.length > 1 && basket.length ? `<p class="small muted">Care is priced as if one person uses it all. Spread across a family, you may owe more because each person has their own deductible.</p>` : "";
  const shown = ui.morePlans ? rows : rows.slice(0, 8);

  ui.peek = `${planLabel(best.plan)} · ${usd0(best[sortKey])}`;
  drawPeek();
  root.innerHTML = `<div class="panel best">
      <h2>${esc(planLabel(best.plan))} ${reason}</h2>
      <p class="big">${usd0({ best: best.best, worst: best.worst }[state.sort] ?? best.total)} <span>${{ best: "best case for 2027", worst: "worst case for 2027" }[state.sort] || "for all of 2027"}</span></p>
      <p>${usd0(best.monthly)} a month in premiums, plus ${state.sort === "worst" ? `at most ${usd0(best.worst - best.premium)}` : `about ${usd0(state.sort === "best" ? best.best - best.premium : best.care)}`} for care.${rows.length > 1 ? ` The most expensive match costs ${usd0(Math.max(...rows.map((r) => r[sortKey])) - best[sortKey])} more.` : ""}</p>
      ${best.videoSaves >= 1 ? `<p class="note">Counts on video visits. The price is for ${videoWith(best.plan)}. In person, this care would cost about ${usd0(best.videoSaves)} more. Uncheck video visits to compare without them.</p>` : ""}
      ${unlisted(best.run).length ? `<p class="note">This plan's drug list leaves out ${esc(unlisted(best.run).map((l) => l.item.name).join(" and "))}. The price includes paying for it in full.</p>` : ""}
      ${kept.length && ui.keepAll && !keepsAll.length ? `<p class="note">No ${state.metal || ""} plan covers all ${kept.length} of your doctors and clinics. These cover the most: ${kept.length - fewest} of ${kept.length}.</p>` : ""}
      ${helpLine(help, skip)}${family}
    </div>${head}
    <p class="small muted">Estimates from what you entered, not a recommendation. Confirm premiums, benefits, and your doctors before you enroll.</p>
    ${shown.map(planRow).join("")}
    ${rows.length > shown.length ? `<button type="button" class="link" data-all>Show all ${plural(rows.length, "plan")}</button>` : ""}
    <p class="small muted">Best case prices your care at the lowest-priced clinics. Worst case is a year of premiums plus the plan's out-of-pocket limit: the most you'd pay for in-network care.</p>
    <div class="panel" style="margin-top:16px"><p>Ready to enroll? Final prices and sign-up are on <a href="https://www.wahealthplanfinder.org">Washington Healthplanfinder</a>.</p><button type="button" class="link" id="share">Copy a link to this comparison</button> <span id="share-done" role="status" class="small muted"></span></div>`;
}

/** On small screens the results sit below the form, so keep the current winner in view. */
function drawPeek() {
  $("peek").hidden = !ui.peek || ui.plansSeen || state.mode !== "choose";
  $("peek").innerHTML = `<span>${esc(ui.peek || "")}</span><b>See plans ↓</b>`;
}

/** Why a plan doesn't get state savings the household otherwise qualifies for. */
function savingsNote({ plan, monthly, savings, help }) {
  if (!help.stateAid || savings.state || monthly === 0) return "";
  const why = plan.metal === "Catastrophic" || plan.metal === "Bronze" ? (help.noFederal ? "only Cascade plans qualify" : "with federal credits, only Cascade Silver and Gold plans qualify")
    : !plan.standard ? "only Cascade plans qualify"
    : `${carrier(plan.carrier).name} doesn't offer a Cascade Bronze plan, which the state requires of insurers`;
  return `<p class="small muted">No Cascade Care Savings here: ${esc(why)}.</p>`;
}

/** Medicines in the basket this plan's drug list leaves out. */
const unlisted = (run) => run.lines.filter((l) => l.item.uncovered);

function drugTags({ found, uncovered, insteadOf }) {
  const tags = [insteadOf && `Instead of ${insteadOf.name.split(" ")[0]}`, uncovered && "Not on drug list", found?.pa && "Prior auth", found?.st && "Step therapy", (found?.unsure || found?.other) && "Check drug list"];
  return tags.filter(Boolean).map((t) => ` <span class="tag">${esc(t)}</span>`).join("");
}

function planRow(r) {
  const { plan, design, run } = r;
  const tags = [plan.metal, plan.hsa && "HSA-eligible"].filter(Boolean).join(" · ");
  const fig = (label, n, cls = "") => `<div class="fig ${cls}"><small>${label}</small>${usd0(n)}</div>`;
  const notes = [design.stale, plan.csr === "unknown" && r.design === book.designs[plan.design] && state.income !== "" ? "If your income qualifies for Silver savings, this plan's costs would be lower than shown." : ""].filter(Boolean);
  return `<details class="plan"><summary>
      <div><b>${esc(planLabel(plan))}</b><br /><span class="small muted">${esc(tags)}${r.kept.length ? ` · ${r.missing ? `keeps ${r.kept.length - r.missing} of ${r.kept.length}` : r.kept.length > 1 ? `keeps all ${r.kept.length}` : "keeps yours"}` : ""}${r.savings.state >= 1 ? ` <span class="tag">State savings</span>` : ""}${r.videoSaves >= 1 ? ` <span class="tag">Video saves ${usd0(r.videoSaves)}</span>` : ""}${unlisted(run).length ? ` <span class="tag warn">${unlisted(run).length === 1 ? `${esc(unlisted(run)[0].item.name.split(" ")[0])} not covered` : `${unlisted(run).length} medicines not covered`}</span>` : ""}</span></div>
      ${fig("Premium/mo", r.monthly)}${fig("Your care", r.care)}${fig("Best case", r.best)}${fig("Expected", r.total, "total")}${fig("Worst case", r.worst)}
    </summary><div class="body">
      <p class="small">Deductible ${usd0(design.deductible)}${design.rx_deductible ? ` (plus ${usd0(design.rx_deductible)} for drugs)` : ""} · Out-of-pocket limit ${usd0(design.oop_max)} · <a href="${esc(design.source)}">Benefit summary</a></p>
      ${r.savings.credit || r.savings.state ? `<table class="lines"><caption>Monthly premium</caption><tbody>
        <tr><th scope="row">Full price</th><td>${usd(r.savings.full)}</td></tr>
        ${r.savings.credit ? `<tr><th scope="row">Federal tax credit</th><td>−${usd(r.savings.credit)}</td></tr>` : ""}
        ${r.savings.state ? `<tr><th scope="row">Cascade Care Savings</th><td>−${usd(r.savings.state)}</td></tr>` : ""}
        <tr class="total"><th scope="row">You pay</th><td>${usd(r.monthly)}</td></tr></tbody></table>` : ""}
      ${savingsNote(r)}
      ${run.lines.length ? `<table class="lines"><caption>Care</caption><tbody>${run.lines.map((l) => `<tr><th scope="row">${esc(l.item.name)} <span class="muted">×${l.qty}</span>${l.item.video ? ` <span class="tag">Video</span>` : ""}${drugTags(l.item)}</th><td>${usd(l.owe)}</td></tr>`).join("")}<tr class="total"><th scope="row">Your share of care</th><td>${usd(run.owe)}</td></tr></tbody></table>` : ""}
      ${r.videoSaves >= 1 ? `<p class="small">The video price is for ${videoWith(plan)}. This assumes every visit tagged Video can be done that way.</p>` : ""}
      ${run.lines.some((l) => l.item.found) ? `<p class="small">Medicines use ${listLink(plan, "this plan's drug list")}. Prior auth means the insurer has to approve it first. Anything not on the list is at full price and doesn't count toward your limits.</p>` : ""}
      ${r.kept.length ? `<h3 style="margin-top:14px">Your doctors and clinics</h3><ul class="ticks">${r.kept.map((k) => `<li class="${k.how === "direct" ? "yes" : "no"}">${esc(k.name)}${k.how === "direct" ? "" : ` <span class="muted">${{ bluecard: "BlueCard only, check Regence's directory", referral: "only with a Kaiser referral" }[k.how] || "not listed"}</span>`}</li>`).join("")}</ul>` : ""}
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
    <li><strong>Medicines</strong> use each plan's own drug list for its tier, prior authorization, step therapy, and quantity limits. Prices are the national average pharmacy cost, for both generics and brands.</li>
    <li><strong>2026 and 2027</strong> use the same price files, the latest insurers have published. Contracts often change in January, so 2027 prices may shift.</li>
    <li><strong>Tax credits</strong> use the 2027 IRS table. Healthplanfinder makes the final decision.</li>
    <li><strong>Cascade Care Savings</strong> is state help for incomes up to 250% of the poverty level, after federal credits: up to $35 a month per adult, or $20 above 200%. It applies to Cascade Silver and Gold plans, but not Wellpoint's. People who can't get federal credits may get up to $185 each instead, and can also use it on Cascade Bronze. Some reasons for not getting credits, such as having an affordable job-based plan, rule out the state savings too.</li>
  </ul>
  <h3>Where it can be wrong</h3>
  <ul>
    <li>Video savings count only what an insurer's documents spell out. Most free video care is for urgent needs; few plans include free therapy.</li>
    <li>Drug lists are read from insurers' PDFs and can change during the year. Prior authorization means it might be approved, not that it will be.</li>
    <li>Real visits can include extra codes, such as a lab test or a longer appointment.</li>
    <li>Hospital fees for emergencies, births, and procedures are county-wide estimates, not one hospital's price.</li>
    <li>We mark whole hospital systems. Some of their sites are freestanding and don't charge a facility fee; ask about the exact address.</li>
    <li>Rate files sometimes list providers who aren't in a plan's network. We remove the hospital systems an insurer's own list leaves out, where it publishes one, but always confirm before you book.</li>
    <li>Data is thin for some insurers. UnitedHealthcare and CHPW publish few local prices, so more of their estimates borrow from other insurers.</li>
    <li>Out-of-network care isn't covered by these plans except in emergencies, and isn't estimated here.</li>
  </ul>`;
}

function drawMode() {
  for (const b of document.querySelectorAll("[data-mode]")) b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode));
  $("have").hidden = state.mode !== "have";
  $("choose").hidden = state.mode !== "choose";
  if (state.mode === "have") { drawPeek(); drawHave(); } else { drawKeep(); drawChoose(); }
}

function fillInputs() {
  const now = mine();
  const { plans } = books[state.year];
  for (const b of document.querySelectorAll("#year [data-year]")) b.setAttribute("aria-pressed", String(Number(b.dataset.year) === state.year));
  $("plan").innerHTML = meta.carriers.filter((c) => plans.some((p) => p.carrier === c.id)).map((c) => `<optgroup label="${esc(c.full)}">${plans.filter((p) => p.carrier === c.id).sort((a, b) => a.name.localeCompare(b.name)).map((p) => `<option value="${p.id}">${esc(c.name)} ${esc(p.name)}</option>`).join("")}</optgroup>`).join("");
  $("plan").value = now.plan;
  $("csr").value = now.csr;
  $("paid").value = now.paid || "";
  $("met").value = now.met ?? "";
  $("met-field").open = now.met !== null;
  $("zip").value = state.zip;
  $("ages").value = state.ages;
  $("income").value = state.income;
  $("size").value = state.size;
  $("video").checked = state.byVideo;
}

function wire() {
  document.querySelector(".modes").addEventListener("click", (e) => {
    const mode = e.target.closest("[data-mode]")?.dataset.mode;
    if (mode) { state.mode = mode; drawMode(); }
  });
  $("plan").addEventListener("change", (e) => { setMine({ plan: e.target.value }); $("year-note").textContent = ""; if (myPlan().plan.csr !== "standard") { setMine({ csr: "" }); $("csr").value = ""; } drawHave(); });
  $("csr").addEventListener("change", (e) => { setMine({ csr: e.target.value }); drawHave(); });
  const dollars = (e) => Math.max(0, Number(e.target.value) || 0);
  $("paid").addEventListener("input", (e) => { setMine({ paid: dollars(e) }); drawHave(); });
  $("met").addEventListener("input", (e) => { setMine({ met: e.target.value === "" ? null : dollars(e) }); drawHave(); });
  $("have").addEventListener("click", (e) => {
    const year = Number(e.target.closest("[data-year]")?.dataset.year);
    if (!year || year === state.year) return;
    state.year = year;
    if (!state.mine[year]) {
      // Start from the same plan if it's sold in both years, or the insurer's same-named one.
      const was = myPlan(year === 2026 ? 2027 : 2026).plan;
      const same = planById(was.id, year) || books[year].plans.find((p) => p.carrier === was.carrier && p.name === was.name);
      $("year-note").textContent = same ? "" : `${carrier(was.carrier).name} doesn't sell ${was.name} in King County for ${year}. Choose a ${year} plan.`;
      if (same) setMine({ plan: same.id }, year);
    } else $("year-note").textContent = "";
    fillInputs(); drawHave();
    if (!$("year").contains(document.activeElement)) $("plan").focus();
  });
  $("zip").addEventListener("input", (e) => { state.zip = e.target.value.trim(); if (!zips[state.zip]) ui.miles = ""; drawHave(); });
  $("eob").addEventListener("click", (e) => {
    const id = e.target.closest("[data-item]")?.dataset.item; // the generic or brand twin
    if (!id) return;
    state.item = id;
    drawOptions("have");
    drawHave().then(() => { $("eob").setAttribute("tabindex", "-1"); $("eob").focus({ preventScroll: true }); });
  });
  $("where").addEventListener("input", (e) => { if (e.target.id === "clinic-q") { ui.clinicQuery = e.target.value; ui.moreClinics = 0; drawHave(); } });
  $("where").addEventListener("change", (e) => {
    if (e.target.id === "bluecard") { state.blueCard = e.target.checked; drawHave().then(() => $("bluecard")?.focus()); }
    if (e.target.id === "miles") { ui.miles = e.target.value; drawHave(); }
    if (e.target.id === "tier") { if (e.target.value) state.tier[state.item] = Number(e.target.value); else delete state.tier[state.item]; drawHave().then(() => $("tier").focus()); }
  });
  $("where").addEventListener("click", (e) => {
    const id = e.target.closest("[data-clinic]")?.dataset.clinic;
    if (id) { const i = Number(id); const { n } = clinics[i]; state.clinic = state.clinic === n ? null : n; drawHave().then(() => document.querySelector(`[data-clinic="${i}"]`)?.focus()); }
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
  $("video").addEventListener("change", (e) => { state.byVideo = e.target.checked; drawChoose(); });
  $("pregnant").addEventListener("change", (e) => { ui.pregnant = e.target.checked; drawChoose(); });
  $("pregnant-when").addEventListener("change", (e) => { ui.pregnancyEnded = e.target.value === "ended"; drawChoose(); });
  $("pregnant-age").addEventListener("change", (e) => { ui.pregnantAge = Number(e.target.value); drawChoose(); });
  $("no-federal").addEventListener("change", (e) => { ui.noFederal = e.target.checked; drawChoose(); });
  $("starters").innerHTML = [...Object.keys(STARTERS), ].map((n) => `<button type="button" class="chip big" data-starter="${n}" aria-pressed="false">${n}</button>`).join("") + `<button type="button" class="link" data-clear>Clear all</button>`;
  $("starters").addEventListener("click", (e) => {
    const name = e.target.closest("[data-starter]")?.dataset.starter;
    if (name) { const changed = toggleStarter(name); drawOptions("choose"); drawChoose(); flash(changed); }
    if (e.target.closest("[data-clear]")) { state.care = {}; drawOptions("choose"); drawChoose(); }
  });
  $("cart").addEventListener("click", (e) => {
    const b = e.target.closest("[data-step]");
    if (!b) return;
    const { id, step } = b.dataset;
    const qty = Math.min(365, (state.care[id] || 0) + Number(step));
    if (qty > 0) state.care[id] = qty; else delete state.care[id];
    drawOptions("choose"); drawChoose(); flash([id]);
    $("cart").querySelector(`[data-id="${id}"][data-step="${step}"]`)?.focus();
  });
  $("keep").addEventListener("input", (e) => { if (e.target.id === "keep-q") { ui.keepQuery = e.target.value; loadDoctors(); drawKeep(); } });
  $("keep").addEventListener("click", (e) => {
    const add = e.target.closest("[data-keep]");
    const drop = e.target.closest("[data-drop]");
    if (add) {
      const { keep, npi } = add.dataset;
      if (npi) { const d = doctors.doctors.find((x) => x[0] === npi); toggleKeep({ npi, name: d[1], in: d[3] }); }
      else toggleKeep({ clinic: clinics[Number(keep)].n });
    } else if (drop) state.keep.splice(Number(drop.dataset.drop), 1);
    else return;
    drawKeep(); drawChoose();
    if (add) $("keep-q").focus();
  });
  $("keep").addEventListener("change", (e) => { if (e.target.id === "keep-all") { ui.keepAll = e.target.checked; drawChoose(); } });
  $("keep").addEventListener("focusin", (e) => { if (e.target.id === "keep-q") loadDoctors(); });
  new IntersectionObserver(([seen]) => { ui.plansSeen = seen.isIntersecting; drawPeek(); }).observe($("plans"));
  $("plans").addEventListener("change", (e) => { if (["sort", "metal", "level"].includes(e.target.id)) { const { id } = e.target; state[id] = e.target.value; drawChoose(); $(id).focus(); } });
  $("plans").addEventListener("click", async (e) => {
    const use = e.target.closest("[data-use]")?.dataset.use;
    if (use) {
      const { csr } = E.financialHelp(book.plans, household());
      state.year = 2027; setMine({ plan: use, csr: (planById(use).csr === "standard" && csr) || "", paid: 0, met: null });
      state.clinic = null; state.mode = "have";
      const first = Object.keys(state.care)[0];
      if (first) state.item = first;
      fillInputs(); drawOptions("have"); drawMode(); scrollTo({ top: 0, behavior: "smooth" });
    }
    if (e.target.closest("[data-all]")) { ui.morePlans = true; drawChoose(); }
    if (e.target.id === "share") {
      const { mode, ages, income, size, care: list, keep, sort, metal, level, byVideo } = state;
      const link = `${location.href.split("#")[0]}#${encodeURIComponent(JSON.stringify({ mode, ages, income, size, care: list, keep, sort, metal, level, byVideo }))}`;
      try { await navigator.clipboard.writeText(link); $("share-done").textContent = "Copied. The link includes the ages, income, and care you entered."; } catch { location.hash = link.split("#")[1]; $("share-done").textContent = "Copy the address from your browser's address bar."; }
    }
  });
}

try {
  let clinicRows;
  [books, care, clinicRows, zips, meta] = await Promise.all(["plans", "services", "clinics", "zips", "meta"].map(load));
  book = books[2027]; // the only year still for sale
  clinics = clinicRows;
  clinicByName = new Map(clinics.map((c, i) => [c.n, i]));
  carrierIndex = Object.fromEntries(meta.carriers.map((c, i) => [c.id, i]));
  items = new Map([...care.services, ...care.drugs].map((it) => [it.id, it]));
  for (const it of care.drugs) if (it.twin) it.twinItem = items.get(it.twin);
  let raw = null;
  try { raw = location.hash.startsWith("#%7B") ? JSON.parse(decodeURIComponent(location.hash.slice(1))) : JSON.parse(localStorage.getItem(STORE)); } catch { /* a broken link or blocked storage just means defaults */ }
  restore(raw);
  ui.group.have = items.get(state.item).group;
  $("status").hidden = true;
  fillInputs(); drawPicker("have"); drawPicker("choose"); drawAbout(); wire(); drawMode();
} catch (err) {
  console.error(err);
  $("status").textContent = "Prices didn't load. Check your connection and reload the page.";
}
