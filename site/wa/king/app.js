import { quick, groups, examples, yearLabels, searchExamples, CareExamples, restoreExamples } from "./examples.js";
import { complaintGuide, complaintSummary } from "./complaints.js";
import { areaInfo, areaResults, areaLeads, travelDestinations, matchesTravel, travelStates } from "./areas.js";
import { appealRoute } from "./appeals.js";
import { finderMatch, listed, localStores, searchStores, storeKey, storeLabel } from "./pharmacies.js";
import { breastBenefit, breastLaw, colonLaw, directory, isCascadeSelect, pharmacyLeads, pharmacyRoutes, planHighlights, regenceVideoBenefit, topics } from "./coverage.js";
import { comparisonData, householdError, parseAges } from "./inputs.js";
import * as E from "./engine.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
const usd0 = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

const ambetterSource = "https://www.ambetterhealth.com/en/wa/json-file-directory/";
const STORE = "benefitpredict.wa.king.v2";
// Only the original King County calculator may inherit the old opt-in settings.
try {
  const previous = localStorage.getItem("benefitpredict.v2");
  if (previous !== null) {
    if (localStorage.getItem(STORE) === null) localStorage.setItem(STORE, previous);
    localStorage.removeItem("benefitpredict.v2");
  }
} catch { /* Storage may be blocked or full. */ }
let careExamples;

/** Open enrollment runs November 1 to January 15, when most visitors are picking a plan. */
function enrolling(now = new Date()) {
  const month = now.getMonth() + 1;
  return month >= 11 || (month === 1 && now.getDate() <= 15);
}

let state = {
  byVideo: true, rewards: false, blueCard: false,  mode: enrolling() ? "choose" : "have", year: new Date().getFullYear() < 2027 ? 2026 : 2027, mine: {}, zip: "", item: "mri_knee", clinic: null, tier: {},
  ages: "40", income: "", size: 1, care: { ...quick["Mostly healthy"] }, keep: [], travel: [], listedOnly: false, includeFinders: false, sort: "total", metal: "", level: "mid",
};
// Session controls. Only the pregnancy selection can be saved locally.
const ui = { group: { have: "", choose: "" }, query: { have: "", choose: "" }, clinicQuery: "", miles: "", moreClinics: 0, morePlans: false, keepQuery: "", keepAll: true, noFederal: false, pregnant: false, pregnantAge: null, pregnancyEnded: false };
let books, book, destinations, care, items, clinics, clinicByName, zips, meta, carrierIndex;
let pharmacies, stores, finders, areas, leads, complaints;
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

let remember = false;
function storeDetails() {
  const pregnancy = ui.pregnant ? { age: pregnantAdult(), ended: ui.pregnancyEnded } : undefined;
  const grouping = careExamples.snapshot();
  localStorage.setItem(STORE, JSON.stringify({ ...state, remember: true, pregnancy, grouping }));
}

function save() {
  if (!remember) return;
  try { storeDetails(); } catch { /* private browsing: just don't remember */ }
}

/** Only accept known keys with sane values, since links can be edited by hand. */
function restore(raw) {
  if (!raw || typeof raw !== "object") return;
  const next = { ...state };
  for (const key of Object.keys(state)) if (raw && key in raw && (raw[key] !== null && (typeof raw[key] === typeof state[key] || state[key] === null))) next[key] = raw[key];
  if (raw && typeof raw.plan === "string" && !raw.mine) next.mine = { 2027: { plan: raw.plan, csr: raw.csr, spent: raw.spent } }; // saved before 2026 was added
  next.travel = travelStates(next.travel, destinations);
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
  if (!["have", "choose", "save"].includes(next.mode)) next.mode = "have";
  if (!["low", "mid", "high"].includes(next.level)) next.level = "mid";
  next.byVideo = next.byVideo !== false;
  next.blueCard = next.blueCard === true;
  if (!["total", "best", "worst", "monthly"].includes(next.sort)) next.sort = "total";
  if (!["Bronze", "Silver", "Gold", "Catastrophic"].includes(next.metal)) next.metal = "";
  if (!Number.isFinite(Number(next.income))) next.income = "";
  next.size = Math.min(12, Math.max(1, Number(next.size) || 1));
  next.care = Object.fromEntries(Object.entries(next.care || {}).filter(([id, n]) => items.has(id) && Number.isFinite(n) && n >= 1).map(([id, n]) => [id, Math.min(365, Math.round(n))]));
  // The old "Mostly healthy" example assumed an antidepressant; swap it for the generic placeholder.
  if (JSON.stringify(next.care) === '{"physical":1,"pcp":2,"panel":1,"rx_sertraline":12}') next.care = { ...quick["Mostly healthy"] };
  next.tier = Object.fromEntries(Object.entries(next.tier || {}).filter(([id, t]) => items.has(id.split(":")[2]) && [1, 2, 3, 4].includes(t)));
  // Saved by name, not position: positions change whenever the data is rebuilt.
  if (!clinicByName.has(next.clinic)) next.clinic = null;
  next.keep = (Array.isArray(next.keep) ? next.keep : []).filter(k => k?.pharmacy ? stores.has(k.pharmacy) : (typeof k?.npi === "string" && typeof k.name === "string" && Number.isInteger(k.in)) || clinicByName.has(k?.clinic));
  if (!next.keep.some(k => k.pharmacy)) next.listedOnly = false;
  state = next;
}

/** The service or drug, with any drug tier the person corrected. */
const tierKey = id => `${state.year}:${mine().plan}:${id}`;
function item(id) {
  const it = items.get(id);
  const tier = state.mode === "have" && state.tier[tierKey(id)];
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
    <ul class="options"></ul>
    <button class="link" type="button" data-drug-rules="">Compare drug rules across plans</button>`;
  root.querySelector("input").addEventListener("input", (e) => { ui.query[where] = e.target.value; drawOptions(where); });
  root.addEventListener("click", (e) => {
    const group = e.target.closest("[data-group]")?.dataset.group;
    if (group) {
      ui.group[where] = !ui.query[where] && ui.group[where] === group ? "" : group;
      ui.query[where] = $(`${where}-q`).value = "";
      drawOptions(where);
    }
    const id = e.target.closest("[data-item]")?.dataset.item;
    if (!id) return;
    if (where === "have") {
      state.item = id; state.clinic = null; ui.clinicQuery = ""; ui.moreClinics = 0;
      drawOptions(where); drawHave();
      if (matchMedia("(max-width: 900px)").matches) $("eob").scrollIntoView({ behavior: "smooth" });
    } else {
      state.care[id] = Math.min(365, (state.care[id] || 0) + 1);
      careExamples.edit(id, state.care[id]);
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
  const plan = where === "have" ? myPlan().plan : null;
  const matches = found.filter(it => it.on);
  root.querySelector("[data-drug-rules]").dataset.drugRules = matches.length === 1 ? matches[0].id : "";
  const restriction = it => {
    const rule = plan && E.coverage(plan, it);
    return rule?.out ? drugTag("Not on drug list") : rule?.pa ? drugTag("Preapproval required") : "";
  };
  const picked = (id) => (where === "have" ? state.item === id : Boolean(state.care[id]));
  list.innerHTML = found.length
    ? found.map((it) => `<li><button type="button" data-item="${it.id}" aria-pressed="${picked(it.id)}"><span>${esc(it.name)}${restriction(it)}</span>${where === "choose" ? `<span class="mark">${state.care[it.id] ? `✓ ${state.care[it.id]}` : "+ Add"}</span>` : ""}</button></li>`).join("")
    : query ? `<li class="muted small">Nothing matches “${esc(query)}” yet. Try a simpler word, or browse a category above.</li>` : "";
  if (/vaccin|immuni[sz]|flu shot|travel shot|shingles shot|tetanus shot/i.test(query)) {
    if (!found.length) list.innerHTML = "";
    list.insertAdjacentHTML("afterbegin", '<li><button type="button" class="link" data-guide="preventive" data-topic="vaccines">Check routine and travel vaccine coverage →</button></li>');
  }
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
    case "breastExam": return "This assumes a covered in-network diagnostic mammogram to evaluate an abnormal finding.";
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
  const token = ++drawToken;
  const { plan, design } = myPlan();
  const it = item(state.item);
  const key = state.year + ":" + plan.id;
  if (ui.benefitKey !== key) {
    ui.benefitKey = key;
    $("my-benefits").innerHTML = highlightPreview(plan, state.year) + areaPreview(plan, state.year) +
      `<button type="button" class="link small" data-guide="complaints" data-for-plan="${plan.id}">Insurer complaints and preapprovals</button>`;
  }
  if (ui.pickerPlan !== plan.drugs) {
    ui.pickerPlan = plan.drugs;
    drawOptions("have");
  }
  $("csr-field").hidden = plan.csr !== "standard";
  $("zip-hint").textContent = state.zip && !zips[state.zip] ? "Use a King County ZIP to filter by distance." : "";
  const { paid, met } = mine();
  const error = !$("paid").validity.valid || !$("met").validity.valid
    ? "Enter nonnegative amounts for spending and deductible."
    : met > paid ? "Deductible met can’t exceed what you’ve paid. Check both amounts." : "";
  $("spending-error").hidden = !error;
  $("spending-error").textContent = error;
  if (error) {
    $("standing").textContent = $("eob").textContent = $("where").textContent = "";
    return;
  }
  save();
  drawStanding(design);

  let table = null;
  let failed = false;
  if (it.clinics) {
    try { table = await clinicPrices(it.id); } catch { failed = true; }
    if (token !== drawToken) return; // something newer is already drawing
  }
  const prices = (table || []).map((r) => ({ i: r[0], ...rateFor(r, net(plan)) })).filter((r) => r.price);
  const chosen = prices.find((r) => clinics[r.i].n === state.clinic && (!r.blueCard || state.blueCard));
  if (!chosen && !failed && state.clinic) { state.clinic = null; save(); }
  drawEob(it, plan, design, chosen);
  if (it.group === "rx") drawPharmacy(it, plan, design);
  else drawClinics(it, plan, design, prices, failed);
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

function videoTerms(plan, showScope = true) {
  const v = plan.virtual;
  const benefit = regenceVideoBenefit(plan);
  if (benefit) return `${showScope ? benefit.detail + " " : ""}Use <a href="${esc(benefit.source)}">any in-network provider offering video</a>, including ${esc(v.by)}.`;
  if (v.any_provider) return `The lower video price applies only to primary care with <a href="${esc(v.source)}">an in-network provider offering video</a>, including ${esc(v.by)}.`;
  return `The video price applies only to visits through <a href="${esc(v.source)}">${esc(v.by)}</a>.`;
}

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
    ${approvalNotice(plan, [it])}
    ${it.id === "mammo_dx" ? breastNote(plan) : ""}
    ${it.group !== "rx" && (it.preventive || topics.some(t => t[4].split(" ").includes(it.id))) ? `
      <div class="prevention-tip">${it.preventive ? "This estimate assumes you qualify for preventive coverage at an in-network provider." : "The reason for the visit can affect your cost."}
      <button type="button" class="link" data-guide="preventive">Check preventive benefits</button></div>` : ""}
    ${claims.map((c, i) => claimTable(c, design, titles[i])).join("")}
    ${video === null ? `<p class="owe"><span>You'd owe</span><strong>${usd(owe)}</strong></p>` : `<div class="either">
      <p class="owe"><span>You'd owe in person</span><strong>${usd(owe)}</strong></p>
      <p class="owe video"><span>You'd owe by video</span><strong>${usd(video)}</strong></p>
    </div>
    <p>${videoTerms(plan)} Everything else on this page is for an in-person visit.</p>`}
    ${free ? `<p>${regenceVideoBenefit(plan) ? videoTerms(plan) : `${esc(carrier(plan.carrier).name)}'s own virtual care service is free on this plan.`}</p>` : [...new Set(claims.map((c) => explain(c, design, it.group === "rx")))].map((t) => `<p>${esc(t)}</p>`).join("")}
    ${it.tierSet ? '<p class="note">This bill uses your tier override for this plan and year. The published drug list is shown below.</p>' : ""}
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
    <button type="button" class="appeal-link" data-appeal aria-haspopup="dialog">Wrong bill or denied claim? <span>See what to do →</span></button>
    <p class="small" style="margin:12px 0 0"><a href="${esc(plan.source || design.source)}">Official benefit summary</a>${plan.source || design.source.includes(plan.id) || plan.design === plan.id ? "" : " (standard design, the same at every insurer)"} · <a href="https://github.com/timothycrosley/benefitpredict/issues/new?template=wrong-estimate.yml">Report a site error (public)</a></p>
  </article>`;
}

/** The year-end question: is this cheaper now, or after the deductible starts over? */
function nextYear(it, owe, inPerson = false) {
  if (state.year !== 2026) return "";
  const reset = "Your deductible and out-of-pocket limit start over on January 1, 2027.";
  if (!state.mine[2027]) return `<p class="small">${reset} <button type="button" class="link" data-year="2027">Pick your 2027 plan</button> to compare.</p>`;
  const { plan, design } = myPlan(2027);
  const next = items.get(it.id);
  const later = E.sum(predict(next, E.priceFor(next, net(plan)), plan, design, { paid: 0, met: null }).claims, "owe");
  const gap = later - owe;
  return `<div class="later"><p><b>If you wait until January:</b> about ${usd(later)}${inPerson ? " in person" : ""} on ${esc(planLabel(plan))}${gap > 1 ? `, ${usd(gap)} more than now` : gap < -1 ? `, ${usd(-gap)} less than now` : ", about the same"}.</p><p class="small muted">${reset} The January figure uses that plan's typical price.${E.coverage(plan, next)?.pa ? " Preapproval required for that plan." : ""}</p></div>`;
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
    ${zips[state.zip] ? "" : `<p class="hint">Enter a King County ZIP code above to filter by distance.</p>`}
    <ul class="rows">${shown.slice(0, 12 + ui.moreClinics).map((r) => {
      const c = r.clinic;
      const place = c.ships ? "Ships to you" : [r.site?.city || c.c, r.far !== null ? `${r.far < 1 ? "under 1" : Math.round(r.far)} mi` : ""].filter(Boolean).join(" · ");
      return `<li><button type="button" class="clinic" data-clinic="${r.i}" aria-pressed="${state.clinic === c.n}"><b>${esc(c.n)}${r.yours ? ` <span class="tag">Yours</span>` : ""}${r.blueCard ? ` <span class="tag">BlueCard</span>` : ""}${r.est ? ` <span class="tag">Estimated</span>` : ""}${plan.carrier === "kaiser" && !covers(c.in, "kaiser")?.startsWith("direct") ? ` <span class="tag">Referral</span>` : ""}${c.h ? ` <span class="tag warn">Hospital</span>` : ""}</b><span class="amt">${usd(r.owe)}</span><small>${esc(place)}</small><small>${r.fee >= 1 ? `with ~${usd0(r.fee)} hospital fee` : Math.abs(r.owe - r.price) < 0.01 ? "full price" : `price ${usd(r.price)}`}</small></button></li>`;
    }).join("")}</ul>
    ${shown.length ? "" : near.length ? `<p>No match for “${esc(ui.clinicQuery)}”. It may be out of network, or ${esc(name)} may not list its price.</p>` : ""}
    ${offNetwork(plan.carrier, ui.clinicQuery)}${cardToggle}
    ${shown.length > 12 + ui.moreClinics ? `<button type="button" class="link" data-more>Show more (${(shown.length - 12 - ui.moreClinics).toLocaleString("en-US")} left)</button>` : ""}
    ${shown.some((r) => r.blueCard) ? `<p class="small muted" style="margin:10px 0 0"><span class="tag">BlueCard</span> ${blueCardNote(it)} See <a href="${esc(areaInfo(areas, plan, state.year)?.source || carrier(plan.carrier).find)}">Regence's network</a>.</p>` : ""}
    ${plan.carrier === "kaiser" ? `<p class="note">Kaiser mostly uses its own clinics and covers outside specialists only with a referral. Start with Kaiser; don't book a place tagged Referral on your own.</p>` : ""}
    <p class="small muted" style="margin:10px 0 0">A listed price isn't proof a clinic is taking patients or is in your exact network. Confirm in ${find}.</p>
  </div>`;
  if (active === "clinic-q") { $("clinic-q").focus(); $("clinic-q").setSelectionRange(caret, caret); }
}

const listLink = (plan, text) => `<a href="${esc(care.lists[plan.drugs])}">${esc(text)}</a>`;

function breastNote(plan) {
  const { noCharge, source } = breastBenefit(plan);
  return `<p class="note">${noCharge ? "Qualifying diagnostic mammograms can have no cost sharing even though they’re diagnostic." : "This HSA plan estimate uses ordinary imaging charges and may be too high. Ask the insurer what applies to a qualifying diagnostic mammogram."} <a href="${source}" target="_blank" rel="noopener noreferrer">Coverage rules ↗</a></p>`;
}

function approvalNotice(plan, drugs) {
  const affected = drugs.filter(d => E.coverage(plan, d)?.pa);
  if (!affected.length) return "";
  const names = affected.map(d => esc(d.name) + (d.insteadOf ? ` (instead of ${esc(d.insteadOf.name)})` : ""));
  return `<div class="approval"><strong>Preapproval required</strong>
    <p>${names.join(", ")}</p>
    This estimate assumes approval. Ask your prescriber to request prior authorization before you fill the prescription. Without approval, you may pay full price.
    ${listLink(plan, "Check the drug list")}${plan.drugs === "molina@2027" ? " (2026 list used for 2027)" : ""}</div>`;
}

function drugStatus(it, plan, design) {
  const found = E.coverage(plan, it);
  if (!found) return '<p class="note">No drug list match to check for preapproval. Confirm the exact medicine and strength with your insurer.</p>';
  const { name } = carrier(plan.carrier);
  const full = usd(Math.min(it.price, it.cash ?? it.price));
  const line = (cls, title, text) => `<li class="${cls}"><b>${title}</b> ${text}</li>`;
  const out = [];
  if (found.out) out.push(line("no unlisted", "Not on this plan's drug list.", `You'd pay full price, about ${full}, unless ${esc(name)} approves an exception. Your prescriber can ask for one.`));
  else if (found.medical) out.push(line("maybe", "Covered as medical care, not at the pharmacy.", "It's usually given in a clinic, so your cost follows those rules. This estimate may be off."));
  else if (found.other) out.push(line("maybe", "Listed only in other strengths or forms.", "Ask your prescriber which one the plan covers. This estimate uses the usual tier."));
  else if (found.unsure) out.push(line("maybe", "We couldn't confirm this one.", "The drug list mentions it, but not clearly. Check before you fill it. This estimate uses the usual tier."));
  else {
    out.push(line("yes", found.tier ? `On the drug list, tier ${found.tier}` : "On the drug list, at no cost", found.tier ? `(${ROW_NAMES[`rx${found.tier}`]}).` : "as preventive care."));

    if (found.st) out.push(line("maybe", "Step therapy.", "You have to try another medicine first, unless the plan makes an exception."));
    if (found.ql) out.push(line("", "Quantity limit.", found.limit ? `The plan covers up to ${esc(found.limit.toLowerCase())}.` : "The plan caps how much it covers at a time."));
  }
  const stale = plan.drugs === "molina@2027" ? " Molina hadn't posted its 2027 list, so this is from October 2026." : "";
  let compare = "";
  if (it.twin) {
    const pair = [it, item(it.twin)].sort((a, b) => (a.kind === "brand") - (b.kind === "brand"));
    compare = `<table class="lines"><caption>Generic or brand</caption><tbody>${pair.map((d) => {
      const c = E.coverage(plan, d);
      const tags = !c ? ["Check drug list"] : c.out ? ["Not on drug list"] : [c.pa && "Preapproval required", c.st && "Step therapy"].filter(Boolean);
      return `<tr><th scope="row">${d.id === it.id ? esc(d.name) : `<button type="button" class="link" data-item="${d.id}">${esc(d.name)}</button>`}${tags.map(drugTag).join("")}</th><td>${usd(predict(d, d.price, plan, design).owe)}</td></tr>`;
    }).join("")}</tbody></table>`;
  }
  return `<ul class="ticks drug">${out.join("")}</ul>${compare}<p class="small muted">From ${listLink(plan, `${name}'s drug list`)}.${esc(stale)} Lists can change during the year.</p>`;
}

function drawPharmacy(it, plan, design) {
  const listed = E.asListed(plan, it);
  const { owe } = predict(it, it.price, plan, design);
  const saves = it.cash ? owe - it.cash : 0;
  $("where").innerHTML = `<div class="panel">
    <h2>Ways to fill it</h2>
    ${it.on ? `<button type="button" class="link" data-drug-rules="${it.id}">Compare drug rules across plans</button><br>` : ""}
    <button type="button" class="link" data-guide="pharmacy">Find pharmacies for ${esc(planLabel(plan))}</button>
    <ul class="rows">
      <li><div class="clinic"><b>${listed.uncovered ? "Without coverage" : E.coverage(plan, it)?.pa ? "With plan approval" : "At an in-network pharmacy"}</b><span class="amt">${usd(owe)}</span><small>${esc(listed.uncovered ? "not on the drug list" : describeRule(it.insulin ? { copay: E.INSULIN_CAP, ded: false } : listed.preventive ? { copay: 0, ded: false } : design.rules[listed.benefit]))}</small><small>30 days</small></div></li>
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
  const adults = parseAges(state.ages).filter((a) => a >= 19);
  return adults.includes(ui.pregnantAge) ? ui.pregnantAge : adults[0] ?? null;
}

function drawPregnant() {
  const adults = [...new Set(parseAges(state.ages).filter((a) => a >= 19))];
  $("pregnancy-reminder").hidden = ui.pregnant || !(state.care.birth || state.care.csection);
  $("pregnant").checked = ui.pregnant;
  $("pregnant-when").value = ui.pregnancyEnded ? "ended" : "now";
  $("pregnant-more").hidden = !ui.pregnant;
  $("pregnant-who").hidden = adults.length < 2;
  $("pregnant-hint").hidden = !ui.pregnancyEnded;
  $("pregnant-age").innerHTML = adults.map((a) => `<option ${a === pregnantAdult() ? "selected" : ""}>${a}</option>`).join("");
}

const household = () => ({ ages: parseAges(state.ages), income: state.income === "" ? null : Number(state.income), size: state.size, noFederal: ui.noFederal, pregnantAge: pregnantAdult(), pregnancyEnded: ui.pregnancyEnded });

function toggleStarter(name) {
  state.care = careExamples.toggle(name);
  drawOptions("choose");
  drawChoose();
  if (careExamples.active.has(name)) flash(Object.keys(examples[name]));
}

function showExamples() {
  modal("More situations and conditions", `<div class="guide example-guide">
    <p class="small">Use these examples to estimate costs. Your clinician can advise you on care.</p>
    <p class="small muted">Shared services use the higher count. Adjust yearly totals and prescriptions in Expected care.</p>
    <div class="example-fields">
      <label>Find care<input type="search" id="example-search" placeholder="Try heart or colonoscopy" autocomplete="off"></label>
      <label>Category<select id="example-group"><option value="">All categories</option>
        ${Object.keys(groups).map(group => `<option>${esc(group)}</option>`).join("")}</select></label>
    </div>
    <div id="example-results"></div>
    <div class="example-footer"><span class="small" role="status" id="example-status"></span>
      <button type="button" class="btn" id="examples-done">Done</button></div>
  </div>`);
  const results = $("example-results");
  const update = () => {
    for (const button of results.querySelectorAll("[data-example]")) {
      const selected = careExamples.active.has(button.dataset.example);
      button.setAttribute("aria-pressed", String(selected));
      button.querySelector("b").textContent = selected ? "✓ Added" : "+ Add";
    }
    $("example-status").textContent = plural(careExamples.active.size, "example") + " selected";
  };
  const render = () => {
    const matches = searchExamples($("example-search").value, items, $("example-group").value);
    results.innerHTML = matches.map(([group, names]) => `<section><h3>${esc(group)}</h3>
      ${names.some(name => yearLabels.has(name)) ? `<p class="small muted">Choose one year per condition. Switching to maintenance removes that example’s scopes. Screening colonoscopy is separate.</p>
        ${names.includes("Barrett’s esophagus with upper endoscopy") ? '<p class="small">For <a href="https://www.niddk.nih.gov/health-information/digestive-diseases/barretts-esophagus/diagnosis" target="_blank" rel="noopener noreferrer">Barrett’s surveillance</a>, choose a procedure year if you expect an upper endoscopy with biopsy.</p>' : ""}` : ""}
      ${names.map(name => {
        const lines = Object.entries(examples[name]).map(([id, qty]) => `${qty} × ${esc(items.get(id).name)}`);
        return `<button type="button" class="example-option" data-example="${esc(name)}">
          <strong>${esc(yearLabels.get(name) || name)}</strong><b></b><span>${lines.join(" · ")}</span></button>`;
      }).join("")}</section>`).join("") || '<p>No examples found. Try another term or add individual services in Expected care.</p>';
    update();
  };
  $("example-search").oninput = render;
  $("example-group").onchange = render;
  $("examples-done").onclick = () => $("modal").close();
  results.onclick = e => {
    const button = e.target.closest("[data-example]");
    if (button) { toggleStarter(button.dataset.example); update(); }
  };
  render();
}

/** Briefly light up the lines that just changed, so a tap visibly lands somewhere. */
function flash(ids) {
  for (const id of ids) $("cart").querySelector(`[data-line="${id}"]`)?.classList.add("flash");
}

function drawCart() {
  const list = Object.entries(state.care);
  $("care-count").textContent = list.length || "";
  for (const b of $("starters").querySelectorAll("[data-starter]")) b.setAttribute("aria-pressed", String(careExamples.active.has(b.dataset.starter)));
  const more = [...careExamples.active.keys()].filter(name => !Object.hasOwn(quick, name));
  $("selected-examples").innerHTML = more.map(name => `<button type="button" class="chip" data-remove-example="${esc(name)}" aria-label="Remove ${esc(yearLabels.get(name) || name)}">${esc(yearLabels.get(name) || name)} ×</button>`).join("");
  $("selected-examples").hidden = !more.length;
  $("cart").innerHTML = list.length
    ? list.map(([id, qty]) => `<li data-line="${id}"><span>${esc(items.get(id).name)}${items.get(id).on ? `<br><button class="link small" type="button" data-drug-rules="${id}">Compare drug rules</button>` : ""}</span><span class="step"><button type="button" data-step="-1" data-id="${id}" aria-label="One fewer: ${esc(items.get(id).name)}">−</button><output aria-label="Times a year">${qty}</output><button type="button" data-step="1" data-id="${id}" aria-label="One more: ${esc(items.get(id).name)}">+</button></span></li>`).join("")
    : `<li class="muted">No care added. Plans are ranked by premium alone.</li>`;
}

const keepName = k => k.pharmacy ? storeLabel(stores.get(k.pharmacy)) : k.name || k.clinic;
const sameKeep = (a, b) => a.pharmacy || b.pharmacy ? a.pharmacy === b.pharmacy : a.npi ? a.npi === b.npi : a.clinic === b.clinic;
const isKept = (clinicName) => state.keep.some((k) => k.clinic === clinicName);

function toggleKeep(entry) {
  const at = state.keep.findIndex((k) => sameKeep(k, entry));
  if (at >= 0) state.keep.splice(at, 1); else state.keep.push(entry);
}

/** The doctor list is large, so fetch it only when someone starts looking. A failure retries on the next keystroke. */
let loadingDoctors = null;
function loadDoctors() {
  if (doctors || loadingDoctors) return;
  ui.doctorError = false;
  loadingDoctors = load("doctors").then((d) => { doctors = d; drawKeep(); }, () => { ui.doctorError = true; drawKeep(); }).finally(() => { loadingDoctors = null; });
}

function drawKeep() {
  const root = $("keep");
  if (!root.querySelector("input")) {
    root.innerHTML = `<ul class="kept"></ul><label for="keep-q">Add a doctor, clinic, or hospital</label>
      <input id="keep-q" type="search" autocomplete="off" placeholder="Swedish, Polyclinic, or a doctor's name" /><ul class="options"></ul>
      <label class="check" id="keep-all-row"><input id="keep-all" type="checkbox" ${ui.keepAll ? "checked" : ""} /> Only show plans that list all my doctors and clinics</label>
      <label for="store-q">Add a pharmacy</label>
      <input id="store-q" type="search" autocomplete="off" placeholder="Pharmacy name, address, or ZIP" />
      <ul class="options" id="store-options"></ul>
      <p class="small muted" id="store-help" role="status"></p>
      <label class="check" id="store-only-row"><input type="checkbox" id="store-only" /> Only show plans listing all my pharmacies</label>
      <label class="check" id="include-finders-row"><input type="checkbox" id="include-finders" /> Include finder matches that need verification</label>`;
  }
  root.querySelector(".kept").innerHTML = state.keep.map((k, i) => `<li><span>✓ ${esc(keepName(k))}</span><button type="button" class="link" data-drop="${i}" aria-label="Remove ${esc(keepName(k))}">Remove</button></li>`).join("");
  $("keep-all-row").hidden = !state.keep.some(k => !k.pharmacy);
  drawStores();

  const words = ui.keepQuery.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const ready = words.join("").length >= 3;
  const hit = (text) => words.every((w) => text.toLowerCase().includes(w));
  const places = ready ? clinics.map((c, i) => ({ c, i })).filter(({ c }) => hit(c.n)).slice(0, 12) : [];
  const people = ready && doctors ? doctors.doctors.filter((d) => hit(d[1])).slice(0, 25) : [];
  const option = (data, on, name, detail) => `<li><button type="button" ${data} aria-pressed="${on}"><span>${esc(name)}${detail ? `<br /><small class="muted">${esc(detail)}</small>` : ""}</span><span class="mark">${on ? "✓ Added" : "+ Add"}</span></button></li>`;
  root.querySelector(".options").innerHTML = places.map(({ c, i }) => option(`data-keep="${i}"`, isKept(c.n), c.n, c.c)).join("")
    + people.map((d) => option(`data-keep data-npi="${d[0]}"`, state.keep.some((k) => k.npi === d[0]), d[1], doctors.places[d[2]])).join("")
    || (ready ? `<li class="muted small">${doctors ? "No match. Try just a last name, or the name on your bill." : ui.doctorError ? "Couldn’t load doctors. Edit your search to retry." : "Looking up doctors…"}</li>` : "");
}

function storeAccess(s) {
  return /\b(LTC|LONG TERM|INFUSION|SPECIALTY|MAIL ORDER|IP|CENTRAL FILL|VAMC|USCG)\b/.test(s.name)
    ? ' <span class="tag">Check access</span>' : "";
}

function storeNetworks(s, year) {
  const names = [];
  if (s.page) names.push("CHPW Cascade Select");
  if (pharmacies.networks[s.network]?.some(id => id.startsWith(year + ":"))) names.push("Ambetter");
  const more = finderNames(s).map(id => carrier(id).name);
  return [names.length ? "Listed by " + names.join(", ") : "", more.length ? "Verify with " + more.join(", ") : ""].filter(Boolean).join(" · ");
}

function finderNames(s) {
  return Object.keys(pharmacyRoutes).filter(id => finderMatch(s, id));
}

function finderUrl(s, id) {
  if (id === "kaiser") return s.kaiser;
  if (id === "wellpoint") return "https://file.wellpoint.com/Base_West_Pharmacy_Nationwide_West_Region.pdf#page=" + s.finders.wellpoint;
  return pharmacyRoutes[id][0];
}

function drawStores() {
  const input = $("store-q");
  const query = input.value.trim();
  const chosen = state.keep.filter(k => k.pharmacy);
  if (!chosen.length) state.listedOnly = state.includeFinders = false;
  $("include-finders-row").hidden = !chosen.length || !state.listedOnly;
  $("include-finders").checked = state.includeFinders;
  $("store-only-row").hidden = !chosen.length;
  $("store-only").checked = state.listedOnly;
  input.disabled = !pharmacies;
  if (!pharmacies) {
    $("store-help").textContent = "Pharmacy listings unavailable. Use Find pharmacies for insurer links.";
    return;
  }
  const hits = query.length >= 2 ? searchStores(localStores(pharmacies, null, 2027, false), query) : [];
  $("store-options").innerHTML = hits.map(s => {
    const key = storeKey(s);
    const on = chosen.some(k => k.pharmacy === key);
    return `<li><button type="button" data-keep data-store="${esc(key)}" aria-pressed="${on}">
      <span>${esc(s.name)}${storeAccess(s)}<br><small>${esc(s.street)}, ${esc(s.city)} ${s.zip}</small>
      <br><small class="muted">${esc(storeNetworks(s, 2027))}</small></span>
      <span class="mark">${on ? "✓ Added" : "+ Add"}</span></button></li>`;
  }).join("");
  $("store-help").textContent = (query.length < 2 ? "" : hits.length ? plural(hits.length, "location") + ". " : "No match. Try a ZIP code. ")
    + "Only Ambetter and CHPW Cascade Select have plan-specific listings. Other finder matches need confirmation for your plan.";
}

function storeStatus(s, plan, year) {
  const confirmed = listed(pharmacies, s, plan, year);
  const chpw = isCascadeSelect(plan);
  let url = pharmacyRoutes[plan.carrier][0];
  if (confirmed) url = chpw ? directory(year) + "#page=" + s.page : ambetterSource;
  else if (finderMatch(s, plan.carrier)) {
    return `<a href="${esc(finderUrl(s, plan.carrier))}" target="_blank" rel="noopener noreferrer">Finder match · verify plan ↗</a>`;
  }
  const label = confirmed ? "Listed" + (chpw && s.ninety ? " · 90-day supply" : "") : "Unverified · check with insurer";
  return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`;
}

function helpLine(help, skip = []) {
  if (help.fpl === null) return ui.pregnant ? `<p class="note">Add your income above. People who are pregnant, or were in the past 12 months, can get free Apple Health at higher incomes than other adults.</p>` : "";
  const kids = help.kids ? `<p class="note">At this income, ${help.kids === 1 ? "your child" : `your ${help.kids} children`} under 19 likely qualif${help.kids === 1 ? "ies" : "y"} for <a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/children">Apple Health for Kids</a>, which is free or has a small monthly premium. ${help.nobodyLeft ? "The prices below are without financial help" : `These prices cover only the ${help.ages.length === 1 ? "adult" : "adults"}${help.pregnant ? ` who need${help.ages.length === 1 ? "s" : ""} a plan` : ""}`}.</p>` : "";
  const ended = ui.pregnancyEnded;
  const link = `<a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/${ended ? "after-pregnancy-coverage" : "pregnant-individuals"}">${ended ? "After-Pregnancy Coverage" : "Apple Health for pregnant individuals"}</a>`;
  const who = ended ? "The adult who was recently pregnant" : "The pregnant adult";
  const covers = ended
    ? "free Apple Health until 12 months after the month the pregnancy ended, even if they didn't have it while pregnant, whatever their immigration status. Apply any time before then. They'll need other coverage once it ends."
    : "free coverage for the pregnancy and 12 months after, whatever their immigration status, with no work rules. Apply any time.";
  const pregnant = help.pregnant ? `<p class="note"><b>${who} likely qualifies for ${link}:</b> ${covers} ${!help.nobodyLeft ? `These prices leave them out${skip.length ? ", along with the pregnancy care in your list" : ""}.` : "Check that before buying a plan. The prices below are without financial help."}</p>`
    : ui.pregnant && pregnantAdult() !== null ? `<p class="small">This income looks too high for ${link} (the limit is 215% of the poverty level${ended ? "" : ", counting the baby"}).</p>` : "";
  if (help.nobodyLeft) return pregnant + kids;
  return pregnant + kids + adultHelp(help);
}

function appliedSavings({ savings, plan, help }) {
  const reductions = [];
  if (savings.credit > 0) reductions.push(`${usd0(savings.credit)} federal tax credit`);
  if (savings.state > 0) reductions.push(`${Number.isInteger(savings.state) ? usd0(savings.state) : usd(savings.state)} in Cascade Care Savings`);
  const premium = reductions.length ? `<div>Monthly premium includes an estimated ${reductions.join(" and ")}.</div>` : "";
  const care = help.csr && plan.csr === "standard" ? `<div>Care costs include Silver ${help.csr} savings.</div>` : "";
  return premium + care;
}

function adultHelp(help) {
  if (help.noFederal && !help.stateAid) return `<p class="small">Your income is above the Cascade Care Savings limit. Prices reflect full premiums.</p>`;
  if (help.medicaid && help.noFederal) return `<p class="note">Check <a href="https://www.wahealthplanfinder.org">Washington Apple Health</a> first. If you qualify for it, you can't use state savings.</p>`;
  if (help.medicaid) {
    const adults = `<a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/individual-adults">Apple Health for Adults</a>`;
    const rules = `<a href="https://www.hca.wa.gov/assets/free-or-low-cost/hr1-work-requirements-and-renewals-fact-sheet.pdf">Work rules</a>`;
    return parseAges(state.ages).some((a) => a < 14)
      ? `<p class="note">At this income you likely qualify for free coverage through ${adults}. ${rules} start January 1, 2027, but parents and caretakers of a child under 14 are exempt. The prices below are without financial help.</p>`
      : `<p class="note">At this income you may qualify for free coverage through ${adults}. ${rules} start January 1, 2027: most adults need at least $580 a month in household income, or 80 hours a month of work, school, or volunteering. Many people are exempt, including for health or disability. The prices below are without financial help.</p>`;
  }
  if (help.credit || help.stateAid) return "";
  return `<p>${help.fpl > 400 ? "This income is above the limit for tax credits, so these are full prices." : "At this income and age, the benchmark plan is already considered affordable, so there's no tax credit."}</p>`;
}

function householdSavings(help) {
  if (!help.stateAid && !help.csr) return "";
  const levels = help.noFederal ? "Bronze, Silver and Gold" : "Silver and Gold";
  return `<section class="household-savings" aria-labelledby="savings-title">
    <h3 id="savings-title">Savings your household may qualify for</h3>
    ${help.stateAid ? `<p><b>Cascade Care Savings</b> · Up to ${usd0(help.stateAid)} a month on eligible Cascade ${levels} plans.</p>` : ""}
    ${help.csr ? `<p><b>Silver ${help.csr}</b> · Lower deductibles and copays on Silver plans only.</p>` : ""}
    <p class="muted">Each estimate already includes the savings we could apply to that plan.</p>
  </section>`;
}

const selected = new Set();
let ranked = [];
function travelFilter() {
  const chosen = state.travel;
  const options = destinations.filter(([code]) => !chosen.includes(code));
  return `<section class="travel-filter" aria-label="Travel">
    <label for="travel">Nearby states I spend time in</label>
    <select id="travel" aria-describedby="travel-note" ${options.length ? "" : "disabled"}>
      <option value="">${!areas ? "Data unavailable" : !options.length ? "No more states" : chosen.length ? "Add another state" : "Add a state"}</option>
      ${options.map(([code, name]) => `<option value="${code}">${esc(name)}</option>`).join("")}
    </select>
    ${chosen.length ? `<div class="chips">${chosen.map(code => {
      const name = destinations.find(([id]) => id === code)[1];
      return `<button type="button" class="chip" data-remove-state="${code}" aria-label="Remove ${esc(name)}">${esc(name)} ×</button>`;
    }).join("")}<button type="button" class="link" data-clear-travel>Clear travel filter</button></div>` : ""}
    <p class="small muted" id="travel-note"><a href="https://www.healthcare.gov/using-marketplace-coverage/getting-emergency-care/" target="_blank" rel="noopener noreferrer">Emergency room care</a> is covered across the US, even out of network. Your share of the cost still applies. Most plans limit routine care to specific locations.</p>
    ${chosen.length ? `<p class="small">Showing plans with documented non-emergency care in <b>every selected state</b>. This may be limited to certain clinics or visiting-member programs. Check the exact location before you travel. Prices reflect King County.</p>` : ""}
  </section>`;
}

function changeTravel(next) {
  const top = $("travel").getBoundingClientRect().top;
  state.travel = travelStates(next, destinations);
  drawChoose();
  const field = $("travel");
  field.focus({ preventScroll: true });
  window.scrollBy(0, field.getBoundingClientRect().top - top);
}

function drawChoose() {
  drawCart();
  ui.peek = "";
  drawPregnant();
  const root = $("plans");
  const ages = parseAges(state.ages);
  const error = householdError(ages, $("size").value, $("income").validity.valid);
  $("input-error").hidden = !error;
  $("input-error").textContent = error;
  if (error) { drawPeek(); root.innerHTML = ""; return; }

  save();
  // Apple Health would pay for the pregnancy, so leave that care out of everyone else's plan.
  const covered = E.financialHelp(book.plans, household());
  const skip = covered.pregnant && !covered.nobodyLeft ? Object.keys(state.care).filter((id) => PREGNANCY_CARE.has(id)) : [];
  const basket = Object.entries(state.care).filter(([id]) => !skip.includes(id)).map(([id, qty]) => ({ item: item(id), qty }));
  const { help, rows: all } = E.rankPlans(book, basket, household(), { fees: care.facility, level: state.level, video: state.byVideo, rewards: state.rewards });
  const selectedStores = state.keep.filter(k => k.pharmacy).map(k => stores.get(k.pharmacy));
  const kept = state.keep.filter(k => !k.pharmacy).map((k) => ({ name: keepName(k), bits: k.npi ? k.in : clinics[clinicByName.get(k.clinic)].in }));
  const inLevel = all
    .filter(r => matchesTravel(areas, r.plan, 2027, state.travel))
    .filter((r) => !state.metal || r.plan.metal === state.metal)
    .map(r => ({ ...r, stores: selectedStores, finderCount: selectedStores.filter(s => finderMatch(s, r.plan.carrier)).length, listedCount: selectedStores.filter(s => listed(pharmacies, s, r.plan, 2027)).length }))
    .filter(r => !state.listedOnly || r.listedCount + (state.includeFinders ? r.finderCount : 0) === selectedStores.length)
    .map((r) => ({ ...r, help, kept: kept.map((k) => ({ ...k, how: covers(k.bits, net(r.plan)) })) }))
    .map((r) => ({ ...r, missing: r.kept.filter((k) => k.how !== "direct").length }));
  const keepsAll = inLevel.filter((r) => !r.missing);
  const fewest = Math.min(...inLevel.map((r) => r.missing));
  const rows = (!ui.keepAll ? inLevel : keepsAll.length ? keepsAll : inLevel.filter((r) => r.missing === fewest))
    .sort((a, b) => a[state.sort] - b[state.sort] || a.total - b.total);

  ranked = rows;
  for (const id of selected) if (!rows.some(r => r.plan.id === id)) selected.delete(id);
  const storeMatches = rows.filter(r => r.listedCount === selectedStores.length).length;
  const storeFilter = state.listedOnly ? "Show all pharmacy networks"
    : storeMatches ? `Show only ${plural(storeMatches, "plan")} listing ${selectedStores.length === 1 ? "my pharmacy" : "all my pharmacies"}` : "";
  const head = `<div class="rank-title"><h2 aria-live="polite">${plural(rows.length, "plan")}</h2>
      <button class="compare" id="compare" disabled>Compare selected</button>
      <button class="link" id="share">Share</button></div>
    ${householdSavings(help)}
    ${helpLine(help, skip)}
    ${selectedStores.length ? `<p class="small">${storeFilter
      ? `<button type="button" class="link" id="toggle-stores">${storeFilter}</button>`
      : "No plans in these results list every pharmacy you chose. Check with the insurer."}</p>` : ""}
    ${state.listedOnly && state.includeFinders ? '<p class="small muted">Includes finder matches. Verify your plan before enrolling.</p>' : ""}
    <div class="toolbar">
      <label>Sort by <select id="sort">${[["total", "Expected cost"], ["best", "Best-case cost"], ["worst", "Worst-case cost"], ["monthly", "Monthly premium"]].map(([v, t]) => `<option value="${v}" ${state.sort === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Level <select id="metal">${[["", "All"], ["Bronze", "Bronze"], ["Silver", "Silver"], ["Gold", "Gold"], ["Catastrophic", "Catastrophic"]].map(([v, t]) => `<option value="${v}" ${state.metal === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Clinics <select id="level">${[["low", "Low-priced"], ["mid", "Typical"], ["high", "High-priced"]].map(([v, t]) => `<option value="${v}" ${state.level === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    </div>
    ${travelFilter()}`;
  if (!rows.length) { drawPeek(); root.innerHTML = `${head}<div class="panel"><h2>No plans match</h2><p>${state.travel.length ? "We couldn’t verify routine care in every selected state with these filters. Other plans may offer care there. Remove a state or check the insurer’s directory." : state.listedOnly ? "No plan at this level has confirmed listings for every pharmacy you chose. Turn off the pharmacy filter to include unverified plans." : "Change the level to see more plans."}</p></div>`; return; }

  const best = rows[0];
  const reason = { total: "Lowest expected cost", best: "Lowest best-case cost", worst: "Lowest worst-case cost", monthly: "Lowest monthly premium" }[state.sort];
  const key = state.sort === "monthly" ? "total" : state.sort;
  const annual = best[key];
  const gross = best.gross[key];
  const careCost = gross - best.premium;
  const scenario = { best: "best case", worst: "worst case" }[state.sort] || "estimated";
  const family = help.ages.length > 1 && basket.length ? `<p class="small muted">Care is priced as if one person uses it all. Spread across a family, you may owe more because each person has their own deductible.</p>` : "";
  const shown = rows.filter((r, i) => ui.morePlans || i < 8 || selected.has(r.plan.id));

  ui.peek = `${planLabel(best.plan)} · ${usd0(annual)}/yr`;
  drawPeek();
  root.innerHTML = `<div class="panel best">
      <div class="overview">
        <div>
          <div class="eyebrow">${reason} · 2027</div>
          <h2>${esc(planLabel(best.plan))}</h2>
          <p class="big">${usd0(annual)} <span>/ year · ${scenario}</span></p>
        </div>
        <div class="breakdown">
          <div class="ring" aria-hidden="true" style="--portion:${gross ? best.premium / gross * 100 : 0}%"></div>
          <div><p>Premiums <b>${usd0(best.premium)}</b></p><p>Care <b>${usd0(careCost)}</b></p>
            ${annual < gross ? `<p class="reward-line">Est. rewards <b>−${usd0(gross - annual)}</b></p>` : ""}</div>
        </div>
      </div>
      <div class="overview-foot">${usd(best.monthly)}/mo premium${best.videoSaves >= 1 && state.sort !== "worst" ? `<div>${videoTerms(best.plan)}</div>` : ""}
        ${appliedSavings(best)}
        ${!help.nobodyLeft && (help.kids || help.pregnant) ? `<div>Estimate covers ${plural(help.ages.length, "adult")}. See Apple Health eligibility below.</div>` : ""}
      </div>
      ${best.stores.length ? `<p class="store-summary">${storeSummary(best)}</p>` : ""}
      ${highlightPreview(best.plan, 2027)}
      ${areaPreview(best.plan, 2027)}
      ${approvalNotice(best.plan, E.preapprovals(best))}
      ${state.care.mammo_dx ? breastNote(best.plan) : ""}
      ${best.design.stale ? `<p class="note">${esc(best.design.stale)}</p>` : ""}
      ${unlisted(best.run).length ? `<p class="note unlisted">This plan's drug list leaves out ${esc(unlisted(best.run).map((l) => l.item.name).join(" and "))}. The price includes paying for it in full.</p>` : ""}
      ${kept.length && ui.keepAll && !keepsAll.length ? `<p class="note">No matching plan lists all your doctors and clinics. Showing the closest matches (${kept.length - fewest} of ${kept.length}).</p>` : ""}
      ${state.rewards ? `<p class="small">Annual totals include estimated rewards where eligible. Check activity requirements before you enroll.</p>` : ""}
      ${family}
    </div>${head}

    ${shown.map(planRow).join("")}
    ${rows.length > shown.length ? `<button type="button" class="link" data-all>Show all ${plural(rows.length, "plan")}</button>` : ""}
    <p class="small muted">Best case prices your care at the lowest-priced clinics. Worst case adds the individual out-of-pocket limit and listed uncovered medicines to annual premiums. Family costs can be higher.</p>
    <div class="panel" style="margin-top:16px"><p>Ready to enroll? Final prices and sign-up are on <a href="https://www.wahealthplanfinder.org">Washington Healthplanfinder</a>.</p></div>`;
  updateSelection();
}

/** On small screens the results sit below the form, so keep the current winner in view. */
function drawPeek() {
  $("peek").hidden = !ui.peek || ui.plansSeen || state.mode !== "choose";
  $("peek").innerHTML = `<span>${esc(ui.peek || "")}</span><b>See plans ↓</b>`;
}

/** Why a plan doesn't get state savings the household otherwise qualifies for. */
/** Medicines in the basket this plan's drug list leaves out. */
const unlisted = (run) => run.lines.filter((l) => l.item.uncovered);

function drugTag(text) {
  const style = text === "Preapproval required" ? "warn" : text === "Not on drug list" ? "unlisted" : "";
  return ` <span class="tag ${style}">${esc(text)}</span>`;
}

function drugTags({ found, uncovered, insteadOf }) {
  const tags = [insteadOf && `Instead of ${insteadOf.name.split(" ")[0]}`, uncovered && "Not on drug list", found?.pa && "Preapproval required", found?.st && "Step therapy", (found?.unsure || found?.other) && "Check drug list"];
  return tags.filter(Boolean).map(drugTag).join("");
}

function storeSummary(r) {
  const remaining = r.stores.length - r.listedCount - r.finderCount;
  if (r.stores.length === 1) {
    if (r.finderCount) return "Pharmacy finder match · verify plan";
    return remaining ? "Pharmacy unverified" : "✓ Pharmacy listed";
  }
  return ["Pharmacies", r.listedCount && r.listedCount + " listed", r.finderCount && r.finderCount + " to verify", remaining && remaining + " unknown"].filter(Boolean).join(" · ");
}

function planRow(r) {
  const { plan, design, run } = r;
  const approvals = E.preapprovals(r);
  const highlights = planHighlights(plan, 2027);
  const tags = [plan.metal, plan.hsa && "HSA-eligible"].filter(Boolean).join(" · ");
  const fig = (label, n, key) => `<div class="fig ${key === state.sort ? "total" : ""}"><small>${label}</small>${usd0(n)}</div>`;
  const notes = [design.stale, plan.csr === "unknown" && r.design === book.designs[plan.design] && state.income !== "" ? "If your income qualifies for Silver savings, this plan's costs would be lower than shown." : ""].filter(Boolean);
  return `<div class="plan-wrap">
    <input type="checkbox" data-select="${plan.id}" aria-label="Compare ${esc(planLabel(plan))}" ${selected.has(plan.id) ? "checked" : ""}>
    <details class="plan"><summary>
      <div><b>${esc(planLabel(plan))}</b><br /><span class="small muted">${esc(tags)}${r.kept.length ? ` · ${r.missing ? `keeps ${r.kept.length - r.missing} of ${r.kept.length}` : r.kept.length > 1 ? `keeps all ${r.kept.length}` : "keeps yours"}` : ""}${r.savings.state > 0 ? ` <span class="tag">State savings</span>` : ""}${r.help.csr && plan.csr === "standard" ? ` <span class="tag">Silver ${r.help.csr}</span>` : ""}${r.videoSaves >= 1 ? ` <span class="tag">Video saves ${usd0(r.videoSaves)}</span>` : ""}${approvals.length ? ` <span class="tag warn">Preapproval required · ${approvals.length}</span>` : ""}${unlisted(run).length ? ` <span class="tag unlisted">${unlisted(run).length === 1 ? `${esc(unlisted(run)[0].item.name.split(" ")[0])} not on list` : `${unlisted(run).length} medicines not on list`}</span>` : ""}</span>${r.stores.length ? `<span class="benefit-label${r.listedCount < r.stores.length ? " pending" : ""}">${storeSummary(r)}</span>` : ""}${r.total < r.gross.total ? `<span class="benefit-label">${esc(r.program.name)} · −${usd0(r.gross.total - r.total)} estimated</span>` : highlights.length ? `<span class="benefit-label">${esc(highlights[0].label)}</span>` : ""}</div>
      ${fig("Premium/mo", r.monthly, "monthly")}${fig("Your care", r.care)}${fig("Best case", r.best, "best")}${fig("Expected", r.total, "total")}${fig("Worst case", r.worst, "worst")}
    </summary><div class="body">
      ${approvalNotice(plan, approvals)}
      ${state.rewards && r.program ? `<p class="note">${r.reward ? `${usd0(r.gross.total)} before rewards · ${usd0(r.reward)} in potential household rewards · ${usd0(r.total)} estimated yearly cost after rewards` : "No covered member meets the minimum age for these rewards."}</p>` : ""}
      ${state.care.mammo_dx ? breastNote(plan) : ""}
      ${highlights.length ? `<h3>Plan highlights</h3>${benefitList(highlights)}` : ""}
      ${areaPreview(plan, 2027)}
      <p class="small">WA Attorney General · ${complaintSummary(complaints, plan)}. <button type="button" class="link" data-guide="complaints" data-for-plan="${plan.id}">Complaint history and limits</button></p>
      <div class="plan-guides"><button class="link" data-guide="pharmacy" data-for-plan="${plan.id}">Find pharmacies</button>
        <button class="link" data-guide="preventive" data-for-plan="${plan.id}">Preventive benefits</button></div>
      <p class="small">Deductible ${usd0(design.deductible)}${design.rx_deductible ? ` (plus ${usd0(design.rx_deductible)} for drugs)` : ""} · Out-of-pocket limit ${usd0(design.oop_max)} · <a href="${esc(plan.source || design.source)}">Benefit summary</a></p>
      ${r.savings.credit || r.savings.state ? `<table class="lines"><caption>Monthly premium</caption><tbody>
        <tr><th scope="row">Full price</th><td>${usd(r.savings.full)}</td></tr>
        ${r.savings.credit ? `<tr><th scope="row">Federal tax credit</th><td>−${usd(r.savings.credit)}</td></tr>` : ""}
        ${r.savings.state ? `<tr><th scope="row">Cascade Care Savings</th><td>−${usd(r.savings.state)}</td></tr>` : ""}
        <tr class="total"><th scope="row">You pay</th><td>${usd(r.monthly)}</td></tr></tbody></table>` : ""}
      ${run.lines.length ? `<table class="lines"><caption>Care</caption><tbody>${run.lines.map((l) => `<tr><th scope="row">${esc(l.item.name)} <span class="muted">×${l.qty}</span>${l.item.video ? ` <span class="tag">Video</span>` : ""}${drugTags(l.item)}</th><td>${usd(l.owe)}</td></tr>`).join("")}<tr class="total"><th scope="row">Your share of care</th><td>${usd(run.owe)}</td></tr></tbody></table>` : ""}
      ${r.videoSaves >= 1 ? `<p class="small">${videoTerms(plan, false)} This assumes every visit tagged Video can be done that way.</p>` : ""}
      ${run.lines.some((l) => l.item.found) ? `<p class="small">Medicines use ${listLink(plan, "this plan's drug list")}. A missing preapproval flag doesn’t confirm unrestricted coverage. Anything not on the list is at full price and doesn't count toward your limits.</p>` : ""}
      ${r.stores.length ? `<h3>Your pharmacies</h3><ul class="ticks">${r.stores.map(s =>
        `<li class="${listed(pharmacies, s, plan, 2027) ? "yes" : "maybe"}">${esc(storeLabel(s))} · ${storeStatus(s, plan, 2027)}</li>`).join("")}</ul>` : ""}
      ${r.kept.length ? `<h3 style="margin-top:14px">Your doctors and clinics</h3><ul class="ticks">${r.kept.map((k) => `<li class="${k.how === "direct" ? "yes" : "no"}">${esc(k.name)}${k.how === "direct" ? "" : ` <span class="muted">${{ bluecard: "BlueCard only, check Regence's directory", referral: "only with a Kaiser referral" }[k.how] || "not listed"}</span>`}</li>`).join("")}</ul>` : ""}
      ${notes.map((n) => `<p class="note" style="margin-top:10px">${esc(n)}</p>`).join("")}
      <p style="margin:14px 0 0"><button type="button" class="btn" data-use="${plan.id}">See bills and clinics on this plan</button></p>
    </div></details></div>`;
}

// ------------------------------------------------------------------------------ page

function formatDate(iso) {
  return new Date(iso + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

// Switch views in place so private calculator input stays in memory.
const calculatorTitle = document.title;
function showPage() {
  const contributing = location.hash === "#contribute";
  const reading = contributing || location.hash === "#about-h";
  if (!reading && $("methodology").hidden) return;
  for (const id of ["calculator", "calculator-hero", "how-link", "reset", "method-footer"]) $(id).hidden = reading;
  $("return-link").hidden = $("methodology").hidden = !reading;
  document.title = reading ? "How estimates work · BenefitPredict" : calculatorTitle;
  if (contributing) {
    $("contribute").focus({ preventScroll: true });
    $("contribute").scrollIntoView({ block: "start" });
    return;
  }
  $(reading ? "method-title" : "calculator-title").focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function drawAbout() {
  $("cost-date").dateTime = meta.built;
  $("cost-date").textContent = formatDate(meta.built);
  $("freshness").hidden = false;
  const day = new Date(`${meta.built}T12:00`).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  $("about").innerHTML = `<p class="data-stamp">Cost data as of ${day} · Individual source files may be older.</p>
  <section class="panel"><h2>Prices and coverage</h2><ul>
    <li><strong>Clinic prices</strong> come from the rate files insurers must publish by federal law. We matched them to ${plural(meta.clinics, "King County clinic")} and suppliers, giving ${meta.prices.toLocaleString("en-US")} prices.</li>
    <li><strong>Plans and premiums</strong> are the ${meta.plans} King County plans and 2027 rates approved by the <a href="https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums">state insurance commissioner</a>.</li>
    <li><strong>Your share</strong> follows each plan's official benefit summary, including the deductible, copays, coinsurance and yearly limit.</li>
    <li><strong>Medicines</strong> use each plan's own drug list for its tier, prior authorization, step therapy, and quantity limits. Prices are the national average pharmacy cost, for both generics and brands.</li>
    <li><strong>Pharmacies</strong> come from the <a href="${ambetterSource}">Ambetter facility files</a> ${pharmacies ? `(${formatDate(pharmacies.updated)})` : ""} and the CHPW Cascade Select directories ${[2026, 2027].map(y => `<a href="${directory(y)}">${y}</a>${pharmacies?.chpwUpdated ? ` (${formatDate(pharmacies.chpwUpdated[y])})` : ""}`).join(" and ")}. Other pharmacy finders show possible matches that need confirmation for the plan and year. Unverified stores may still participate. Pharmacy choices filter plans without changing drug prices.</li>
    <li><strong>2026 and 2027</strong> use the same price files, the latest insurers have published. Contracts often change in January, so 2027 prices may shift.</li>
  </ul></section>
  <section class="panel"><h2>Savings and rewards</h2><ul>
    <li><strong>Tax credits</strong> use the 2027 IRS table. Healthplanfinder makes the final decision.</li>
    <li><strong>Cascade Care Savings</strong> is state help for incomes up to 250% of the poverty level, after federal credits. It provides up to $35 a month per adult, or $20 above 200%. It applies to Cascade Silver and Gold plans, but not Wellpoint's. People who can't get federal credits may get up to $185 each instead, and can also use it on Cascade Bronze. Some reasons for not getting credits, such as having an affordable job-based plan, rule out the state savings too.</li>
    <li><strong>Rewards</strong> reduce annual estimates only if you opt in. We count gift cards and credits at face value for eligible household members. Check activity requirements and deadlines with the insurer.</li>
  </ul></section>
  <section class="panel"><h2>What can change your bill</h2>
  <ul>
    <li>Video savings depend on the visit type and provider. Some plans limit discounts to their own virtual care service.</li>
    <li>Drug lists are read from insurers' PDFs and can change during the year. If a medicine requires preapproval, the insurer decides whether to cover it.</li>
    <li>Real visits can include extra codes, such as a lab test or a longer appointment.</li>
    <li>Hospital fees for emergencies, births, and procedures are county-wide estimates, not one hospital's price.</li>
    <li>We mark whole hospital systems. Some of their sites are freestanding and don't charge a facility fee. Ask about the exact address.</li>
    <li><strong>Care locations</strong> come from carrier network maps, hospital lists, primary care directories and visiting-member guidance. Ambetter locations include facilities listed as clinics, health centers or hospitals for the plan year. The separate enrollment county lists come from state rate filings. Location guides don’t change King County price estimates.</li>
    <li>Rate files sometimes list providers who aren't in a plan's network. We remove the hospital systems an insurer's own list leaves out, where it publishes one, but always confirm before you book.</li>
    <li>Data is thin for some insurers. UnitedHealthcare and CHPW publish few local prices, so more of their estimates borrow from other insurers.</li>
    <li>Out-of-network care isn't covered by these plans except in emergencies, and isn't estimated here.</li>
  </ul></section>`;
}

function drawSavings() {
  const { plan } = myPlan();
  const label = planLabel(plan) + " · " + state.year;
  $("saving-plan-name").textContent = label;
  const v = plan.virtual;
  const free = v?.free?.map(row => ROW_NAMES[row] + "s") || [];
  const offer = free.length ? "$0 by video for " + new Intl.ListFormat("en").format(free) + ". "
    : v?.copay?.pcp != null ? usd0(v.copay.pcp) + " for a primary care video visit. " : "";
  $("saving-video").innerHTML = `<strong>${esc(label)}</strong><br>` +
    (offer ? esc(offer) + videoTerms(plan, false) : "We haven’t confirmed a reduced video rate. Check the cost with the insurer before booking.");
  const rates = items.get("mri_knee")?.price?.[net(plan)];
  const example = $("saving-mri");
  example.hidden = !rates || rates.est || rates.high <= rates.low;
  if (!example.hidden) {
    example.innerHTML = `<strong>Knee MRI · ${esc(label)}</strong><br>
      ${usd0(rates.low)} to ${usd0(rates.high)} across King County clinics (10th to 90th percentile).
      These are estimated negotiated prices before insurance pays its share. Hospital fees may be extra.`;
  }
}

function drawMode() {
  for (const b of document.querySelectorAll("[data-mode]")) b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode));
  for (const mode of ["have", "choose", "save"]) $(mode).hidden = state.mode !== mode;
  drawPeek();
  if (state.mode === "save") { drawSavings(); save(); }
  else if (state.mode === "have") drawHave();
  else { drawKeep(); drawChoose(); }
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
  $("rewards").checked = state.rewards;
  $("video").checked = state.byVideo;
}

function wire() {
  $("guides").hidden = false;
  $("save").addEventListener("click", e => {
    const button = e.target.closest("button");
    if (!button) return;
    const { jump, tool, focus } = button.dataset;
    if (tool) { state.mode = tool; drawMode(); }
    if (jump || focus) {
      const destination = $(jump ? "saving-" + jump : focus);
      destination.focus({ preventScroll: true });
      destination.scrollIntoView({ block: jump ? "start" : "center" });
    }
  });
  document.addEventListener("click", event => {
    if (event.target.closest("[data-appeal]")) showAppeals();
    const rules = event.target.closest("[data-drug-rules]");
    if (rules) showDrugRules(rules.dataset.drugRules);
    const button = event.target.closest("[data-guide]");
    if (button) showGuide(button.dataset.guide, button.dataset.forPlan, button.dataset.topic);
  });
  $("privacy").onclick = privacySettings;
  $("reset").onclick = () => {
    modal("Reset your estimates?", `<p>This clears both calculators and any details saved in this browser.</p><button class="btn" id="confirm-reset">Clear and start over</button>`);
    $("confirm-reset").onclick = () => {
      try { localStorage.removeItem(STORE); } catch { /* storage blocked */ }
      history.replaceState(null, "", location.pathname);
      location.reload();
    };
  };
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
    if (e.target.id === "tier") { if (e.target.value) state.tier[tierKey(state.item)] = Number(e.target.value); else delete state.tier[tierKey(state.item)]; drawHave().then(() => $("tier").focus()); }
  });
  $("where").addEventListener("click", (e) => {
    const id = e.target.closest("[data-clinic]")?.dataset.clinic;
    if (id) { const i = Number(id); const { n } = clinics[i]; state.clinic = state.clinic === n ? null : n; drawHave().then(() => document.querySelector(`[data-clinic="${i}"]`)?.focus()); }
    if (e.target.closest("[data-more]")) { ui.moreClinics += 24; drawHave(); }
    if (e.target.closest("[data-retry]")) drawHave();
  });

  $("ages").addEventListener("input", (e) => {
    state.ages = e.target.value;
    const n = parseAges(state.ages).length;
    if (n > state.size) { state.size = n; $("size").value = n; }
    drawChoose();
  });
  $("income").addEventListener("input", (e) => { state.income = e.target.value; drawChoose(); });
  $("size").addEventListener("input", (e) => { state.size = Math.min(12, Math.max(1, Number(e.target.value) || 1)); drawChoose(); });
  $("rewards").addEventListener("change", (e) => { state.rewards = e.target.checked; drawChoose(); });
  $("video").addEventListener("change", (e) => { state.byVideo = e.target.checked; drawChoose(); });
  $("review-pregnancy").onclick = () => {
    $("eligibility").open = true;
    $("pregnant").focus({ preventScroll: true });
    $("eligibility").scrollIntoView({ block: "center" });
  };
  $("pregnant").addEventListener("change", (e) => { ui.pregnant = e.target.checked; drawChoose(); });
  $("pregnant-when").addEventListener("change", (e) => { ui.pregnancyEnded = e.target.value === "ended"; drawChoose(); });
  $("pregnant-age").addEventListener("change", (e) => { ui.pregnantAge = Number(e.target.value); drawChoose(); });
  $("no-federal").addEventListener("change", (e) => { ui.noFederal = e.target.checked; drawChoose(); });
  $("starters").innerHTML = Object.keys(quick).map((n) => `<button type="button" class="chip big" data-starter="${n}" aria-pressed="false">${n}</button>`).join("") + `<button type="button" class="link" data-clear>Clear all</button>`;
  $("more-examples").onclick = showExamples;
  $("selected-examples").onclick = e => {
    const button = e.target.closest("[data-remove-example]");
    if (button) { toggleStarter(button.dataset.removeExample); $("more-examples").focus({ preventScroll: true }); }
  };
  $("starters").addEventListener("click", (e) => {
    const name = e.target.closest("[data-starter]")?.dataset.starter;
    if (name) toggleStarter(name);
    if (e.target.closest("[data-clear]")) { state.care = {}; careExamples = new CareExamples({}); drawOptions("choose"); drawChoose(); }
  });
  $("cart").addEventListener("click", (e) => {
    const b = e.target.closest("[data-step]");
    if (!b) return;
    const { id, step } = b.dataset;
    const qty = Math.min(365, (state.care[id] || 0) + Number(step));
    careExamples.edit(id, qty);
    if (qty > 0) state.care[id] = qty; else delete state.care[id];
    drawOptions("choose"); drawChoose(); flash([id]);
    $("cart").querySelector(`[data-id="${id}"][data-step="${step}"]`)?.focus();
  });
  $("keep").addEventListener("input", e => {
    if (e.target.id === "store-q") drawStores();
    if (e.target.id === "keep-q") { ui.keepQuery = e.target.value; loadDoctors(); drawKeep(); }
  });
  $("keep").addEventListener("click", (e) => {
    const add = e.target.closest("[data-keep]");
    const drop = e.target.closest("[data-drop]");
    if (add) {
      const { keep, npi, store } = add.dataset;
      if (store) toggleKeep({ pharmacy: store });
      else if (npi) { const d = doctors.doctors.find((x) => x[0] === npi); toggleKeep({ npi, name: d[1], in: d[3] }); }
      else toggleKeep({ clinic: clinics[Number(keep)].n });
    } else if (drop) state.keep.splice(Number(drop.dataset.drop), 1);
    else return;
    drawKeep(); drawChoose();
    if (add) $(add.dataset.store ? "store-q" : "keep-q").focus({ preventScroll: true });
  });
  $("keep").addEventListener("change", e => {
    if (e.target.id === "store-only") {
      state.listedOnly = e.target.checked;
      state.includeFinders = false;
      drawStores();
    } else if (e.target.id === "include-finders") state.includeFinders = e.target.checked;
    else if (e.target.id === "keep-all") ui.keepAll = e.target.checked;
    else return;
    drawChoose();
  });
  $("keep").addEventListener("focusin", (e) => { if (e.target.id === "keep-q") loadDoctors(); });
  new IntersectionObserver(([seen]) => { ui.plansSeen = seen.isIntersecting || seen.boundingClientRect.bottom < 0; drawPeek(); }).observe($("plans"));
  $("plans").addEventListener("change", (e) => {
    if (e.target.id === "travel" && e.target.value) return changeTravel([...state.travel, e.target.value]);
    const id = e.target.dataset.select;
    if (id) {
      if (e.target.checked) selected.add(id); else selected.delete(id);
      updateSelection();
    }
    if (["sort", "metal", "level"].includes(e.target.id)) { const { id } = e.target; state[id] = e.target.value; drawChoose(); $(id).focus(); } });
  $("plans").addEventListener("click", async (e) => {
    if (e.target.closest("[data-clear-travel]")) return changeTravel([]);
    const removeState = e.target.closest("[data-remove-state]")?.dataset.removeState;
    if (removeState) return changeTravel(state.travel.filter(code => code !== removeState));
    const use = e.target.closest("[data-use]")?.dataset.use;
    if (use) {
      const { csr } = E.financialHelp(book.plans, household());
      state.year = 2027; setMine({ plan: use, csr: (planById(use).csr === "standard" && csr) || "", paid: 0, met: null });
      state.clinic = null; state.mode = "have";
      const first = Object.keys(state.care)[0];
      if (first) state.item = first;
      ui.query.have = $("have-q").value = ui.clinicQuery = "";
      ui.group.have = items.get(state.item).group;
      ui.moreClinics = 0;
      $("year-note").textContent = "";
      fillInputs(); drawOptions("have"); drawMode(); scrollTo({ top: 0, behavior: "smooth" });
    }
    if (e.target.id === "toggle-stores") {
      state.listedOnly = !state.listedOnly;
      state.includeFinders = false;
      drawStores();
      drawChoose();
      $("toggle-stores")?.focus();
    }
    if (e.target.closest("[data-all]")) { ui.morePlans = true; drawChoose(); }
    if (e.target.id === "compare") comparePlans();
    if (e.target.id === "share") sharePlans();
  });
}

try {
  let clinicRows;
  [books, care, clinicRows, zips, meta, pharmacies, finders, areas, leads, complaints] = await Promise.all([
    ...["plans", "services", "clinics", "zips", "meta"].map(load),
    load("pharmacies").catch(() => null),
    load("pharmacy-finders").catch(() => null),
    load("areas").catch(() => null),
    load("area-leads").catch(() => null),
    load("complaints").catch(() => null),
  ]);

  for (const s of pharmacies?.rows || []) s.finders = finders?.matches[storeKey(s)];
  stores = new Map((pharmacies?.rows || []).map(s => [storeKey(s), s]));
  book = books[2027]; // the only year still for sale
  destinations = travelDestinations(areas, book.plans, 2027);
  clinics = clinicRows;
  clinicByName = new Map(clinics.map((c, i) => [c.n, i]));
  carrierIndex = Object.fromEntries(meta.carriers.map((c, i) => [c.id, i]));
  items = new Map([...care.services, ...care.drugs].map((it) => [it.id, it]));
  for (const it of care.drugs) if (it.twin) it.twinItem = items.get(it.twin);
  let raw = null;
  if (/^#%7b/i.test(location.hash)) {
    try { raw = JSON.parse(decodeURIComponent(location.hash.slice(1))); } catch { /* use defaults */ }
    history.replaceState(null, "", location.pathname);
  } else {
    try { raw = JSON.parse(localStorage.getItem(STORE)); remember = raw?.remember === true; } catch { /* storage unavailable */ }
  }
  restore(raw);
  careExamples = restoreExamples(state.care, remember ? raw?.grouping : null);
  // Only restore sensitive answers from an opted-in local save, never from a URL.
  if (remember && typeof raw?.pregnancy?.ended === "boolean") {
    ui.pregnant = true;
    ui.pregnancyEnded = raw.pregnancy.ended;
    ui.pregnantAge = raw.pregnancy.age;
    $("eligibility").open = true;
  }
  if (raw?.keepAll === false) ui.keepAll = false;
  ui.group.have = items.get(state.item).group;
  $("status").hidden = true;
  fillInputs(); drawPicker("have"); drawPicker("choose"); drawAbout(); wire(); drawMode();
  window.addEventListener("hashchange", showPage);
  showPage();
} catch (err) {
  console.error(err);
  $("status").hidden = false;
  $("status").innerHTML = 'Prices didn’t load. Check your connection. <button class="link">Try again</button>';
  $("status").querySelector("button").onclick = () => location.reload();
}

function modal(title, html) {
  $("modal-title").textContent = title;
  $("modal-content").innerHTML = html;
  $("modal").showModal();
  $("modal").scrollTop = 0;
}

function showAppeals() {
  const { plan } = myPlan();
  const route = appealRoute(plan, state.year);
  const link = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${esc(label)} ↗</a>`;
  modal("Bill corrections and appeals", `<div class="guide appeal-guide">
    <p>Start with the plan you had on the date of care. A difference from this estimate alone doesn’t mean the bill is wrong.</p>
    <div class="guide-note">
      <b>${esc(planLabel(plan))} · ${state.year}</b>
      <p>${esc(route?.instructions || "Follow the filing instructions on your denial notice or call the member number on your insurance card.")}</p>
      ${route?.booklet ? `<p>File an internal appeal within <b>${route.deadlineDays} days</b> of receiving the original adverse decision.</p>` : ""}
      ${route ? link(route.url, route.label) : ""}
      ${route?.booklet ? `<p>${link(route.booklet, "Your plan’s appeal instructions (PDF)")}</p>` : ""}
    </div>
    <p class="small"><strong>Check the denial deadline now.</strong> Follow the notice even while seeking a correction or filing a complaint. If waiting could seriously jeopardize your health, call the insurer now to request an expedited review and ask your clinician to support it.</p>
    <h3>What happened?</h3>
    <details class="topic"><summary>The bill has a mistake or looks too high</summary>
      <p>Ask the provider for an itemized bill. Compare the date, services, quantities and payments with the insurer’s explanation of benefits (EOB). The EOB shows your share of a processed claim.</p>
      <p>For a duplicate charge, wrong code or missing payment, call the billing office. Ask for a correction, a resubmitted claim if needed and a written hold on collections while they investigate. Confirm any hold and due date.</p>
      <p>If there’s no EOB, ask whether the provider billed the right plan. If the insurer used the wrong deductible or network rate, ask it to reprocess the claim and check your appeal deadline.</p>
      ${link("https://www.cms.gov/initiatives/your-patient-rights/medical-bill-rights/get-help/guides-resources/check-your-bill-errors", "Federal bill checklist")}
    </details>
    <details class="topic"><summary>My insurer denied care, a drug or payment</summary>
      <p>Ask the insurer for the reason in writing, the policy provision and the records it relied on. Ask your clinician for supporting notes or a letter of medical necessity. For a drug, ask your prescriber about prior authorization or a formulary exception.</p>
      <p>Use the member appeal process above. Include the claim or authorization number, date of care, denial, relevant records and the decision you want changed. Keep copies, call reference numbers and proof of submission.</p>
      <blockquote>“I’m appealing the decision dated [date] for [service]. I believe the plan covers it because [reason]. Please review the attached evidence and send me a written decision.”</blockquote>
      ${link("https://www.insurance.wa.gov/insurance-resources/health-insurance/appealing-health-insurance-denial/how-appeal-health-insurance-denial", "Washington appeal guide")}
    </details>
    <details class="topic"><summary>I got a surprise out-of-network bill</summary>
      <p>Emergency care and some services at in-network facilities may have special protections. Ask the insurer and billing office to review the charge under surprise billing rules and confirm your in-network share. If unresolved, contact the state insurance commissioner.</p>
      ${link("https://www.insurance.wa.gov/insurance-resources/health-insurance/how-health-insurance-works/what-consumers-need-know-about-surprise-or-balance-billing", "Washington surprise billing protections")}
    </details>
    <details class="topic"><summary>My appeal failed or the insurer isn’t responding</summary>
      <p><b>Denial upheld?</b> Check the final notice for independent external review eligibility, filing instructions and the deadline. In urgent cases, ask if you can request external review alongside your internal appeal.</p>
      ${link("https://www.healthcare.gov/using-marketplace-coverage/appealing-insurance-company-decisions/", "External and urgent reviews")}
      <p><b>Delays, mishandling or possible rule violations?</b> File a complaint with Washington’s Office of the Insurance Commissioner. A complaint doesn’t replace an appeal.</p>
      ${link("https://www.insurance.wa.gov/complaints-appeals-fraud/complaints/file-complaint-or-check-your-complaint-status", "File a Washington insurance complaint")}
    </details>
    <p class="small muted">Send claim details only through official channels. Never post medical or insurance information in a public site report.</p>
  </div>`);
}

function privacySettings() {
  modal("Your privacy", `<p>Calculations run in this browser. The site requests price files by service. Its host can log file requests and IP addresses.</p>
    <label class="check"><input type="checkbox" id="remember" ${remember ? "checked" : ""}> Remember my details on this device</label>
    <p class="small">This includes ages, income, pregnancy selection, selected examples, care, providers, pharmacies, travel states, ZIP code and spending. Leave this off on shared devices. Turning it off removes previously saved details. The federal tax credit eligibility answer is never saved.</p>
    <button class="link" id="forget">Remove saved details</button>
    <p role="status" id="saved"></p><a href="./terms.html">Terms of use</a>`);
  $("forget").onclick = () => {
    $("remember").checked = false;
    $("remember").dispatchEvent(new Event("change"));
  };
  $("remember").onchange = e => {
    try {
      if (e.target.checked) storeDetails();
      else localStorage.removeItem(STORE);
      remember = e.target.checked;
      $("saved").textContent = remember ? "Saving enabled." : "Saved details removed.";
    } catch {
      e.target.checked = remember;
      $("saved").textContent = "Browser storage is unavailable.";
    }
  };
}

function sharePlans() {
  const data = comparisonData(state, ui.keepAll);
  const link = `${location.origin}${location.pathname}#${encodeURIComponent(JSON.stringify(data))}`;
  modal("Share these estimates", `<p>Anyone with the link can read the ages, household size, income, care, providers, pharmacy locations and travel states you entered.</p>
    <p>Pregnancy and federal credit eligibility answers and side-by-side selections are excluded. Results may differ.</p>
    <button class="btn" id="copy">Copy comparison link</button>
    <p role="status" id="copied"></p><input id="manual" aria-label="Comparison link" readonly hidden>`);
  $("copy").onclick = async () => {
    const status = $("copied"), manual = $("manual");
    try {
      await navigator.clipboard.writeText(link);
      status.textContent = "Link copied.";
    } catch {
      status.textContent = "Select and copy the link below.";
      manual.hidden = false;
      manual.value = link;
      manual.select();
    }
  };
}

function updateSelection() {
  const count = selected.size;
  $("compare").textContent = count ? `Compare (${count}/3)` : "Compare selected";
  $("compare").disabled = count < 2;
  for (const box of $("plans").querySelectorAll("[data-select]")) box.disabled = count >= 3 && !box.checked;
}

function comparePlans() {
  const plans = ranked.filter(r => selected.has(r.plan.id));
  const row = (label, value) => `<tr><th scope="row">${label}</th>${plans.map(r => `<td>${value(r)}</td>`).join("")}</tr>`;
  modal("Compare 2027 plans", `<div class="comparison" tabindex="0"><table>
    <thead><tr><th>Plan</th>${plans.map(r => `<th scope="col">${esc(planLabel(r.plan))}</th>`).join("")}</tr></thead>
    <tbody>
      ${state.rewards ? row("Before rewards", r => usd0(r.gross.total)) +
        row("Estimated rewards", r => r.total < r.gross.total ? `−${usd0(r.gross.total - r.total)} · ${esc(r.program.name)}` : "None counted") : ""}
      ${row(state.rewards ? "Year after rewards" : "Expected year", r => usd0(r.total))}
      ${plans.some(r => r.run.lines.some(l => l.item.group === "rx")) ? row("Preapproval", r => {
        const names = E.preapprovals(r).map(d => esc(d.name));
        return names.length ? `<strong class="alert-text">Required for ${names.join(", ")}</strong>` : "None flagged. Check drug list.";
      }) : ""}
      ${plans.some(r => unlisted(r.run).length) ? row("Not on drug list", r =>
        unlisted(r.run).map(l => `<span class="tag unlisted">${esc(l.item.name)}</span>`).join(" ") || "—") : ""}
      ${row("Monthly premium", r => usd(r.monthly))}
      ${row("Annual care", r => usd0(r.care))}
      ${row("Deductible", r => usd0(r.design.deductible))}
      ${row("Separate drug deductible", r => usd0(r.design.rx_deductible || 0))}
      ${row("Individual limit", r => usd0(r.design.oop_max))}
      ${row("Best case", r => usd0(r.best))}
      ${row("Worst case", r => usd0(r.worst))}
      ${state.keep.some(k => !k.pharmacy) ? row("Providers listed", r => `${r.kept.length - r.missing} of ${r.kept.length}`) : ""}
      ${row("Where to get care", r => esc(areaInfo(areas, r.plan, 2027)?.summary || "Check with insurer"))}
      ${row("WA complaints", r => complaintSummary(complaints, r.plan))}
      ${row("Plan highlights", r => {
        const benefits = planHighlights(r.plan, 2027);
        return benefits.length ? benefitList(benefits) : "No verified highlights yet";
      })}
      ${plans[0].stores.map(s => row(esc(storeLabel(s)), r => storeStatus(s, r.plan, 2027))).join("")}
      ${row("Pharmacies", r => `<a href="${pharmacyRoutes[r.plan.carrier][0]}" target="_blank" rel="noopener noreferrer">Check network ↗</a>`)}
      ${row("Benefits", r => `<a href="${esc(r.plan.source || r.design.source)}">Summary</a>`)}
    </tbody></table></div><p class="small">Estimates use one person’s deductible and limit. Check coverage and network details before enrolling.</p>
    <p class="small">Complaint counts cover businesses of different sizes and can span products. They don’t measure claim denial rates.</p>`);
}

function areaPreview(plan, year) {
  const info = areaInfo(areas, plan, year);
  return info ? `<button class="area-preview" data-guide="areas" data-for-plan="${plan.id}">
    <span>Where to get care</span> ${esc(info.summary)} →</button>` : "";
}

// Browsing the guide only changes a comparison when someone explicitly keeps a store.
function showGuide(kind, planId, topic) {
  if (kind === "complaints") {
    const plan = planId ? planById(planId, state.mode === "have" ? state.year : 2027) : null;
    modal("Complaints and preapprovals", complaintGuide(complaints, plan));
    return;
  }
  const geography = kind === "areas";
  const pharmacy = kind === "pharmacy";
  const highlights = kind === "highlights";
  const current = state.mode !== "choose";
  const year = current ? state.year : 2027;
  modal(geography ? "Where to get care" : pharmacy ? "Find pharmacies" : highlights ? "Plan highlights" : "What counts as preventive care?", `
    <div class="guide">
      <div class="guide-fields">
        <label>Year<select id="guide-year"><option>2026</option><option>2027</option></select></label>
        <label>Marketplace plan<select id="guide-plan"></select></label>
      </div>
      <div id="guide-benefits"></div>
      ${highlights ? '<p class="small muted">Selected benefits with published sources. Other plans may also cover these services. To include rewards in annual estimates, select “I plan to earn all available rewards” when comparing plans.</p>' : ""}
      ${geography ? `<label for="area-mode">Show me</label>
        <select id="area-mode"><option value="care">Medical care locations</option><option value="sold">Where residents can enroll</option></select>` : ""}
      <label for="guide-search">${geography ? "Search listed locations" : pharmacy ? "Search local listings" : highlights ? "Search benefits or plans" : "Explore preventive care"}</label>
      <input type="search" autocomplete="off" id="guide-search" placeholder="${geography ? "State, listed city or WA county" : pharmacy ? "Pharmacy, address, city or ZIP" : highlights ? "Try travel, rewards or a plan name" : "Try vaccines, colonoscopy or blood tests"}">
      ${pharmacy ? '<label class="check"><input type="checkbox" id="ninety"> Only CHPW locations listed for 90-day supplies</label>' : ""}
      <p role="status" id="guide-count" class="small muted"></p>
      <div id="guide-results"></div>
    </div>`);
  const yearSelect = $("guide-year"), planSelect = $("guide-plan"), search = $("guide-search");
  yearSelect.value = year;
  search.value = topic || "";
  let limit = 8;
  function changeYear(id) {
    const plans = books[yearSelect.value].plans;
    planSelect.innerHTML = '<option value="">All plans</option>' + meta.carriers.map(c => {
      const group = plans.filter(p => p.carrier === c.id);
      return group.length ? `<optgroup label="${esc(c.name)}">${group.map(p => `<option value="${p.id}">${esc(planLabel(p))}</option>`).join("")}</optgroup>` : "";
    }).join("");
    planSelect.value = plans.some(p => p.id === id) ? id : "";
    refresh();
  }
  function refresh() {
    const y = Number(yearSelect.value);
    const plan = planById(planSelect.value, y);
    if (geography) {
      const sold = $("area-mode").value === "sold";
      $("guide-benefits").innerHTML = `<div class="guide-note">${sold
        ? "These filings show where residents can buy each plan. Members may have access to care beyond these counties. Prices on this site are for King County."
        : "Check routine care separately from emergency care. Some insurers list hospitals, others list clinics or regions. A match doesn’t guarantee coverage for a specific provider or service."}
        ${areas ? `<p>Sources checked ${formatDate(areas.checked)}.</p>` : ""}</div>`;
      search.placeholder = sold ? "Washington county" : "State, listed city or WA county";
      const candidates = plan ? [plan] : books[y].plans;
      const results = areaResults(areas, y, candidates, carrier, search.value, sold, esc);
      const hints = sold ? "" : areaLeads(leads, candidates, carrier, search.value, esc);
      $("guide-count").textContent = areas ? `${plural(results.count, "plan")} · ${y}` : "Location data is unavailable.";
      $("guide-results").innerHTML = areas ? results.html + hints : "";
      return;
    }
    if (highlights) {
      const words = search.value.toLowerCase().trim().split(/\s+/);
      const matches = (plan ? [plan] : books[y].plans).map(p => {
        const benefits = planHighlights(p, y).filter(h => {
          const text = [planLabel(p), h.label, h.detail].join(" ").toLowerCase();
          return words.every(w => text.includes(w));
        });
        return { p, benefits };
      }).filter(entry => entry.benefits.length);
      $("guide-count").textContent = matches.length ? `${plural(matches.length, "plan")} with verified highlights in ${y}` : "No verified highlights for this selection. Check the plan booklet.";
      $("guide-results").innerHTML = !plan ? groupedBenefits(matches) : matches.map(({p, benefits}) =>
        `<section class="benefit-group"><h3>${esc(planLabel(p))}</h3>${benefitList(benefits)}</section>`).join("");
      return;
    }
    const local = pharmacies && (!plan || isCascadeSelect(plan) || plan.carrier === "ambetter" || pharmacies.rows.some(s => finderMatch(s, plan.carrier)));
    const selection = y + ":" + planSelect.value;
    const benefits = $("guide-benefits");
    if (benefits.dataset.selection !== selection) {
      benefits.dataset.selection = selection;
      benefits.innerHTML = pharmacy ? networkGuide(plan, y) : preventionGuide(plan, y);
    }
    if (pharmacy) {
      search.hidden = search.labels[0].hidden = !local;
      const extended = $("ninety");
      extended.closest("label").hidden = !local || Boolean(plan && !isCascadeSelect(plan));
      if (extended.closest("label").hidden) extended.checked = false;
      if (!local) {
        $("guide-results").innerHTML = "";
        $("guide-count").textContent = pharmacies ? "Use the insurer’s lookup above. We don’t have local listings for this plan." : "Local listings unavailable. Use the insurer links above.";
        return;
      }
      const leads = !plan && !extended.checked ? pharmacyLeads(books[y].plans, search.value) : [];
      const hits = searchStores(localStores(pharmacies, plan, y, extended.checked), search.value);
      const partial = plan && !isCascadeSelect(plan) && plan.carrier !== "ambetter";
      $("guide-count").textContent = hits.length ? plural(hits.length, "location") + (partial ? " in the finder · verify your plan" : "") : "No local match. Check the insurer before ruling out a pharmacy.";
      const examples = leads.length ? `<div class="suggestions"><b>Check these insurer references</b>
        <p>These examples don’t confirm a particular store or plan.</p>
        ${leads.map(pharmacyRoute).join("")}</div>` : "";
      $("guide-results").innerHTML = `<ul class="rows locations">${hits.slice(0, limit).map(s => {
        const matches = books[y].plans.filter(p => listed(pharmacies, s, p, y) && (!plan || plan.id === p.id) && (!extended.checked || isCascadeSelect(p)));
        const ambetter = matches.some(p => p.carrier === "ambetter");
        const chpw = matches.some(isCascadeSelect);
        const key = storeKey(s);
        const on = state.keep.some(k => k.pharmacy === key);
        return `<li><b>${esc(s.name)}</b>${storeAccess(s)}${chpw && s.ninety ? ' <span class="tag">CHPW 90-day supply</span>' : ""}
          <div>${esc(s.street)}, ${esc(s.city)} ${s.zip}</div>
          ${chpw ? `<a href="${directory(y)}#page=${s.page}" target="_blank" rel="noopener noreferrer">CHPW Cascade Select · p. ${s.page} ↗</a>` : ""}
          ${ambetter ? `<a href="${ambetterSource}" target="_blank" rel="noopener noreferrer">Ambetter · NPI ${esc(s.npi)} ↗</a>` : ""}
          ${extended.checked ? "" : finderLinks(s, plan)}
          ${matches.length && !plan ? `<details><summary>${plural(matches.length, "plan")} listing this location</summary>
            ${matches.map(p => esc(planLabel(p))).join("<br>")}</details>` : ""}
          ${!current && y === 2027 ? `<button type="button" class="link" data-add-store="${esc(key)}" aria-pressed="${on}">${on ? "✓ Added · Remove" : "+ Keep this pharmacy"}</button>` : ""}
          </li>`;
      }).join("")}</ul>
        ${hits.length > limit ? '<button class="link" id="more-locations">Show more locations</button>' : ""}${examples}`;
      for (const button of $("guide-results").querySelectorAll("[data-add-store]")) {
        button.onclick = () => {
          toggleKeep({ pharmacy: button.dataset.addStore });
          drawKeep();
          drawChoose();
          const on = button.getAttribute("aria-pressed") !== "true";
          button.setAttribute("aria-pressed", on);
          button.textContent = on ? "✓ Added · Remove" : "+ Keep this pharmacy";
        };
      }
      if ($("more-locations")) $("more-locations").onclick = () => { limit += 12; refresh(); };
    } else {
      const words = search.value.toLowerCase().trim().split(/\s+/);
      const notes = plan ? planHighlights(plan, y) : [];
      const results = topics.filter(([title, eligible, other, , keywords]) =>
        words.every(w => [title, eligible, other, keywords].join(" ").toLowerCase().includes(w)));
      $("guide-count").textContent = results.length ? "General guidance for in-network care. Age, risk and timing matter." : "No topic found. Try a shorter search or ask your plan.";
      $("guide-results").innerHTML = results.map(([title, eligible, other, url, ids]) =>
        `<details class="topic" ${search.value || (current && ids.split(" ").includes(state.item)) ? "open" : ""}>
          <summary>${title}</summary><b>Often preventive</b><p>${eligible}</p>
          ${ids.startsWith("vaccine") && notes.some(h => h.topic === "vaccine") ? benefitList(notes.filter(h => h.topic === "vaccine"))
            : `<b>Check separately</b><p>${other}</p>`}
          ${ids.includes("colonoscopy") && notes.some(h => h.topic === "colonoscopy") ? benefitList(notes.filter(h => h.topic === "colonoscopy")) : ""}
          ${ids.includes("colonoscopy") ? `<p><a href="${colonLaw}" target="_blank" rel="noopener noreferrer">Washington law ↗</a> also requires coverage for qualifying high-risk people under 50. Confirm cost sharing and screening frequency.</p>` : ""}
          ${ids.includes("mammo_dx") ? `<a href="${breastLaw}" target="_blank" rel="noopener noreferrer">Washington law ↗</a> · ` : ""}
          <a href="${url}" target="_blank" rel="noopener noreferrer">Federal guidance ↗</a>
        </details>`).join("") + `<p class="small">Before scheduling, ask the provider why the service is being ordered and for the billing codes. Confirm the provider, lab and facility with your insurer. <a href="https://www.healthcare.gov/coverage/preventive-care-benefits/" target="_blank" rel="noopener noreferrer">Preventive care basics ↗</a></p>`;
    }
  }
  yearSelect.onchange = () => changeYear(planSelect.value);
  planSelect.onchange = refresh;
  search.oninput = () => { limit = 8; refresh(); };
  if (geography) $("area-mode").onchange = () => { search.value = ""; refresh(); };
  if (pharmacy) $("ninety").onchange = refresh;
  changeYear(planId || (current ? mine().plan : ""));
}

function finderLinks(s, plan) {
  const ids = finderNames(s).filter(id => !plan || plan.carrier === id);
  if (!ids.length) return "";
  return `<div class="finder-links">Finder matches · verify plan
    <div>${ids.map(id => `<a href="${esc(finderUrl(s, id))}" target="_blank" rel="noopener noreferrer">${esc(carrier(id).name)} ↗</a>`).join(" ")}</div></div>`;
}

function pharmacyRoute(id) {
  const [url, hint, specialty] = pharmacyRoutes[id];
  const date = id === "wellpoint" && finders ? "Base West directory · " + formatDate(finders.wellpointPublished)
    : finders && ["regence", "bridgespan", "uhc"].includes(id) ? "Finder checked " + formatDate(finders.checked)
    : id === "kaiser" ? "Facility pages checked Dec 11, 2026 · verify plan"
    : ["lifewise", "premera", "molina"].includes(id) ? "Insurer lookup only · no directory date verified" : "";
  return `<p>${date ? `<b>${esc(carrier(id).name)} · ${date}</b><br>` : ""}${hint} <a href="${url}" target="_blank" rel="noopener noreferrer">${esc(carrier(id).name)} pharmacy information ↗</a>
      ${specialty ? `<a href="${specialty}" target="_blank" rel="noopener noreferrer">Specialty network ↗</a>` : ""}</p>`;
}

function networkGuide(plan, year) {
  const plans = books[year].plans;
  const others = [...new Set(plans.map(p => p.carrier))];
  return `<div class="guide-note">
    ${plan ? pharmacyRoute(plan.carrier) : `<details><summary>All insurer pharmacy lookups</summary>${others.map(pharmacyRoute).join("")}</details>`}
    ${pharmacies && (!plan || isCascadeSelect(plan)) ? `<p><a href="${directory(year)}" target="_blank" rel="noopener noreferrer">CHPW Cascade Select ↗</a>${pharmacies.chpwUpdated ? " · " + formatDate(pharmacies.chpwUpdated[year]) : ""}</p>` : ""}
    ${pharmacies && (!plan || plan.carrier === "ambetter") ? `<p><a href="${ambetterSource}" target="_blank" rel="noopener noreferrer">Ambetter facility directory ↗</a> · ${formatDate(pharmacies.updated)}</p>` : ""}
    ${!plan && finders ? `<p>Regence, BridgeSpan and UnitedHealthcare finders checked ${formatDate(finders.checked)}. Wellpoint Base West directory dated ${formatDate(finders.wellpointPublished)}.</p>` : ""}
    ${!plan || (!isCascadeSelect(plan) && plan.carrier !== "ambetter") ? "<p>Finder matches are partial. They don’t confirm your plan or year.</p>" : ""}
    Confirm the store, prescription and supply before enrolling.
  </div>`;
}

function groupedBenefits(matches, compact = false) {
  const groups = new Map();
  for (const { p, benefits } of matches) {
    for (const h of benefits) {
      const key = JSON.stringify([h.label, h.detail]);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push({ p, h });
    }
  }
  const ordered = [...groups.values()].sort((a, b) => a[0].h.label.localeCompare(b[0].h.label, "en", { numeric: true }));
  return ordered.map(entries => {
    const { label, detail } = entries[0].h;
    const names = [...new Set(entries.map(({ p }) => carrier(p.carrier).name))];
    const links = entries.map(({ p, h }) =>
      `<a href="${esc(h.source)}" target="_blank" rel="noopener noreferrer">${esc(planLabel(p))} ↗</a>`).join("<br>");
    const plans = `${esc(names.join(", "))} · ${plural(entries.length, "plan")}`;
    if (compact) return `<details class="benefit-sources"><summary>${esc(label)} · ${plans}</summary>
      <p>${esc(detail)}</p>${links}</details>`;
    return `<section class="benefit-group"><h3>${esc(label)}</h3><p>${esc(detail)}</p>
      <details class="benefit-sources"><summary>${plans}</summary>${links}</details></section>`;
  }).join("");
}

function benefitList(benefits) {
  return `<ul class="benefit-list">${benefits.map(h => `<li><strong>${esc(h.label)}</strong>
    <div>${esc(h.detail)} <a href="${esc(h.source)}" target="_blank" rel="noopener noreferrer">Source ↗</a></div></li>`).join("")}</ul>`;
}

function highlightPreview(plan, year) {
  const highlights = planHighlights(plan, year);
  if (!highlights.length) return "";
  return `<button type="button" class="benefit-preview" data-guide="highlights" data-for-plan="${plan.id}">
    <strong>${esc(highlights[0].label)}</strong>
    <span>Plan highlights →</span></button>`;
}

function preventionGuide(plan, year) {
  if (plan) {
    const summary = plan.source || books[year].designs[plan.design].source;
    const notes = planHighlights(plan, year).filter(h => h.topic);
    return `<div class="guide-note"><b>${year} · ${esc(planLabel(plan))}</b>
      ${notes.length ? benefitList(notes) : "<p>We haven’t verified additional screening or travel vaccine benefits for this plan. Ask your insurer about the exact service.</p>"}
      <a href="${esc(summary)}" target="_blank" rel="noopener noreferrer">Benefit summary ↗</a></div>`;
  }
  const matches = books[year].plans.map(p => ({
    p, benefits: planHighlights(p, year).filter(h => h.topic === "vaccine"),
  }));
  return `<div class="guide-note"><b>Travel vaccine benefits · ${year}</b>
    ${groupedBenefits(matches, true)}
    <p>Select a plan to check details and high-risk colon screening. Other plans may also offer coverage.</p>
    ${year === 2027 ? '<p><a href="https://www.lifewise.com/navigator/" target="_blank" rel="noopener noreferrer">LifeWise left King County in 2027 ↗</a>. Choose 2026 to see its benefits.</p>' : ""}</div>`;
}

function showDrugRules(id) {
  const current = state.mode === "have";
  const initial = id || (current ? state.item : Object.keys(state.care).find(key => items.get(key).on));
  const drugs = care.drugs.filter(d => d.on).sort((a, b) => a.name.localeCompare(b.name));
  modal("Compare drug rules", `<div class="guide">
    <div class="guide-fields">
      <label>Year<select id="rules-year"><option>2026</option><option>2027</option></select></label>
      <label>Medicine and strength<select id="rules-drug"><option value="">Choose a medicine</option>
        ${drugs.map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join("")}</select></label>
    </div>
    <p class="small muted">Checks the selected medicine without substituting a brand or generic. Plans sharing a drug list appear together. A missing flag doesn’t guarantee coverage.</p>
    <div role="status" id="rules-count"></div>
    <div id="rules-results"></div>
    <p class="small"><a href="https://www.healthcare.gov/using-marketplace-coverage/prescription-medications/" target="_blank" rel="noopener noreferrer">How to request a drug exception or appeal ↗</a></p>
  </div>`);
  const year = $("rules-year"), medicine = $("rules-drug");
  year.value = current ? state.year : 2027;
  medicine.value = items.get(initial)?.on ? initial : "";
  function render() {
    const drug = items.get(medicine.value);
    const groups = drug ? E.formularyGroups(books[year.value].plans, drug) : [];
    const selected = current && year.value === String(state.year) ? mine().plan : null;
    const includesCurrent = group => group.plans.some(plan => plan.id === selected);
    groups.sort((a, b) => Number(includesCurrent(b)) - Number(includesCurrent(a))
      || carrier(a.plans[0].carrier).name.localeCompare(carrier(b.plans[0].carrier).name));
    const flagged = groups.filter(g => g.rule?.pa).length;
    $("rules-count").textContent = drug ? `Preapproval flagged on ${flagged} of ${groups.length} drug lists` : "";
    $("rules-results").innerHTML = groups.map(group => {
      const { plans, rule } = group;
      const first = plans[0];
      const status = !rule || rule.unsure ? "Coverage unclear" : rule.out ? "Not on drug list"
        : rule.medical ? "Check medical benefits" : rule.other ? "Other strengths or forms only"
        : rule.tier === 0 ? "Preventive tier" : `Tier ${rule.tier}`;
      return `<section class="drug-rule">
        <h3>${esc(carrier(first.carrier).name)} ${includesCurrent(group) ? '<span class="tag">Your selected plan</span>' : ""}</h3>
        <p class="small muted">${plans.map(p => esc(p.name)).join(" · ")}</p>
        ${rule?.pa ? '<strong class="tag warn">Preapproval required</strong> ' : ""}
        ${rule?.out ? drugTag(status) : `<b>${status}</b>`}
        ${rule?.st ? "<p>Step therapy may require trying another medicine first.</p>" : ""}
        ${rule?.ql ? `<p>Quantity limit${rule.limit ? " · " + esc(rule.limit) : " applies"}</p>` : ""}
        ${first.drugs === "molina@2027" ? '<p class="alert-text">Uses the October 2026 list. Confirm 2027 rules.</p>' : ""}
        <a href="${esc(care.lists[first.drugs])}" target="_blank" rel="noopener noreferrer">Verify in drug list ↗</a>
      </section>`;
    }).join("");
  }
  year.onchange = medicine.onchange = render;
  render();
}
