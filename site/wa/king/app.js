import { cashExample, cashChoice, savedCash, chosenCash, cashControl, workplaceWithCash, uninsuredFallback, uninsuredSummary } from "./cash-alternatives.js?v=afc87dd865";
import { isMedicare, loadMedicare, medicareQuote, medicareYear } from "../../medicare.js?v=82d0c44bb3";
import { applyAgeDefault, appleShopper, chooseForPerson, coverageHint, drawCoveragePicker } from "./coverage-picker.js?v=3259a606ac";
import { yearSummary, quoteText, showCashPrice } from "./program-estimate.js?v=7b031cd5dc";
import { showMedicare } from "./medicare-panel.js?v=c23943adc3";
import {cashFor,cashRule,cleanCashCare} from "./cash-care.js?v=cf3a58a16a";
import { cleanFamily, distribute, enrollmentDate, familyNote, familyOptions, familyStanding, familySummary, renderFamily, renderProgress, wireFamily } from "./family.js?v=050f6d3559";
import { qualitySummary, qualityPanel as cmsQualityPanel, coverageExamples, memberSurveySummary } from "./marketplace.js?v=581d224a91";
import { cashComparison, collectLocalCash, hospitalPrices, networkReports } from "./hospital-prices.js?v=008df52289";
import { hospitalGuide, centerGuide, clinicEvidence, linkedHospital } from "./community.js?v=c8b983386b";
import { installScenarios, surveyGroup, surveySamples, quick, groups, examples, extraServices, yearLabels, searchExamples, CareExamples, restoreExamples } from "./examples.js?v=7c77fde525";
import { complaintGuide, complaintSummary } from "./complaints.js";
import { areaInfo, areaResults, areaLeads, travelDestinations, matchesTravel, travelStates } from "./areas.js";
import { appealRoute, appealDocument, appealIssues, appealLetter, documentAccess } from "./appeals.js?v=a15e787eab";
import { regencePage } from "./regence.js?v=c4bdce58c7";
import { regenceLocation, finderMatch, listed, localStores, searchStores, storeKey, storeLabel } from "./pharmacies.js?v=2eb709a13c";
import { breastBenefit, directory, isCascadeSelect, pharmacyLeads, pharmacyRoutes, planHighlights, regenceVideoBenefit } from "./coverage.js?v=dc51857fbe";
import { authorizationGuide } from "./authorizations.js?v=62027d1a50";
import { currentDoctors } from "./providers.js";
import { rewardProgram } from "./rewards.js";
import { privateComparison, evidence, matches, hsaEstimate, reconcile, crossing } from "./insights.js?v=3570096792";
import { householdError, parseAges } from "./inputs.js?v=17dc044e63";
import * as E from "./engine.js?v=571ea11757";
import { appleCompareView, appleEstimate, appleId, appleOptions, applePanel, applePlan, appleValue, appleWhere, formatAges, groupSwitcher, kidsMonthlyPremium } from "./apple-plan.js?v=00d2fc8ec6";
import { createCodeReader, getProcedureInfo, guessBenefitRow, isQuantityUnitCode, parseCodeQuery, renderCodeClinics, renderCodeEob, searchIndex } from "./code-lookup.js?v=24d37cd0e0";
import { activePerson, activePregnancies, cleanPeople, createPerson, hasSelectedCoverage, marketplacePeople, migrateLegacyHousehold, personCompletedForYear, personLabel, personProgressForYear } from "./people.js?v=380c04d244";
import { fetchWorkplaceRate, findWorkplacePlans, renderWorkplaceEob, renderWorkplaceWhere } from "./ratecommons.js?v=fed8396d82";
import { billSplitBar, checklistProgressBar, costCompositionBar, fplThermometer, spendingJourney } from "./visuals.js?v=6fa2d576a9";
import { openGuidedWizard } from "./wizard.js?v=b6019cc517";
import {cleanWatches,watchKey,clinicWatch,codeWatch,rateMoney,increased,changeText} from "./saved-care.js?v=ebf1a8ed20";
import { householdOffline } from "./household-offline.js?v=222d1aae36";
import { cancelInstall, receiveInstall } from "./household-transfer.js?v=7ae840799b";
import { waJson } from "../data-base.js?v=6d6d09de78";
import { cleanCodeGroupLabel, looksLikeCodeQuery, scoreServices, searchServices } from "./care-search.js?v=a5c820fc0e";

const county = document.body.dataset.county || "King";
const countySlug = county.toLowerCase().replaceAll(" ", "-");
const isKing = county === "King";
const localLabel = county + " County";
const pricingNote = !isKing ? "No local rate matched this network for these services. We apply the plan’s benefits to typical rates from other local insurers, or a statewide estimate if local prices are missing." : "This insurer has prices from fewer than three local clinics for each listed service. We estimate those prices using other insurers’ rates and apply this plan’s cost-sharing rules.";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
const usd0 = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

const ambetterSource = "https://www.ambetterhealth.com/en/wa/json-file-directory/";
const appOnly = location.search === "?care=import";
const STORE = `benefitpredict.wa.${countySlug}${appOnly ? ".app" : ""}.v2`;
const OPT_OUT = "benefitpredict.no_remember";
// Only the original King County calculator may inherit the old opt-in settings.
try {
  const previous = isKing && !appOnly ? localStorage.getItem("benefitpredict.v2") : null;
  if (previous !== null) {
    if (localStorage.getItem(STORE) === null) localStorage.setItem(STORE, previous);
    localStorage.removeItem("benefitpredict.v2");
  }
} catch { /* Storage may be blocked or full. */ }
let careExamples;

function updateEnrollment() {
  const now = new Date();
  const badge = $("enrollment-deadline");
  const deadline = enrollmentDate(now, true);
  badge.hidden = !deadline;
  if (badge.textContent !== deadline) badge.textContent = deadline;
  const hint = $("enrollment-date");
  if (hint) {
    const full = enrollmentDate(now);
    if (hint.textContent !== full) hint.textContent = full;
  }
}

// Keep both notices current when someone leaves the calculator open overnight.
// Keep one set of live county links in visual and keyboard order.
const desktopHeader = matchMedia("(min-width: 1160px)");
function placeCountyInfo() {
  const before = desktopHeader.matches ? $("how-link") : $("toggle-hero");
  before.before($("county-info"));
}
placeCountyInfo();
desktopHeader.addEventListener("change", placeCountyInfo);

updateEnrollment();
document.addEventListener("visibilitychange", updateEnrollment);
setInterval(updateEnrollment, 60_000);

/** Open enrollment runs November 1 to January 15, when most visitors are picking a plan. */
function enrolling(now = new Date()) {
  const month = now.getMonth() + 1;
  return month >= 11 || (month === 1 && now.getDate() <= 15);
}

let comparison;
let state = {
  customRewards: false, caps: {}, swap: false, denied: false,
  byVideo: true, rewards: false, blueCard: false,  mode: enrolling() ? "choose" : "have", year: new Date().getFullYear() < 2027 ? 2026 : 2027, mine: {}, zip: "", item: "mri_knee", clinic: null, tier: {},
  family: cleanFamily(null, {}), people: [createPerson({ id: "p1", age: 40 }, 0)], activePersonId: "p1", ages: "40", income: "", size: 1, care: { ...quick["Mostly healthy"] }, keep: [], travel: [], listedOnly: false, includeFinders: false, sort: "total", metal: "", market: "", insurer: "", hsaOnly: false, level: "mid",
};
// Session controls. Only the pregnancy selection can be saved locally.
const ui = { group: { have: "", choose: "" }, query: { have: "", choose: "" }, clinicQuery: "", miles: "", moreClinics: 0, morePlans: false, keepQuery: "", keepAll: true, noFederal: false, pregnant: false, pregnantAge: null, pregnancyEnded: false, apple: "", chooseGroup: "", travelOpen: false, filtersOpen: false, codeLookup: null, mapCode: "", rcSearch: { loading: false, results: [], error: "", query: "" }, rcRate: null, rankedTop: null, userPickedPlans: new Map(), userPickedCare: false };
const codeReader = createCodeReader({ local: ["localhost", "127.0.0.1"].includes(location.hostname) });
let curatedCodes = new Set();
const parseMapCode = text => parseCodeQuery(String(text || "").split("·")[0]);
// An Apple Health choice is an eligibility answer: kept for the session, saved only with Remember my details, never in links.
let pdl = null, pdlState = "idle";
function loadPdl(onDone) {
  if (pdlState === "ready" || pdlState === "loading") return;
  pdlState = "loading";
  waJson("apple-health/pdl.json")
    .then(d => { pdl = d; pdlState = "ready"; }, () => { pdl = null; pdlState = "error"; })
    .then(onDone);
}
let appleProviderOne = null, appleProviderOneState = "idle";
function loadAppleProviderOne(onDone) {
  if (appleProviderOneState === "ready" || appleProviderOneState === "loading" || appleProviderOneState === "missing") return;
  appleProviderOneState = "loading";
  waJson(`${countySlug}/data/apple-providerone.json`)
    .then(d => {
      appleProviderOne = { ...d, npiSet: new Set(d.npis || []), practiceNpiSet: new Set(d.practiceNpis || []), clinicSet: new Set(d.clinics || []) };
      appleProviderOneState = "ready";
    }, () => {
      appleProviderOne = null;
      appleProviderOneState = "missing";
    })
    .then(onDone);
}
let books, book, destinations, care, items, clinics, clinicByName, zips, meta, carrierIndex, baseCarrierCount, appleHealth;
let marketplace, community, hospitalRates, cashPrices, practices;
let pharmacies, stores, finders, areas, leads, complaints;
let doctors = null; // loaded the first time someone looks for one
let priceBundle;

/** Which network's prices and doctors apply. Most insurers have one; Ambetter's Cascade Select plans differ. */
const net = (plan) => plan.net || plan.carrier;
const carrier = (id) => meta.carriers[carrierIndex[id]];
const planById = (id, year = 2027) => books[year].plans.find((p) => p.id === id);

/** Plan, savings level and spending so far are remembered separately for each year. */
const DEFAULT_PLAN = "87718WA2170015";
function initialPlan(year) {
  if (isKing) return DEFAULT_PLAN;
  const plans = books[year].plans;
  const counts = items.get("mri_knee").price;
  // Prefer a network with actual local imaging prices for the sample bill.
  return (plans.find(p => counts[net(p)]?.n && p.metal !== "Catastrophic") ||
    plans.find(p => p.metal !== "Catastrophic") || plans[0]).id;
}
const mine = (year = state.year) => ({ plan: initialPlan(year), csr: "", paid: 0, met: null, ...state.mine[year] });
function setMine(change, year = state.year) {
  state.mine[year] = { ...mine(year), ...change };
  const person = state.people?.length ? activePerson(state.people, state.activePersonId) : null;
  if (person) {
    const m = state.mine[year];
    const yr = Number(year) === 2026 ? 2026 : 2027;
    const snap = {
      paid: m.paid || 0,
      met: m.met ?? null,
      rxDeductible: m.rxDeductible || 0,
      firstVisits: Array.isArray(m.firstVisits) ? [...m.firstVisits] : [],
      visits: { ...(m.visits || {}) },
    };
    if (!person.progressByYear) person.progressByYear = { 2026: personProgressForYear(person, 2026), 2027: personProgressForYear(person, 2027) };
    person.progressByYear[yr] = snap;
    if (yr === state.year) person.progress = snap;
  }
}
const planLabel = (p) => `${carrier(p.carrier).name} ${p.name}`;

let remember = true;
let temporaryLink = false;
function savingAllowed() {
  try { return localStorage.getItem(OPT_OUT) !== "1"; } catch { return false; }
}
function clearSavedHouseholds() {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (/^benefitpredict\.wa\..+\.v2\.update$/.test(key)) sessionStorage.removeItem(key);
    }
  } catch { /* Session storage may be unavailable. */ }
  try {
    document.querySelector('.update-report')?.remove();
    for (const p of state.people) { p.savedCare = []; p.cashCare = []; }
    document.querySelectorAll('[data-save-care]').forEach(b=>b.remove());
    $('saved-care')?.replaceChildren();
    $('pay-cash')?.closest("label")?.remove();
    cancelInstall();
    const keys = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && (k === "benefitpredict.v2" || /^benefitpredict\.wa\..+\.v2$/.test(k))) keys.push(k);
    }
    for (const k of keys) localStorage.removeItem(k);
  } catch { /* storage unavailable */ }
}
// RateCommons prices are requested individually by the user. Keep them
// separate from shareable inputs and only persist with both saving choices.
const rateStore = STORE.replace(".v2", ".workplace.v2");
const requestedRates = new Map();
const remembering = () => remember && !temporaryLink && savingAllowed();
function saveRates() {
  if (!remembering()) return;
  try {
    const previous = JSON.parse(localStorage.getItem(rateStore) || "[]");
    const rates = new Map([...previous, ...requestedRates]);
    const selected = localStorage.getItem(downloadStore);
    const plans = state.people.filter(p => (!selected || p.id === selected) && p.coverage === "workplace").map(p => p.workplace);
    const saved = [...rates].filter(([key]) => {
      const [, payer, network] = JSON.parse(key);
      return plans.some(wp => wp?.payer === payer && wp.networkQuery === network);
    });
    if (saved.length) localStorage.setItem(rateStore, JSON.stringify(saved.slice(-500)));
    else localStorage.removeItem(rateStore);
  } catch { return false; }
}
function previousRate(key) {
  if (!remembering()) return null;
  try { return new Map(JSON.parse(localStorage.getItem(rateStore) || "[]")).get(key); }
  catch { return null; }
}
// A person ID is local to the saved household and never part of the app URL.
const downloadStore = STORE.replace(".v2", ".download.v2");
const careShortcut = appOnly || location.search === "?care";
const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
let installPayload = location.hash.startsWith('#install=') ? location.hash.slice(9) : '';
let imported = false;
let installIssue = 'The app opened without a personalized setup link.';
if (installPayload) history.replaceState(null, '', location.pathname + location.search);
const launchedApp = careShortcut || standalone || location.hash === "#household";
let careOnly = Boolean(launchedApp || !navigator.onLine || document.querySelector('meta[name="offline-copy"]'));
let singleId = null;
function coverageReady(person) {
  if (!person) return false;
  if (isMedicare(person) || person.coverage === "none") return true;
  if (person.coverage === "workplace") return !!person.workplace?.payer;
  const selected = person.selectedPlan;
  if (selected?.kind === "apple") return !!applePlan(appleHealth, county, selected.id);
  return selected?.kind === "market" && !!planById(selected.id, selected.year);
}
function downloadChoices() {
  const members = state.people.map((p, i) => ({
    id: p.id, name: personLabel(p, i), ready: coverageReady(p), workplace: p.coverage === "workplace",
    plan: coverageReady(p) ? activePlanTitle(p) : p.coverage === "workplace" ? "Choose a workplace plan" : "Choose a plan",
  }));
  const available = careOnly && singleId ? members.filter(p => p.id === singleId) : members;
  return {members:available, active:available.find(p => p.id === state.activePersonId), careOnly};
}
function openCoverage(id) {
  if (careOnly) return;
  $("modal").close();
  if (currentPerson().id !== id) {
    const tab = [...document.querySelectorAll(".person-tab")].find(el => el.dataset.person === id);
    tab?.click();
  }
  state.mode = "have";
  drawMode();
  const target = currentPerson().coverage === "workplace" ? $("rc-query") : $("quick-plan");
  target?.focus();
  target?.scrollIntoView({block:"center"});
}
function activateCareView() {
  document.body.classList.toggle("care-only", careOnly);
  singleId = null;
  if (!careOnly) return;
  try { singleId = localStorage.getItem(downloadStore); } catch { /* Storage is optional. */ }
  const person = state.people.find(p => p.id === singleId);
  if (person && person !== currentPerson()) {
    saveActivePersonCare();
    state.activePersonId = person.id;
    loadActivePersonCare();
  }
  if (state.mode === "choose") state.mode = "have";
  applyActivePersonPlan();
}
function careReady() {
  return remembering() && (singleId ? currentPerson().id === singleId && coverageReady(currentPerson())
    : state.people.every(coverageReady));
}
const {hasDownload, firstLaunch, resumeUpdate} = householdOffline({
  downloadStore, downloadChoices, openCoverage, persist:storeDetails,
  slug: countySlug, county, modal, remembering, saveRates, store: STORE,
  updatePrices(prices) {
    for (const {person,key,price,previous} of prices) {
      const watch = state.people.find(p=>p.id===person)?.savedCare?.find(w=>watchKey(w)===key);
      if (watch) Object.assign(watch,{price,previous});
    }
    if (state.mode==="plan") reviewSavedCare(currentPerson());
  },
  clearRates() { requestedRates.clear(); localStorage.removeItem(rateStore); },
});
function storeDetails() {
  saveActivePersonCare();
  const pregs = activePregnancies(state.people);
  const pregnancy = pregs.length ? { age: pregs[0].age, ended: pregs[0].ended } : undefined;
  const grouping = careExamples.snapshot();
  localStorage.setItem(STORE, JSON.stringify({ ...state, remember: true, pregnancy, grouping, apple: ui.apple || undefined }));
}

function save() {
  if (temporaryLink) return;
  if (!savingAllowed()) { remember = false; return; }
  if (!remember) return;
  try { storeDetails(); } catch { /* private browsing: just don't remember */ }
}

/** Only accept known keys with sane values, since links can be edited by hand. */
function restore(raw, localSave = false) {
  if (!raw || typeof raw !== "object") return;
  const next = { ...state };
  for (const key of Object.keys(state)) if (raw && key in raw && (raw[key] !== null && (typeof raw[key] === typeof state[key] || state[key] === null))) next[key] = raw[key];
  if (raw && typeof raw.plan === "string" && !raw.mine) next.mine = { 2027: { plan: raw.plan, csr: raw.csr, spent: raw.spent } }; // saved before 2026 was added
  next.caps = Object.fromEntries(meta.carriers.map(c => [c.id, Math.max(0, Number(next.caps?.[c.id]) || 0)]));
  next.travel = travelStates(next.travel, destinations);
  next.year = next.year === 2026 ? 2026 : 2027;
  const dollars = (n) => Math.min(99999, Math.max(0, Number(n) || 0));
  next.mine = Object.fromEntries([2026, 2027].filter((y) => planById(next.mine?.[y]?.plan, y)).map((y) => {
    const m = next.mine[y];
    // Older saves kept the deductible ("spent") and out-of-pocket ("oop") amounts apart.
    const paid = Math.max(dollars(m.paid), dollars(m.spent), dollars(m.oop));
    const met = m.met ?? (dollars(m.spent) && dollars(m.oop) > dollars(m.spent) ? m.spent : null);
    const progress = localSave ? {
      rxDeductible: Math.min(paid, dollars(m.rxDeductible)),
      firstVisits: Array.isArray(m.firstVisits) ? m.firstVisits.slice(0, 3).map(n => Math.floor(dollars(n))) : [],
      visits: { pt: Math.floor(dollars(m.visits?.pt)), chiro: Math.floor(dollars(m.visits?.chiro)) },
    } : {};
    return [y, { ...progress, plan: m.plan, csr: ["73", "87", "94"].includes(m.csr) ? m.csr : "", paid, met: met === null ? null : Math.min(paid, dollars(met)) }];
  }));
  if (!items.has(next.item)) next.item = state.item;
  if (!["plan", "have", "choose", "find"].includes(next.mode)) next.mode = "have";
  if (!["low", "mid", "high"].includes(next.level)) next.level = "mid";
  next.byVideo = next.byVideo !== false;
  next.blueCard = next.blueCard === true;
  if (!["total", "best", "worst", "monthly", "fit"].includes(next.sort)) next.sort = "total";
  if (!["Bronze", "Silver", "Gold", "Catastrophic"].includes(next.metal)) next.metal = "";
  if (!["", "on", "off"].includes(next.market)) next.market = "";
  if (!book.plans.some(p => p.carrier === next.insurer)) next.insurer = "";
  if (!Number.isFinite(Number(next.income))) next.income = "";
  next.size = Math.min(12, Math.max(1, Number(next.size) || 1));
  next.care = Object.fromEntries(Object.entries(next.care || {}).filter(([id, n]) => items.has(id) && Number.isFinite(n) && n >= 1).map(([id, n]) => [id, Math.min(365, Math.round(n))]));
  // Preserve the prescription count in legacy example saves without implying a diagnosis.
  if (JSON.stringify(next.care) === '{"physical":1,"pcp":2,"panel":1,"rx_sertraline":12}') next.care = { ...quick["Mostly healthy"], rx_generic:12 };
  next.family = cleanFamily(localSave ? raw.family : null, next.care);
  next.tier = Object.fromEntries(Object.entries(next.tier || {}).filter(([id, t]) => items.has(id.split(":")[2]) && [1, 2, 3, 4].includes(t)));
  // Saved by name, not position: positions change whenever the data is rebuilt.
  if (!clinicByName.has(next.clinic)) next.clinic = null;
  next.keep = (Array.isArray(next.keep) ? next.keep : []).filter(k => k?.pharmacy ? stores.has(k.pharmacy) : (typeof k?.npi === "string") || clinicByName.has(k?.clinic));
  if (!next.keep.some(k => k.pharmacy)) next.listedOnly = false;
  const isLegacySave = localSave && !Array.isArray(raw.people);
  next.people = cleanPeople(localSave ? raw.people : null, next.ages, localSave ? raw.pregnancy : null);
  if (isLegacySave) {
    migrateLegacyHousehold({
      people: next.people,
      care: next.care,
      keep: next.keep,
      mine: next.mine,
      year: next.year,
      mode: next.mode,
      family: next.family,
      apple: typeof raw?.apple === "string" && applePlan(appleHealth, county, raw.apple) ? raw.apple : "",
    });
    next.family.assigned = {};
  }
  next.people.forEach((p, idx) => {
    if (p.selectedPlan?.kind === "apple" && !applePlan(appleHealth, county, p.selectedPlan.id)) p.selectedPlan = null;
    applyAgeDefault(p);
    p.cashCare = localSave ? cleanCashCare(raw.people?.[idx]?.cashCare) : [];
    p.savedCare = localSave ? cleanWatches(raw.people?.[idx]?.savedCare) : [];
    const rawCare = p.care ?? (idx === 0 ? next.care : {});
    p.care = Object.fromEntries(Object.entries(rawCare || {}).filter(([id, n]) => items.has(id) && Number.isFinite(n) && n >= 1).map(([id, n]) => [id, Math.min(365, Math.round(n))]));
    const rawKeep = p.keep ?? (idx === 0 ? next.keep : []);
    p.keep = (Array.isArray(rawKeep) ? rawKeep : []).filter(k => k?.pharmacy ? stores.has(k.pharmacy) : (typeof k?.npi === "string") || clinicByName.has(k?.clinic));
  });
  next.activePersonId = activePerson(next.people, localSave ? raw.activePersonId : null).id;
  if (localSave) {
    const legacy = raw.people?.find(p => p.id === next.activePersonId && p.coverage === "appleMember");
    if (items.has(legacy?.scenario?.appleItem)) next.item = legacy.scenario.appleItem;
  }
  if (next.people.length > next.size) next.size = next.people.length;
  next.ages = marketplacePeople(next.people).map(p => p.age).join(", ");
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
  return waJson(`${countySlug}/data/${name}.json`);
}

// Snapshot the selected benefit variant only. Never copy the household, saved answers or bill.
async function offlineSnapshot() {
  const { plan, design } = myPlan();
  const { year } = state;
  const variant = mine().csr || "";
  const network = net(plan);
  const prices = await load("clinic-prices");
  const services = [...items.values()].map(it => {
    const listed = E.asListed(plan, E.byVideo(plan, it, false));
    const { benefit, cash, facility, free, insulin, noChargeExam, preventive, rule, uncovered, any_generic, found, visitRow } = listed;
    const visitMap = new Map();
    if (it.visit) {
      for (const row of prices[it.visit] || []) {
        const rate = rateFor(row, network);
        if (rate.price && !rate.blueCard) visitMap.set(row[0], rate.price);
      }
    }
    const sites = [];
    for (const row of prices[it.id] || []) {
      const rate = rateFor(row, network);
      if (!rate.price || rate.blueCard) continue;
      const clinic = clinics[row[0]];
      const fee = clinic.h ? it.hospital?.typical || 0 : 0;
      const visitPrice = visitRow ? visitMap.get(row[0]) || 0 : 0;
      const entry = [clinic.n + " · " + clinic.c, rate.price,
        (rate.est ? "Estimated clinic price from other schedules." : "Published clinic price.") +
        (fee ? " Includes a modeled hospital charge in the estimate." : ""), fee];
      if (visitPrice) entry.push(visitPrice);
      sites.push(entry);
    }
    sites.sort((a,b) => a[1] - b[1]);
    const office = visitRow && listed.visitPrice ? E.priceFor({ price: listed.visitPrice }, network) : 0;
    const rates = it.price?.[network];
    const source = it.group === "rx" ? "Estimated pharmacy price" : rates?.statewide
      ? "Washington price estimate" : rates && rates.n < 3 ? "Limited pricing data · approximate price" : "Typical area price";
    const note = [
      office && "Includes the office visit billed with this procedure.",
      facility && "The total includes a modeled facility charge.",
      found?.pa && "Preapproval required. The estimate assumes approval.",
      found?.st && "Step therapy applies.", found?.ql && "Quantity limits apply.",
      uncovered && "Not listed as covered. Estimated full price.",
      it.group === "rx" && !any_generic && !uncovered && found?.tier == null && "Drug coverage unverified. Confirm the tier and restrictions.",
      found?.conditional, design.assumed?.includes(benefit) && "Estimated using a similar benefit."
    ].filter(Boolean).join(" ");
    const used = { benefit, cash, facility, free, insulin, noChargeExam, preventive, rule, uncovered, any_generic };
    if (visitRow) used.visitRow = visitRow;
    const out = {
      name: it.name, terms: [...(it.codes || []), care.groups[it.group], it.aliases || ""].join(" "),
      used, price: E.priceFor(it, network), fee: facility ? care.facility[facility].typical : 0,
      sites, source, note
    };
    if (office) out.office = office;
    return out;
  });
  return {
    region: "WA-" + county, area: localLabel + ", WA", year, variant, built: meta.built, id: plan.id,
    title: planLabel(plan) + (variant ? " · Silver " + variant : ""), design, services,
    note: [design.stale, design.partial_csr && "Some reduced Silver amounts are approximate.",
      plan.csr === "unknown" && "Base Silver benefits only. Reduced benefits unverified."].filter(Boolean).join(" ")
  };
}

$('offlineTools').addEventListener('click', async event => {
  const button = event.target.closest('button[data-offline]');
  if (!button) return;
  try {
    const tools = await import('/offline/export.js');
    await tools.runExport(button, offlineSnapshot);
  } catch {
    $('offlineStatus').textContent = 'Connect to the internet to prepare the offline calculator.';
  }
});

async function clinicPrices(id) {
  priceBundle ??= load("clinic-prices").catch(err => { priceBundle = null; throw err; });
  const table = (await priceBundle)[id];
  if (!table) throw new Error("Missing clinic prices");
  return table;
}

// ------------------------------------------------------------------------------ care picker

// Put the plan first in both reading and keyboard order on small screens.
function setupEstimatePicker(root) {
  const panel = $("have-care");
  const desktopColumn = panel.parentElement;
  const input = $("have-q");
  const fullHint = input.placeholder;
  const categories = root.querySelector(".chips");
  const feedback = root.querySelector(".search-feedback");
  const results = root.querySelector(".options");
  const rules = root.querySelector("[data-drug-rules]");
  const more = document.createElement("details");
  more.id = "have-more";
  more.innerHTML = "<summary>More care options</summary>";
  function layout() {
    input.placeholder = singleColumn.matches ? "Try knee MRI or 99214" : fullHint;
    if (singleColumn.matches) {
      $("eob").before(panel);
      root.append(more);
      more.append(categories, rules);
      if (!ui.query.have.trim()) categories.after(results);
    } else {
      desktopColumn.append(panel);
      feedback.before(categories);
      feedback.after(results, rules);
      more.remove();
    }
  }
  layout();
  singleColumn.addEventListener("change", layout);
}

function drawPicker(where) {
  const root = $(`${where}-picker`);
  root.innerHTML = `
    <label for="${where}-q">${where === "have" ? "What care do you need?" : "Add care, medicine, or equipment"}</label>
    <input id="${where}-q" type="search" autocomplete="off" placeholder="Try knee MRI, spine care, CPAP, Ozempic, or code 99214" />
    <div class="chips" role="group" aria-label="Type of care">
      ${Object.entries(care.groups).map(([id, name]) => `<button type="button" class="chip" data-group="${id}" aria-pressed="false">${esc(name)}</button>`).join("")}
    </div>
    <div class="search-feedback" hidden>
      <span class="small muted" role="status"></span>
      <button class="link small" type="button" data-browse>Browse categories</button>
    </div>
    <ul class="options"></ul>
    <button class="link" type="button" data-drug-rules="">Compare drug rules across plans</button>`;
  if (where === "have") setupEstimatePicker(root);
  const input = root.querySelector("input");
  function updateSearch() {
    ui.query[where] = input.value;
    if (input.value.trim().length >= 2 && !codeReader.getIndex() && !(where === "have" && (ui.apple || isMedicare(currentPerson())))) {
      codeReader.loadIndex()
        .catch(() => {})
        .finally(() => { if (ui.query[where].trim().length >= 2) drawOptions(where); });
    }
    drawOptions(where);
    root.querySelector(".options").scrollTop = 0;
  }
  input.addEventListener("input", updateSearch);
  root.querySelector("[data-browse]").onclick = () => {
    input.value = "";
    updateSearch();
    if (where === "have" && singleColumn.matches) $("have-more").open = true;
    (root.querySelector('[data-group][aria-pressed="true"]') || root.querySelector("[data-group]")).focus();
  };
  root.addEventListener("click", (e) => {
    const group = e.target.closest("[data-group]")?.dataset.group;
    if (group) {
      ui.group[where] = !ui.query[where] && ui.group[where] === group ? "" : group;
      ui.query[where] = $(`${where}-q`).value = "";
      drawOptions(where);
    }
    const r2Code = e.target.closest("[data-r2-code]")?.dataset.r2Code;
    const id = e.target.closest("[data-item]")?.dataset.item;
    if ((id || r2Code) && where === "have" && singleColumn.matches) {
      $("have-more").open = false;
      ui.query.have = input.value = "";
    }
    if (r2Code) {
      if (where === "have") {
        startCodeLookup(r2Code);
        if (matchMedia("(max-width: 900px)").matches) $("eob").scrollIntoView({ behavior: "smooth" });
      } else {
        addCodeToExpectedCare(r2Code, root);
      }
      return;
    }
    if (!id) return;
    if (where === "have") {
      ui.codeLookup = null;
      state.item = id; state.clinic = null; ui.clinicQuery = ""; ui.moreClinics = 0;
      if (isMedicare(currentPerson())) currentPerson().scenario.careId = id;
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
  return searchServices(query, group, items.values(), care.groups);
}

function drawOptions(where) {
  const root = $(`${where}-picker`);
  const query = ui.query[where].trim();
  const group = ui.group[where];
  root.querySelector(".chips").hidden = Boolean(query);
  for (const b of root.querySelectorAll("[data-group]")) b.setAttribute("aria-pressed", String(!query && b.dataset.group === group));
  const list = root.querySelector(".options");
  const curatedItems = [...items.values()].filter(it => !String(it.id).startsWith("code:"));
  const scoredCurated = query || group ? scoreServices(query, group, curatedItems, care.groups) : [];
  const found = scoredCurated.map((r) => r.it);
  const feedback = root.querySelector(".search-feedback");
  feedback.hidden = !query;
  if (where === "have" && singleColumn.matches) {
    // Typed matches remain visible even when category browsing is folded.
    if (query) feedback.after(list);
    else root.querySelector(".chips").after(list);
  }
  const program = where === "have" && isMedicare(currentPerson());
  const plan = where === "have" && !ui.apple && !program ? myPlan().plan : null;
  root.querySelector("[data-drug-rules]").hidden = program || (where === "have" && !!ui.apple);
  const matches = found.filter(it => it.on);
  root.querySelector("[data-drug-rules]").dataset.drugRules = matches.length === 1 ? matches[0].id : "";
  const restriction = it => {
    const rule = plan && E.coverage(plan, it);
    return rule?.out ? drugTag("Not on drug list") : rule?.pa ? drugTag("Preapproval required") : "";
  };
  const picked = (id) => (where === "have" ? state.item === id : Boolean(state.care[id]));
  const renderCuratedRow = (it) =>
    `<li><button type="button" data-item="${it.id}" aria-pressed="${picked(it.id)}"><span>${esc(it.name)}${restriction(it)}</span>${where === "choose" ? `<span class="mark">${state.care[it.id] ? `✓ ${state.care[it.id]}` : "+ Add"}</span>` : ""}</button></li>`;
  const renderCodeRow = (m) => {
    const cid = "code:" + m.code;
    const idxState = codeReader.getIndexState();
    const notPublished = m.priceStatus === "not-published";
    const unitOnly = where === "choose" && isQuantityUnitCode(m);
    const blockedInChoose = where === "choose" && (unitOnly || notPublished);
    const pressed = where === "have" ? ui.codeLookup?.code === m.code : Boolean(state.care[cid]);
    const mark = where === "choose"
      ? notPublished
        ? `<span class="mark muted">No WA prices</span>`
        : unitOnly
          ? `<span class="mark muted">Unit price only</span>`
          : `<span class="mark">${state.care[cid] ? `✓ ${state.care[cid]}` : "+ Add"}</span>`
      : "";
    const label = m.source === "vocab" ? m.name : cleanCodeGroupLabel(m.name);
    const relTag = m.related ? "Related · " : "";
    const unitTag = m.billingUnit ? ` · ${esc(m.billingUnit)}` : "";
    const priceStatus = notPublished
      ? " · No published WA prices"
      : idxState === "error"
        ? " · Local prices unavailable"
        : idxState === "loading"
          ? " · Checking local prices…"
          : "";
    const meta = m.category
      ? `${relTag}${esc(m.code)} · ${esc(m.category)}${unitTag}${priceStatus}`
      : `${relTag}Billing code ${esc(m.code)}${priceStatus}`;
    const text = label
      ? `${esc(label)} <small class="muted">· ${meta}</small>`
      : `Billing code ${esc(m.code)}`;
    if (blockedInChoose) {
      const title = notPublished
        ? "No published Washington prices are available for this service."
        : `Billed ${esc(m.billingUnit)} — look up unit prices under I have a plan instead of adding as annual visits.`;
      return `<li><button type="button" disabled title="${title}"><span>${text}</span>${mark}</button></li>`;
    }
    return `<li><button type="button" data-r2-code="${esc(m.code)}" aria-pressed="${pressed}"><span>${text}</span>${mark}</button></li>`;
  };

  const isEquivalentCurated = (it, code) => {
    const codes = it.codes || [];
    if (codes.length !== 1 || codes[0] !== code) return false;
    if ((it.quantity && it.quantity !== 1) || it.units || it.bundle || it.facility || it.visit) return false;
    const info = getProcedureInfo(code);
    if (it.preventive && info?.row !== "preventive") return false;
    return true;
  };

  const canCode = !(where === "have" && (ui.apple || isMedicare(currentPerson())));
  const exactCode = query.length >= 2 ? parseCodeQuery(query) : "";
  const matchedCuratedCodes = exactCode
    ? new Set()
    : new Set(found.flatMap(it => (it.codes || []).filter(c => isEquivalentCurated(it, c))));
  const r2Matches = (canCode && query.length >= 2)
    ? searchIndex(codeReader.getIndex(), query, {
        limit: 12,
        excludeCodes: matchedCuratedCodes,
        includeGeneric: Boolean(exactCode || looksLikeCodeQuery(query) || !found.length),
        allowWithoutIndex: true,
      })
    : [];

  if (query) {
    const rawCombined = [
      ...scoredCurated.map(({ it, score, fuzzy = false }) => {
        const singleCode = (it.codes || []).length === 1 ? it.codes[0] : "";
        const inheritedPri = singleCode && isEquivalentCurated(it, singleCode)
          ? (getProcedureInfo(singleCode)?.pri || 0)
          : 0;
        return {
          kind: "curated",
          score,
          fuzzy,
          priority: inheritedPri,
          label: it.name,
          html: renderCuratedRow(it),
        };
      }),
      ...r2Matches.map((m) => ({
        kind: "code",
        score: exactCode && m.code === exactCode ? 101 : m.score,
        fuzzy: m.score === 20,
        priority: m.priority || 0,
        label: m.name || m.code,
        html: renderCodeRow(m),
      })),
    ];
    if (canCode && exactCode && !r2Matches.some(m => m.code === exactCode)) {
      const idxState = codeReader.getIndexState();
      const mark = where === "choose" ? `<span class="mark">+ Add</span>` : "";
      const info = getProcedureInfo(exactCode);
      const status = idxState === "error" ? " (local prices unavailable)" : "";
      const prompt = info
        ? `Look up <b>${esc(info.name)}</b> (${esc(exactCode)}) in ${esc(localLabel)}${status} →`
        : `Look up billing code <b>${esc(exactCode)}</b> in ${esc(localLabel)}${status} →`;
      rawCombined.push({
        kind: "code",
        score: 101,
        fuzzy: false,
        priority: info?.pri || 0,
        label: info?.name || exactCode,
        html: `<li><button type="button" data-r2-code="${esc(exactCode)}" aria-pressed="${ui.codeLookup?.code === exactCode}"><span>${prompt}</span>${mark}</button></li>`,
      });
    }
    const nonFuzzyCount = rawCombined.filter(r => !r.fuzzy && r.score > 20).length;
    const combined = (nonFuzzyCount > 0 ? rawCombined.filter(r => !r.fuzzy) : rawCombined).sort(
      (a, b) =>
        (b.score - a.score)
        || (b.priority - a.priority)
        || ((b.kind === "curated" ? 1 : 0) - (a.kind === "curated" ? 1 : 0))
        || a.label.localeCompare(b.label)
    );
    let nextHtml = combined.length
      ? combined.map(row => row.html).join("")
      : `<li class="muted small">Nothing matches “${esc(query)}” yet. Try a shorter search or browse categories.</li>`;
    if (!program && /vaccin|immuni[sz]|flu shot|travel shot|shingles shot|tetanus shot/i.test(query)) {
      nextHtml = '<li><button type="button" class="link" data-guide="highlights" data-topic="vaccin">View published vaccine benefits →</button></li>' + nextHtml;
    }
    if (list._renderedHtml !== nextHtml) {
      list._renderedHtml = nextHtml;
      list.innerHTML = nextHtml;
    }
  } else {
    const nextHtml = found.length ? found.map(renderCuratedRow).join("") : "";
    if (list._renderedHtml !== nextHtml) {
      list._renderedHtml = nextHtml;
      list.innerHTML = nextHtml;
    }
  }
  const count = list.querySelectorAll("button").length;
  feedback.querySelector("[role=status]").textContent = query ? plural(count, "result") : "";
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
    case "uncovered": return "This drug wasn’t found on the plan’s list. The estimate assumes you could pay full price, with no credit toward your deductible or out-of-pocket limit.";
    case "visitLimit": return "This exceeds the estimated visit allowance. We use the full price outside the deductible and spending limit. Verify the actual rate and possible exceptions.";
    case "breastExam": return "This assumes a covered in-network diagnostic mammogram to evaluate an abnormal finding.";
    case "preventive": return rx ? "This estimate assumes $0 if the plan covers this drug as preventive care." : "This estimate assumes $0 for eligible in-network preventive care. If the visit turns into treating a problem, that part can be billed.";
    case "first": {
      const offer = design.first.find((f) => f.rows.includes(c.row));
      const kinds = new Intl.ListFormat("en", { type: "disjunction" }).format(offer.rows.map((row) => ROW_NAMES[row].replace(/ visit$/, "")));
      const later = E.claim({ ...design, first: [] }, E.newYear(design, mine()), c.row, c.allowed).owe;
      return `The estimate uses ${usd0(offer.copay || 0)} per visit for the first ${offer.count} ${kinds} visits each year, including in-person visits. If you've already used those, you could owe ${usd(later)} for this visit.`;
    }
    case "insulin": return "This estimate uses a $35 cap for a 30-day insulin supply, with no deductible.";
    case "limit": return "Based on the spending entered, you may have reached your annual out-of-pocket limit. You could owe $0 for this covered care.";
    case "copay": if (c.row === "inpatient") return `The hospital copay could be ${usd0(rule.copay)} a day, even before you meet the deductible.`;
      return c.copay === c.allowed && c.allowed && c.copay < rule.copay ? `The estimated price is below your ${usd0(rule.copay)} copay, so you could pay the lower amount.` : `A flat ${what} copay could apply even before you meet the deductible.`;
    case "coinsurance": return `You could pay ${Math.round(rule.coins * 100)}% of the price even before you meet the deductible.`;
    case "deductible": return `If you haven’t met your ${ded} deductible, you could pay the full negotiated price.`;
    case "split": return `Part of this cost could bring you to your ${ded} deductible. Estimated share of the rest: ${describeRule({ ...rule, ded: false })}.`;
    default: return rule.copay > c.copay && c.copay === c.allowed
      ? `After the deductible, the estimated ${what} copay is the lower of ${usd0(rule.copay)} and the price.`
      : `After the deductible, you could pay ${"copay" in rule && rule.copay ? "a " : ""}${describeRule({ ...rule, ded: false })}.`;
  }
}

function claimTable(c, design, title, estimated = false) {
  const row = (cls, name, amount) => `<tr class="${cls}"><th scope="row">${name}</th><td>${amount}</td></tr>`;
  const rule = design.rules[c.row];
  return `<table class="lines">${title ? `<caption>${esc(title)}</caption>` : ""}<tbody>
    ${row("", c.why === "uncovered" ? "Pharmacy price" : estimated ? "Estimated price" : "Negotiated price", usd(c.allowed))}
    ${row("", "Estimated plan share", c.planPays ? `−${usd(c.planPays)}` : usd(0))}
    ${c.deductible ? row("sub", "Estimated deductible credit", usd(c.deductible)) : ""}
    ${c.copay ? row("sub", "Copay", usd(c.copay)) : ""}
    ${c.coinsurance ? row("sub", `Coinsurance (${Math.round(rule.coins * 100)}%)`, usd(c.coinsurance)) : ""}
    ${title ? row("total", "You could owe", usd(c.owe)) : ""}
  </tbody></table>`;
}

function myPlan(year = state.year) {
  const { plan: id, csr } = mine(year);
  const plan = planById(id, year);
  const design = E.designFor(plan, books[year].designs, csr || null);
  return { plan, design };
}

/** The claims for the chosen care at a given price, from where the person stands today. */
/** `visit` is the clinic's own office-visit price, when known; `facility` overrides the typical facility fee. */
function predict(it, price, plan, design, progress = mine(), hospitalPrice = 0, { visit = 0, facility = null } = {}) {
  const year = E.newYear(design, progress);
  const used = E.asListed(plan, E.byVideo(plan, it, false));
  const free = Boolean(used.free);
  const office = used.visitRow && used.visitPrice ? visit || E.priceFor({ price: used.visitPrice }, net(plan)) : 0;
  const fee = it.facility ? facility ?? care.facility[it.facility].typical : 0;
  const claims = E.visit(design, year, used, price, fee, hospitalPrice, office);
  return { claims, year, free, owe: E.sum(claims, "owe"), office };
}

let drawToken = 0;

async function addCodeToExpectedCare(code, root) {
  const info = getProcedureInfo(code);
  if (isQuantityUnitCode(info)) {
    const btn = root?.querySelector(`[data-r2-code="${code}"] .mark`);
    if (btn) btn.textContent = "Unit price only";
    return;
  }
  const idx = codeReader.getIndex();
  if (idx && !Object.hasOwn(idx.codes || {}, code)) {
    const btn = root?.querySelector(`[data-r2-code="${code}"] .mark`);
    if (btn) btn.textContent = "No WA prices";
    return;
  }
  const id = "code:" + code;
  if (items.has(id)) {
    state.care[id] = Math.min(365, (state.care[id] || 0) + 1);
    careExamples.edit(id, state.care[id]);
    drawOptions("choose"); drawChoose(); flash([id]);
    root?.querySelector(`[data-r2-code="${code}"]`)?.focus();
    return;
  }
  const btn = root?.querySelector(`[data-r2-code="${code}"] .mark`);
  if (btn) btn.textContent = "…";
  try {
    const res = await codeReader.lookupCounty(county, code);
    if (!res.found) {
      if (btn) btn.textContent = "No local rates";
      return;
    }
    const price = {};
    const fallback = { mid: res.typical, low: res.low, high: res.high, n: res.count, est: true };
    for (const p of book.plans) {
      const k = net(p);
      if (k in price) continue;
      const r2Net = res.planNetworks[p.id];
      price[k] = (r2Net && res.networks[r2Net]) || fallback;
    }
    const billingMeta = [res.billingUnit, res.priceScope].filter(Boolean).join(" · ");
    const billingNote = [billingMeta, res.caution].filter(Boolean).join(" — ");
    items.set(id, {
      id,
      name: `${res.service || cleanCodeGroupLabel(res.group)} (${code})`,
      group: "procedure",
      benefit: guessBenefitRow(code),
      per: res.billingUnit || "visit",
      billingUnit: res.billingUnit || "",
      priceScope: res.priceScope || "",
      caution: res.caution || "",
      note: billingNote,
      codes: [code],
      price,
    });
    state.care[id] = 1;
    careExamples.edit(id, 1);
    drawOptions("choose"); drawChoose(); flash([id]);
    root?.querySelector(`[data-r2-code="${code}"]`)?.focus();
  } catch {
    if (btn) btn.textContent = "Unavailable";
  }
}

let codeToken = 0;
function startCodeLookup(code, pid = null, watch = null) {
  const token = ++codeToken;
  const { plan } = myPlan();
  const key = `${county}:${plan.id}:${state.year}:${code}`;
  const reuse = ui.codeLookup?.key === key && ui.codeLookup.result;
  ui.codeLookup = reuse
    ? { ...ui.codeLookup, pid, loading: false, error: "" }
    : { code, key, benefitRow: guessBenefitRow(code), pid, query: "", more: 0, loading: true, result: null, error: "" };
  drawOptions("have");
  drawHave();
  if (reuse) return;
  Promise.all([
    codeReader.lookup(county, plan.id, state.year, code),
    codeReader.lookupCash(code),
  ]).then(
    ([result, r2Cash]) => {
      if (token !== codeToken || !ui.codeLookup) return;
      ui.codeLookup.loading = false;
      ui.codeLookup.result = result;
      // The same provider may have separate professional and facility rows.
      // Use a per-result selection index, never a saved provider number.
      if (result.found) {
        result.rows = result.rows.map((row,pid)=>({...row,pid}));
        if (watch) ui.codeLookup.pid = result.rows.find(row=>{
          const candidate=codeWatch(plan,state.year,code,row);
          return candidate && watchKey(candidate)===watchKey(watch);
        })?.pid ?? null;
      }
      ui.codeLookup.r2Cash = r2Cash; drawHave(); },
    err => { if (token !== codeToken || !ui.codeLookup) return; ui.codeLookup.loading = false; ui.codeLookup.error = String(err); drawHave(); },
  );
}

const currentPerson = () => activePerson(state.people, state.activePersonId);
const personAppleEligible = (person = currentPerson()) => appleShopper(person, state);

function saveActivePersonCare() {
  const person = currentPerson();
  if (!person) return;
  person.care = { ...state.care };
  if (careExamples) person.careGrouping = careExamples.snapshot();
  person.keep = state.keep.map((k) => ({ ...k }));
}

function loadActivePersonCare() {
  const person = currentPerson();
  if (!person) return;
  if (!person.care) person.care = { ...quick["Mostly healthy"] };
  if (!Array.isArray(person.keep)) person.keep = [];
  state.care = { ...person.care };
  state.keep = person.keep.map((k) => ({ ...k }));
  if (!state.keep.some((k) => k.pharmacy)) state.listedOnly = false;
  careExamples = restoreExamples(state.care, person.careGrouping);
  updatePersonSectionHeaders();
}

function updatePersonSectionHeaders() {
  const person = currentPerson();
  const idx = state.people.findIndex((p) => p.id === person.id);
  const label = personLabel(person, idx);
  const multi = state.people.length > 1 && !(careOnly && singleId);
  $("care-title").textContent = multi ? `${label}’s expected care in 2027` : "Expected care in 2027";
  $("keep-title").textContent = multi ? `${label}’s doctors` : "Keep your doctors";
}

// Keep both editors mounted so folding a section never resets a search or selection.
const singleColumn = matchMedia("(max-width: 900px)");
for (const id of ["care", "keep"]) {
  const heading = $(`${id}-h`);
  const panel = heading.parentElement;
  const content = document.createElement("div");
  content.id = `${id}-content`;
  while (heading.nextSibling) content.append(heading.nextSibling);
  panel.append(content);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "editor-toggle";
  button.setAttribute("aria-controls", content.id);
  let expanded = false;
  function renderEditor() {
    if (singleColumn.matches && !button.parentElement) {
      button.append(...heading.childNodes);
      heading.append(button);
    } else if (!singleColumn.matches && button.parentElement) {
      button.replaceWith(...button.childNodes);
    }
    button.setAttribute("aria-expanded", String(expanded));
    content.hidden = singleColumn.matches && !expanded;
  }
  button.addEventListener("click", () => {
    expanded = !expanded;
    renderEditor();
  });
  singleColumn.addEventListener("change", renderEditor);
  renderEditor();
}

function checklistYear(person) {
  return person?.coverage === "market" && !ui.apple ? state.year : 2027;
}

function personCompletedMap(person, year = state.year) {
  const yr = Number(year) === 2026 ? 2026 : 2027;
  if (!person.completedByYear) {
    person.completedByYear = { 2026: { ...personCompletedForYear(person, 2026) }, 2027: { ...personCompletedForYear(person, 2027) } };
  }
  if (!person.completedByYear[yr]) person.completedByYear[yr] = {};
  if (yr === state.year) person.completed = person.completedByYear[yr];
  return person.completedByYear[yr];
}

function completedCount(person, id, year = state.year) {
  const rec = personCompletedForYear(person, year)?.[id];
  if (!rec) return 0;
  return Array.isArray(rec.items) ? rec.items.length : (Number(rec.done) || 0);
}

function completedPaidTotal(person, year = state.year) {
  let sum = 0;
  for (const rec of Object.values(personCompletedForYear(person, year) || {})) {
    if (Array.isArray(rec?.items)) sum += rec.items.reduce((a, x) => a + (Number(x?.paid) || 0), 0);
    else sum += Number(rec?.paid) || 0;
  }
  return Math.round(sum * 100) / 100;
}

function groupBasket(members, skip = [], remainingOnly = false, year = 2027) {
  const skipSet = new Set(skip);
  const out = [];
  members.forEach((p, idx) => {
    const c = p.care || {};
    for (const [id, qty] of Object.entries(c)) {
      if (skipSet.has(id) || !items.has(id) || !qty) continue;
      const rem = remainingOnly ? Math.max(0, qty - completedCount(p, id, year)) : qty;
      if (!rem) continue;
      out.push({ item: items.get(id), qty: rem, person: idx });
    }
  });
  return out;
}

function groupCareCounts(members) {
  const counts = {};
  for (const p of members) {
    for (const [id, qty] of Object.entries(p.care || {})) {
      if (!items.has(id) || !qty) continue;
      counts[id] = (counts[id] || 0) + qty;
    }
  }
  return counts;
}

function groupKeep(members) {
  const seen = new Set();
  const out = [];
  for (const p of members) {
    for (const k of p.keep || []) {
      const key = k.pharmacy ? `ph:${k.pharmacy}` : k.npi ? `npi:${k.npi}` : `cl:${k.clinic}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(k);
    }
  }
  return out;
}

function activePlanTitle(person = currentPerson()) {
  if (!person) return null;
  if (isMedicare(person)) return "Medicare";
  if (person.coverage === "none") return "No insurance · Cash prices";
  if (person.coverage === "workplace") {
    return person.workplace
      ? `${person.workplace.payerName} · ${person.workplace.product || person.workplace.label}`
      : "Workplace plan";
  }
  if (person.selectedPlan?.kind === "apple") {
    const ap = applePlan(appleHealth, county, person.selectedPlan.id);
    return ap ? `Apple Health · ${ap.name}` : "Apple Health";
  }
  if (person.selectedPlan?.kind === "market") {
    const p = planById(person.selectedPlan.id, person.selectedPlan.year || 2027);
    return p ? planLabel(p) : null;
  }
  return null;
}

function syncFromPeople() {
  const mAges = marketplacePeople(state.people).map(p => p.age);
  state.ages = mAges.join(", ");
  if ($("ages")) $("ages").value = state.ages;
  if (state.people.length > state.size) {
    state.size = Math.min(12, state.people.length);
  }
  if ($("size")) {
    $("size").min = String(state.people.length);
    $("size").placeholder = `Auto (${state.people.length})`;
    if (document.activeElement !== $("size")) {
      $("size").value = state.size > state.people.length ? String(state.size) : "";
    }
  }
  const pregs = activePregnancies(state.people);
  ui.pregnant = pregs.length > 0;
  ui.pregnancyEnded = pregs.length > 0 && pregs.every(p => p.ended);
  ui.pregnantAge = pregs[0]?.age ?? null;
}

function applyActivePersonPlan() {
  const person = currentPerson();
  if (!person) return;
  if (person.coverage === "market" && person.selectedPlan) {
    if (person.selectedPlan.kind === "apple" && applePlan(appleHealth, county, person.selectedPlan.id)) {
      ui.apple = person.selectedPlan.id;
    } else if (person.selectedPlan.kind === "market" && planById(person.selectedPlan.id, person.selectedPlan.year || state.year)) {
      ui.apple = "";
      state.year = person.selectedPlan.year || state.year;
      const p = personProgressForYear(person, state.year);
      state.mine[state.year] = {
        ...mine(state.year),
        plan: person.selectedPlan.id,
        csr: person.selectedPlan.csr || "",
        paid: p.paid || 0,
        met: p.met ?? null,
        rxDeductible: p.rxDeductible || 0,
        firstVisits: Array.isArray(p.firstVisits) ? [...p.firstVisits] : [],
        visits: { ...(p.visits || {}) },
      };
    }
  } else if (person.coverage === "market") {
    ui.apple = "";
    const picked = ui.userPickedPlans.get(person.id);
    if (picked && planById(picked.plan, picked.year)) {
      state.year = picked.year;
    }
    const p = personProgressForYear(person, state.year);
    state.mine[state.year] = {
      ...mine(state.year),
      ...(picked && planById(picked.plan, state.year) ? { plan: picked.plan, csr: picked.csr || "" } : {}),
      paid: p.paid || 0,
      met: p.met ?? null,
      rxDeductible: p.rxDeductible || 0,
      firstVisits: Array.isArray(p.firstVisits) ? [...p.firstVisits] : [],
      visits: { ...(p.visits || {}) },
    };
  }
}

function sharedMarketplaceMembers(planId) {
  if (careOnly && singleId) return [currentPerson()];
  const active = currentPerson();
  if (!active || active.coverage !== "market" || personAppleEligible(active)) return [active].filter(Boolean);
  const market = state.people.filter(p => p.coverage === "market" && !personAppleEligible(p));
  if (active.selectedPlan?.kind === "market") {
    const same = market.filter(p => p.selectedPlan?.kind === "market" && p.selectedPlan.id === active.selectedPlan.id);
    return same.includes(active) ? same : [active];
  }
  const same = market.filter(p => !p.selectedPlan || (p.selectedPlan.kind === "market" && p.selectedPlan.id === planId));
  return same.includes(active) ? same : [active];
}

function activeFamilyStanding(plan, design) {
  const active = currentPerson();
  const members = sharedMarketplaceMembers(plan.id);
  const activeIdx = Math.max(0, members.findIndex(m => m.id === active.id));
  const progressList = members.map((m, i) => (i === activeIdx ? mine() : personProgressForYear(m, state.year)));
  return { members, activeIdx, ...familyStanding(design, progressList, activeIdx, E) };
}

function personGroupInfo(p) {
  if (isMedicare(p)) return { key:p.coverage, label:"Medicare", cls:"group-plan" };
  if (p.coverage === "none") return { key: "none", label: "Uninsured", cls: "group-uninsured" };
  if (p.coverage === "workplace") {
    const id = p.workplace?.id || `wp:${p.id}`;
    const label = (p.workplace?.payerName ? `${p.workplace.payerName} · Workplace` : "Workplace");
    return { key: `wp:${id}`, label, cls: "group-workplace" };
  }
  if (personAppleEligible(p)) {
    if (p.selectedPlan?.kind === "apple") {
      const ap = applePlan(appleHealth, county, p.selectedPlan.id);
      const shortAh = ap ? ap.name.replace(/Community Health Plan of Washington/i, "CHPW").replace(/Healthcare of Washington/i, "").trim() : "Apple Health";
      return { key: `ah:${p.selectedPlan.id}`, label: `Apple Health · ${shortAh}`, cls: "group-apple" };
    }
    return { key: "ah:shopping", label: "Apple Health", cls: "group-apple" };
  }
  if (p.selectedPlan?.kind === "market") {
    const plan = planById(p.selectedPlan.id, p.selectedPlan.year || 2027);
    const short = plan ? `${carrier(plan.carrier).name} ${plan.metal}` : "Selected plan";
    return { key: `mkt:${p.selectedPlan.id}`, label: short, cls: "group-plan" };
  }
  return { key: "mkt:shopping", label: "Marketplace", cls: "group-market" };
}

function drawPeopleBar() {
  const person = currentPerson();
  const idx = state.people.findIndex(p => p.id === person.id);
  const tabs = $("people-tabs");
  if (!tabs) return;
  const multi = state.people.length > 1 && !(careOnly && singleId);
  if (multi || person.age !== 40 || person.name) $("demo").hidden = true;
  const bar = $("people-tabs-bar");
  const add = $("add-person");
  const host = multi ? tabs.parentElement : $("person-panel").querySelector(".person-fields");
  if (add.parentElement !== host) host.append(add);
  bar.hidden = !multi;
  bar.classList.toggle("is-multi", multi);
  $("person-panel").setAttribute("role", multi ? "tabpanel" : "group");
  const renderTab = p => {
    const i = state.people.findIndex(x => x.id === p.id);
    const selectedTab = p.id === person.id;
    const pregTag = p.age >= 19 && p.pregnant !== "none"
      ? `<span class="p-badge">${p.pregnant === "now" ? "Pregnant" : "Postpartum"}</span>`
      : "";
    const closeBtn = selectedTab && !careOnly
      ? `<button type="button" class="tab-close" data-tab-remove="${esc(p.id)}" aria-label="Remove ${esc(personLabel(p, i))}" title="Remove ${esc(personLabel(p, i))}">×</button>`
      : "";
    return `<div class="person-tab-wrap has-close">
      <button type="button" class="person-tab" data-person="${esc(p.id)}" aria-pressed="${selectedTab}">
        <span>${esc(personLabel(p, i))}</span>
        <span class="p-meta">age ${p.age}</span>
        ${pregTag}
      </button>${closeBtn}
    </div>`;
  };
  if (multi) {
    const groupMap = new Map();
    for (const p of state.people) {
      const info = personGroupInfo(p);
      if (!groupMap.has(info.key)) groupMap.set(info.key, { ...info, members: [] });
      groupMap.get(info.key).members.push(p);
    }
    const groupList = [...groupMap.values()];
    tabs.innerHTML = groupList.map(g => {
      const isActive = g.members.some(m => m.id === person.id);
      return `<div class="people-group ${g.cls}${isActive ? " group-active" : ""}" data-group-first="${esc(g.members[0].id)}" aria-label="${esc(g.label)} group">
        <span class="group-pill">${esc(g.label)}</span>
        <div class="people-group-tabs">${g.members.map(renderTab).join("")}</div>
      </div>`;
    }).join("");
  } else {
    tabs.replaceChildren();
  }
  add.disabled = state.people.length >= 12;

  if (document.activeElement !== $("person-name")) {
    $("person-name").value = person.name || "";
    $("person-name").placeholder = `Person ${idx + 1}`;
  }
  if (document.activeElement !== $("person-age")) {
    $("person-age").value = person.age;
  }
  drawCoveragePicker($("person-coverage"), person, state);
  const hint = $("program-hint");
  hint.textContent = coverageHint(person);
  hint.hidden = careOnly || !hint.textContent;
  const canPreg = person.age >= 19;
  $("person-pregnant-wrap").hidden = !canPreg;
  $("person-pregnant").checked = canPreg && person.pregnant !== "none";
  $("person-pregnant-when").hidden = !canPreg || person.pregnant === "none";
  $("person-pregnant-when").value = person.pregnant === "ended" ? "ended" : "now";
  $("remove-person").hidden = state.people.length <= 1;

  // Workplace RateCommons search bar
  const isWp = person.coverage === "workplace";
  const searchBar = $("workplace-bar");
  const searchHost = state.mode === "have" ? $("workplace-estimate-search") : $("plan-overview-details");
  if (searchBar.parentElement !== searchHost) searchHost.prepend(searchBar);
  searchBar.hidden = careOnly || !isWp;
  if (isWp) {
    if (person.workplace) {
      $("rc-selected").hidden = false;
      $("rc-selected").innerHTML = `<span><strong>${esc(person.workplace.payerName)}</strong> · ${esc(person.workplace.product || person.workplace.label)}${person.workplace.matchingPlans?.length ? ` <span class="muted">(${esc(person.workplace.matchingPlans[0])})</span>` : ""}</span>
        <button type="button" class="link" id="rc-clear">Change</button>`;
    } else {
      $("rc-selected").hidden = true;
      $("rc-selected").innerHTML = "";
    }
    if (ui.rcSearch.loading) {
      $("rc-status").textContent = "Searching RateCommons employer plans…";
      $("rc-results").hidden = true;
    } else if (ui.rcSearch.error) {
      $("rc-status").textContent = ui.rcSearch.error;
      $("rc-results").hidden = true;
    } else if (ui.rcSearch.results.length) {
      $("rc-status").textContent = `${plural(ui.rcSearch.results.length, "matching network")} from RateCommons. Select yours:`;
      $("rc-results").hidden = false;
      $("rc-results").innerHTML = ui.rcSearch.results.map((r, i) => `<li><button type="button" class="wp-result-btn" data-rc-pick="${i}">
        <strong>${esc(r.payerName)} · ${esc(r.product || r.label)}</strong>
        <small>${esc(r.matchingPlans?.length ? r.matchingPlans.join(" · ") : r.label)}${r.nPlans ? ` · ${r.nPlans.toLocaleString("en-US")} plans` : ""}</small>
      </button></li>`).join("");
    } else if (ui.rcSearch.query) {
      $("rc-status").textContent = `No RateCommons plans matched "${ui.rcSearch.query}". Try your insurer name (e.g. Aetna, Cigna, UHC) or employer.`;
      $("rc-results").hidden = true;
    } else {
      $("rc-status").textContent = person.workplace ? "" : "Search by employer name or insurer product (Aetna, Cigna, UHC, Anthem, BCBS).";
      $("rc-results").hidden = true;
    }
  }

  // Compact household summary next to income
  const parts = [`${plural(state.people.length, "person").replace("persons", "people")}`];
  const hasCustomTaxSize = state.size > state.people.length;
  if (hasCustomTaxSize) parts.push(`tax size ${state.size}`);
  const moreBadge = $("hh-more-badge");
  if (moreBadge) {
    moreBadge.hidden = !hasCustomTaxSize;
    moreBadge.textContent = hasCustomTaxSize ? `tax size ${state.size}` : "";
  }
  if ($("size")) {
    $("size").min = String(state.people.length);
    $("size").placeholder = `Auto (${state.people.length})`;
  }
  const mCount = marketplacePeople(state.people).length;
  const wpCount = state.people.filter(p => p.coverage === "workplace").length;
  const noCount = state.people.filter(p => p.coverage === "none").length;
  if (wpCount) parts.push(`${wpCount} workplace`);
  if (noCount) parts.push(`${noCount} uninsured`);
  const programMembers = state.people.filter(isMedicare);
  if (programMembers.length) parts.push("Medicare");
  if (mCount && (wpCount || noCount || programMembers.length)) parts.push(`${mCount} marketplace/Apple Health`);
  const summaryEl = $("hh-summary");
  summaryEl.classList.toggle("solo-count", !multi && parts.length === 1 && state.income === "");
  if (state.income !== "" && Number.isFinite(Number(state.income))) {
    const fpl = (Number(state.income) / E.povertyLine(Math.max(state.size || 1, state.people.length))) * 100;
    const prefix = parts.join(" · ");
    parts.push(`~${Math.round(fpl)}% FPL`);
    summaryEl.classList.add("has-gauge");
    summaryEl.innerHTML = `<span class="hh-summary-text">${esc(parts.join(" · "))}</span><div class="hh-summary-gauge">${fplThermometer({
      fpl,
      hasKids: state.people.some(p => p.age < 19),
      hasPregnant: state.people.some(p => p.age >= 19 && p.pregnant !== "none"),
      compact: true,
      prefix,
    })}</div>`;
  } else {
    summaryEl.classList.remove("has-gauge");
    summaryEl.textContent = parts.join(" · ");
  }
  drawHouseholdTotal();
}

let dockCollapsed = false;

function drawHouseholdTotal() {
  if (careOnly) return;
  const bar = $("hh-total-bar");
  if (!bar || !book?.plans?.length || !items?.size) return;
  saveActivePersonCare();
  const appleMembers = state.people.filter(p => p.coverage === "market" && personAppleEligible(p));
  const marketMembers = state.people.filter(p => p.coverage === "market" && !personAppleEligible(p));
  const wpMembers = state.people.filter(p => p.coverage === "workplace");
  const uninsuredMembers = state.people.filter(p => p.coverage === "none");

  const h = household();
  const covered = E.financialHelp(book.plans, h);
  const skip = covered.pregnant && !covered.nobodyLeft ? Object.keys(groupCareCounts(marketMembers)).filter((id) => PREGNANCY_CARE.has(id)) : [];

  let least = 0;
  let estimated = 0;
  let most = 0;
  let unbounded = false;
  let scaleMin = 0;
  let scaleMax = 10000;
  const notes = [];
  const perPerson = new Map();

  if (marketMembers.length) {
    const options = { fees: care.facility, level: state.level, video: state.byVideo, ...familyOptions(state), ...comparisonOptions() };
    const byPlan = new Map();
    for (const m of marketMembers) {
      const k = m.selectedPlan?.kind === "market" ? m.selectedPlan.id : "shopping";
      if (!byPlan.has(k)) byPlan.set(k, []);
      byPlan.get(k).push(m);
    }
    for (const [planKey, members] of byPlan.entries()) {
      const subAges = members.map(m => m.age);
      const subHelp = E.subgroupHelp(book.plans, covered, subAges);
      const memberProgress = members.map(m => (m.id === state.activePersonId && state.year === 2027 ? mine(2027) : personProgressForYear(m, 2027)));
      const hasProgress = planKey !== "shopping" && members.some((m, idx) => {
        if (m.selectedPlan?.year === 2026) return false;
        const pr = memberProgress[idx];
        return (Number(pr.paid) || 0) > 0 || pr.met != null || (Number(pr.rxDeductible) || 0) > 0 || Object.keys(personCompletedForYear(m, 2027)).length > 0;
      });
      const subBasket = groupBasket(members, skip, hasProgress, 2027);
      const paidSoFar = hasProgress ? memberProgress.reduce((s, pr) => s + (Number(pr.paid) || 0), 0) : 0;
      const startOpt = hasProgress ? { start: members.length === 1 ? memberProgress[0] : memberProgress } : {};
      const { rows } = E.rankPlans(book, subBasket, h, { ...options, ...startOpt, help: subHelp });
      if (!rows.length) continue;
      const chosen = (planKey !== "shopping" && rows.find(r => r.plan.id === planKey)) || rows[0];
      const effBest = planLeast(chosen) + paidSoFar;
      const effTotal = hasProgress ? chosen.total + paidSoFar : chosen.total;
      least += effBest;
      estimated += effTotal;
      most += chosen.worst;
      scaleMin = Math.min(scaleMin, ...rows.map(r => Math.min(planLeast(r), r.total)));
      scaleMax = Math.max(scaleMax, ...rows.map(r => r.worst));
      const short = `${carrier(chosen.plan.carrier).name} ${chosen.plan.metal}`;
      const who = byPlan.size > 1 ? ` (${members.map(m => personLabel(m, state.people.findIndex(x => x.id === m.id))).join(", ")})` : "";
      notes.push(`${planKey !== "shopping" ? short : `Lowest est. (${short})`}${who}`);

      for (const m of members) {
        let pEst = effTotal;
        if (members.length > 1) {
          const mHelp = E.subgroupHelp(book.plans, covered, [m.age]);
          const mPr = m.id === state.activePersonId && state.year === 2027 ? mine(2027) : personProgressForYear(m, 2027);
          const mHasProg = planKey !== "shopping" && m.selectedPlan?.year !== 2026 && ((mPr.paid || 0) > 0 || mPr.met != null || Object.keys(personCompletedForYear(m, 2027)).length > 0);
          const mPaid = mHasProg ? (Number(mPr.paid) || 0) : 0;
          const mBasket = groupBasket([m], skip, mHasProg, 2027);
          const mStart = mHasProg ? { start: mPr } : {};
          const mRanked = E.rankPlans(book, mBasket, h, { ...options, ...mStart, help: mHelp }).rows;
          const mRow = mRanked.find(r => r.plan.id === chosen.plan.id) || mRanked[0];
          if (mRow) pEst = mHasProg ? mRow.total + mPaid : mRow.total;
          else pEst = effTotal / members.length;
        }
        perPerson.set(m.id, {
          plan: planKey !== "shopping" ? short : `${short} (est.)`,
          est: usd0(pEst),
          amount: Math.max(0, pEst),
        });
      }
    }
  }

  if (appleMembers.length && appleHealth) {
    const kidsCount = appleMembers.filter(p => p.age < 19).length;
    const baseSize = Math.max(state.size || 1, state.people.length);
    const fpl = state.income !== "" && Number.isFinite(Number(state.income))
      ? (Number(state.income) / E.povertyLine(baseSize)) * 100
      : covered.fpl;
    const childPremium = kidsMonthlyPremium(appleHealth, fpl, kidsCount) * 12;
    const ahYear = childPremium + appleMembers.reduce((sum, m) => sum + completedPaidTotal(m, 2027), 0);
    least += ahYear;
    estimated += ahYear;
    most += ahYear;
    notes.push(`Apple Health (${appleMembers.length}): ${usd0(ahYear)}/yr`);
    for (const m of appleMembers) {
      const mShare = completedPaidTotal(m, 2027) + (m.age < 19 && kidsCount > 0 ? childPremium / kidsCount : 0);
      const selName = m.selectedPlan?.kind === "apple" ? (applePlan(appleHealth, county, m.selectedPlan.id)?.name || "Apple Health") : "Apple Health";
      perPerson.set(m.id, { plan: selName, est: usd0(mShare), amount: Math.max(0, mShare) });
    }
  }

  let upperDifference = 0;
  const missing = [];
  if (uninsuredMembers.length) {
    unbounded = true;
    const u = estimateUninsured(groupBasket(uninsuredMembers, [], true, 2027), care.facility);
    const uPaid = uninsuredMembers.reduce((s, m) => s + completedPaidTotal(m, 2027), 0);
    least += uPaid;
    estimated += u.expected + uPaid;
    upperDifference += u.high-u.expected;
    scaleMin = Math.min(scaleMin, uPaid);
    scaleMax = Math.max(scaleMax, u.expected + uPaid);
    notes.push(`${uninsuredMembers.length} uninsured (unbounded)`);
    for (const m of uninsuredMembers) {
      const mu = estimateUninsured(groupBasket([m], [], true, 2027), care.facility);
      const mp = completedPaidTotal(m, 2027);
      const amt = Math.max(0, mu.expected + mp);
      if(mu.partial) missing.push(m);
      perPerson.set(m.id, { plan:"Uninsured", est:usd0(amt)+(mu.high>mu.expected?"–"+usd0(mp+mu.high):"")+(mu.partial?" · partial":""), amount: amt });
    }
  }

  missing.push(...state.people.filter(p=>p.coverage==="unresolved"));
  const extra = [...wpMembers, ...state.people.filter(isMedicare)];
  for (const p of extra) {
    const explicit = p.coverage === "workplace" ? p.workplaceBenefits?.annual : null;
    const year = explicit != null && explicit!=="" ? null : isMedicare(p) ? currentProgramYear(p) : workplaceBudget(p);
    const amount = Number(explicit || year?.total || 0);
    const spread = year ? year.high - year.low : 0;
    upperDifference += spread;
    if ((explicit == null || explicit === "") && (!year || year.missing.length || year.partial.length)) missing.push(p);
    estimated += amount;
    perPerson.set(p.id, {
      plan: activePlanTitle(p), amount,
      est: spread ? usd0(amount)+"–"+usd0(amount+spread)+(missing.includes(p) ? " · partial" : "") : missing.includes(p) ? (amount ? usd0(amount) + " · partial" : "Incomplete") : usd0(amount),
    });
  }
  if (missing.length) notes.push(`${missing.length} with unpriced care or premiums`);
  const totalScaleMax = Math.max(scaleMax, most) + 1000;
  const totalScaleMin = Math.min(scaleMin, least);
  const scale = { min: totalScaleMin, max: totalScaleMax, span: Math.max(1, totalScaleMax - totalScaleMin) };
  const peopleLabel = plural(state.people.length, "person").replace("persons", "people");

  const SHARE_COLORS = ["#096c60", "#3b82b6", "#d97706", "#7c5cbf", "#c25134", "#2d8a68"];
  let popoverHtml = "";
  let fullBreakdownHtml = "";
  if (state.people.length > 1 || notes.length) {
    const entries = state.people.map((p, i) => {
      const info = perPerson.get(p.id) || { plan: "", est: "—", amount: 0 };
      return { label: personLabel(p, i), color: SHARE_COLORS[i % SHARE_COLORS.length], ...info };
    });
    const totalAmt = entries.reduce((s, e) => s + e.amount, 0);
    const barSegs = totalAmt > 0
      ? entries.filter(e => e.amount > 0).map(e => {
          const pct = (e.amount / totalAmt) * 100;
          return `<span class="hh-share-seg" style="width:${pct.toFixed(1)}%;background:${e.color}"></span>`;
        }).join("")
      : `<span class="hh-share-seg is-zero" style="width:100%"></span>`;
    const rows = state.people.length > 1
      ? `<div class="hh-share-bar" aria-hidden="true">${barSegs}</div>
         <ul class="hh-pop-list">${entries.map(e => {
           const pct = totalAmt > 0 && e.amount > 0 ? ` (${Math.round((e.amount / totalAmt) * 100)}%)` : "";
           return `<li><span class="hh-pop-who"><i style="background:${e.amount > 0 ? e.color : "#cbd5e1"}"></i><strong>${esc(e.label)}</strong> <span class="muted">${esc(e.plan)}</span></span><span class="hh-pop-amt">${esc(e.est)}<span class="muted">${esc(pct)}</span></span></li>`;
         }).join("")}</ul>`
      : `<p class="small muted" style="margin:0">${esc(notes.join(" · "))}</p>`;
    fullBreakdownHtml = rows;
    popoverHtml = `<div class="hh-dock-popover" role="region" aria-label="Household cost breakdown">${rows}</div>`;
  }

  const showBudget = extra.length > 0 || upperDifference > 0 || missing.length > 0;
  const rangeHtml = showBudget ? "" : rangeBar({ best: least, expected: estimated, worst: most, unbounded }, scale, { showLabels: true });

  const multiPerson = state.people.length > 1;
  const budgetLabel = missing.length ? "Partial estimate" : "Household estimate";
  const budgetValue = upperDifference ? usd0(estimated)+"–"+usd0(estimated+upperDifference) : !estimated && missing.length ? "Check costs" : usd0(estimated);
  const summary = showBudget ? `<b>${budgetLabel} · ${budgetValue}</b>` : "";
  bar.hidden = !multiPerson;
  bar.classList.remove("is-collapsed");
  bar.classList.toggle("is-open", dockCollapsed);
  bar.innerHTML = `${popoverHtml}
    <div class="hh-dock-line" tabindex="0">
      <strong class="hh-dock-title">Household 2027 <span class="muted">(${esc(peopleLabel)})</span></strong>
      <div class="hh-dock-range">${summary ? "" : rangeHtml}</div>
      <span class="hh-dock-nums">${summary || `
        <span class="muted">Least</span> <b>${esc(usd0(least))}</b>
        <span class="muted">· Est.</span> <b class="hh-est-val">${esc(usd0(estimated))}</b>
        <span class="muted">· Most</span> <b>${unbounded ? "unbounded" : esc(usd0(most))}</b>`}
      </span>
      <button type="button" class="hh-dock-mobile-toggle" data-dock-toggle="1" aria-expanded="${dockCollapsed}">${dockCollapsed ? "Hide ▾" : "Breakdown ▴"}</button>
    </div>`;

  const fullCard = $("hh-total-full");
  if (fullCard) {
    fullCard.hidden = !multiPerson;
    fullCard.innerHTML = `<div class="hh-full-head">
        <h2>${summary ? "2027 budget" : "Whole-household 2027 estimate"} <span class="muted">(${esc(peopleLabel)})</span></h2>
        <span class="small muted">${esc(notes.join(" · "))}</span>
      </div>
      ${summary || rangeHtml}
      ${fullBreakdownHtml ? `<div class="hh-full-breakdown">${fullBreakdownHtml}</div>` : ""}`;
    if (!fullCard._dockObserved && "IntersectionObserver" in window) {
      fullCard._dockObserved = true;
      const obs = new IntersectionObserver((entries) => {
        const visible = entries.some(en => en.isIntersecting);
        bar.classList.toggle("is-docked-away", visible);
      }, { threshold: 0.15 });
      obs.observe(fullCard);
    }
  }

  bar.querySelector("[data-dock-toggle]")?.addEventListener("click", () => {
    dockCollapsed = !dockCollapsed;
    drawHouseholdTotal();
  });
}

function drawModeTabs() {
  const modesEl = document.querySelector(".modes");
  if (!modesEl) return;
  const person = currentPerson();
  const title = activePlanTitle(person);
  if (careOnly) {
    modesEl.innerHTML = `
      <button type="button" data-mode="plan">${person.coverage === "none" ? "Self-pay" : "Benefits"}</button>
      <button type="button" data-mode="have">Estimate costs</button>
      <button type="button" data-mode="find">Find care</button>`;
  } else if (hasSelectedCoverage(person) && title && state.mode !== "choose") {
    modesEl.innerHTML = `
      <button type="button" data-mode="plan" class="plan-selected-tab"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 4h7v16H3zM14 4h7v16h-7zM6 9h1m10 0h1M6 13h1m10 0h1"/></svg><span>${isMedicare(person) ? "Coverage" : esc(title)}</span></button>
      <button type="button" data-mode="have"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 3h14v19l-4-2-3 2-3-2-4 2zM9 8h6m-6 4h6m-6 4h3"/></svg><span>Estimate <span class="wide-label">care </span>costs</span></button>
      <button type="button" data-mode="find"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>Find care</button>`;
  } else {
    modesEl.innerHTML = `
      <button type="button" data-mode="choose"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 4h7v16H3zM14 4h7v16h-7zM6 9h1m10 0h1M6 13h1m10 0h1"/></svg><span>Shop for plans</span></button>
      <button type="button" data-mode="have"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 3h14v19l-4-2-3 2-3-2-4 2zM9 8h6m-6 4h6m-6 4h3"/></svg><span>Estimate <span class="wide-label">care </span>costs</span></button>
      <button type="button" data-mode="find"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>Find care</button>`;
  }
  for (const b of modesEl.querySelectorAll("[data-mode]")) {
    b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode));
  }
}

function drawSelectedBanner(person) {
  const banner = $("selected-plan-banner");
  if (!banner) return;
  const title = activePlanTitle(person) || planLabel(myPlan().plan);
  const idx = state.people.findIndex(p => p.id === person.id);
  $("selected-plan-info").innerHTML = `<strong>${esc(personLabel(person, idx))}</strong> · ${esc(title)}`;
  $("shop-different-plan").textContent = person.coverage === "none" ? "Shop for a plan" : "Shop for a different plan";
  const warn = $("enrollment-warning");
  if (!warn) return;
  if (!careOnly && person.coverage === "market" && person.selectedPlan && !person.selectedPlan.enrolled) {
    const hpf = '<a href="https://www.wahealthplanfinder.org/us/en/home-page.html" target="_blank" rel="noopener noreferrer">Washington Healthplanfinder ↗</a>';
    const dismiss = ' <button type="button" class="link" id="mark-enrolled" style="min-height:auto;padding:0 0 0 8px">I already enrolled</button>';
    if (person.selectedPlan.kind === "apple") {
      warn.innerHTML = `<strong>Not enrolled yet:</strong> Selecting this plan here only lets you estimate costs—it does not enroll you. Apply for Apple Health and pick your plan on ${hpf}.${dismiss}`;
    } else {
      const p = planById(person.selectedPlan.id, person.selectedPlan.year || state.year);
      warn.innerHTML = (p?.offExchange
        ? `<strong>Not enrolled yet:</strong> Selecting this plan here only lets you estimate costs—it does not enroll you. To enroll in this off-exchange plan, apply directly with ${esc(carrier(p.carrier).name)}.`
        : `<strong>Not enrolled yet:</strong> Selecting this plan here only lets you estimate costs—it does not enroll you. To actually enroll, select this plan on ${hpf}.`) + dismiss;
    }
    warn.hidden = false;
  } else {
    warn.hidden = true;
    warn.textContent = "";
  }
}

function estimateChecklistCost(person, itemId, count = 1) {
  const it = items.get(itemId);
  if (!it || count <= 0) return 0;
  const cash = chosenCash(person, it, count);
  if (cash) return cash.component || cash.estimated ? "" : cash.total ?? "";
  if (person.coverage === "none") {
    const unit = it.cashExample;
    return unit && !unit.component && !unit.estimated && unit.low === unit.high ? unit.low * count : "";
  }
  if (isMedicare(person)) {
    return medicareQuote(it,person.scenario || {},medicareData(),count).total ?? "";
  }
  if (person.coverage === "workplace") return "";
  if (ui.apple) return 0;
  const { plan, design } = myPlan();
  const st = activeFamilyStanding(plan, design);
  const run = E.simulate(plan, st.effectiveDesign, [{ item: it, qty: count }], {
    fees: care.facility,
    level: state.level,
    video: state.byVideo,
    start: mine(),
    ages: [person.age],
    swap: state.swap,
    denied: state.denied,
    hospital: state.family.hospital,
  });
  return Math.round(run.owe * 100) / 100;
}

// Use the same visit list and annual totals as the plan and estimate views.
function trackedProgress(person) {
  return person.coverage === "market" ? mine() : personProgressForYear(person, checklistYear(person));
}
function setTrackedProgress(person, values) {
  if (person.coverage === "market" && !ui.apple) {
    setMine(values);
    $("paid").value = mine().paid || "";
    $("met").value = mine().met ?? "";
    $("met-field").open = mine().met != null;
  } else if (person.coverage === "workplace") {
    const year = checklistYear(person);
    person.progressByYear[year] = { ...trackedProgress(person), ...values };
    person.progress = person.progressByYear[year];
  }
}
function adjustTrackedPaid(person, delta) {
  if (!delta || (person.coverage !== "workplace" && (person.coverage !== "market" || ui.apple))) return;
  const current = trackedProgress(person);
  const paid = Math.max(0, Math.round((current.paid + delta) * 100) / 100);
  setTrackedProgress(person, {paid, met: current.met == null ? null : Math.min(current.met, paid)});
  if (person.coverage === "market") drawStanding(myPlan().design);
}
function trackCare() {
  const person = currentPerson();
  const name = personLabel(person, state.people.indexOf(person));
  const market = person.coverage === "market" && !ui.apple;
  const insured = market || person.coverage === "workplace";
  const design = market ? myPlan().design : person.workplaceBenefits;
  const label = activePlanTitle(person) || (market ? planLabel(myPlan().plan) : "Care");
  modal("Track care", `<div id="care-tracker">
    <p><strong>${esc(name)} · ${checklistYear(person)}</strong><br>${esc(label)}</p>
    ${!remembering() ? '<p class="note">Changes are for this session only. Enable saving in Privacy to keep them.</p>' : ""}
    ${insured ? `<div class="tracker-fields">
      <label>Out-of-pocket paid ($)<input id="track-paid" type="number" min="0" max="99999" step="0.01" inputmode="decimal"></label>
      <label>Deductible met ($)<input id="track-met" type="number" min="0" max="99999" step="0.01" inputmode="decimal" placeholder="Estimated"></label>
    </div>
    <p class="hint">Use year-to-date totals from your insurer, excluding premiums. Log visits first to avoid counting payments twice. Leave deductible met blank to estimate it.</p>
    <p id="track-summary" role="status"></p>` : ""}
  </div>`);
  const tracker = $("care-tracker");
  const list = $("plan-care-checklist");
  const anchor = document.createComment("care checklist");
  list.before(anchor);
  tracker.append(list);
  drawPlanChecklist(person);
  function totals(syncFields = true) {
    if (!insured) return;
    const progress = trackedProgress(person);
    const paid = $("track-paid"), met = $("track-met");
    if (syncFields) {
      paid.value = progress.paid || "";
      met.value = progress.met ?? "";
    }
    const deductible = Number(design?.deductible);
    const limit = Number(design?.oop_max ?? design?.oopMax);
    const applied = progress.met ?? Math.max(0, progress.paid - (progress.rxDeductible || 0));
    const lines = [];
    if (deductible > 0) lines.push((progress.met == null ? "Estimated deductible left " : "Deductible left ") + usd(Math.max(0, deductible - applied)));
    if (limit > 0) lines.push("Out-of-pocket limit left " + usd(Math.max(0, limit - progress.paid)));
    if (market) {
      const {count, family, totals} = activeFamilyStanding(myPlan().plan, design);
      if (count > 1) {
        lines.push("Family deductible left " + usd(family.deductible - totals.deductible));
        lines.push("Family limit left " + usd(family.oop - totals.oop));
      }
    }
    $("track-summary").textContent = lines.join("\n");
  }
  totals();
  if (insured) {
    const paid = $("track-paid"), met = $("track-met");
    function update() {
      const amount = Number(paid.value);
      const applied = met.value === "" ? null : Number(met.value);
      if (!paid.validity.valid || !met.validity.valid || (applied || 0) + (trackedProgress(person).rxDeductible || 0) > amount + .0001) {
        $("track-summary").textContent = "Not saved. Check your amounts. Deductibles met cannot exceed your total paid.";
        return;
      }
      setTrackedProgress(person, {paid:amount, met:applied});
      save();
      totals(false);
    }
    paid.oninput = met.oninput = update;
    for (const event of ["input", "change", "click"]) {
      list.addEventListener(event, totals);
    }
  }
  $("modal").addEventListener("close", () => {
    for (const event of ["input", "change", "click"]) list.removeEventListener(event, totals);
    anchor.replaceWith(list);
    tracker.remove();
    drawMode();
  }, {once:true});
}

function careProgress(person) {
  const year = checklistYear(person);
  const entries = Object.entries(person.care || {}).filter(([id, qty]) => items.has(id) && qty > 0);
  const totalVisits = entries.reduce((s, [, q]) => s + q, 0);
  const totalDone = entries.reduce((s, [id, q]) => s + Math.min(q, completedCount(person, id, year)), 0);
  const bar = checklistProgressBar({done: totalDone, total: totalVisits, paid: completedPaidTotal(person, year), usd0: usd});
  return {totalVisits, totalDone, bar};
}

function drawPlanChecklist(person) {
  const root = $("plan-care-checklist");
  if (!root || !items?.size) return;
  const idx = state.people.findIndex(p => p.id === person.id);
  const label = personLabel(person, idx);
  const careMap = person.care || {};
  const yr = checklistYear(person);
  const completed = personCompletedMap(person, yr);
  const entries = Object.entries(careMap).filter(([id, qty]) => items.has(id) && qty > 0);
  const availableToAdd = [...items.values()]
    .filter(it => !careMap[it.id])
    .sort((a, b) => a.name.localeCompare(b.name));

  const rowsHtml = entries.map(([id, qty]) => {
    const original = items.get(id);
    const it = id === "physical" && isMedicare(person) && person.scenario?.careTerms?.physical?.visitType === "wellness"
      ? {...original, name:"Medicare yearly wellness visit"} : original;
    const doneItems = Array.isArray(completed[id]?.items) ? completed[id].items : [];
    const doneCount = doneItems.length;
    const allDone = doneCount >= qty;
    const findClinics = (isMedicare(person) || ["none","workplace"].includes(person.coverage)) && !$("care-tracker") && !allDone
      ? `<button type="button" class="link small" data-price-item="${esc(id)}">Estimate this care →</button>`
      : !careOnly && !$("care-tracker") && !allDone && it.clinics && watchPlan()
      ? `<button type="button" class="link small" data-find-clinics="${esc(id)}" aria-label="Find clinics for ${esc(it.name)}">Find clinics →</button>` : "";

    if (qty === 1) {
      const isDone = doneCount >= 1;
      const paidVal = isDone ? doneItems[0].paid : "";
      return `<li class="checklist-item${isDone ? " is-done" : ""}" data-cl-item="${esc(id)}">
        <div class="checklist-row">
          <label class="check">
            <input type="checkbox" data-check-done="${esc(id)}" data-check-idx="0" ${isDone ? "checked" : ""} />
            <span class="checklist-name">${esc(it.name)}</span>
          </label>
          <div class="step">
            <button type="button" data-cl-step="-1" data-cl-id="${esc(id)}" aria-label="Remove one ${esc(it.name)}">−</button>
            <span style="padding:0 8px;font-family:var(--num);font-size:14px">${qty}</span>
            <button type="button" data-cl-step="1" data-cl-id="${esc(id)}" aria-label="Add one ${esc(it.name)}">+</button>
          </div>
        </div>
        ${findClinics}
        ${isDone ? `<div class="checklist-paid-row">
          <label>Amount paid ($) <input type="number" min="0" step="any" inputmode="decimal" data-check-paid="${esc(id)}" data-check-idx="0" value="${paidVal}" placeholder="${isMedicare(person) ? "Enter paid" : "0"}" /></label>
        </div>` : ""}
      </li>`;
    }

    // Always reveal visits progressively: all completed visits plus the next 1 unchecked.
    const visibleSlots = Math.min(qty, doneCount + 1);
    const subRows = Array.from({ length: visibleSlots }, (_, s) => {
      const isDone = s < doneCount;
      const paidVal = isDone ? doneItems[s].paid : "";
      return `<div class="checklist-subrow${isDone ? " is-done" : ""}">
        <label class="check">
          <input type="checkbox" data-check-done="${esc(id)}" data-check-idx="${s}" ${isDone ? "checked" : ""} />
          <span class="checklist-name">#${s + 1} of ${qty}</span>
        </label>
        ${isDone ? `<label class="checklist-inline-paid">Paid ($) <input type="number" min="0" step="any" inputmode="decimal" data-check-paid="${esc(id)}" data-check-idx="${s}" value="${paidVal}" placeholder="${isMedicare(person) ? "Enter paid" : "0"}" /></label>` : ""}
      </div>`;
    }).join("");

    return `<li class="checklist-item${allDone ? " is-done" : ""}" data-cl-item="${esc(id)}">
      <div class="checklist-row">
        <span class="checklist-group-title"><strong>${esc(it.name)}</strong> <span class="muted small">(${doneCount}/${qty} done)</span></span>
        <div class="step">
          <button type="button" data-cl-step="-1" data-cl-id="${esc(id)}" aria-label="Remove one ${esc(it.name)}">−</button>
          <span style="padding:0 8px;font-family:var(--num);font-size:14px">${qty}</span>
          <button type="button" data-cl-step="1" data-cl-id="${esc(id)}" aria-label="Add one ${esc(it.name)}">+</button>
        </div>
      </div>
      ${findClinics}
      <div class="checklist-sublist">${subRows}</div>
    </li>`;
  }).join("");

  const {totalVisits, totalDone, bar} = careProgress(person);
  const prevQuery = $("checklist-add-q")?.value || "";
  const workplace = person.coverage === "workplace" && !$("care-tracker");
  const disclosure = $("workplace-checklist");
  const title = `${label}’s ${yr} care checklist`;
  disclosure.hidden = !workplace;
  if (workplace) {
    $("workplace-checklist-title").textContent = `${title} · ${totalDone} of ${totalVisits} completed`;
    if (root.parentElement !== disclosure) disclosure.append(root);
  } else if (root.parentElement === disclosure) {
    disclosure.after(root);
  }
  root.innerHTML = `${workplace ? "" : `<h3>${esc(title)}</h3>`}
    <p class="hint">Check off each visit or fill and replace the suggested amount with what you paid. Completed visits drop out of remaining estimates.</p>
    <div id="care-progress">${bar}</div>
    ${entries.length ? `<ul class="checklist-items">${rowsHtml}</ul>` : '<p class="small muted" style="margin:10px 0">No expected care listed yet. Search below to add services or medicines.</p>'}
    <div class="checklist-add-wrap">
      <label for="checklist-add-q">Add expected care or medicine</label>
      <input type="search" id="checklist-add-q" value="${esc(prevQuery)}" placeholder="Search visits, tests, procedures, or medicines…" autocomplete="off" />
      <ul id="checklist-add-results" class="options checklist-results" hidden></ul>
    </div>`;
  drawChecklistSearch(prevQuery);
}

function drawChecklistSearch(query) {
  const list = $("checklist-add-results");
  if (!list) return;
  const q = String(query || "").trim();
  if (!q) {
    list.hidden = true;
    list.innerHTML = "";
    return;
  }
  const matches = search(q, "").slice(0, 12);
  list.hidden = false;
  if (!matches.length) {
    list.innerHTML = '<li class="small muted" style="padding:8px 10px">No matching care or medicines found.</li>';
    return;
  }
  list.innerHTML = matches.map(it => {
    const qty = state.care[it.id] || 0;
    return `<li><button type="button" data-cl-add="${esc(it.id)}"><span>${esc(it.name)}</span><span class="mark">${qty ? `×${qty} · +1` : "+ Add"}</span></button></li>`;
  }).join("");
}

function workplaceBudget(person) {
  const wp = person.workplace;
  return workplaceWithCash(person,groupBasket([person], [], true, 2027),trackedProgress(person),completedPaidTotal(person,2027),code=>{
    if(!wp)return null;
    const key=JSON.stringify([2027,wp.payer,wp.networkQuery,code]);
    return (requestedRates.get(key) || previousRate(key))?.rate;
  });
}

// Update in place after a coverage change, keeping the cash and completion
// checkboxes distinct. A choice affects only unfinished units of the service.
function checklistCash(button, person, it, quote) {
  const old = button.nextElementSibling;
  if (old?.classList.contains("cash-option")) old.remove();
  if (person.coverage === "none") return;
  button.insertAdjacentHTML("afterend",cashControl(person,it,quote,true));
}

function priceButtons(lines) {
  for (const button of $("plan-care-checklist").querySelectorAll("[data-price-item]")) {
    const line=lines.find(l=>l.item.id===button.dataset.priceItem);
    if(!line)continue;
    const price=line.owe==null ? line.reason || "No cash quote" : usd(line.owe)+(line.high>line.owe?"–"+usd(line.high):"");
    const fbTag=line.fallback ? (line.modeled ? " · modeled WA est." : " · est. insurer 90th pct") : "";
    const partTag=line.doseOnly ? " · dose only" : line.component ? " · partial" : "";
    button.textContent=price+(line.cash?" · cash":"")+fbTag+partTag+(line.qty>1?" remaining":"")+" →";
    checklistCash(button,currentPerson(),line.item,line);
  }
}

function drawPlanYearEstimate(person) {
  if (careOnly) { $("plan-year-estimate").hidden = true; return; }
  const box = $("plan-year-estimate");
  if (!box || !book?.plans?.length || !items?.size) return;
  if (isMedicare(person)) {
    const year = currentProgramYear(person);
    box.hidden = !year;
    if (year) {
      for (const button of $("plan-care-checklist").querySelectorAll("[data-price-item]")) {
        const line = year.lines.find(q => q.id === button.dataset.priceItem);
        if (line) {
          button.textContent = quoteText(line) + (line.count > 1 && (line.total != null || line.low != null) ? " remaining" : "") + " →";
          checklistCash(button,person,items.get(line.id),line);
        }
      }
      box.innerHTML = yearSummary(year);
    }
    return;
  }

  if (person.coverage === "none") {
    const paidSoFar = completedPaidTotal(person, 2027);
    const rem = estimateUninsured(groupBasket([person], [], true, 2027), care.facility);
    priceButtons(rem.lines);
    const least = paidSoFar;
    const est = paidSoFar + rem.expected;
    const scale = { min: 0, max: Math.max(10000, est + 2000), span: Math.max(10000, est + 2000) };
    box.hidden = false;
    box.innerHTML = `<h2>Estimated 2027 cost · Self-pay</h2>
      ${rangeBar({ best: least, expected: est, unbounded: true }, scale, { showLabels: true })}
      <table class="lines" style="margin-top:12px"><tbody>
        <tr><th scope="row">Annual premiums</th><td>$0</td></tr>
        <tr><th scope="row">Already paid this year</th><td>${usd(paidSoFar)}</td></tr>
        <tr><th scope="row">Estimated remaining care (${rem.lines.length} item${rem.lines.length === 1 ? "" : "s"})</th><td>${usd(rem.expected)}${rem.high>rem.expected?"–"+usd(rem.high):""}</td></tr>
        <tr class="total"><th scope="row">${rem.partial?"Partial 2027 estimate":"Estimated 2027 total"}</th><td>${usd(est)}${rem.high>rem.expected?"–"+usd(paidSoFar+rem.high):""}</td></tr>
      </tbody></table>
      <p class="small muted" style="margin-top:8px">Open each price for its source and location. Hospital examples cover facility charges only. Pharmacy estimates may differ from retail prices. Missing charges are excluded. No annual out-of-pocket cap (unbounded worst-case exposure).</p>`;
    return;
  }

  if (person.coverage === "workplace") {
    const paidSoFar = completedPaidTotal(person, 2027);
    box.hidden = false;
    const year=workplaceBudget(person);
    priceButtons(year.lines);
    box.innerHTML = `<h2>2027 care spending · Workplace plan</h2>
      <p>Recorded payments ${usd(paidSoFar)} · Partial year ${usd(year.total)}${year.high>year.total?"–"+usd(year.high):""}</p>
      <p class="small">Uses rates you requested for this network and the shared benefit settings. Assumes each priced visit uses the same rule. Payroll premiums, separate facilities and missing rates are excluded. Open a visit to look up a Washington rate.</p>`;
    return;
  }

  if (ui.apple && appleHealth) {
    const appleMembers = state.people.filter(p => p.coverage === "market" && personAppleEligible(p));
    const kidsCount = appleMembers.filter(p => p.age < 19).length;
    const baseSize = Math.max(state.size || 1, state.people.length);
    const fpl = state.income !== "" && Number.isFinite(Number(state.income))
      ? (Number(state.income) / E.povertyLine(baseSize)) * 100
      : null;
    const monthly = kidsMonthlyPremium(appleHealth, fpl, kidsCount);
    const yearly = monthly * 12;
    const paidSoFar = appleMembers.reduce((s, m) => s + completedPaidTotal(m, 2027), 0);
    const total = yearly + paidSoFar;
    const scale = { min: 0, max: Math.max(1000, total + 1000), span: Math.max(1000, total + 1000) };
    box.hidden = false;
    box.innerHTML = `<h2>Estimated 2027 cost · Apple Health</h2>
      ${rangeBar({ best: total, expected: total, worst: total }, scale, { showLabels: true })}
      <table class="lines" style="margin-top:12px"><tbody>
        <tr><th scope="row">Annual premiums${monthly ? ` (${usd0(monthly)}/mo for children)` : ""}</th><td>${usd(yearly)}</td></tr>
        <tr><th scope="row">Already paid this year</th><td>${usd(paidSoFar)}</td></tr>
        <tr><th scope="row">Estimated remaining covered care</th><td>$0</td></tr>
        <tr class="total"><th scope="row">Estimated 2027 total</th><td>${usd(total)}</td></tr>
      </tbody></table>`;
    return;
  }

  const { plan, design } = myPlan();
  const members = sharedMarketplaceMembers(plan.id);
  const h = household();
  const covered = E.financialHelp(book.plans, h);
  const subAges = members.map(m => m.age);
  const subHelp = E.subgroupHelp(book.plans, covered, subAges);
  const skip = covered.pregnant && !covered.nobodyLeft ? Object.keys(groupCareCounts(members)).filter(id => PREGNANCY_CARE.has(id)) : [];
  const is2027Plan = state.year === 2027;
  const remBasket = groupBasket(members, skip, is2027Plan, 2027);
  const memberProgress = members.map(m => (m.id === person.id && is2027Plan ? mine(2027) : personProgressForYear(m, 2027)));
  const paidSoFar = memberProgress.reduce((s, pr) => s + (Number(pr.paid) || 0), 0);
  const st = activeFamilyStanding(plan, design);
  const options = {
    fees: care.facility,
    level: state.level,
    video: state.byVideo,
    ...familyOptions(state),
    ...comparisonOptions(),
    start: members.length === 1 ? memberProgress[0] : memberProgress,
    help: subHelp,
  };
  const { rows } = E.rankPlans(book, remBasket, h, options);
  const row = rows.find(r => r.plan.id === plan.id);
  if (!row) { box.hidden = true; return; }

  const remEst = row.care;
  const estTotal = Math.max(0, row.premium + paidSoFar + remEst - row.reward);
  const leastTotal = planLeast(row) + paidSoFar;
  const mostTotal = row.worst;
  const scaleMin = Math.min(0, leastTotal);
  const scaleMax = Math.max(mostTotal, estTotal) + 1000;
  const scale = { min: scaleMin, max: scaleMax, span: Math.max(1, scaleMax - scaleMin) };
  const whoLabel = members.length > 1 ? ` (${members.map(m => personLabel(m, state.people.findIndex(x => x.id === m.id))).join(" & ")})` : "";

  const creditTypes = [];
  const creditNotes = [];
  if (row.savings.credit) {
    creditTypes.push("tax credit");
    creditNotes.push(`${usd(row.savings.credit)}/mo federal tax credit (${usd(row.savings.credit * row.months)} total)`);
  }
  if (row.savings.state) {
    creditTypes.push("Cascade Care Savings");
    creditNotes.push(`${usd(row.savings.state)}/mo Cascade Care Savings (${usd(row.savings.state * row.months)} total)`);
  }
  const afterLabel = creditTypes.length ? ` after ${creditTypes.join(" & ")}` : "";
  box.hidden = false;
  box.innerHTML = `<h2>Estimated 2027 cost · ${esc(planLabel(plan))}${esc(whoLabel)}</h2>
    ${rangeBar({ best: leastTotal, expected: estTotal, worst: mostTotal }, scale, { showLabels: true })}
    ${costCompositionBar({ premium: row.premium, paid: paidSoFar, remaining: remEst, reward: row.reward, usd0 })}
    <table class="lines" style="margin-top:12px"><tbody>
      <tr><th scope="row">Plan premiums (${usd(row.monthly)}/mo${afterLabel} × ${row.months} mo)${creditNotes.length ? `<br><span class="muted small">Includes ${creditNotes.join(" · ")}</span>` : ""}</th><td>${usd(row.premium)}</td></tr>
      <tr><th scope="row">Care already paid this year</th><td>${usd(paidSoFar)}</td></tr>
      <tr><th scope="row">Estimated remaining care (${remBasket.reduce((s, b) => s + b.qty, 0)} remaining)</th><td>${usd(remEst)}</td></tr>
      ${row.reward ? `<tr><th scope="row">Estimated plan rewards</th><td>−${usd(row.reward)}</td></tr>` : ""}
      <tr class="total"><th scope="row">Estimated 2027 total</th><td>${usd(estTotal)}</td></tr>
    </tbody></table>
    ${row.run.lines.length ? `<details style="margin-top:10px"><summary>Remaining care breakdown (${row.run.lines.length} service${row.run.lines.length === 1 ? "" : "s"})</summary>
      <table class="lines"><tbody>${row.run.lines.map(l => `<tr><th scope="row">${esc(l.item.name)} <span class="muted">×${l.qty}</span></th><td>${usd(l.owe)}</td></tr>`).join("")}</tbody></table>
    </details>` : '<p class="small muted" style="margin-top:8px">All expected care on the checklist is completed.</p>'}`;
}

// Saved prices are distinct from annual care quantities and completed visits.
function watchPlan() {
  const person = currentPerson();
  const plan = person.selectedPlan;
  return remembering() && person.coverage === "market" && !ui.apple &&
    plan?.kind === "market" && plan.id === myPlan().plan.id && plan.year === state.year;
}

function changeSavedCare(person, next, control) {
  if (person !== currentPerson() || !watchPlan()) return false;
  const prior = person.savedCare;
  person.savedCare = next;
  try { storeDetails(); return true; }
  catch {
    person.savedCare = prior;
    control.textContent = "Couldn’t save. Check device storage.";
    return false;
  }
}

function confirmEstimatePlan(person) {
  person.selectedPlan = ui.apple ? {kind:"apple", id:ui.apple}
    : {kind:"market", id:mine().plan, year:state.year, csr:mine().csr || ""};
}

function offerSave(root, watch) {
  const person = currentPerson();
  if (!root || !remembering() || person.coverage!=="market" || ui.apple || (careOnly && !watchPlan())) return;
  if (!watch) {
    const note = document.createElement("small");
    note.textContent = "Price tracking needs a direct negotiated rate.";
    root.append(note);
    return;
  }
  const key = watchKey(watch);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "link save-care";
  button.dataset.saveCare = "";
  const saved = () => person.savedCare?.some(w => watchKey(w) === key);
  const label = () => {
    const select = person.selectedPlan ? "Switch to this plan" : "Use this plan";
    button.textContent = !watchPlan() ? select + (saved() ? " & view saved care" : " & save care")
      : saved() ? (careOnly ? "✓ Saved · View in Benefits" : "✓ Saved · View in plan") : "＋ Save care";
    button.setAttribute("aria-label",button.textContent+" · "+watch.label+" · "+watch.provider);
  };
  label();
  button.onclick = () => {
    if (person !== currentPerson() || !remembering() || person.coverage!=="market" || ui.apple ||
        watch.plan!==myPlan().plan.id || watch.year!==state.year) return;
    const priorPlan = person.selectedPlan;
    const select = !watchPlan();
    if (select) {
      if (careOnly) return;
      confirmEstimatePlan(person);
    }
    if (saved()) {
      state.mode = "plan";
      drawMode();
      $("saved-care").open = true;
      $("saved-care").scrollIntoView({block:"nearest"});
      $("saved-care").querySelector("summary").focus({preventScroll:true});
    } else if (changeSavedCare(person,[...(person.savedCare || []),watch],button)) {
      if (select) {
        drawPeopleBar();
        drawModeTabs();
        if (state.mode==="have") drawHavePlanSummary(person);
      }
      label();
    } else if (select) person.selectedPlan = priorPlan;
  };
  root.append(button);
}

function setCashCare(person, next) {
  if (person !== currentPerson()) return false;
  const prior = person.cashCare;
  person.cashCare = next;
  if (!remembering()) return true;
  try { storeDetails(); return true; }
  catch {
    person.cashCare = prior;
    modal("Couldn’t save cash choice", "<p>Check available storage and try again.</p>");
    return false;
  }
}

function changeCash(person, it, checked) {
  const choice = cashChoice(person,it);
  if (!choice || (checked && !it.cashExample)) return false;
  const prior = savedCash(person,it);
  const next = (person.cashCare || []).filter(c => c !== prior);
  if (checked) next.push(choice);
  if (!setCashCare(person,next)) return false;
  for (const toggle of document.querySelectorAll("#program-panel [data-use-cash]")) {
    if (toggle.dataset.useCash === it.id) toggle.checked=checked;
  }
  drawHouseholdTotal();
  if (state.mode === "plan") drawPlanYearEstimate(person);
  return true;
}

async function offerCash(it, plan, token) {
  const person = currentPerson();
  // The website can estimate a different plan before the user confirms it.
  const selected = ui.apple ? {kind:"apple",id:ui.apple} : {kind:"market",id:plan.id,year:state.year};
  const saved = cashFor(person,selected).find(c=>c.item===it.id);
  const rule = cashRule(selected,it,plan,appleHealth,pdl);
  const benchmark=it.cashExample;
  if (!saved && !["required","after-12","out"].includes(rule) && !(selected.kind==="market" && benchmark)) return;

  if (saved) {
    const rx = it.group==="rx";
    const code = !rx && it.codes?.length===1 && /^[A-Z0-9]{5}$/.test(it.codes[0]) ? it.codes[0] : "";
    const shard = code ? await codeReader.lookupCash(code) : null;
    if (token !== drawToken || person !== currentPerson()) return;
    const entries = code ? collectLocalCash(hospitalRates,cashPrices,countySlug,code,shard) : [];
    const retail = rx && !it.cash && Number.isFinite(it.price) && it.price>0;
    const price = benchmark?.low ?? (entries.length ? entries[0].min/100 : retail ? it.price : it.cash);
    const amount = Number.isFinite(price) && price>0;
    const label = benchmark?.component ? "Hospital charges only" : entries.length ? "Facility cash from" : retail ? "Estimated 30-day fill" : rx ? "Cash per 30-day fill" : "Cash estimate";
    const detail = benchmark ? esc(benchmark.label)+" · "+esc(benchmark.note) : !amount ? "No published cash price on file. Ask for a self-pay quote."
      : entries.length ? "Lowest published facility fee at " + esc(entries[0].name) + ". Ask for a total including clinician and other fees."
      : retail ? "No published cash quote. This estimate uses the national average pharmacy cost plus a dispensing fee. Ask your pharmacy for its cash price."
      : rx ? "Cost Plus Drugs, including shipping." : "Confirm the full price with the provider.";
    $("eob").innerHTML = `<article class="eob">
      <header><div><h2>${esc(it.name)}</h2><p>Paying without insurance</p></div></header>
      ${amount ? `<p class="owe"><span>${label}</span><strong>${usd(price)}</strong></p>` : ""}
      <p>${detail}</p>
      <p class="small">This estimate adds nothing to your deductible or out-of-pocket limit.${ui.apple ? " Check with Apple Health before agreeing to pay." : ""}</p>
    </article>`;
    $("where").innerHTML = entries.length ? `<div class="panel">${cashTable(entries,code)}</div>` : "";
  }
  const reason = {out:"Not listed as covered",required:"Prior authorization required",
    "after-12":"Approval after 12 physical therapy visits this year",covered:"Listed as covered",
    "no-pa":"No prior authorization required"}[rule] || "Check current coverage";
  const prompt = rule==="required" || rule==="after-12"
    ? "Show what I’d pay in cash if my plan doesn’t approve this"
    : "Show what I’d pay in cash without insurance";
  const header = $("eob").querySelector("article header");
  header.insertAdjacentHTML("afterend", `<label class="cash-choice">
    <input type="checkbox" id="pay-cash" ${saved ? "checked" : ""}>
    <span>${prompt}${benchmark?" · "+usd(benchmark.low)+(benchmark.high>benchmark.low?"–"+usd(benchmark.high):"")+(benchmark.component?" facility only":benchmark.estimated?" estimated":""):""}<small>${reason}${remembering() ? "" : " · This session only"}</small></span></label>`);
  $("pay-cash").onchange = async e => {
    const next = saved ? person.cashCare.filter(c=>c!==saved) :
      [...(person.cashCare || []),{kind:selected.kind,plan:selected.id,year:selected.year ?? null,item:it.id}];
    if (!setCashCare(person,next)) { e.target.checked = Boolean(saved); return; }
    await drawHave();
    ($("pay-cash") || $("eob")).focus({preventScroll:true});
  };
}

function appendCashCare(section, person, saved) {
  const row = document.createElement("div");
  const it = items.get(saved.item);
  row.className = "saved-rate";
  row.innerHTML = `<div><strong>${esc(it?.name || saved.item)}</strong><span>Paying cash</span></div>
    <div class="saved-actions">${it ? '<button class="link" data-review-cash>Review estimate</button>' : ""}
    <button class="link" data-remove-cash>Remove cash choice</button></div>`;
  if (it) row.querySelector("[data-review-cash]").onclick = () => {
    ui.codeLookup = null;
    state.item = it.id;
    state.clinic = null;
    state.mode = "have";
    resetCareSearch();
    drawMode();
    document.querySelector(".modes").scrollIntoView({block:"start"});
  };
  row.querySelector("[data-remove-cash]").onclick = () => {
    if (setCashCare(person,person.cashCare.filter(c=>c!==saved))) reviewSavedCare(person);
  };
  section.append(row);
}

function openCareLocation(mode, w) {
  ui.mapCode = w.type==="code" ? w.service : "";
  ui.codeLookup = null;
  ui.miles = "";
  state.clinic = null;
  if (w.type==="clinic") {
    if (!items.has(w.service)) {
      modal("Care unavailable","<p>This service isn’t in the current download.</p>");
      return;
    }
    state.item = w.service;
    if (mode==="have") state.clinic = w.provider;
    resetCareSearch();
  }
  ui.openClinics = mode==="find";
  state.mode = mode;
  drawMode();
  if (mode==="have" && w.type==="code") startCodeLookup(w.service,null,w);
  document.querySelector(".modes").scrollIntoView({block:"start"});
}

function reviewSavedCare(person) {
  const section = $("saved-care");
  const rates = watchPlan();
  const cash = remembering() && (rates || ui.apple===person.selectedPlan?.id) ? cashFor(person) : [];
  section.hidden = !rates && !cash.length;
  section.replaceChildren();
  if (section.hidden) return;
  const list = (rates && person.savedCare || []).filter(w=>w.plan===person.selectedPlan.id && w.year===state.year);
  section.innerHTML = `<summary>Saved care (${list.length + cash.length})</summary>
    <p class="small muted">${list.length ? "We track billing group prices before your benefits or extra fees. Updates flag missing rates and increases over 20%." : "Choose a provider in Find care or Estimate costs, then tap Save care to track its base price."}</p>`;
  if (!rates) section.querySelector("p").remove();
  for (const c of cash) appendCashCare(section,person,c);
  for (const w of list) {
    const row = document.createElement("div");
    row.className = "saved-rate";
    const delta = w.previous && w.price && w.price!==w.previous ? changeText(w.previous,w.price) : "";
    row.innerHTML = `<div><strong>${esc(w.label)}</strong><span>${esc(w.provider)}</span></div>
      <div class="saved-amount"><strong>${w.price ? rateMoney(w.price) : "Unavailable"}</strong>
      ${delta ? `<span class="${increased(w.previous,w.price) ? "rate-rise" : ""}">${delta} from ${rateMoney(w.previous)}</span>` :
        w.previous && !w.price ? `<span>Was ${rateMoney(w.previous)}</span>` : ""}
      ${w.type==="code" && w.price ? "<span>Lowest listed</span>" : ""}</div>
      <div class="saved-actions">
        ${w.price ? '<button type="button" class="link" data-reestimate>Estimate</button>' : ""}
        <button type="button" class="link" data-alternatives>Compare nearby</button>
        <button type="button" class="link" data-unwatch aria-label="Remove ${esc(w.label)} at ${esc(w.provider)}" title="Remove saved care"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/></svg></button>
      </div>`;
    row.querySelector("[data-unwatch]").onclick = e => {
      if (changeSavedCare(person,person.savedCare.filter(x=>x!==w),e.currentTarget)) {
        reviewSavedCare(person);
        section.querySelector("summary").focus({preventScroll:true});
      }
    };
    const estimate = row.querySelector("[data-reestimate]");
    if (estimate) estimate.onclick = () => openCareLocation("have",w);
    row.querySelector("[data-alternatives]").onclick = () => openCareLocation("find",w);
    section.append(row);
  }
}

function drawPlan() {
  if (isMedicare(currentPerson())) {
    drawPlanChecklist(currentPerson());
    drawPlanYearEstimate(currentPerson());
    return save();
  }
  const person = currentPerson();
  reviewSavedCare(person);
  drawSelectedBanner(person);
  drawPlanChecklist(person);
  drawPlanYearEstimate(person);
  const isMarket = person.coverage === "market";
  $("uninsured-panel").hidden = person.coverage !== "none";
  $("workplace-benefits").hidden = person.coverage !== "workplace";
  $("my-plan").classList.toggle("at-work", person.coverage === "workplace");
  $("market-plan-controls").hidden = !isMarket;
  $("my-plan").classList.toggle("on-apple", isMarket && Boolean(ui.apple));

  if (person.coverage === "none") {
    const inc = state.income !== "" && Number.isFinite(Number(state.income)) ? Number(state.income) : null;
    if (inc != null) {
      const fpl = Math.round((inc / E.povertyLine(Math.max(state.size || 1, state.people.length))) * 100);
      $("uninsured-charity").textContent = fpl <= 300
        ? `At ~${fpl}% FPL, Washington hospitals must provide free or deeply discounted Charity Care for eligible hospital bills.`
        : fpl <= 400
          ? `At ~${fpl}% FPL, larger Washington hospitals may offer partial Charity Care discounts on hospital bills.`
          : `At ~${fpl}% FPL, ask providers for a written self-pay discount or Good Faith Estimate before care.`;
    } else {
      $("uninsured-charity").textContent = "Enter household income above to check Washington hospital Charity Care guidelines.";
    }
    $("my-benefits").innerHTML = `<div class="plan-overview-card">
      <h2>Self-pay overview</h2>
      <p class="small">Without health insurance, there is no monthly premium and no annual out-of-pocket limit.</p>
      <ul class="apple-list">
        <li><b>Good Faith Estimate:</b> Under federal law, uninsured patients have the right to a written estimate before scheduled care.</li>
        <li><b>WA Charity Care:</b> Washington hospitals offer income-based financial assistance up to 300–400% FPL.</li>
        <li><b>Community health centers:</b> Sliding-scale clinics in ${esc(localLabel)} base fees on household income (see Find care → Community clinics).</li>
      </ul>
    </div>`;
    save();
    return;
  }

  if (person.coverage === "workplace") {
    const b = person.workplaceBenefits || {};
    if (document.activeElement !== $("wp-deductible")) $("wp-deductible").value = b.deductible ?? "";
    if (document.activeElement !== $("wp-coinsurance")) $("wp-coinsurance").value = b.coinsurance ?? "";
    if (document.activeElement !== $("wp-oop")) $("wp-oop").value = b.oopMax ?? "";
    if (document.activeElement !== $("wp-annual")) $("wp-annual").value = b.annual ?? "";
    if (document.activeElement !== $("wp-copay")) $("wp-copay").value = b.copay ?? "";
    const wp = person.workplace;
    $("my-benefits").innerHTML = wp
      ? `<div class="plan-overview-card">
          <h2>${esc(wp.payerName)} · ${esc(wp.product || wp.label)}</h2>
          ${wp.matchingPlans?.length ? `<p class="small muted">Matched employer plan: ${esc(wp.matchingPlans.join(" · "))}</p>` : ""}
          <p class="small">Negotiated prices in <b>Estimate care costs</b> are looked up live for Washington via <a href="https://www.ratecommons.org" target="_blank" rel="noopener noreferrer">RateCommons</a> (insurer Transparency in Coverage files).</p>
          <p class="small">Enter your deductible, coinsurance, or copay from your employer's Summary of Benefits and Coverage (SBC) to estimate your out-of-pocket share.</p>
        </div>`
      : "";
    save();
    return;
  }

  if (ui.apple) {
    $("my-benefits").innerHTML = `<div class="plan-overview-card"><h2>Apple Health plan overview</h2>${applePanel(appleHealth, county, ui.apple)}</div>`;
    ui.benefitKey = "apple:" + ui.apple;
    save();
    return;
  }

  const { plan, design } = myPlan();
  const it = item(state.item);
  const key = state.year + ":" + plan.id + ":" + mine().csr;
  $("csr-field").hidden = !["standard", "limits"].includes(plan.csr);
  const { paid, met } = mine();
  const progressError = renderProgress(design, mine(), it, ROW_NAMES, key);
  const error = !$("paid").validity.valid || !$("met").validity.valid
    ? "Enter nonnegative amounts for spending and deductible."
    : met > paid ? "Deductible met can’t exceed what you’ve paid. Check both amounts." : progressError;
  $("spending-error").hidden = !error;
  $("spending-error").textContent = error;
  if (!error) drawStanding(design);
  else $("standing").textContent = "";

  const st = activeFamilyStanding(plan, design);
  const highlights = planHighlights(plan, state.year);
  const sv = memberSurveySummary(marketplace, plan, state.year);
  const ruleText = (r) => !r ? "Check plan" : ("copay" in r ? usd0(r.copay) : Math.round((r.coins || 0) * 100) + "%") + (r.ded ? " after ded." : "");
  $("my-benefits").innerHTML = `<div class="plan-overview-card">
    <h2>${esc(planLabel(plan))} <span class="muted small">· ${state.year}</span></h2>
    <p class="small muted">${esc(plan.metal)}${plan.hsa ? " · HSA-eligible" : ""}${plan.offExchange ? " · Off-exchange" : ""}${mine().csr ? ` · Silver ${mine().csr}` : ""}${st.count > 1 ? ` · Shared by ${st.count} people` : ""}</p>
    <div class="plan-key-stats">
      <div class="plan-stat"><small>Individual deductible</small><b>${usd0(design.deductible)}</b></div>
      <div class="plan-stat"><small>Individual OOP limit</small><b>${usd0(design.oop_max)}</b></div>
      ${st.count > 1 ? `<div class="plan-stat"><small>Family deductible${st.family.estimated ? " (est.)" : ""}</small><b>${usd0(st.family.deductible)}</b></div>
      <div class="plan-stat"><small>Family OOP limit${st.family.estimated ? " (est.)" : ""}</small><b>${usd0(st.family.oop)}</b></div>` : ""}
      <div class="plan-stat"><small>Primary care</small><b>${esc(ruleText(design.rules.pcp))}</b></div>
      <div class="plan-stat"><small>Specialist</small><b>${esc(ruleText(design.rules.specialist))}</b></div>
      <div class="plan-stat"><small>Generic Rx</small><b>${esc(ruleText(design.rules.rx1))}</b></div>
      <div class="plan-stat"><small>Emergency room</small><b>${esc(ruleText(design.rules.er))}</b></div>
      ${sv ? `<div class="plan-stat" title="${esc(sv.detail)}"><small>${sv.year} member survey</small><b>${sv.avg}/100</b></div>` : ""}
    </div>
    <div class="plan-guides-bar" role="group" aria-label="Plan guides">
      <button type="button" class="chip" data-guide="highlights" data-for-plan="${plan.id}">Plan highlights</button>
      <button type="button" class="chip" data-guide="areas" data-for-plan="${plan.id}">Care locations</button>
      <button type="button" class="chip" data-guide="pharmacy" data-for-plan="${plan.id}">Find pharmacies</button>
      ${carrier(plan.carrier)?.find ? `<a class="chip" href="${esc(carrier(plan.carrier).find)}" target="_blank" rel="noopener noreferrer">Provider directory ↗</a>` : ""}
      <button type="button" class="chip" data-guide="complaints" data-for-plan="${plan.id}">Complaints</button>
    </div>
    ${highlights.length ? `<h3>Unique benefits &amp; highlights</h3>${benefitList(highlights)}` : ""}
    ${areaPreview(plan, state.year)}
    ${cmsQualityPanel(marketplace, plan, state.year)}
    ${coverageExamples(marketplace, plan, state.year, mine().csr)}
    ${authorizationGuide(plan, state.year)}
    ${plan.source || plan.summary || design.source ? `<p class="small" style="margin-top:12px"><a href="${esc(plan.source || plan.summary || design.source)}" target="_blank" rel="noopener noreferrer">Official benefit summary ↗</a></p>` : ""}
  </div>`;
  ui.benefitKey = key;
  save();
}

function drawHavePlanSummary(person) {
  const box = $("have-plan-summary");
  if (!box) return;
  const selected = hasSelectedCoverage(person);
  const title = activePlanTitle(person) || planLabel(myPlan().plan);
  let sub = "";
  if (isMedicare(person)) {
    sub = person.scenario?.supplement==="G" || person.scenario?.supplement==="F" ? "Medigap Plan "+person.scenario.supplement : "Parts A and B · 2027";
  } else if (person.coverage === "market" && !ui.apple) {
    const { plan, design } = myPlan();
    const st = activeFamilyStanding(plan, design);
    const now = st.years[st.activeIdx];
    sub = st.count > 1
      ? `${state.year} · Family OOP ${usd0(st.totals.oop)}/${usd0(st.family.oop)} · Individual ${usd0(now.oop)}/${usd0(design.oop_max)}`
      : `${state.year} · Deductible ${usd0(now.deductible)}/${usd0(design.deductible)} · OOP ${usd0(now.oop)}/${usd0(design.oop_max)}`;
  } else if (person.coverage === "market" && ui.apple) {
    sub = "$0 copays & deductibles for covered services";
  } else if (person.coverage === "workplace") {
    sub = person.workplace ? "RateCommons WA negotiated prices" : "Search your workplace plan above";
  } else {
    sub = "Self-pay / hospital cash prices";
  }
  const canSwitchPlan = !careOnly && person.coverage === "market";
  const headHtml = canSwitchPlan
    ? `<div class="have-plan-picker">
        <select id="quick-plan" class="have-plan-select" aria-label="Switch plan for estimate">${$("plan").innerHTML}</select>
      </div>`
    : `<strong>${esc(title)}</strong>`;
  box.innerHTML = `${headHtml}
    <div class="have-plan-foot">
      <button type="button" class="link" data-track-care>Track care</button>
      <span class="small muted">${esc(sub)}</span>
      ${canSwitchPlan && !selected ? '<button type="button" class="link" data-confirm-plan>Use this plan</button>' : ""}
      <button type="button" class="link" data-open-plan>${selected ? "Plan overview &amp; spending →" : "Shop for plans →"}</button>
    </div>`;
  if (canSwitchPlan && $("quick-plan")) {
    $("quick-plan").value = $("plan").value;
  }
}

function cashTable(cashEntries,code) {
  const rows = cashEntries.map(e => {
    const price = e.min === e.max ? usd(e.min / 100) : `${usd(e.min / 100)}–${usd(e.max / 100)}`;
    return `<tr><th scope="row">${esc(e.name)}</th><td>${price}</td></tr>`;
  }).join("");
  return `<table class="lines"><caption>Published hospital facility cash prices (code ${esc(code)})</caption><tbody>${rows}</tbody></table>`;
}

function drawUninsuredHave(token, person) {
  const it = item(state.item);
  const code = ui.codeLookup?.code || it.codes?.[0] || "";
  if (ui.pickerPlan !== null) { ui.pickerPlan = null; drawOptions("have"); }
  save();
  if (token !== drawToken) return;

  // WA Charity Care income hint
  const inc = state.income !== "" && Number.isFinite(Number(state.income)) ? Number(state.income) : null;
  if (inc != null) {
    const fpl = Math.round((inc / E.povertyLine(Math.max(state.size || 1, state.people.length))) * 100);
    $("uninsured-charity").textContent = fpl <= 300
      ? `At ~${fpl}% FPL, Washington hospitals must provide free or deeply discounted Charity Care for eligible hospital bills.`
      : fpl <= 400
        ? `At ~${fpl}% FPL, larger Washington hospitals may offer partial Charity Care discounts on hospital bills.`
        : `At ~${fpl}% FPL, ask providers for a written self-pay discount or Good Faith Estimate before care.`;
  } else {
    $("uninsured-charity").textContent = "Enter household income above to check Washington hospital Charity Care guidelines.";
  }

  const cashEntries = code ? collectLocalCash(hospitalRates, cashPrices, countySlug, code, ui.codeLookup?.r2Cash || null) : [];
  const named = !ui.codeLookup && it.cashExample;
  if (named) {
    $("eob").innerHTML = `<article class="eob">
      <header><div><h2>${esc(it.name)}</h2><p>No insurance · Self-pay</p></div><span class="stamp">Self-pay</span></header>
      <p class="owe"><span>${named.doseOnly?"Dose cost only (administration extra)":named.component?"Hospital charges only":named.estimated?(named.label||"Cost estimate"):"Cash price"}</span><strong>${usd(named.low)}${named.high>named.low?"–"+usd(named.high):""}</strong></p>
      <p>${named.source?`<a href="${esc(named.source)}" rel="noopener noreferrer" target="_blank">${esc(named.label)}</a>`:esc(named.label)} · ${esc(named.note)}</p>
      <p class="small">This example is for the named source. Confirm your own location and any additional charges.</p></article>`;
  } else if (cashEntries.length) {
    const low = cashEntries[0].min / 100;
    const high = Math.max(...cashEntries.map(e => e.max)) / 100;
    $("eob").innerHTML = `<article class="eob">
      <header><div><h2>${esc(it.name)}</h2><p>No insurance · Published hospital cash prices (code ${esc(code)})</p></div><span class="stamp">Self-pay</span></header>
      <p class="owe"><span>Lowest published hospital cash</span><strong>${usd(low)}</strong></p>
      <p class="small">Range across ${plural(cashEntries.length, "local hospital")}: <b>${usd0(low)}–${usd0(high)}</b>. Hospital cash prices are facility charges only and may exclude doctor, reading or anesthesia fees. Always ask for a written Good Faith Estimate.</p>
    </article>`;
  } else {
    const fb = !ui.codeLookup && uninsuredFallback(it);
    if (fb) {
      $("eob").innerHTML = `<article class="eob">
        <header><div><h2>${esc(it.name)}</h2><p>No insurance · ${fb.modeled ? "Modeled statewide benchmark" : "Local insurer benchmark"}</p></div><span class="stamp">${fb.modeled ? "Modeled" : "Estimated"}</span></header>
        <p class="owe"><span>${esc(fb.label)}</span><strong>${usd(fb.low)}</strong></p>
        <p>${esc(fb.note)}</p>
        <p class="small">Sliding-scale community health centers in ${esc(localLabel)} base fees on household income.</p>
      </article>`;
    } else {
      $("eob").innerHTML = `<article class="eob">
        <header><div><h2>${esc(it.name)}</h2><p>No insurance · Self-pay</p></div><span class="stamp">Self-pay</span></header>
        <p>No published local cash price is on file for this exact service in ${esc(localLabel)}. Under federal law, uninsured patients have the right to a written <strong>Good Faith Estimate</strong> before scheduled care.</p>
        <p class="small">Sliding-scale community health centers in ${esc(localLabel)} base fees on household income.</p>
      </article>`;
    }
  }

  const rows = cashEntries.length ? cashTable(cashEntries,code) : "";
  $("where").innerHTML = `<div class="panel">
    <h2>Self-pay options in ${esc(localLabel)}</h2>
    ${rows || "<p class=\"small\">No local hospital cash rows matched this service. Try searching a specific CPT code or checking community clinics.</p>"}
    <p class="small" style="margin-top:12px">Need affordable primary care? Switch to <strong>Find care → Community clinics</strong> for sliding-scale clinics in ${esc(localLabel)}.</p>
  </div>`;
}

function workplaceCash(person,it) {
  if (ui.codeLookup) return;
  const header = $("eob").querySelector("article header");
  if (!header) return;
  const insured = {};
  const cash = chosenCash(person,it);
  if (cash) {
    const article = header.closest("article");
    const amount = document.createElement("p");
    amount.className = "owe";
    amount.innerHTML = '<span data-cost-label></span><strong data-cost></strong>';
    showCashPrice(amount,cash);
    article.replaceChildren(header,amount);
  }
  header.insertAdjacentHTML("afterend",cashControl(person,it,insured));
  const toggle = $("eob").querySelector("[data-use-cash]");
  if (toggle) toggle.onchange = async () => {
    if (!changeCash(person,it,toggle.checked)) { toggle.checked=!toggle.checked; return; }
    await drawHave();
    $("pay-cash")?.focus({preventScroll:true});
  };
}

async function drawWorkplaceHave(token, person) {
  const it = item(state.item);
  const code = ui.codeLookup?.code || it.codes?.[0] || "";
  if (ui.pickerPlan !== null) { ui.pickerPlan = null; drawOptions("have"); }
  const b = person.workplaceBenefits || {};
  if (document.activeElement !== $("wp-deductible")) $("wp-deductible").value = b.deductible ?? "";
  if (document.activeElement !== $("wp-coinsurance")) $("wp-coinsurance").value = b.coinsurance ?? "";
  if (document.activeElement !== $("wp-oop")) $("wp-oop").value = b.oopMax ?? "";
  if (document.activeElement !== $("wp-copay")) $("wp-copay").value = b.copay ?? "";
  save();

  const wp = person.workplace;
  const cashHtml = code ? cashComparison({ hospitalRates, extraCash: cashPrices, countySlug, code, owe: NaN }) : "";
  if (!wp || !code) {
    $("eob").innerHTML = renderWorkplaceEob({ plan: wp, item: ui.codeLookup ? null : it, code, rateState: null, benefits: b, progress: trackedProgress(person), E, usd, usd0, cashHtml });
    $("where").innerHTML = renderWorkplaceWhere({ plan: wp, code });
    return;
  }

  const key = JSON.stringify([2027, wp.payer, wp.networkQuery, code]);
  if (careOnly || !navigator.onLine) {
    const saved = previousRate(key);
    const rate = saved?.rate;
    const rateState = {loading: false, rate, error: rate ? "" : "Look up this price in the online calculator before using it here."};
    const comparison = rate ? cashComparison({ hospitalRates, extraCash: cashPrices, countySlug, code, owe: rate.median }) : cashHtml;
    $("eob").innerHTML = (rate ? `<p class="small">Offline workplace price saved ${new Date(saved.date).toLocaleDateString()}</p>` : "") +
      renderWorkplaceEob({plan:wp, item:ui.codeLookup ? null : it, code, rateState, benefits:b, progress:trackedProgress(person), E, usd, usd0, cashHtml:comparison});
    $("eob").querySelector("[data-rc-retry]")?.remove();
    $("where").innerHTML = renderWorkplaceWhere({ plan: wp, code });
    return;
  }
  if (!ui.rcRate || ui.rcRate.key !== key) {
    const svcName = ui.codeLookup ? (getProcedureInfo(code)?.name || `Code ${code}`) : it.name;
    $("eob").innerHTML = `<article class="eob">
      <header><div><h2>${esc(svcName)}</h2><p>${esc(wp.payerName)} · ${esc(wp.label || wp.product || "Workplace plan")}</p></div><span class="stamp">Workplace</span></header>
      <p class="small">To protect your privacy, BenefitPredict does <strong>not</strong> send billing codes to third parties automatically.</p>
      <p class="small muted">Clicking below sends billing code <code>${esc(code)}</code> and your employer plan name (<strong>${esc(wp.payerName)}</strong>, WA) to <a href="https://www.ratecommons.org" target="_blank" rel="noopener noreferrer">RateCommons ↗</a> to look up negotiated rates.</p>
      <p style="margin:12px 0 0"><button type="button" class="btn" id="rc-fetch-rate">Look up rate on RateCommons</button></p>
      ${cashHtml}
    </article>`;
    $("where").innerHTML = renderWorkplaceWhere({ plan: wp, code });
    $("rc-fetch-rate")?.addEventListener("click", async () => {
      ui.rcRate = { key, loading: true, rate: null, error: "" };
      $("eob").innerHTML = renderWorkplaceEob({ plan: wp, item: ui.codeLookup ? null : it, code, rateState: ui.rcRate, benefits: b, progress: trackedProgress(person), E, usd, usd0, cashHtml });
      const res = await fetchWorkplaceRate(code, { payer: wp.payer, network: wp.networkQuery, state: "WA" });
      if (token !== drawToken) return;
      ui.rcRate = { key, loading: false, rate: res.rate, error: res.error };
      if(res.rate) {
        requestedRates.set(key, {date: Date.now(), rate: res.rate});
        drawHouseholdTotal();
      }
      if (res.rate && remembering()) {
        if (hasDownload() && saveRates() === false) {
          $("household-offline").textContent = "Offline !";
          $("household-offline").title = "Workplace price could not be saved. Check browser storage.";
        }
      }
      const rateCashHtml = ui.rcRate.rate ? cashComparison({ hospitalRates, extraCash: cashPrices, countySlug, code, owe: ui.rcRate.rate.median }) : cashHtml;
      $("eob").innerHTML = renderWorkplaceEob({ plan: wp, item: ui.codeLookup ? null : it, code, rateState: ui.rcRate, benefits: b, progress: trackedProgress(person), E, usd, usd0, cashHtml: rateCashHtml });
      $("where").innerHTML = renderWorkplaceWhere({ plan: wp, code });
      workplaceCash(person,it);
    });
    return;
  }
  const rateCashHtml = ui.rcRate.rate ? cashComparison({ hospitalRates, extraCash: cashPrices, countySlug, code, owe: ui.rcRate.rate.median }) : cashHtml;
  $("eob").innerHTML = renderWorkplaceEob({ plan: wp, item: ui.codeLookup ? null : it, code, rateState: ui.rcRate, benefits: b, progress: trackedProgress(person), E, usd, usd0, cashHtml: rateCashHtml });
  $("where").innerHTML = renderWorkplaceWhere({ plan: wp, code });
}

/** Estimate care costs for someone who chose an Apple Health plan: no commercial prices or cost sharing apply. */
function drawAppleHave(token) {
  const it = item(state.item);
  $("my-benefits").innerHTML = applePanel(appleHealth, county, ui.apple);
  ui.benefitKey = "apple:" + ui.apple;
  if (ui.pickerPlan !== null) { ui.pickerPlan = null; drawOptions("have"); }
  save();
  if (it.group === "rx" && pdlState === "idle") {
    loadPdl(() => { if (ui.apple && state.mode === "have") drawHave(); });
  }
  if (token !== drawToken) return;
  const fullPrice = it.group === "rx" && Number.isFinite(it.price) ? Math.min(it.price, it.cash ?? it.price) : null;
  $("eob").innerHTML = appleEstimate(appleHealth, county, ui.apple, it, { pdl, pdlState, fullPrice });
  $("where").innerHTML = appleWhere(appleHealth, county, ui.apple);
  return offerCash(it,null,token);
}

async function drawHave() {
  if (isMedicare(currentPerson())) return state.mode === "have" ? drawMode() : save();
  const token = ++drawToken;
  const person = currentPerson();
  drawHavePlanSummary(person);
  if (singleColumn.matches && !$("eob").hasChildNodes()) {
    $("eob").textContent = "Loading estimate…";
  }
  const isMarket = person.coverage === "market";
  $("have").classList.toggle("on-apple", isMarket && Boolean(ui.apple));
  if (person.coverage === "none") return drawUninsuredHave(token, person);
  if (person.coverage === "workplace") {
    await drawWorkplaceHave(token,person);
    if (token === drawToken && person === currentPerson()) workplaceCash(person,item(state.item));
    return;
  }
  if (ui.apple) return drawAppleHave(token);
  const { plan, design: baseDesign } = myPlan();
  const st = activeFamilyStanding(plan, baseDesign);
  const design = st.effectiveDesign;
  const it = item(state.item);
  if (ui.pickerPlan !== plan.drugs) {
    ui.pickerPlan = plan.drugs;
    drawOptions("have");
  }
  if ($("zip-hint")) $("zip-hint").textContent = state.zip && !zips[state.zip] ? `Use a ZIP in ${localLabel} to filter by distance.` : "";
  save();

  if (ui.codeLookup) {
    const wantKey = `${county}:${plan.id}:${state.year}:${ui.codeLookup.code}`;
    if (ui.codeLookup.key !== wantKey && !ui.codeLookup.loading) {
      startCodeLookup(ui.codeLookup.code, null);
      return;
    }
    $("eob").innerHTML = renderCodeEob({
      code: ui.codeLookup.code, state: ui.codeLookup, localLabel, planName: planLabel(plan), year: state.year,
      design, progress: mine(), rowNames: ROW_NAMES, E, explain, claimTable, usd, usd0,
      cashHtml: (owe) => cashComparison({ hospitalRates, extraCash: cashPrices, countySlug, code: ui.codeLookup.code, owe, r2Cash: ui.codeLookup.r2Cash }),
    });
    const active = document.activeElement?.id;
    const caret = document.activeElement?.selectionStart;
    $("where").innerHTML = renderCodeClinics({ code: ui.codeLookup.code, state: ui.codeLookup, localLabel, usd });
    const selected = ui.codeLookup.result?.rows?.find(row=>row.pid===ui.codeLookup.pid);
    if (selected) {
      const target = $("where").querySelector('[data-code-pid][aria-pressed="true"]')?.parentElement || $("eob").querySelector(".eob");
      offerSave(target,codeWatch(plan,state.year,ui.codeLookup.code,selected));
    }
    if (active === "code-clinic-q") { $("code-clinic-q").focus(); $("code-clinic-q").setSelectionRange(caret, caret); }
    return;
  }

  let table = null;
  let failed = false;
  if (it.clinics) {
    try { table = await clinicPrices(it.id); } catch { failed = true; }
    if (token !== drawToken) return; // something newer is already drawing
  }
  const prices = (table || []).map((r) => ({ i: r[0], ...rateFor(r, net(plan)) })).filter((r) => r.price);
  const chosen = prices.find((r) => clinics[r.i].n === state.clinic && (!r.blueCard || state.blueCard));
  if (!chosen && !failed && state.clinic) { state.clinic = null; save(); }
  const visits = await visitRates(it, plan);
  if (token !== drawToken) return;
  drawEob(it, plan, design, chosen, visits);
  if (it.group === "rx") drawPharmacy(it, plan, design);
  else {
    drawClinics(it, plan, design, prices, failed, visits);
    if (chosen) offerSave($("where").querySelector('[aria-pressed="true"] + .clinic-feedback') || $("eob").querySelector(".eob"),
      clinicWatch(plan,state.year,it,state.clinic,chosen));
  }
  return offerCash(it,plan,token);
}

/** Show unified Deductible -> OOP Max spending journey for individual and shared family. */
function drawStanding(design) {
  const { plan } = myPlan();
  const st = activeFamilyStanding(plan, design);
  const now = st.years[st.activeIdx];
  const active = st.members[st.activeIdx];
  const activeName = st.count > 1 ? `${personLabel(active, state.people.findIndex(p => p.id === active.id))}’s spending` : `Your ${state.year} spending journey`;
  const remInd = groupBasket([active], [], true, state.year);
  const projInd = remInd.length
    ? E.simulate(plan, st.effectiveDesign, remInd, { fees: care.facility, level: state.level, video: state.byVideo, start: mine(), ages: [active.age] }).owe
    : 0;
  const indJourney = spendingJourney({
    label: activeName,
    deductible: design.deductible,
    oopMax: design.oop_max,
    paid: now.oop,
    deductibleMet: now.deductible,
    projectedRemaining: projInd,
    usd0,
  });
  const familyJourney = st.count > 1 ? spendingJourney({
    label: "Shared family spending journey",
    deductible: st.family.deductible,
    oopMax: st.family.oop,
    paid: st.totals.oop,
    deductibleMet: st.totals.deductible,
    projectedRemaining: projInd,
    estimated: st.family.estimated,
    usd0,
  }) : "";
  const familyLine = st.count > 1
    ? `<p class="small muted" style="margin:0">Combined: ${st.members.map((m, i) => `${esc(personLabel(m, state.people.findIndex(p => p.id === m.id)))} ${usd0(st.years[i].oop)}`).join(" + ")} = <b>${usd0(st.totals.oop)}</b> of ${usd0(st.family.oop)} family limit.</p>`
    : "";
  const doneBanner = st.count > 1 && st.totals.oop >= st.family.oop
    ? `<p class="done">Based on combined family spending, your household may have reached the shared family out-of-pocket limit. Covered in-network care could be $0 for everyone on this plan for the rest of ${state.year}.</p>`
    : (st.count === 1 && now.oop >= design.oop_max
      ? `<p class="done">Based on the amount entered, you may have reached your limit. You could owe $0 for covered in-network care for the rest of ${state.year}.</p>`
      : "");
  $("standing").innerHTML = `${indJourney}${familyJourney}${familyLine}${doneBanner}`;
}

/** Each clinic's own office-visit price for the visit this procedure happens during: clinic index -> price. */
async function visitRates(it, plan) {
  const visit = it.visit && items.get(it.visit);
  if (!visit?.clinics) return new Map();
  try {
    return new Map((await clinicPrices(visit.id)).map((r) => [r[0], rateFor(r, net(plan))]).filter(([, r]) => r.price && !r.blueCard).map(([i, r]) => [i, r.price]));
  } catch { return new Map(); }
}

const SETTING = { pcp: "a primary care office", urgent: "urgent care", specialist: "a specialist's office" };

/**
 * The bills one place could send for this care. The first is the most likely; the others are the
 * common alternatives, each with your share. Questions close the gap before you go. Only amounts
 * we can price are listed; the rest become questions.
 */
function billScenarios(it, price, plan, design, { clinic = null, visit = 0 } = {}) {
  const hospital = Boolean(clinic?.h);
  const fee = hospital && it.hospital ? it.hospital.typical : 0;
  const owe = (x, opts = {}) => predict(x, price, plan, design, mine(), opts.fee ?? fee, opts).owe;
  const base = predict(it, price, plan, design, mine(), fee, { visit });
  const list = [];
  const ask = [];
  const code = (it.codes || []).map((c) => c.split("×")[0]).join(", ");
  const insurer = carrier(plan.carrier).name;
  const inVisit = base.claims.length > 1 && it.visitRow && base.claims[0].row === it.visitRow;
  const at = clinic ? "this clinic" : "a typical clinic";
  if (inVisit) {
    const visitName = ROW_NAMES[it.visitRow] || it.visitName.toLowerCase();
    list.push({ label: `${visitName[0].toUpperCase()}${visitName.slice(1)} plus the procedure`, owe: base.owe, likely: true,
      detail: `Most offices bill the visit and the procedure separately.${visit ? " Uses this clinic's own visit price." : ""}${fee ? " Includes the hospital's typical facility fee." : ""}` });
    list.push({ label: "Procedure only", owe: owe({ ...it, visitRow: null }), detail: `If the office bills code ${code} and no visit${fee ? ", plus the facility fee" : ""}.` });
    if (it.altVisit) list.push({ label: clinic ? `If the visit is billed as ${it.altVisit.row === "urgent" ? "urgent care" : "a primary care visit"}` : `At ${SETTING[it.altVisit.row] || it.altVisit.name.toLowerCase()} instead`,
      detail: "The visit share changes with the kind of office.",
      owe: owe({ ...it, visitRow: it.altVisit.row, visitPrice: it.altVisit.price, visitName: it.altVisit.name }) });
    ask.push(`“I’m coming in only for this. Will you bill an office visit as well as the procedure (code ${code}), or the procedure only?”`);
    if (it.altVisit || it.visitRow === "urgent") ask.push("“Do you bill visits as urgent care or as a primary care office visit?” The two can have different copays.");
  } else {
    list.push({ label: hospital && fee ? "With a hospital facility fee" : it.hospital ? "At a freestanding clinic" : "As listed", owe: base.owe, likely: true,
      detail: hospital && fee ? "This is a hospital system, so we include its typical facility fee." : `The usual bill ${clinic ? "here" : "at a freestanding clinic"}.` });
  }
  if (it.hospital) {
    if (hospital) list.push({ label: "Without a facility fee", owe: owe(it, { fee: 0, visit }), detail: "If this site bills like a freestanding clinic." });
    else if (!clinic) {
      // At a named clinic that isn't a hospital system, the hospital case is a question, not part of its range.
      const [low, high] = [owe(it, { fee: it.hospital.low, visit }), owe(it, { fee: it.hospital.high, visit })];
      list.push({ label: "At a hospital outpatient department", owe: high, low, detail: "The hospital also bills a facility fee." });
    }
  }
  if (it.facility && it.facility !== "er") {
    const f = care.facility[it.facility];
    list.push({ label: `${f.label}: lower end`, owe: owe(it, { facility: f.low, visit }), detail: `Facility fees here run ${usd0(f.low)}–${usd0(f.high)}.` });
    list.push({ label: `${f.label}: higher end`, owe: owe(it, { facility: f.high, visit }), detail: "Usually a hospital rather than a surgery center." });
    ask.push("“Is this done at a surgery center or a hospital, and who else will bill me: anesthesia, pathology, the facility?”");
  }
  if (it.hospital || hospital) ask.push(`“Is ${clinic ? "this location" : "the place I’m booking"} part of a hospital? Will there be a separate facility fee?”`);
  if (it.group === "imaging" || it.benefit === "xray" || it.benefit === "imaging") {
    ask.push("“Does the radiologist who reads the scan bill separately, and are they in my network?”");
    if (!hospital) ask.push("Your doctor’s order isn’t tied to one place. You can take it to any in-network imaging center.");
  }
  if (it.benefit === "lab") ask.push("“Is there a separate fee to draw blood? Is this a hospital lab?”");
  if (it.visitRow === "pcp" || it.benefit === "pcp") ask.push(`“Is this clinic my primary care provider on file with ${insurer}?” Some plans charge more at other offices.`);
  if (["pcp", "specialist", "mental", "urgent"].includes(it.benefit) && !inVisit) ask.push("Tests or procedures done during a visit are billed on top. Ask what’s likely for your reason for visiting.");
  if (it.id === "biopsy") ask.push("The lab that reads the sample bills separately. Ask which lab they use and whether it’s in your network.");
  const amounts = list.flatMap((x) => [x.owe, x.low ?? x.owe]);
  return { likely: base.owe, low: Math.min(...amounts), high: Math.max(...amounts), list, ask, at };
}

function drawScenarios(sc) {
  if (sc.list.length < 2 && !sc.ask.length) return "";
  const range = sc.high - sc.low >= 1;
  return `<section class="scenarios">
    <h3>Most likely ${usd(sc.likely)}${range ? ` <span>· could be ${usd0(sc.low)} to ${usd0(sc.high)}</span>` : ""}</h3>
    ${sc.list.length > 1 ? `<p class="small muted">What you could owe at ${sc.at} depends on how the bill is coded:</p>
    <table class="scen"><tbody>${sc.list.map((x) => `<tr class="${x.likely ? "likely" : ""}"><th scope="row">${esc(x.label)}${x.likely ? ' <span class="tag">Most likely</span>' : ""}<br /><small>${esc(x.detail)}</small></th><td>${x.low != null && Math.abs(x.low - x.owe) >= 1 ? `${usd0(x.low)}–${usd0(x.owe)}` : usd(x.owe)}</td></tr>`).join("")}</tbody></table>` : ""}
    ${sc.ask.length ? `<h4>Ask before you go</h4><ul>${sc.ask.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>` : ""}
  </section>`;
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
  const cost = E.sum(E.visit(design, E.newYear(design, mine()), video, price), "owe");
  return cost < owe - 0.5 ? cost : null;
}

function drawEob(it, plan, design, chosen, visits = new Map()) {
  const price = chosen ? chosen.price : E.priceFor(it, net(plan));
  const atHospital = Boolean(chosen && clinics[chosen.i].h);
  const visit = chosen ? visits.get(chosen.i) || 0 : 0;
  const { claims, year, free } = predict(it, price, plan, design, mine(), atHospital && it.hospital ? it.hospital.typical : 0, { visit });
  const scenarios = it.group === "rx" || it.group === "dme" || free ? null : billScenarios(it, price, plan, design, { clinic: chosen && clinics[chosen.i], visit });
  const owe = E.sum(claims, "owe");
  const estimate = typeof it.price === "object" ? it.price[net(plan)] : null;
  const combined = it.id === "combined_scopes";
  const inVisit = claims.length > 1 && it.visitRow && claims[0].row === it.visitRow;
  const titles = combined ? ["Doctor’s fees for both scopes", "One estimated facility fee"]
    : inVisit ? [it.visitName, `${it.name}, billed on top`, "Hospital facility fee (typical)"]
    : claims.length > 1 ? ["Doctor's bill", it.facility ? care.facility[it.facility].label : "Hospital facility fee (typical)"] : [""];
  const place = chosen ? state.clinic : it.group === "rx" ? "Estimated pharmacy price" : estimate?.statewide ? "Washington estimate" : `Typical ${localLabel} price`;
  const codes = (it.codes || []).join(", ");

  const notes = [];
  if (!isKing && plan.carrier === "lifewise") notes.push("LifeWise publishes shared rates. Verify the exact network and office with your plan.");
  if (plan.csr === "unknown") notes.push("This estimate uses the base Silver schedule. We couldn’t verify reduced cost-sharing variants. Check your benefit summary before relying on this price.");
  if (design.partial_csr) notes.push("We use the reduced Silver deductible and spending limit from CMS, with base-plan copays and coinsurance. Your share may be lower. Verify your exact variant.");
  if (design.stale) notes.push(design.stale);
  if (plan.carrier === "kaiser_nw" && design.tip && it.benefit === "surgery" && !it.facility && !atHospital) {
    notes.push("This estimate covers the doctor’s fee only. Your plan groups outpatient surgery with a facility charge. Ask the office how it expects to bill this procedure.");
  }
  if (claims.some((c) => design.assumed?.includes(c.row))) notes.push(`This plan's benefit summary doesn't spell out its ${ROW_NAMES[it.benefit]} share, so we used the closest match. Confirm it with ${carrier(plan.carrier).name}.`);
  if (!chosen && estimate?.statewide) notes.push(`No local prices matched this service. This uses a statewide benchmark across insurers. Ask the clinic for a quote.`);
  else if (!chosen && estimate && !estimate.est && estimate.n < 3) notes.push(`Only ${plural(estimate.n,"local rate")} available. Confirm your price before booking.`);
  else if (!chosen && !estimate && it.group !== "rx") notes.push(`We don’t have local negotiated clinic rates on file for ${carrier(plan.carrier).name} yet. This price uses typical local rates from other insurers.`);
  else if (!chosen && estimate?.est) notes.push(`We found too few local rates for ${carrier(plan.carrier).name}. This price uses other insurers’ local rates.`);
  if (chosen?.blueCard) notes.push(covers(clinics[chosen.i].in, plan.carrier) === "direct"
    ? "This group is in Regence's network, but Regence has only a BlueCard price for this care. Ask for the price, and whether the person you'd see is in Individual Connect."
    : blueCardNote(it));
  if (chosen?.est) notes.push(`This clinic appears in ${carrier(plan.carrier).name}’s rate file without a price for this service. Confirm its network status. This estimate is ${chosen.est.from === "BlueCard" ? "its BlueCard price, the best match we have" : "the middle of what other insurers pay the same clinic"}. Published prices there run from ${usd0(chosen.est.low)} to ${usd0(chosen.est.high)}, so ask before you go.`);
  const video = videoCost(it, plan, design, price, owe);
  if (atHospital && it.benefit === "lab") notes.unshift("This is a hospital system. Hospital labs often charge several times more than Labcorp or Quest, and some plans add a facility fee.");
  if (atHospital && ["surgery", "xray", "imaging"].includes(it.benefit) && !it.hospital && !it.facility) notes.unshift("This is a hospital system. Hospital outpatient departments often add a separate facility fee not included in this estimate. Ask before you go.");
  if (it.facility === "er") notes.push(`The price combines the doctor with a typical hospital fee (${usd0(care.facility.er.low)}–${usd0(care.facility.er.high)}). Tests and scans add more.`);
  if (["birth", "csection"].includes(it.facility)) notes.push("Newborn care is billed separately.");

  const used = Math.min(year.deductible, design.deductible);
  $("eob").innerHTML = `<article class="eob">
    <header><div><h2>${esc(it.name)}</h2><p>${esc(place)}<br />${esc(planLabel(plan))}, ${state.year}</p></div><span class="stamp">Estimate, not a bill</span></header>
    ${approvalNotice(plan, [it])}
    ${it.id === "mammo_dx" ? breastNote(plan) : ""}
    ${it.group !== "rx" && it.preventive ? '<div class="prevention-tip">This estimate assumes eligibility for in-network preventive coverage.</div>' : ""}
    ${combined ? `<div class="prevention-tip">${esc(it.note)} Separate billing for a preventive colonoscopy can change this estimate.</div>` : ""}
    ${["colonoscopy_dx","endoscopy","colonoscopy"].includes(it.id) ? '<p><button class="link" data-item="combined_scopes">Estimate a same-day diagnostic colonoscopy and upper endoscopy →</button></p>' : ""}
    ${claims.map((c, i) => claimTable(c, design, titles[i], combined || Boolean(chosen?.est || (!chosen && estimate?.est)))).join("")}
    ${video === null ? `<p class="owe"><span>You could owe</span><strong>${usd(owe)}</strong></p>` : `<div class="either">
      <p class="owe"><span>You could owe in person</span><strong>${usd(owe)}</strong></p>
      <p class="owe video"><span>You could owe by video</span><strong>${usd(video)}</strong></p>
    </div>
    <p>${videoTerms(plan)} Everything else on this page is for an in-person visit.</p>`}
    ${billSplitBar({ allowed: E.sum(claims, "allowed"), owe, planPays: E.sum(claims, "planPays"), usd })}
    ${it.group !== "rx" && it.codes?.length === 1 ? cashComparison({ hospitalRates, extraCash: cashPrices, countySlug, code: it.codes[0], owe, multiPart: claims.length > 1 || Boolean(inVisit || it.facility) }) : ""}
    ${scenarios ? drawScenarios(scenarios) : ""}
    ${combined ? `<p class="small" id="scope-alternative">If the facility also billed the typical upper endoscopy fee of ${usd(care.facility.endoscopy.typical)}, your estimated total could be <strong>${usd(owe + E.claim(design, {...year}, "facility", care.facility.endoscopy.typical).owe)}</strong>. Ask whether your plan discounts the second scope or charges a separate copay.</p>` : ""}
    ${free ? `<p>${regenceVideoBenefit(plan) ? videoTerms(plan) : `${esc(carrier(plan.carrier).name)} could cover this visit at $0 through its own virtual care service.`}</p>` : [...new Set(claims.map((c) => explain(c, design, it.group === "rx")))].map((t) => `<p>${esc(t)}</p>`).join("")}
    ${it.tierSet ? '<p class="note">This bill uses your tier override for this plan and year. The published drug list is shown below.</p>' : ""}
    ${it.group === "rx" && !it.any_generic ? drugStatus(it, plan, design) : ""}
    ${design.deductible ? `<p class="small muted" style="margin:14px 0 0">Deductible after this: ${usd0(used)} of ${usd0(design.deductible)}</p><div class="meter"><i style="width:${(used / design.deductible) * 100}%"></i></div>` : ""}
    ${design.rx_deductible ? `<p class="small muted">Drug deductible after this: ${usd0(year.rxDeductible)} of ${usd0(design.rx_deductible)}</p>` : ""}
    <p class="small muted" style="margin:0">Out-of-pocket limit after this: ${usd0(year.oop)} of ${usd0(design.oop_max)}</p><div class="meter"><i style="width:${(year.oop / design.oop_max) * 100}%"></i></div>
    ${nextYear(it, owe, video !== null)}
    ${[!combined && it.note, design.tip && ["lab", "xray", "imaging", "rx1"].includes(it.benefit) ? design.tip : ""].filter(Boolean).map((n) => `<p class="small">${esc(n)}</p>`).join("")}
    ${design.partial_csr ? `<p class="small"><a href="${esc(design.limits_source)}">CMS Washington benefit limits (ZIP)</a></p>` : ""}
    ${notes.map((n) => `<p class="note">${esc(n)}</p>`).join("")}
    <details><summary>What can change the estimate?</summary>
      <p>${it.group === "rx" ? "Drug strength, quantity, formulary tier and approval requirements can change the amount." :
      `This estimate uses billing code(s) ${esc(codes)}. Other codes, separate facility fees, network participation and authorization rules can change the amount.`}</p>
    </details>
    ${it.group !== "rx" && it.group !== "dme" ? `<div class="care-actions">
      <button type="button" class="link" data-community="${linkedHospital(chosen && clinics[chosen.i]) || "guide"}">Hospital quality and fees</button>
      <button type="button" class="link" data-community="aid">Help paying a hospital bill</button>
      <button type="button" class="link" data-community="centers">Find a community clinic</button>
    </div>` : ""}
    ${hospitalPrices(hospitalRates, it)}
    ${authorizationGuide(plan, state.year, it)}
    ${reviewBill(it, owe)}
    <button type="button" class="appeal-link" data-appeal aria-haspopup="dialog">Billing and claim denials <span>Appeal documents →</span></button>
    <p class="small" style="margin:12px 0 0"><a href="${esc(plan.source || plan.summary || design.source)}">Official benefit summary</a>${plan.source || plan.summary || design.source.includes(plan.id) || plan.design === plan.id ? "" : " (standard design, the same at every insurer)"} · <a href="https://github.com/timothycrosley/benefitpredict/issues/new?template=wrong-estimate.yml">Report a site error (public)</a></p>
  </article>`;
}

/** The year-end question: is this cheaper now, or after the deductible starts over? */
function nextYear(it, owe, inPerson = false) {
  if (careOnly) return "";
  if (state.year !== 2026) return "";
  const reset = "Your deductible and out-of-pocket limit start over on January 1, 2027.";
  if (!state.mine[2027]) return `<p class="small">${reset} <button type="button" class="link" data-year="2027">Select a 2027 plan</button> to compare.</p>`;
  const { plan, design } = myPlan(2027);
  const next = items.get(it.id);
  const later = E.sum(predict(next, E.priceFor(next, net(plan)), plan, design, { paid: 0, met: null }).claims, "owe");
  const gap = later - owe;
  return `<div class="later"><p><b>January estimate:</b> about ${usd(later)}${inPerson ? " in person" : ""} on ${esc(planLabel(plan))}${gap > 1 ? `, ${usd(gap)} more than now` : gap < -1 ? `, ${usd(-gap)} less than now` : ", about the same"}.</p><p class="small muted">${reset} The January figure uses that plan's typical price.${E.coverage(plan, next)?.pa ? " Preapproval required for that plan." : ""}</p></div>`;
}

const blueCardNote = (it) => it.group === "dme"
  ? "Regence's price file reaches this supplier only through BlueCard. The local suppliers we checked were in network, but a mail-order one wasn't. Look yours up in Regence's directory before you order."
  : "Only a BlueCard price is on file. Participation in Individual Connect is unknown.";

/** Say plainly when a hospital system someone looks for isn't in their insurer's network. */
function offNetwork(carrierId, query) {
  const off = meta.off_network[carrierId];
  if (!off) return "";
  const { name } = carrier(carrierId);
  const q = query.trim().toLowerCase();
  const hit = q.length > 1 ? off.systems.find((sys, i) => sys.toLowerCase().startsWith(q) || new RegExp(off.match[i], "i").test(q) || q.split(/\W+/)[0] === sys.toLowerCase().split(" ")[0]) : null;
  const list = `<a href="${esc(off.source)}">${esc(name)}’s 2026 hospital list</a>`;
  const verify = `<a href="${esc(carrier(carrierId).find)}" target="_blank" rel="noopener noreferrer">Check your ${state.year} plan and exact location ↗</a>`;
  return hit ? `<p class="note"><b>${esc(hit)} is missing from ${list}.</b> We leave these rates out. ${verify}</p>`
    : `<p class="small muted">We omit systems missing from ${list}, including ${esc(off.systems.join(", "))}. ${verify}</p>`;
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
  const idx = carrierIndex[network];
  if (idx == null || idx >= baseCarrierCount) return { price: 0 };
  const at = (id) => {
    const i = carrierIndex[id];
    return i == null || i >= baseCarrierCount ? 0 : row[i + 1];
  };
  if (at(network)) return { price: at(network) };
  const card = row.at(-1);
  if (clinics[row[0]].u & (1 << idx)) {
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
  const idx = carrierIndex[carrierId];
  if (idx == null || idx >= baseCarrierCount) return null;
  if (bits & (1 << idx)) return "direct";
  if (carrierId === "kaiser" && bits & (1 << (baseCarrierCount + 1))) return "referral";
  return carrierId === "regence" && bits & (1 << baseCarrierCount) ? "bluecard" : null;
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

function clinicFeedback(selected) {
  return `<div class="clinic-feedback">
    <span>${selected ? "✓ Used in the estimate above" : `Back to the typical ${localLabel} price`}</span>
    <button type="button" class="link" data-view-estimate>View estimate ↑</button>
  </div>`;
}

function drawClinics(it, plan, design, priced, failed, visits = new Map()) {
  const root = $("where");
  const name = carrier(plan.carrier).name;
  const cards = priced.filter((r) => r.blueCard).length;
  if (!state.blueCard) priced = priced.filter((r) => !r.blueCard);
  const cardToggle = cards ? `<label class="check"><input id="bluecard" type="checkbox" ${state.blueCard ? "checked" : ""} /> Also show ${plural(cards, "BlueCard provider")}${it.group === "dme" ? ". Check whether this supplier is in network" : ", network status unknown"}</label>` : "";
  const find = `<a href="${esc(carrier(plan.carrier).find)}">${esc(name)}'s directory</a>`;
  if (failed) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>Clinic prices didn't load. Check your connection and <button type="button" class="link" data-retry>try again</button>.</p></div>`;
    return;
  }
  if (it.clinics == null) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>${it.benefit === "er" ? "The nearest one. Afterward, if a bill is higher than your in-network share, dispute it: Washington law bans surprise ER bills." : it.benefit === "virtual" ? `Start from the ${esc(name)} app or website to get its virtual care price.` : `Your cost is much the same at any in-network location. Find one in ${find}.`}</p></div>`;
    return;
  }
  if (!priced.length) {
    root.innerHTML = `<div class="panel"><h2>Where to go</h2><p>We couldn’t match ${esc(name)} prices in ${localLabel} for this service. Find an in-network clinic in ${find}, then ask for its price.</p>${cardToggle}</div>`;
    return;
  }

  const query = ui.clinicQuery.toLowerCase();
  const limit = Number(ui.miles) || Infinity;
  const rows = priced
    .map((r) => ({ ...r, clinic: clinics[r.i], site: nearest(clinics[r.i]), yours: isKept(clinics[r.i].n) }))
    .map((r) => ({ ...r, far: r.site?.miles ?? null }))
    .map((r) => {
      const fee = r.clinic.h && it.hospital ? it.hospital.typical : 0;
      const sc = billScenarios(it, r.price, plan, design, { clinic: r.clinic, visit: visits.get(r.i) || 0 });
      return { ...r, owe: sc.likely, low: sc.low, high: sc.high, fee: fee ? sc.likely - predict(it, r.price, plan, design, mine(), 0, { visit: visits.get(r.i) || 0 }).owe : 0 };
    })
    .sort((a, b) => a.owe - b.owe || a.price - b.price || (a.far ?? 999) - (b.far ?? 999));
  const near = rows.filter((r) => limit === Infinity || r.clinic.ships || (r.far !== null && r.far <= limit));
  const matches = near.filter((r) => !query || `${r.clinic.n} ${r.clinic.c || ""}`.toLowerCase().includes(query));
  const shown = [...matches.filter((r) => r.yours), ...matches.filter((r) => !r.yours)];
  const spread = near.length ? near.at(-1).owe - near[0].owe : 0;
  const headline = !near.length ? "No priced clinics that close. Try a wider distance."
    : near.at(-1).owe === 0 ? "You could owe nothing at any of these."
    : spread < 1 ? `You could owe about ${usd(near[0].owe)} at any of these.`
    : `You could owe ${usd0(near[0].owe)} to ${usd0(near.at(-1).owe)}${E.byVideo(plan, it, true).video ? " in person" : ""}, depending on where you go.`;

  const active = document.activeElement?.id;
  const caret = document.activeElement?.selectionStart;
  root.innerHTML = `<div class="panel">
    <h2>${it.group === "dme" ? "Who charges least for it" : "Compare clinic costs and quality"}</h2>
    <p>${headline}</p>
    <button class="link" data-open-map>See clinic prices on a map →</button>
    ${it.group !== "dme" ? `<p class="small"><a href="https://www.wahealthcarecompare.com/provider-quality-search" target="_blank" rel="noreferrer">Compare practice ratings ↗</a> · <button class="link" data-community="guide">See hospital ratings</button></p>` : ""}
    <div class="filters where-filters">
      <div><label for="clinic-q">Find a ${it.group === "dme" ? "supplier" : "clinic"}</label><input id="clinic-q" type="search" autocomplete="off" value="${esc(ui.clinicQuery)}" placeholder="Name or city" /></div>
      <div><label for="zip">ZIP code</label><input id="zip" inputmode="numeric" maxlength="5" value="${esc(state.zip)}" placeholder="98101" autocomplete="postal-code" aria-describedby="zip-hint" /></div>
      <div><label for="miles">Distance</label><select id="miles" ${zips[state.zip] ? "" : "disabled"}>
        ${[["", "Any"], ["5", "5 miles"], ["10", "10 miles"], ["25", "25 miles"]].map(([v, t]) => `<option value="${v}" ${ui.miles === v ? "selected" : ""}>${t}</option>`).join("")}
      </select></div>
    </div>
    <p class="hint" id="zip-hint">${state.zip && !zips[state.zip] ? `Use a ZIP in ${localLabel} to filter by distance.` : !zips[state.zip] ? `Enter a ZIP code in ${localLabel} to filter by distance.` : ""}</p>
    <p class="hint clinic-instructions">Select a ${it.group === "dme" ? "supplier" : "clinic"} to update the estimate above. Select it again to use the typical ${localLabel} price.</p>
    <ul class="rows">${shown.slice(0, 12 + ui.moreClinics).map((r) => {
      const c = r.clinic;
      const place = c.ships ? "Ships to you" : [r.site?.city || c.c, r.far !== null ? `${r.far < 1 ? "under 1" : Math.round(r.far)} mi` : ""].filter(Boolean).join(" · ");
      return `<li><button type="button" class="clinic" data-clinic="${r.i}" aria-pressed="${state.clinic === c.n}"><b>${esc(c.n)}${r.yours ? ` <span class="tag">Yours</span>` : ""}${r.blueCard ? ` <span class="tag">BlueCard</span>` : ""}${r.est ? ` <span class="tag">Estimated</span>` : ""}${plan.carrier === "kaiser" && !covers(c.in, "kaiser")?.startsWith("direct") ? ` <span class="tag">Referral</span>` : ""}${c.h ? ` <span class="tag warn">Hospital</span>` : ""}</b><span class="amt">${usd(r.owe)}</span><span class="clinic-meta"><small>${esc(place)}</small><small>${r.fee >= 1 ? `with ~${usd0(r.fee)} hospital fee` : Math.abs(r.owe - r.price) < 0.01 ? "full price" : `price ${usd(r.price)}`}${r.high - r.low >= 1 ? ` · could be ${usd0(r.low)}–${usd0(r.high)}` : ""}</small></span></button>
        ${state.clinic === c.n ? clinicFeedback(true) : ""}
        ${clinicEvidence(community,c)}</li>`;
    }).join("")}</ul>
    ${shown.length ? "" : near.length ? `<p>No match for “${esc(ui.clinicQuery)}”. Network data not available for this state with these search terms. Participation is unknown.</p>` : ""}
    ${offNetwork(plan.carrier, ui.clinicQuery)}${cardToggle}
    ${shown.length > 12 + ui.moreClinics ? `<button type="button" class="link" data-more>Show more (${(shown.length - 12 - ui.moreClinics).toLocaleString("en-US")} left)</button>` : ""}
    ${shown.some((r) => r.blueCard) ? `<p class="small muted" style="margin:10px 0 0"><span class="tag">BlueCard</span> ${blueCardNote(it)} See <a href="${esc(areaInfo(areas, plan, state.year)?.source || carrier(plan.carrier).find)}">Regence's network</a>.</p>` : ""}
    ${plan.carrier === "kaiser" ? `<p class="note">Kaiser mostly uses its own clinics and covers outside specialists only with a referral. Start with Kaiser; don't book a place tagged Referral on your own.</p>` : ""}
    <p class="small muted" style="margin:10px 0 0">A listed price isn't proof a clinic is taking patients or is in your exact network. Confirm in ${find}.</p>
  </div>`;
  if (active === "clinic-q" && $("clinic-q")) { $("clinic-q").focus(); $("clinic-q").setSelectionRange(caret, caret); }
  else if (active === "zip" && $("zip")) { $("zip").focus(); $("zip").setSelectionRange(caret, caret); }
}

function listLink(plan, text) {
  const url = care.lists[plan.drugs];
  if (url) return `<a href="${esc(url)}">${esc(text)}</a>`;
  const year = Number(plan.drugs?.split("@")[1]);
  if (plan.carrier === "kaiser_nw" && [2026,2027].includes(year)) {
    const date = year === 2026 ? "Dec 17, 2026" : "Jan 21, 2027";
    return `<a href="https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/formularies/nw/washington-marketplace-formulary-nw-en-${year}-commercial.pdf">Kaiser Northwest list effective ${date}</a>. Check that it applies on your fill date.`;
  }
  if (plan.carrier === "regence_or") return `<a href="${pharmacyRoutes.regence_or[0]}">Select your Clark County plan with Regence</a> to check coverage.`;
  return "Drug list unverified. Check with your insurer.";
}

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
    ${state.mode === "choose" && state.denied ? "This scenario assumes denial." : "This estimate assumes approval."} Without approval, you may pay full price.
    ${listLink(plan, "Check the drug list")}</div>`;
}

function drugStatus(it, plan, design) {
  const found = E.coverage(plan, it);
  if (!found) return `<p class="note">Coverage and preapproval are unverified. This estimate assumes the usual tier. ${listLink(plan, "Check the drug list")}</p>`;
  const { name } = carrier(plan.carrier);
  const full = usd(Math.min(it.price, it.cash ?? it.price));
  const line = (cls, title, text) => `<li class="${cls}"><b>${title}</b> ${text}</li>`;
  const out = [];
  if (found.out) out.push(line("no unlisted", "Not on this plan's drug list.", `You could pay full price, about ${full}, unless ${esc(name)} approves an exception. Your prescriber can ask for one.`));
  else if (found.medical) out.push(line("maybe", "Check medical benefits.", "The list points to medical coverage. The pharmacy estimate here may miss clinic charges and different cost sharing."));
  else if (found.other) out.push(line("maybe", "Listed only in other strengths or forms.", "This estimate uses the usual tier."));
  else if (found.unsure) out.push(line("maybe", "We couldn't confirm this one.", "The drug list mentions it, but not clearly. Check before you fill it. This estimate uses the usual tier."));
  else {
    out.push(line("yes", found.tier ? `On the drug list, tier ${found.tier}` : "On the drug list, at no cost", found.tier ? `(${ROW_NAMES[`rx${found.tier}`]}).` : "as preventive care."));

    if (found.st) out.push(line("maybe", "Step therapy.", "You have to try another medicine first, unless the plan makes an exception."));
    if (found.ql) out.push(line("", "Quantity limit.", found.limit ? `The plan covers up to ${esc(found.limit.toLowerCase())}.` : "The plan caps how much it covers at a time."));
  }
  if (found.conditional) out.push(line("maybe", esc(found.conditional) + ".", "This bill uses the ordinary tier. Confirm eligibility with your plan and prescriber."));
  if (found.ageLimit) out.push(line("maybe", "Age restrictions.", "Confirm that the person taking it meets the plan’s age requirements."));
  if (E.asListed(plan, it).found?.risk) out.push(line("maybe", "If coverage falls through", `Estimated cost outside the plan is ${full} per fill.`));
  let compare = "";
  if (it.twin) {
    const verified = care.identity?.drugs?.[it.id]?.equivalent === it.twin;
    const pair = [it, item(it.twin)].sort((a, b) => (a.kind === "brand") - (b.kind === "brand"));
    compare = `<table class="lines"><caption>${verified ? "Generic or brand" : "Related products · check with your pharmacist"}</caption><tbody>${pair.map((d) => {
      const c = E.coverage(plan, d);
      const tags = !c || c.unsure || c.other ? ["Check drug list"] : c.out ? ["Not on drug list"] : [c.medical && "Check medical benefits", c.pa && "Preapproval required", c.st && "Step therapy", c.conditional, c.ageLimit && "Age restrictions"].filter(Boolean);
      return `<tr><th scope="row">${d.id === it.id ? esc(d.name) : `<button type="button" class="link" data-item="${d.id}">${esc(d.name)}</button>`}${tags.map(drugTag).join("")}</th><td>${usd(predict(d, d.price, plan, design).owe)}</td></tr>`;
    }).join("")}</tbody></table>
      <p class="small">${verified ? "The sampled packages share an FDA Orange Book equivalence code. Confirm the exact product before switching." : "We couldn’t verify equivalence for these products. Automatic substitution is off for this pair."}</p>`;
  }
  return `<ul class="ticks drug">${out.join("")}</ul>${compare}<p class="small muted">From ${listLink(plan, `${name}'s drug list`)} (${esc(care.listDates?.[plan.drugs] || plan.drugs.split('@')[1])}). Lists can change during the year. Confirm alternatives with your prescriber before switching.</p>`;
}

function drawPharmacy(it, plan, design) {
  const listed = E.asListed(plan, it);
  const identity = care.identity?.drugs?.[it.id];
  const units = { EA: "units", ML: "mL", GM: "g" };
  const { owe } = predict(it, it.price, plan, design);
  const baseline = listed.uncovered ? it.price : owe;
  const saves = it.cash ? baseline - it.cash : 0;
  const cashNote = listed.uncovered
    ? "No plan payment assumed. We use the lower available estimate in your bill."
    : "Your insurance cost may change after meeting the deductible or out-of-pocket limit. Cash purchases outside insurance are excluded from both in this estimate.";
  $("where").innerHTML = `<div class="panel">
    <h2>Ways to fill it</h2>
    ${it.on ? `<button type="button" class="link" data-drug-rules="${it.id}">Compare drug rules across plans</button><br>` : ""}
    <button type="button" class="link" data-guide="pharmacy">Find pharmacies for ${esc(planLabel(plan))}</button>
    <ul class="rows">
      <li><div class="clinic"><b>${listed.uncovered ? "Estimated pharmacy cost" : E.coverage(plan, it)?.pa ? "With plan approval" : listed.found?.risk ? "If covered in network" : "At an in-network pharmacy"}</b><span class="amt">${usd(baseline)}</span><small>${esc(listed.uncovered ? "not on the drug list" : describeRule(it.insulin ? { copay: E.INSULIN_CAP, ded: false } : listed.preventive ? { copay: 0, ded: false } : design.rules[listed.benefit]))}</small><small>30 days</small></div></li>
      ${it.cash ? `<li><div class="clinic"><b><a href="${esc(it.cash_url)}">Cost Plus Drugs</a>, paying cash</b><span class="amt">${usd(it.cash)}</span><small>By mail, shipping included.</small><small>30 days</small></div></li>` : ""}
    </ul>
    <p>${saves >= 2 ? `Cost Plus could cost about ${usd(saves)} less for this fill.` : saves > -2 && it.cash ? "The two could cost about the same." : it.cash ? `The ${listed.uncovered ? "pharmacy estimate" : "plan price"} is about ${usd(-saves)} less for this fill.` : it.any_generic ? "Pick your exact medicine to compare a cash price." : "No cash alternative on file for this one. Ask the pharmacist for a discount-card price."}</p>
    ${it.cash ? `<p class="small muted">${cashNote}</p>` : ""}
    <p class="small"><a href="https://arrayrxcard.com/" target="_blank" rel="noreferrer">Compare ArrayRx cash prices ↗</a> ·
      <a href="https://www.hca.wa.gov/about-hca/programs-and-initiatives/prescription-drug-program/how-participate" target="_blank" rel="noreferrer">Washington discount card</a>.
      Enter the exact product and quantity there. Card purchases don’t count toward your deductible or out-of-pocket limit. We don’t include card discounts in estimates.</p>
    ${it.any_generic ? "" : !identity ? '<p class="note">Package match unavailable. Confirm the drug, strength and package size with your pharmacy.</p>' : `
      ${identity.check === "review" ? '<p class="note">Check the package size. The amount dispensed may differ from the quantity priced here.</p>' : ""}
      <details><summary>Check the product and quantity</summary>
        <p>Estimated fill · ${esc(String(identity.quantity))} ${esc(units[identity.unit] || identity.unit)}.
          ${identity.packageQuantity ? `Sample package · ${esc(String(identity.packageQuantity))} ${esc(units[identity.unit])}.` : ""}
          The manufacturer’s package may supply multiple fills.</p>
        ${identity.rxcui ? `<p>${esc(identity.concept)} · RxNorm ${esc(identity.rxcui)}</p>` : "<p>RxNorm identity unconfirmed.</p>"}
        <p class="small">Sample package NDC ${esc(identity.ndc)} · ${esc(identity.package)}</p>
        <p class="small">We matched ${identity.matched} of ${identity.surveyed} package codes for this national price description in the
          <a href="https://open.fda.gov/apis/drug/ndc/" target="_blank" rel="noreferrer">FDA directory</a> (${esc(care.identity.ndcDate)}).
          Your pharmacy may dispense a different package. Prices and coverage vary. A listing alone doesn’t establish approval.</p>
        ${identity.orange ? `<p class="small"><a href="https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files" target="_blank" rel="noreferrer">Orange Book</a> · ${esc(care.identity.orangeFileDate)} · ${esc(identity.application)} · ${esc(identity.orange.code)} · ${esc(identity.orange.form)} · ${esc(identity.orange.strength)}</p>` : ""}
        <p class="small muted">Uses public <a href="https://www.lhncbc.nlm.nih.gov/RxNav/TermsofService.html" target="_blank" rel="noreferrer">RxNorm data</a> from the U.S. National Library of Medicine (NIH, HHS). The library takes no responsibility for this tool and does not endorse it.</p>
      </details>`}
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
  const pregs = activePregnancies(state.people);
  const hasPreg = pregs.length > 0;
  $("pregnancy-reminder").hidden = hasPreg || !(state.care.birth || state.care.csection);
}

const household = () => {
  // An explicit Apple Health choice stays in tax household size, even when
  // income alone would put this member in the Marketplace premium quote.
  const shoppers = state.people.filter(p => p.coverageSource !== "apple" && p.selectedPlan?.kind !== "apple");
  const mAges = marketplacePeople(shoppers).map((p) => p.age);
  const pregs = activePregnancies(shoppers);
  return {
    ages: mAges,
    income: state.income === "" ? null : Number(state.income),
    size: Math.max(state.size || 1, state.people.length),
    employer: ui.employer,
    noFederal: ui.noFederal,
    pregnancies: pregs,
    pregnantAge: pregs[0]?.age ?? null,
    pregnancyEnded: pregs.length > 0 && pregs.every((p) => p.ended),
  };
};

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
    ${groups[surveyGroup] ? '<button type="button" class="link" id="survey-examples">Try visit counts from a national survey</button>' : ""}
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
      ${group === surveyGroup ? `<p class="small">Choose a middle estimate (median) or a busier year (75th percentile). Switching replaces the other count. Add tests and prescriptions separately.</p>
        <details><summary>Where these numbers come from</summary>
        <p class="small">These are weighted annual counts among U.S. survey participants who had at least one office visit for that condition with that type of doctor. Primary care includes family, general and internal medicine. One visit can address multiple conditions.</p>
        <p class="small">These national examples don’t predict your care or local use. We show groups with at least 100 respondents. See the 2023 AHRQ Medical Expenditure Panel Survey
          <a href="https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-248G" target="_blank" rel="noreferrer">office visits</a>,
          <a href="https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-249" target="_blank" rel="noreferrer">conditions</a> and
          <a href="https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-248I" target="_blank" rel="noreferrer">condition links</a>.</p></details>` : ""}
      ${names.some(name => yearLabels.has(name)) ? `<p class="small muted">Choose one year per condition. Switching to maintenance removes that example’s scopes. Screening colonoscopy is separate.</p>
        ${names.includes("Barrett’s esophagus with upper endoscopy") ? '<p class="small">For <a href="https://www.niddk.nih.gov/health-information/digestive-diseases/barretts-esophagus/diagnosis" target="_blank" rel="noopener noreferrer">Barrett’s surveillance</a>, choose a procedure year if you expect an upper endoscopy with biopsy.</p>' : ""}` : ""}
      ${names.map(name => {
        const lines = Object.entries(examples[name]).map(([id, qty]) => `${qty} × ${esc(items.get(id).name)}`);
        if (surveySamples.has(name)) lines.push(`${surveySamples.get(name).n} respondents`);
        return `<button type="button" class="example-option" data-example="${esc(name)}">
          <strong>${esc(yearLabels.get(name) || name)}</strong><b></b><span>${lines.join(" · ")}</span></button>`;
      }).join("")}</section>`).join("") || '<p>No examples found. Try another term or add individual services in Expected care.</p>';
    update();
  };
  $("example-search").oninput = render;
  if ($("survey-examples")) $("survey-examples").onclick = () => {
    $("example-search").value = "";
    $("example-group").value = surveyGroup;
    render();
  };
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
  const scopes = state.care.combined_scopes;
  const separate = state.care.colonoscopy_dx || state.care.colonoscopy;
  $("scope-note").hidden = !scopes && !(separate && state.care.endoscopy);
  $("scope-note").textContent = scopes
    ? items.get("combined_scopes").note + (separate || state.care.endoscopy ? " Separate scope entries count as additional visits. Remove any duplicates." : "")
    : "These entries count as separate visits. For two diagnostic scopes at one visit, replace them with the same-day colonoscopy and upper endoscopy option.";
  const list = Object.entries(state.care);
  $("care-count").textContent = list.length || "";
  const [first] = careExamples.active.keys();
  const scenario = careExamples.active.size > 1 ? plural(careExamples.active.size, "example")
    : first ? yearLabels.get(first) || first : "Custom care";
  $("care-summary").textContent = list.length
    ? `${scenario} · ${plural(list.length, "service")}` : "No services · Premiums only";
  for (const b of $("starters").querySelectorAll("[data-starter]")) b.setAttribute("aria-pressed", String(careExamples.active.has(b.dataset.starter)));
  const more = [...careExamples.active.keys()].filter(name => !Object.hasOwn(quick, name));
  $("selected-examples").innerHTML = more.map(name => `<button type="button" class="chip" data-remove-example="${esc(name)}" aria-label="Remove ${esc(yearLabels.get(name) || name)}">${esc(yearLabels.get(name) || name)} ×</button>`).join("");
  $("selected-examples").hidden = !more.length;
  $("cart").innerHTML = list.length
    ? list.map(([id, qty]) => {
      const it = items.get(id);
      const unitMeta = [it.billingUnit, it.priceScope].filter(Boolean).join(" · ");
      const detail = [unitMeta, it.caution].filter(Boolean).join(" — ");
      return `<li data-line="${id}"><span>${esc(it.name)}${detail ? `<br><small class="muted">${esc(detail)}</small>` : ""}${it.on ? `<br><button class="link small" type="button" data-drug-rules="${id}">Compare drug rules</button>` : ""}</span><span class="step"><button type="button" data-step="-1" data-id="${id}" aria-label="One fewer: ${esc(it.name)}">−</button><output aria-label="${esc(it.billingUnit ? `Units (${it.billingUnit})` : "Times a year")}">${qty}</output><button type="button" data-step="1" data-id="${id}" aria-label="One more: ${esc(it.name)}">+</button></span></li>`;
    }).join("")
    : `<li class="muted">No care added. Plans are ranked by premium alone.</li>`;
}

const keepName = k => k.pharmacy ? storeLabel(stores.get(k.pharmacy)) : k.name || k.clinic;
const sameKeep = (a, b) => a.pharmacy || b.pharmacy ? a.pharmacy === b.pharmacy : a.npi ? a.npi === b.npi : a.clinic === b.clinic;
const isKept = (clinicName) => state.keep.some((k) => k.clinic === clinicName);

function toggleKeep(entry) {
  const at = state.keep.findIndex((k) => sameKeep(k, entry));
  if (at >= 0) state.keep.splice(at, 1); else state.keep.push(entry);
}

// Recheck saved IDs before the first comparison, then retry on search if unavailable.
async function revalidateDoctors() {
  state.keep = state.keep.flatMap(k => {
    if (k.pharmacy) return [{ pharmacy: k.pharmacy }];
    if (/^\d{10}$/.test(k.npi)) return [{ npi: k.npi, name: k.name }];
    return clinicByName.has(k.clinic) ? [{ clinic: k.clinic }] : [];
  });
  if (!state.keep.some(k => k.npi)) return;
  try { doctors = await load("doctors"); } catch { ui.doctorError = true; }
  state.keep = currentDoctors(state.keep, doctors);
}

function loadPractices() {
  if (practices !== undefined) return;
  practices = null;
  load("practices").then(data => {
    practices = data;
    if (state.mode === "choose" && $("keep-q")) drawKeep();
  }).catch(() => { practices = undefined; });
}

function practiceHint(npi) {
  const records = practices?.people?.[npi];
  if (!records?.length) return "";
  const specialties = [...new Set(records.map(r => r[0]))].join(", ");
  const cities = [...new Set(records.map(r => r[1]))].join(", ");
  return `CMS ${practices.released} · ${specialties} · ${cities}`;
}

let loadingDoctors = null;
function loadDoctors() {
  loadPractices();
  if (doctors || loadingDoctors) return;
  ui.doctorError = false;
  loadingDoctors = load("doctors").then((d) => {
    doctors = d;
    if (state.keep.some(k => k.npi)) {
      state.keep = currentDoctors(state.keep, doctors);
      drawChoose();
    }
    drawKeep();
  }, () => {
    ui.doctorError = true;
    drawKeep();
  }).finally(() => { loadingDoctors = null; });
}

function drawKeep() {
  const root = $("keep");
  const pharmacies = state.keep.filter(k => k.pharmacy).length;
  const providers = state.keep.length - pharmacies;
  $("keep-summary").textContent = [
    providers && plural(providers, "provider"),
    pharmacies && (pharmacies === 1 ? "1 pharmacy" : `${pharmacies} pharmacies`),
  ].filter(Boolean).join(" · ") || "No providers or pharmacies selected";
  if (!root.querySelector("input")) {
    root.innerHTML = `<ul class="kept"></ul><label for="keep-q">Add a doctor, clinic, or hospital</label>
      <input id="keep-q" type="search" autocomplete="off" placeholder="Doctor, clinic, hospital, or NPI" /><ul class="options"></ul>
      <label class="check" id="keep-all-row"><input id="keep-all" type="checkbox" ${ui.keepAll ? "checked" : ""} /> Only show likely matches for all my doctors and clinics</label>
      <p class="small muted">Matches come from insurer price files. Confirm the exact address, clinician and plan in each plan’s provider directory. A missing rate can hide a participating provider.</p>
      ${networkReports()}
      <p class="hint">CMS specialties and cities reflect Medicare practice records. Check your exact network and <a href="https://doh.wa.gov/licenses-permits-and-certificates/provider-credential-or-facility-search" target="_blank" rel="noreferrer">verify Washington credentials ↗</a>.</p>
      <label for="store-q">Add a pharmacy</label>
      <input id="store-q" type="search" autocomplete="off" placeholder="Pharmacy name, address, or ZIP" />
      <ul class="options" id="store-options"></ul>
      <p class="small muted" id="store-help" role="status"></p>
      <label class="check" id="store-only-row"><input type="checkbox" id="store-only" /> Only show plans listing all my pharmacies</label>
      <label class="check" id="include-finders-row"><input type="checkbox" id="include-finders" /> Include finder matches that need verification</label>`;
  }
  root.querySelector(".kept").innerHTML = state.keep.map((k, i) => `<li><span>${k.unverified ? "⚠" : "✓"} ${esc(keepName(k))}${k.npi && practiceHint(k.npi) ? `<br><small>${esc(practiceHint(k.npi))}</small>` : ""}${k.unverified ? `<br><small>${ui.doctorError ? "Network data not available for this state. Directory load failed." : "Network data not available for this state under this provider ID."}</small>` : ""}</span><button type="button" class="link" data-drop="${i}" aria-label="Remove ${esc(keepName(k))}">Remove</button></li>`).join("");
  $("keep-all-row").hidden = !state.keep.some(k => !k.pharmacy);
  drawStores();

  const words = ui.keepQuery.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const ready = words.join("").length >= 2;
  const hit = (text) => words.every((w) => text.toLowerCase().includes(w));
  const places = ready ? clinics.map((c, i) => ({ c, i })).filter(({ c }) => hit(c.n)).slice(0, 12) : [];
  const people = ready && doctors ? doctors.doctors.filter((d) => hit(d[1] + " " + d[0] + " " + (practices?.people?.[d[0]] || []).flat().join(" "))).slice(0, 25) : [];
  const option = (data, on, name, detail) => `<li><button type="button" ${data} aria-pressed="${on}"><span>${esc(name)}${detail ? `<br /><small class="muted">${esc(detail)}</small>` : ""}</span><span class="mark">${on ? "✓ Added" : "+ Add"}</span></button></li>`;
  root.querySelector(".options").innerHTML = places.map(({ c, i }) => option(`data-keep="${i}"`, isKept(c.n), c.n, c.c)).join("")
    + people.map((d) => option(`data-keep data-npi="${d[0]}"`, state.keep.some((k) => k.npi === d[0]), d[1], [doctors.places[d[2]], "NPI " + d[0], practiceHint(d[0])].filter(Boolean).join(" · "))).join("")
    || (ready ? `<li class="muted small">${doctors ? "Network data not available for this state with these search terms. Participation is unknown. Search by last name or billing name." : ui.doctorError ? "Network data not available for this state. Doctor listings could not load." : "Looking up doctors…"}</li>` : "");
}

function storeAccess(s) {
  return /\b(LTC|LONG TERM|INFUSION|SPECIALTY|MAIL ORDER|IP|CENTRAL FILL|VAMC|USCG)\b/.test(s.name)
    ? ' <span class="tag">Check access</span>' : "";
}

function storeNetworks(s, year) {
  const names = [];
  if (s.page) names.push("CHPW Cascade Select");
  if (pharmacies.networks[s.network]?.some(id => id.startsWith(year + ":"))) names.push("Ambetter");
  const regence = carrier("regence") && regenceLocation(s);
  const more = finderNames(s).filter(id => id !== "regence" || !regence).map(id => carrier(id).name);
  return [names.length ? "Listed by " + names.join(", ") : "", regence ? "In Regence’s pharmacy finder" : "", more.length ? "Verify with " + more.join(", ") : ""].filter(Boolean).join(" · ");
}

function finderNames(s) {
  return Object.keys(pharmacyRoutes).filter(id => carrier(id) && finderMatch(s, id));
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
  input.disabled = !pharmacies?.rows.length;
  if (pharmacies && !pharmacies.rows.length) {
    $("store-help").textContent = "Network data not available for this state in these directories. Find pharmacies links to insurer lookups.";
    return;
  }
  if (!pharmacies) {
    $("store-help").textContent = "Network data not available for this state. Pharmacy listings could not load.";
    return;
  }
  const hits = query.length >= 2 ? searchStores(localStores(pharmacies, null, 2027, false), query) : [];
  $("store-options").innerHTML = hits.map(s => {
    const key = storeKey(s);
    const on = chosen.some(k => k.pharmacy === key);
    return `<li><button type="button" data-keep data-store="${esc(key)}" aria-pressed="${on}">
      <span>${esc(s.name)}${storeAccess(s)}${s.alias ? `<br><small class="muted">Also listed as ${esc(s.alias)}</small>` : ""}<br><small>${esc(s.street)}, ${esc(s.city)} ${s.zip}</small>
      <br><small class="muted">${esc(storeNetworks(s, 2027))}</small></span>
      <span class="mark">${on ? "✓ Added" : "+ Add"}</span></button></li>`;
  }).join("");
  const exact = chosen.length ? book.plans.filter(p => chosen.every(k => listed(pharmacies, stores.get(k.pharmacy), p, 2027))).length : 0;
  $("store-help").textContent = (chosen.length ? `${plural(exact, "plan")} with directory listings for all your pharmacies before other filters. ` : "") + (query.length < 2 ? "" : hits.length ? plural(hits.length, "location") + ". " : "Network data not available for this state with these search terms. Try a ZIP code. ")
    + "Only Ambetter and CHPW Cascade Select have plan-specific listings. Other stores may participate. Confirm the location, drug and preferred pricing before enrolling.";
}

function regenceListing(s) {
  const record = carrier("regence") && regenceLocation(s);
  if (!record) return "";
  return `<a href="${pharmacyRoutes.regence[0]}" target="_blank" rel="noopener noreferrer">Listed in Regence’s finder ↗</a>
    <small class="muted">${esc(record.name)} · Search ZIP ${esc(record.zipSearch)} · ${formatDate(finders.checked)}</small>`;
}

function regenceNetwork(plan, year) {
  const url = regencePage(plan, year, "pharmacy");
  return url ? `<a href="${url}" target="_blank" rel="noopener noreferrer">Your policy describes a nationwide network with over 1,200 Washington pharmacies ↗</a>` : "";
}

function storeStatus(s, plan, year) {
  if (plan.carrier === "regence" && regenceLocation(s)) return regenceListing(s);
  const confirmed = listed(pharmacies, s, plan, year);
  const chpw = isCascadeSelect(plan);
  let url = pharmacyRoutes[plan.carrier][0];
  if (confirmed) url = chpw ? directory(year) + "#page=" + s.page : ambetterSource;
  else if (finderMatch(s, plan.carrier)) {
    return `<a href="${esc(finderUrl(s, plan.carrier))}" target="_blank" rel="noopener noreferrer">Finder match · verify plan ↗</a>`;
  }
  const label = confirmed ? "Listed" + (chpw && s.ninety ? " · 90-day supply" : "") : "Network data not available for this state at this pharmacy";
  return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>${s.zipApproximation ? " · ZIP crosses county lines" : ""}`;
}

function helpLine(help, skip = []) {
  if (help.medicareCheck) return "";
  if (help.fpl === null) return ui.pregnant ? `<p class="note">Add your income above. People who are pregnant, or were in the past 12 months, can get free Apple Health at higher incomes than other adults.</p>` : "";
  // The Apple Health group already explains who is outside this comparison.
  if (help.pregnant && !help.nobodyLeft) {
    const adults = marketplacePeople(state.people).filter(p => p.age >= 19 && p.pregnant !== "none");
    if (adults.length === help.pregnantCount && adults.every(p => personAppleEligible(p))) return adultHelp(help);
  }
  const ended = ui.pregnancyEnded;
  const link = `<a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/${ended ? "after-pregnancy-coverage" : "pregnant-individuals"}">${ended ? "After-Pregnancy Coverage" : "Apple Health for pregnant individuals"}</a>`;
  const who = ended ? "The adult who was recently pregnant" : "The pregnant adult";
  const covers = ended
    ? "free Apple Health until 12 months after the month the pregnancy ended, even if they didn't have it while pregnant, whatever their immigration status. Applications are accepted during that period."
    : "free coverage for the pregnancy and 12 months after, whatever their immigration status, with no work rules. Applications are accepted year-round.";
  const pregnant = help.pregnant ? `<p class="note"><b>${who} likely qualifies for ${link}:</b> ${covers} ${!help.nobodyLeft ? `These prices leave them out${skip.length ? ", along with the pregnancy care in your list" : ""}.` : "The prices below are without financial help."}</p>`
    : ui.pregnant && pregnantAdult() !== null ? `<p class="small">This income exceeds the screening threshold for ${link} (the limit is 215% of the poverty level${ended ? "" : ", counting the baby"}).</p>` : "";
  if (help.nobodyLeft) return pregnant;
  return pregnant + adultHelp(help);
}

function appliedSavings({ savings, plan, help }) {
  if (plan.offExchange) return `<div>Off-exchange plan · no federal tax credit or Cascade Care Savings.</div>`;
  const reductions = [];
  if (savings.credit > 0) reductions.push(`${usd0(savings.credit)} federal tax credit`);
  if (savings.state > 0) reductions.push(`${Number.isInteger(savings.state) ? usd0(savings.state) : usd(savings.state)} in Cascade Care Savings`);
  const premium = reductions.length ? `<div>Monthly premium includes an estimated ${reductions.join(" and ")}.</div>` : "";
  const care = help.csr && plan.csr === "standard" ? `<div>Care costs include Silver ${help.csr} savings.</div>` : "";
  return premium + care;
}

function adultHelp(help) {
  if (help.seniorCheck) return '<p class="note">Apple Health for Adults covers ages 19–64. For someone 65 or older at this income, check eligibility with <a href="https://www.wahealthplanfinder.org/">Washington Healthplanfinder</a>. We show full prices until you confirm.</p>';
  if (help.medicaid) {
    const adults = `<a href="https://www.hca.wa.gov/free-or-low-cost-health-care/i-need-medical-dental-or-vision-care/individual-adults">Apple Health for Adults</a>`;
    const rules = `<a href="https://www.hca.wa.gov/about-hca/news/announcements/washington-state-delay-enforcement-new-medicaid-work-requirements-through-june-30-2027">Washington’s work reporting update</a>`;
    return `<p class="note"><b>Possible eligibility for ${adults}.</b> We use annual income as a rough screen. Monthly income, age and other factors affect eligibility. ${help.stateAid ? "State savings shown assume you cannot get Apple Health." : "These are full marketplace prices."} Reporting starts January 1, 2027. Under ${rules}, missing these requirements alone won’t end or prevent coverage through June 30, 2027.</p>`;
  }
  if (help.employer) return '<p class="small">Full premiums shown because you reported qualifying job-based coverage.</p>';
  if (help.noFederal && !help.stateAid) return `<p class="small">Your income is above the Cascade Care Savings limit. Prices reflect full premiums.</p>`;
  if (help.credit || help.stateAid) return "";
  return `<p>${help.fpl > 400 ? "This income is above the limit for tax credits, so these are full prices." : "At this income and age, the benchmark plan is already considered affordable, so there's no tax credit."}</p>`;
}

const selected = new Set();
let ranked = [];
function travelFilter() {
  const chosen = state.travel;
  const options = destinations.filter(([code]) => !chosen.includes(code));
  return `<details class="travel-disclosure" ${ui.travelOpen ? "open" : ""}>
    <summary>Nearby states${chosen.length ? ` <span class="filter-badge">${chosen.length}</span>` : ""}</summary>
    <div class="travel-filter" role="region" aria-label="Travel">
      <label for="travel">Nearby states I spend time in</label>
      <select id="travel" aria-describedby="travel-note" ${options.length ? "" : "disabled"}>
        <option value="">${!areas ? "No travel listings loaded" : !options.length ? "No more states" : chosen.length ? "Add another state" : "Add a state"}</option>
        ${options.map(([code, name]) => `<option value="${code}">${esc(name)}</option>`).join("")}
      </select>
      ${chosen.length ? `<div class="chips">${chosen.map(code => {
        const name = destinations.find(([id]) => id === code)[1];
        return `<button type="button" class="chip" data-remove-state="${code}" aria-label="Remove ${esc(name)}">${esc(name)} ×</button>`;
      }).join("")}<button type="button" class="link" data-clear-travel>Clear travel filter</button></div>` : ""}
      <p class="small muted" id="travel-note"><a href="https://www.healthcare.gov/using-marketplace-coverage/getting-emergency-care/" target="_blank" rel="noopener noreferrer">Emergency room care</a> is covered across the US, even out of network. Your share of the cost still applies. Most plans limit routine care to specific locations.</p>
      ${chosen.length ? `<p class="small">Showing plans with documented non-emergency care in <b>every selected state</b>. This may be limited to certain clinics or visiting-member programs. Check the exact location before you travel. Prices reflect ${localLabel}.</p>` : ""}
    </div>
  </details>`;
}

function travelActiveChips() {
  if (!state.travel.length) return "";
  return `<div class="active-travel-chips">${state.travel.map(code => {
    const name = destinations.find(([id]) => id === code)?.[1] || code;
    return `<button type="button" class="chip compact-chip" data-remove-state="${code}" aria-label="Remove ${esc(name)}">${esc(name)} ×</button>`;
  }).join("")}</div>`;
}

function changeTravel(next) {
  const prev = $("travel");
  const top = prev && ui.travelOpen ? prev.getBoundingClientRect().top : null;
  state.travel = travelStates(next, destinations);
  drawChoose();
  if (ui.travelOpen) {
    const field = $("travel");
    if (field) {
      field.focus({ preventScroll: true });
      if (top !== null) window.scrollBy(0, field.getBoundingClientRect().top - top);
    }
  }
}

function drawChoose() {
  ui.rankedTop = null;
  if (isMedicare(currentPerson())) return save();
  if (careOnly) return;
  $("reward-settings").hidden = !state.rewards;
  $("caps").hidden = !state.customRewards;
  $("hsa-result").textContent = "";
  saveActivePersonCare();
  updatePersonSectionHeaders();
  drawCart();
  drawPregnant();
  drawPeopleBar();
  const root = $("plans");
  const mPeople = marketplacePeople(state.people);
  const ages = mPeople.map(p => p.age);
  if (!ages.length) {
    $("input-error").hidden = true;
    root.innerHTML = `<div class="panel"><h2>No one is shopping for a marketplace plan</h2>
      <p>To compare 2027 Washington marketplace or Apple Health plans, switch a person's coverage above to <strong>Marketplace / Apple Health</strong>.</p>
      <p><button type="button" class="btn" id="switch-to-market">Compare plans for ${esc(personLabel(currentPerson(), state.people.findIndex(p => p.id === currentPerson().id)))}</button></p></div>`;
    return;
  }
  const rawSize = $("size").value.trim();
  const sizeArg = rawSize === "" ? Math.max(state.people.length, ages.length) : rawSize;
  const error = householdError(ages, sizeArg, $("income").validity.valid);
  $("input-error").hidden = !error;
  $("input-error").textContent = error;
  if (error) { root.innerHTML = ""; return; }

  // Apple Health would pay for the pregnancy, so leave that care out of everyone else's plan.
  const covered = E.financialHelp(book.plans, household());
  const active = currentPerson();
  const activeIsApple = active.coverage === "market" && personAppleEligible(active);
  const skip = covered.pregnant && !covered.nobodyLeft ? Object.keys(state.care).filter((id) => PREGNANCY_CARE.has(id)) : [];
  renderFamily(state, ui, { ...covered, ages: [active.age] }, items, skip);
  save();
  if (activeIsApple && appleHealth) {
    const appleMembers = state.people.filter(p => p.coverage === "market" && personAppleEligible(p));
    const groups = { apple: appleMembers.map(p => p.age) };
    const appleCareCounts = groupCareCounts(appleMembers);
    const careItems = Object.keys(appleCareCounts).map(item);
    if (careItems.some(it => it.group === "rx") && pdlState === "idle") {
      loadPdl(() => { if (state.mode === "choose") drawChoose(); });
    }
    const names = appleMembers.map((p) => personLabel(p, state.people.findIndex(x => x.id === p.id)));
    const groupNote = appleMembers.length > 1
      ? `<p class="later small"><strong>Shared Apple Health group:</strong> Choosing a plan below applies to <b>${esc(names.join(" & "))}</b> (combining their expected care and saved providers).</p>`
      : "";
    const appleKeep = groupKeep(appleMembers);
    if (appleKeep.length && appleProviderOneState === "idle") {
      loadAppleProviderOne(() => { if (state.mode === "choose") drawChoose(); });
    }
    const keptPlaces = appleKeep.map(k => {
      if (k.pharmacy) {
        const s = stores.get(k.pharmacy);
        if (!s) return null;
        return { kind: "pharmacy", name: storeLabel(s), accepted: appleProviderOne ? appleProviderOne.npiSet.has(String(s.npi || "")) : null };
      }
      if (k.npi) {
        const id = String(k.npi);
        const accepted = !appleProviderOne ? null
          : appleProviderOne.npiSet.has(id) ? true
          : appleProviderOne.practiceNpiSet?.has(id) ? "practice"
          : false;
        return { kind: "doctor", name: keepName(k), accepted };
      }
      return { kind: "clinic", name: keepName(k), accepted: appleProviderOne ? appleProviderOne.clinicSet.has(k.clinic) : null };
    }).filter(Boolean);
    const providerOneMeta = appleProviderOne ? { checked: appleProviderOne.checked, source: appleProviderOne.source } : null;
    root.innerHTML = groupNote + appleCompareView(appleHealth, county, {
      groups, help: covered, careItems, careCounts: appleCareCounts, pdl, pregnant: appleMembers.some(p => p.pregnant !== "none"), showMarketplaceLink: false, keptPlaces, providerOneMeta,
    });
    return;
  }
  const marketMembers = state.people.filter(p => p.coverage === "market" && !personAppleEligible(p));
  const otherSelected = marketMembers.some(p => p.id !== active.id && p.selectedPlan?.kind === "market" && p.selectedPlan.id !== active.selectedPlan?.id);
  const compareMembers = otherSelected ? [active] : (marketMembers.length ? marketMembers : [active]);
  const basket = groupBasket(compareMembers, skip);
  const compareHelp = otherSelected ? E.subgroupHelp(book.plans, covered, compareMembers.map(p => p.age)) : null;
  const options = { fees: care.facility, level: state.level, video: state.byVideo, ...familyOptions(state),
    ...comparisonOptions(), ...(compareHelp ? { help: compareHelp } : {}) };
  const { help, rows: all } = E.rankPlans(book, basket, household(), options);
  const marketKeep = groupKeep(compareMembers);
  const selectedStores = marketKeep.filter(k => k.pharmacy).map(k => stores.get(k.pharmacy));
  const kept = marketKeep.filter(k => !k.pharmacy).map((k) => ({ name: keepName(k), bits: k.npi ? k.in : clinics[clinicByName.get(k.clinic)].in }));
  const insurers = meta.carriers.filter(c => book.plans.some(p => p.carrier === c.id))
    .sort((a,b) => a.name.localeCompare(b.name));
  const inLevel = all
    .filter(r => !state.insurer || r.plan.carrier === state.insurer)
    .filter(r => !state.market || (state.market === "off" ? r.plan.offExchange : !r.plan.offExchange))
    .filter(r => !state.hsaOnly || r.plan.hsa)
    .filter(r => matchesTravel(areas, r.plan, 2027, state.travel))
    .filter((r) => !state.metal || r.plan.metal === state.metal)
    .map(r => ({ ...r, stores: selectedStores, finderCount: selectedStores.filter(s => !listed(pharmacies, s, r.plan, 2027) && finderMatch(s, r.plan.carrier)).length, listedCount: selectedStores.filter(s => listed(pharmacies, s, r.plan, 2027)).length }))
    .filter(r => !state.listedOnly || r.listedCount + (state.includeFinders ? r.finderCount : 0) === selectedStores.length)
    .map((r) => ({ ...r, help, kept: kept.map((k) => ({ ...k, how: covers(k.bits, net(r.plan)) })) }))
    .map((r) => ({ ...r, missing: r.kept.filter((k) => k.how !== "direct").length }));
  const keepsAll = inLevel.filter((r) => !r.missing);
  const fewest = Math.min(...inLevel.map((r) => r.missing));
  const sortVal = (r) => state.sort === "best" ? planLeast(r) : r[state.sort];
  const rows = (!ui.keepAll ? inLevel : keepsAll.length ? keepsAll : inLevel.filter((r) => r.missing === fewest))
    .sort((a, b) => (state.sort === "fit" ? matches(b).count - matches(a).count : sortVal(a) - sortVal(b)) || a.total - b.total);

  comparison = { basket, options, help };
  ranked = rows;
  for (const id of selected) if (!rows.some(r => r.plan.id === id)) selected.delete(id);
  const storeMatches = rows.filter(r => r.listedCount === selectedStores.length).length;
  const storeFilter = state.listedOnly ? "Show all pharmacy networks"
    : storeMatches ? `Show only ${plural(storeMatches, "plan")} listing ${selectedStores.length === 1 ? "my pharmacy" : "all my pharmacies"}` : "";
  const notices = `${helpLine(help, skip)}
    ${selectedStores.length ? `<p class="small">${storeFilter
      ? `<button type="button" class="link" id="toggle-stores">${storeFilter}</button>`
      : "Network data not available for this state across all selected pharmacies. Participation is unknown."}</p>` : ""}
    ${state.listedOnly && state.includeFinders ? '<p class="small muted">Includes finder matches. Verify your plan before enrolling.</p>' : ""}`;
  const activeFilterCount = [state.metal, state.insurer, state.market, state.hsaOnly, state.level !== "mid"].filter(Boolean).length + state.travel.length;
  const filtersOpen = ui.filtersOpen || !rows.length;
  const head = `${notices}
    <section class="plan-controls${filtersOpen ? " is-open" : ""}" aria-label="Filter and compare plans">
      <div class="plan-controls-bar">
        <div class="plan-controls-left">
          <h2 aria-live="polite">${plural(rows.length, "plan")}</h2>
          <select id="sort" class="inline-sort" aria-label="Sort plans">${[["total", "Estimated cost"], ["fit", "Most matches"], ["best", state.rewards ? "Lowest net annual cost" : "Lowest annual premium"], ["worst", "Lowest maximum"], ["monthly", "Monthly premium"]].map(([v, t]) => `<option value="${v}" ${state.sort === v ? "selected" : ""}>${t}</option>`).join("")}</select>
          <button type="button" class="filter-toggle-btn${activeFilterCount ? " has-active" : ""}" id="toggle-filters" aria-expanded="${filtersOpen}" aria-controls="filters-drawer">Filters${activeFilterCount ? ` <span class="filter-badge">${activeFilterCount}</span>` : ""} <span aria-hidden="true">${filtersOpen ? "▴" : "▾"}</span></button>
        </div>
        <div class="rank-actions">
          <button class="compare" id="compare" disabled hidden>Compare selected</button>
          ${rows.length > 1 ? `<button class="btn-outline" id="top-plans">Compare top ${Math.min(3, rows.length)}</button>` : ""}
          ${rows.length ? `<button class="link" id="renew" title="Compare with 2026">2026</button>` : ""}
          <button class="link" id="share">Share</button>
        </div>
      </div>
      <div class="filters-drawer" id="filters-drawer"${filtersOpen ? "" : " hidden"}>
        <div class="toolbar" id="filters">
          <label>Level <select id="metal">${[["", "All"], ["Bronze", "Bronze"], ["Silver", "Silver"], ["Gold", "Gold"], ["Catastrophic", "Catastrophic"]].map(([v, t]) => `<option value="${v}" ${state.metal === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
          <label>Insurer
            <select id="insurer"><option value="">All insurers</option>
              ${insurers.map(c => `<option value="${esc(c.id)}" ${state.insurer === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
            </select>
          </label>
          <label>Market
            <select id="market">${[["", "All markets"], ["on", "Marketplace"], ["off", "Off-exchange"]].map(([v, t]) => `<option value="${v}" ${state.market === v ? "selected" : ""}>${t}</option>`).join("")}</select>
          </label>
          <label>Clinics <select id="level">${[["low", "Low-priced"], ["mid", "Typical"], ["high", "High-priced"]].map(([v, t]) => `<option value="${v}" ${state.level === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
          <label class="check hsa-pill"><input id="hsaOnly" type="checkbox" ${state.hsaOnly ? "checked" : ""}> <span>HSA only</span></label>
        </div>
        <div class="controls-foot">
          ${travelFilter()}
          ${rows.length ? priorities(rows) : ""}
          ${travelActiveChips()}
        </div>
      </div>
    </section>`;
  if (!rows.length) { root.innerHTML = `${head}<div class="panel"><h2>No plans match</h2><p>${state.insurer || state.hsaOnly || state.market ? "Try another insurer, market, level or HSA setting." : state.travel.length ? "We couldn’t verify routine care in every selected state with these filters. Other plans may offer care there. Remove a state or check the insurer’s directory." : state.listedOnly ? "Network data not available for this state across all selected pharmacies and filters. Turn off the pharmacy filter to include unverified plans." : "Change the level to see more plans."}</p>${state.insurer || state.hsaOnly || state.market ? '<button class="link" type="button" id="clear-company-hsa">Clear insurer, market and HSA filters</button>' : ""}</div>`; return; }

  const best = rows[0];
  ui.rankedTop = { personId: active.id, id: best.plan.id, year: 2027, csr: best.plan.csr === "standard" ? (best.help.csr || "") : "" };
  const eligible = rows.find(r => r.plan.hsa);
  $("hsa-result").textContent = best.months < 12 ? "Only available for a full year." : eligible ? hsaText(eligible) && planLabel(eligible.plan) + " · " + hsaText(eligible) : "No HSA plans in these results.";
  const reason = { total: "Lowest estimated cost among plans", fit: "Most matches", best: state.rewards ? "Lowest net annual cost among plans (least)" : "Lowest annual premium among plans (least)", worst: "Lowest maximum cost among plans", monthly: "Lowest monthly premium among plans" }[state.sort];
  const key = ["monthly","fit"].includes(state.sort) ? "total" : state.sort;
  const annual = state.sort === "best" ? planLeast(best) : best[key];
  const gross = state.sort === "best" ? best.premium : best.gross[key];
  const careCost = state.sort === "best" ? 0 : gross - best.premium;
  const scenario = { best: state.rewards ? "least (premiums minus rewards)" : "least (premiums only)", worst: state.rewards ? "most (after rewards)" : "most" }[state.sort] || (state.rewards ? "estimated (after rewards)" : "estimated");
  const family = familyNote(help);
  const shown = rows.filter((r, i) => i > 0 && (ui.morePlans || i < 8 || selected.has(r.plan.id)));
  const shownTotal = 1 + shown.length;

  const pricesUsed = isKing ? [] : best.run.lines.map(l => l.item.price?.[net(best.plan)]).filter(Boolean);
  const limited = pricesUsed.some(p => p.statewide) ? "Some services use statewide estimates."
    : pricesUsed.some(p => p.est) ? "Some services use other insurers’ prices."
    : pricesUsed.some(p => p.n < 3) ? "Some services have only one or two local rates." : "";
  const activeSelectedTitle = hasSelectedCoverage(currentPerson()) ? activePlanTitle(currentPerson()) : null;
  const groupBar = activeSelectedTitle
    ? `<p class="later small" style="margin:0 0 12px">Currently selected: <strong>${esc(activeSelectedTitle)}</strong> · <button type="button" class="link" data-back-to-plan>← Back to my plan overview</button></p>`
    : "";
  const uninsured = estimateUninsured(basket, care.facility);
  const scale = costScale(rows, uninsured);
  const scaleKey = `<div class="range-scale-key"><span>Scale: <b>${usd0(scale.min)}</b></span><span class="range-legend"><span><i class="rl-dot dot-best" aria-hidden="true"></i> ${state.rewards ? "Least (premiums − rewards)" : "Least (premiums)"}</span><span><i class="rl-dot dot-expected" aria-hidden="true"></i> ${state.rewards ? "Estimated (after rewards)" : "Estimated (+ care)"}</span><span><i class="rl-dot dot-worst" aria-hidden="true"></i> ${state.rewards ? "Most (after rewards)" : "Most (out-of-pocket max)"}</span></span><span><b>${usd0(scale.max)}</b></span></div>`;
  const activeIdx = state.people.findIndex(p => p.id === active.id);
  const activeName = personLabel(active, activeIdx);
  const multiMarket = marketMembers.length > 1;
  // Match the primary action to the people included in this estimate.
  const defaultAll = compareMembers.length > 1;
  const selection = (planId, all) => ({
    label: all ? `Select for all (${marketMembers.length})` : `Select for ${activeName}`,
    target: planId ? `data-use${all ? "-all" : ""}="${planId}"` : `data-use-uninsured="${all ? "all" : "one"}"`,
  });
  const selectButtons = (planId, isBest = false) => {
    const primary = selection(planId, defaultAll);
    const alternate = selection(planId, !defaultAll);
    const label = multiMarket ? primary.label : planId ? "Select this plan" : "Select uninsured (self-pay)";
    return `<div class="select-actions">
      ${multiMarket ? `<button type="button" class="btn secondary" ${alternate.target}>${esc(alternate.label)}</button>` : ""}
      <button type="button" class="btn${isBest ? " estimate-plan" : ""}" ${primary.target}>${esc(label)}${isBest ? ' <span aria-hidden="true">→</span>' : ""}</button>
    </div>`;
  };
  const showUninsured = !state.insurer && !state.metal && !state.hsaOnly && !state.market;
  const selectRow = (plan = null) => {
    const primary = selection(plan?.id, defaultAll);
    const label = multiMarket ? primary.label : "Select";
    const target = primary.target;
    const name = plan ? planLabel(plan) : "uninsured (self-pay)";
    return `<button type="button" class="plan-row-select${multiMarket ? " for-person" : ""}" ${target} aria-label="${esc(label)} · ${esc(name)}" title="${esc(label)}">${esc(label)}</button>`;
  };
  const listHtml = shown.map(r => planRow(r, scale, selectButtons, selectRow));
  const uninsuredSection = showUninsured
    ? `<div class="uninsured-reference" aria-label="Uninsured reference">
        <p class="uninsured-ref-note small"><strong>For reference only · Not a health plan</strong> — Going uninsured has no cap on medical costs. A single emergency or hospital stay can cost tens of thousands of dollars.</p>
        ${uninsuredRow(uninsured, scale, selectRow, selectButtons)}
      </div>`
    : "";
  const bestSv = memberSurveySummary(marketplace, best.plan, 2027);
  const bestTags = [best.plan.metal, best.plan.hsa && "HSA-eligible", best.plan.offExchange && "Off-exchange"].filter(Boolean).join(" · ");
  const bestCard = `<div class="plan-wrap is-best">
      <div class="panel best">
        <div class="best-top-bar">
          <label class="best-compare"><input type="checkbox" data-select="${best.plan.id}" aria-label="Compare ${esc(planLabel(best.plan))}" ${selected.has(best.plan.id) ? "checked" : ""}><span>Compare</span></label>
          <div class="eyebrow">${help.medicareCheck || help.medicaid || help.nobodyLeft ? "Illustrative estimate" : reason} · 2027${state.insurer || state.hsaOnly || state.market ? " · Filtered" : ""}</div>
          <details class="ranking-info"><summary><span aria-hidden="true">ⓘ</span> How ranking works</summary>
            <p>The selected sort and filters determine the order. Cost ranking leaves out network fit, plan quality and whether your drugs are covered. Estimates use available drug prices and benefit rules. “Most matches” counts recorded matches separately.</p>
          </details>
        </div>
        <div class="best-main">
          <div class="best-title-col">
            <h2>${esc(planLabel(best.plan))}</h2>
            <p class="best-meta">${esc(bestTags)}${bestSv ? ` <span class="best-survey-pill" title="${esc(bestSv.detail)}">${bestSv.year} survey <strong>${bestSv.avg}/100</strong>${bestSv.star ? ` · ${bestSv.star}/5 ★` : ""}</span>` : ""}${best.kept.length ? ` · ${best.kept.length - best.missing}/${best.kept.length} providers` : ""}${best.help.csr && best.plan.csr === "standard" ? ` · Silver ${best.help.csr}` : ""}${best.savings.state > 0 ? " · State savings" : ""}</p>
          </div>
          <div class="best-price-col">
            <div class="best-price-text">
              <p class="big">${usd0(annual)} <span>/ ${best.months === 12 ? "yr" : best.months + " mo"} · ${scenario}</span></p>
              <div class="best-split">
                <span class="split-prem">Premiums <b>${usd0(best.premium)}</b></span>
                <span class="split-care">Care <b>${usd0(careCost)}</b></span>
                ${annual < gross ? `<span>Rewards <b>−${usd0(gross - annual)}</b></span>` : ""}
              </div>
            </div>
            <div class="ring best-ring" aria-hidden="true" style="--portion:${gross ? best.premium / gross * 100 : 0}%"></div>
          </div>
        </div>
        ${rangeBar({ best: planLeast(best), expected: best.total, worst: best.worst }, scale, { showLabels: true })}
        ${caution(best)}
        <div class="best-actions-bar">
          <div class="overview-foot">${usd(best.monthly)}/mo premium${best.stores.length ? ` · ${storeSummary(best)}` : ""}${appliedSavings(best)}${!help.nobodyLeft && (help.kids || help.pregnant) ? `<div>Estimate covers ${plural(help.ages.length, "person").replace("persons", "people")}.</div>` : ""}${limited ? `<div>Limited pricing data · ${limited}</div>` : ""}</div>
          ${selectButtons(best.plan.id, true)}
        </div>
        ${approvalNotice(best.plan, E.preapprovals(best))}
        ${state.care.mammo_dx ? breastNote(best.plan) : ""}
        ${!isKing && best.run.lines.some(l => l.item.group === "rx" && !l.item.any_generic && !care.lists[best.plan.drugs]) ? '<p class="note">Drug coverage is unverified. Check prices and preapproval with the insurer before choosing this plan.</p>' : ""}
        ${best.design.stale ? `<p class="note">${esc(best.design.stale)}</p>` : ""}
        ${unlisted(best.run).length ? `<p class="note unlisted">This plan's drug list leaves out ${esc(unlisted(best.run).map((l) => l.item.name).join(" and "))}. The price includes paying for it in full.</p>` : ""}
        ${kept.length && ui.keepAll && !keepsAll.length ? `<p class="note">Network data not available for this state across all selected doctors and clinics. Showing the closest matches (${kept.length - fewest} of ${kept.length}).</p>` : ""}
        <details class="plan best-details">
          <summary>Plan details, itemized care &amp; guides</summary>
          <div class="body">
            ${best.videoSaves >= 1 && state.sort !== "worst" ? `<p class="small">${videoTerms(best.plan)}</p>` : ""}
            ${state.rewards ? `<p class="small">Totals include estimated rewards where eligible. Check activities and deadlines, especially with a late start.</p>` : ""}
            ${family}
            ${rationale(rows)}
            <button class="area-preview" type="button" data-experience="${best.plan.id}"><span>Member experience</span> ${esc(qualitySummary(marketplace, best.plan, 2027))} →</button>
            ${planBody(best, selectButtons, { includeSelect: false })}
          </div>
        </details>
      </div>
    </div>`;
  root.innerHTML = `${groupBar}${head}${scaleKey}${bestCard}
    ${listHtml.join("")}
    ${rows.length > shownTotal ? `<button type="button" class="link" data-all>Show all ${plural(rows.length, "plan")}</button>` : ""}
    ${uninsuredSection}
    <p class="small muted">Least is annual premiums (after any rewards) if you need no paid care. Estimated adds your selected care. Most adds the modeled household out-of-pocket limit and estimated uncovered costs to premiums. Uninsured has no out-of-pocket limit (unbounded). Additional noncovered or out-of-network bills can exceed insured limits. Estimates only — confirm prices and coverage with your insurer and provider. <a href="./terms.html">Terms</a></p>
    ${help.medicareCheck || help.medicaid || help.nobodyLeft ? "" : `<div class="panel" style="margin-top:16px"><p>Ready to enroll? Marketplace plans sign up on <a href="https://www.wahealthplanfinder.org">Washington Healthplanfinder</a>; off-exchange plans enroll directly with the insurer.</p></div>`}`;
  updateSelection();
}

/** Why a plan doesn't get state savings the household otherwise qualifies for. */
/** Medicines in the basket this plan's drug list leaves out. */
const unlisted = (run) => run.lines.filter((l) => l.item.found?.out);

function drugTag(text) {
  const style = text === "Preapproval required" ? "warn" : text === "Not on drug list" ? "unlisted" : "";
  return ` <span class="tag ${style}">${esc(text)}</span>`;
}

function drugTags({ found, uncovered, insteadOf, cash }, qty) {
  const tags = [insteadOf && `Instead of ${insteadOf.name.split(" ")[0]}`, found?.out && "Not on drug list",
    uncovered && found?.risk && "Priced without coverage", found?.medical && "Check medical benefits",
    found?.ageLimit && "Age restrictions", found?.conditional, found?.ql && "Quantity limit",
    cash && qty && `Cash alternative · ${usd(qty * cash)} for ${qty} fill${qty === 1 ? "" : "s"}`, found?.pa && "Preapproval required", found?.st && "Step therapy", (found?.unsure || found?.other) && "Check drug list"];
  return tags.filter(Boolean).map(drugTag).join("");
}

function storeSummary(r) {
  const remaining = r.stores.length - r.listedCount - r.finderCount;
  if (r.stores.length === 1) {
    if (r.plan.carrier === "regence" && regenceLocation(r.stores[0])) return "Listed in Regence’s pharmacy finder";
    if (r.finderCount) return "Pharmacy finder match · verify plan";
    return remaining ? "Network data not available for this state at this pharmacy" : "✓ Pharmacy listed";
  }
  if (r.plan.carrier === "regence") {
    const count = r.stores.filter(regenceLocation).length;
    if (count) return `${count} of ${r.stores.length} pharmacies listed in Regence’s finder`;
  }
  return ["Pharmacies", r.listedCount && r.listedCount + " listed", r.finderCount && r.finderCount + " to verify", remaining && remaining + " unknown"].filter(Boolean).join(" · ");
}

function estimateUninsured(basket) {
  let best = 0, high = 0, partial=false, hasFallback=false, hasModeled=false;
  const lines = [];
  for (const { item: it, qty } of basket) {
    const quote = it.cashExample || uninsuredFallback(it);
    const low=quote?.low, top=quote?.high;
    if(!quote || quote.component || quote.fallback)partial=true;
    if(quote?.fallback)hasFallback=true;
    if(quote?.modeled)hasModeled=true;
    if(low!=null){best+=low*qty;high+=top*qty;}
    lines.push({item:it,qty,owe:low==null?null:low*qty,high:top==null?null:top*qty,component:!!quote?.component,doseOnly:!!quote?.doseOnly,fallback:!!quote?.fallback,modeled:!!quote?.modeled});
  }
  best=Math.round(best*100)/100;
  return { best, expected:best, high:Math.round(high*100)/100, lines, partial, hasFallback, hasModeled };
}

function planLeast(r) {
  return r.premium - (r.reward || 0);
}

function costScale(rows, uninsured) {
  const mins = rows.map(r => Math.min(planLeast(r), r.total));
  if (uninsured) mins.push(0);
  const min = Math.min(0, ...mins);
  const worsts = rows.map(r => r.worst).filter(Number.isFinite);
  const max = (worsts.length ? Math.max(...worsts) : 10000) + 1000;
  return { min, max, span: Math.max(1, max - min) };
}

function rangeBar({ best, expected, worst, unbounded = false }, scale, { showLabels = true } = {}) {
  if (!scale) return "";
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

function uninsuredRow(uninsured, scale, selectRow, selectButtons) {
  const fig = (label, text, cls = "") => `<div class="fig ${cls}"><small>${label}</small>${text}</div>`;
  const summary = uninsuredSummary(uninsured);
  return `<div class="plan-wrap plan-uninsured">
    <span aria-hidden="true"></span>
    ${selectRow()}
    <details class="plan"><summary>
      <div><b>No insurance (Uninsured · self-pay)</b><br /><span class="small muted">$0 monthly premium · <span class="tag warn">No out-of-pocket limit</span></span></div>
      ${fig("Premium/mo", "$0", state.sort === "monthly" ? "total" : "")}
      ${fig("Your care", usd0(uninsured.expected) + (summary.hasFallback ? " est." : ""))}
      <div class="plan-range-row">${rangeBar({ best: 0, expected: uninsured.expected, unbounded: true }, scale)}</div>
    </summary><div class="body">
      <p class="note"><strong>Unbounded financial risk.</strong> Without insurance, there is no annual out-of-pocket cap. An unexpected ER visit, surgery, or hospitalization can easily exceed any insured plan's worst-case limit.</p>
      <p class="small">${esc(summary.explanation)} Washington hospitals offer income-based <a href="https://www.atg.wa.gov/charity-care" target="_blank" rel="noopener noreferrer">Charity Care</a>, and uninsured patients have the right to a written Good Faith Estimate.</p>
      ${uninsured.lines.length ? `<table class="lines"><caption>Estimated self-pay care</caption><tbody>${uninsured.lines.map(l => `<tr><th scope="row">${esc(l.item.name)} <span class="muted">×${l.qty}</span></th><td>${l.owe==null?"No cash quote":usd(l.owe)+(l.high>l.owe?"–"+usd(l.high):"")+(l.fallback?(l.modeled?" modeled WA est.":" est. insurer 90th pct"):"")+(l.doseOnly?" dose only":l.component?" facility only":"")}</td></tr>`).join("")}<tr class="total"><th scope="row">${uninsured.partial?"Partial":"Estimated"} self-pay total</th><td>${usd(uninsured.expected)}${uninsured.high>uninsured.expected?"–"+usd(uninsured.high):""}</td></tr></tbody></table>` : ""}
      ${summary.breakdown ? `<p class="small muted">${esc(summary.breakdown)}</p>` : ""}
      ${selectButtons(null)}
    </div></details></div>`;
}

function planBody(r, selectButtons = null, { includeSelect = true } = {}) {
  const { plan, design, run } = r;
  const approvals = E.preapprovals(r);
  const highlights = planHighlights(plan, 2027);
  const notes = [design.stale].filter(Boolean);
  if (plan.carrier === "kaiser_nw" && design.tip && run.lines.some(l => l.item.benefit === "surgery" && !l.item.facility)) {
    notes.push("Outpatient surgery can have a separate facility charge. Confirm costs for procedures in a doctor’s office.");
  }
  if (!isKing && plan.carrier === "lifewise") notes.push("LifeWise publishes shared prices. Confirm that your provider participates in your specific LifeWise network.");
  return `${plan.offExchange ? `<p class="small">Off-exchange individual plan sold directly by ${esc(carrier(plan.carrier).name)}. Federal tax credits, Silver cost-sharing reductions, and Cascade Care Savings don’t apply.</p>` : ""}
      ${approvalNotice(plan, approvals)}
      ${familySummary(r)}
      ${cmsQualityPanel(marketplace,plan,2027)}
      ${hsaText(r) ? `<p>HSA · ${hsaText(r)}</p>` : ""}
      ${authorizationGuide(plan, 2027)}
      ${state.rewards && r.program ? `<p class="note">${r.reward ? `${usd0(r.gross.total)} before rewards · ${usd0(r.reward)} in potential household rewards · ${usd0(r.total)} estimated cost after rewards` : "No rewards counted with these settings."}</p>` : ""}
      ${state.care.mammo_dx ? breastNote(plan) : ""}
      ${highlights.length ? `<h3>Plan highlights</h3>${benefitList(highlights)}` : ""}
      ${areaPreview(plan, 2027)}
      <div class="plan-guides-bar" role="group" aria-label="Plan guides">
        <button type="button" class="chip" data-guide="highlights" data-for-plan="${plan.id}">Plan highlights</button>
        <button type="button" class="chip" data-guide="areas" data-for-plan="${plan.id}">Care locations</button>
        <button type="button" class="chip" data-guide="pharmacy" data-for-plan="${plan.id}">Find pharmacies</button>
        ${carrier(plan.carrier)?.find ? `<a class="chip" href="${esc(carrier(plan.carrier).find)}" target="_blank" rel="noopener noreferrer">Provider directory ↗</a>` : ""}
        <button type="button" class="chip" data-guide="complaints" data-for-plan="${plan.id}">Complaints</button>
      </div>
      <p class="small">WA Attorney General · ${complaintSummary(complaints, plan)}.</p>
      <p class="small">Deductible ${usd0(design.deductible)}${design.rx_deductible ? ` (plus ${usd0(design.rx_deductible)} for drugs)` : ""} · Out-of-pocket limit ${usd0(design.oop_max)} · <a href="${esc(plan.source || plan.summary || design.source)}">Benefit summary</a></p>
      ${r.savings.credit || r.savings.state ? `<table class="lines"><caption>Monthly premium</caption><tbody>
        <tr><th scope="row">Full price</th><td>${usd(r.savings.full)}</td></tr>
        ${r.savings.credit ? `<tr><th scope="row">Federal tax credit</th><td>−${usd(r.savings.credit)}</td></tr>` : ""}
        ${r.savings.state ? `<tr><th scope="row">Cascade Care Savings</th><td>−${usd(r.savings.state)}</td></tr>` : ""}
        <tr class="total"><th scope="row">Estimated monthly premium</th><td>${usd(r.monthly)}</td></tr></tbody></table>` : ""}
      ${run.lines.length ? `<table class="lines"><caption>Care</caption><tbody>${run.lines.map((l) => `<tr><th scope="row">${esc(l.item.name)} <span class="muted">×${l.qty}</span>${l.item.video ? ` <span class="tag">Video</span>` : ""}${drugTags(l.item, l.qty)}</th><td>${usd(l.owe)}</td></tr>`).join("")}<tr class="total"><th scope="row">Your share of care</th><td>${usd(run.owe)}</td></tr></tbody></table>` : ""}
      ${r.videoSaves >= 1 ? `<p class="small">${videoTerms(plan, false)} This assumes every visit tagged Video can be done that way.</p>` : ""}
      ${run.lines.some((l) => l.item.found) ? `<p class="small">${care.lists[plan.drugs] ? `Medicines use ${listLink(plan, "this plan's drug list")}.` : "No verified drug list. We used estimated tiers. Check with your insurer."} A missing preapproval flag doesn’t confirm unrestricted coverage. Cash prices and uncovered fills don’t count toward your limits in this estimate.</p>` : ""}
      ${r.stores.length ? `<h3>Your pharmacies</h3><ul class="ticks">${r.stores.map(s =>
        `<li class="${listed(pharmacies, s, plan, 2027) ? "yes" : plan.carrier === "regence" && regenceLocation(s) ? "" : "maybe"}">${esc(storeLabel(s))} · ${storeStatus(s, plan, 2027)}</li>`).join("")}</ul>` : ""}
      ${plan.carrier === "regence" && r.stores.some(regenceLocation) ? `<p class="small">${pharmacyRoutes.regence[1]} ${regenceNetwork(plan, 2027)}</p>` : ""}
      ${r.kept.length ? `<h3 style="margin-top:14px">Your doctors and clinics</h3><ul class="ticks">${r.kept.map((k) => `<li class="${k.how === "direct" ? "yes" : "muted"}">${esc(k.name)}${k.how === "direct" ? " · Likely match, confirm" : ` <span class="muted">${{ bluecard: "BlueCard only, check Regence's directory", referral: "only with a Kaiser referral" }[k.how] || "Network data not available for this state at this provider"}</span>`}</li>`).join("")}</ul>` : ""}
      ${notes.map((n) => `<p class="note" style="margin-top:10px">${esc(n)}</p>`).join("")}
      ${includeSelect ? (selectButtons ? selectButtons(plan.id, false) : `<p style="margin:14px 0 0"><button type="button" class="btn" data-use="${plan.id}">Select this plan</button></p>`) : ""}`;
}

function planRow(r, scale, selectButtons, selectRow) {
  const { plan, run } = r;
  const approvals = E.preapprovals(r);
  const highlights = planHighlights(plan, 2027);
  const quality = evidence(r);
  const sv = memberSurveySummary(marketplace, plan, 2027);
  const borrowedTotal = run.lines.reduce((s, l) => s + (l.item.price?.[net(plan)]?.est ? (l.allowed || 0) : 0), 0);
  const tags = [plan.metal, plan.hsa && "HSA-eligible"].filter(Boolean).join(" · ");
  const fig = (label, n, key) => `<div class="fig ${key === state.sort ? "total" : ""}"><small>${label}</small>${usd0(n)}</div>`;
  return `<div class="plan-wrap">
    <input type="checkbox" data-select="${plan.id}" aria-label="Compare ${esc(planLabel(plan))}" ${selected.has(plan.id) ? "checked" : ""}>
    ${selectRow(plan)}
    <details class="plan"><summary>
      <div><b>${esc(planLabel(plan))}</b><br /><span class="small muted">${esc(tags)}${sv ? ` <span class="tag" title="${esc(sv.detail)}">${sv.year} member survey · ${sv.avg}/100</span>` : ""}${plan.offExchange ? ' <span class="tag">Off-exchange</span>' : ""}${r.kept.length ? ` · ${r.kept.length - r.missing} of ${r.kept.length} provider matches · other matches unknown` : ""}${state.sort === "fit" ? ` · ${matches(r).count}/${matches(r).total} total matches` : ""}${r.help.csr && plan.csr === "unknown" ? ' <span class="tag warn">Silver savings missing</span>' : ""}${quality.borrowed.length && borrowedTotal >= 75 ? ` <span class="tag warn" title="${esc(pricingNote)}">Limited pricing data</span>` : ""}${quality.risk.length ? ' <span class="tag warn">Check drug coverage</span>' : ""}${r.savings.state > 0 ? ` <span class="tag">State savings</span>` : ""}${r.help.csr && plan.csr === "standard" ? ` <span class="tag">Silver ${r.help.csr}</span>` : ""}${r.videoSaves >= 1 ? ` <span class="tag">Video could save ${usd0(r.videoSaves)}</span>` : ""}${approvals.length ? ` <span class="tag warn">Preapproval required · ${approvals.length}</span>` : ""}${unlisted(run).length ? ` <span class="tag unlisted">${unlisted(run).length === 1 ? `${esc(unlisted(run)[0].item.name.split(" ")[0])} not on list` : `${unlisted(run).length} medicines not on list`}</span>` : ""}</span>${r.stores.length ? `<span class="benefit-label${r.listedCount < r.stores.length ? " pending" : ""}">${storeSummary(r)}</span>` : ""}${r.total < r.gross.total ? `<span class="benefit-label">${esc(r.program.name)} · −${usd0(r.gross.total - r.total)} estimated</span>` : highlights.length ? `<span class="benefit-label">${esc(highlights[0].label)}</span>` : ""}</div>
      ${fig("Premium/mo", r.monthly, "monthly")}${fig("Your care", r.care)}
      <div class="plan-range-row">${rangeBar({ best: planLeast(r), expected: r.total, worst: r.worst }, scale)}</div>
    </summary><div class="body">
      ${caution(r)}
      ${planBody(r, selectButtons, { includeSelect: true })}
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
  const quality = location.hash === "#quality";
  const reading = quality || contributing || location.hash === "#about-h";
  if (!reading && $("methodology").hidden) return;
  for (const id of ["calculator", "calculator-hero", "county-info", "how-link", "reset", "method-footer"]) $(id).hidden = reading;
  $("return-link").hidden = $("methodology").hidden = !reading;
  document.title = reading ? "How estimates work · BenefitPredict" : calculatorTitle;
  if (reading) qualityTable();
  if (quality) {
    $("quality").focus({preventScroll:true});
    $("quality").scrollIntoView();
    return;
  }
  if (contributing) {
    $("contribute").focus({ preventScroll: true });
    $("contribute").scrollIntoView({ block: "start" });
    return;
  }
  $(reading ? "method-title" : "calculator-title").focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function qualityPanel() {
  const date = d => d ? formatDate(d) : "unavailable";
  return `<section class="panel" id="quality" tabindex="-1">
    <h2>How much data supports each plan?</h2>
    <p>Each row covers one pricing network. A borrowed price uses other insurers’ rates or a statewide estimate. Provider counts reflect rate files. A missing listing doesn’t rule out coverage.</p>
    <label>Plan year<select id="quality-year"><option>2027</option><option>2026</option></select></label>
    <div id="quality-table"></div>
    <p class="small">Cost data built ${date(meta.built)}. Provider registry snapshot ${esc(String(leads?.registry || "unknown").replace(/^(\d{4})(\d\d)(\d\d)$/, "$1-$2-$3"))}. Network geography checked ${date(areas?.checked)}. Pharmacy finders checked ${date(finders?.checked)}.</p>
    <p class="small">Complaints ${complaints?.years?.join(", ") || "unavailable"} · preapproval data ${complaints?.approval?.year || "unavailable"} · checked ${date(complaints?.checked)}. Check dates describe our review. Files may be older.</p>
  </section>`;
}

async function qualityTable() {
  const year = Number($("quality-year").value);
  if (!doctors) try { doctors = await load("doctors"); } catch { /* allow other sources to render */ }
  if (year !== Number($("quality-year").value)) return;
  const rows = meta.carriers.map(({id,full}, index) => {
    const plans = books[year].plans.filter(p => net(p) === id);
    if (!plans.length) return "";
    const rates = care.services.map(i => i.price?.[id]).filter(Boolean);
    const borrowed = rates.filter(v => v.est).length;
    const statewide = rates.filter(v => v.statewide).length;
    const providers = doctors?.doctors.filter(d => d[3] & (1<<index)).length;
    const locations = [...stores.values()];
    const count = p => locations.filter(s => listed(pharmacies,s,p,year)).length;
    const finder = locations.filter(s => finderMatch(s,plans[0].carrier)).length;
    const sources = [...new Set(plans.map(p => p.drugs))];
    return `<details class="quality-row"><summary>${esc(full)} · ${plural(plans.length,"plan")} · ${borrowed}/${rates.length} borrowed</summary>
      ${statewide ? `<p>${plural(statewide, "service")} with no local prices. We use statewide estimates for these.</p>` : ""}
      <p>${(meta.prices_by_carrier[id] || 0).toLocaleString()} prices · ${providers?.toLocaleString() || "Unknown"} provider rate matches · ${finder} possible pharmacy finder matches.</p>
      ${sources.map(k => !care.lists[k] ? `<p>Drug list unverified. ${listLink(plans.find(p=>p.drugs===k), "Check with the insurer")}</p>` : `<p><a href="${esc(care.lists[k])}">${esc(k.split("@")[0])} drug list</a> · ${esc(care.listDates?.[k] || year)}</p>`).join("")}
      <ul>${plans.map(p => {
        const n = count(p);
        return `<li><a href="${esc(p.source || p.summary || books[year].designs[p.design].source)}">${esc(p.name)}</a> · ${n ? plural(n,"listed pharmacy location") : "No verified pharmacy listings here"} · ${esc(areaInfo(areas,p,year)?.summary || "Check service area")}</li>`;
      }).join("")}</ul>
    </details>`;
  });
  $("quality-table").innerHTML = rows.join("");
}

function drawAbout() {
  $("cost-date").dateTime = meta.built;
  $("cost-date").textContent = formatDate(meta.built);
  $("freshness").hidden = false;
  const day = new Date(`${meta.built}T12:00`).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  $("about").innerHTML = `<p class="data-stamp">Cost data as of ${day} · Individual source files may be older.</p>
  ${qualityPanel()}
  <section class="panel"><h2>Independent checks and local resources</h2>
    <p>${marketplace ? `We matched ${marketplace.audit[2027].typeMatched} of ${marketplace.audit[2027].plans} plans to the same issuer, state and plan type. Other results are labeled as issuer context or unavailable.` : "CMS survey data is unavailable."} <a href="https://www.cms.gov/marketplace/about/health-insurance-quality-initiatives/downloads">CMS quality and member surveys</a> have no effect on cost rankings.</p>
    <p>${community ? `${Object.keys(community.hospitals).length} hospital records from CMS (${formatDate(community.releases["xubh-q36u"])}) and ${community.centers.length} HRSA community sites (${formatDate(community.centersDate)}).` : "The local directory is unavailable."} Fee reports describe past visits across hospital-owned clinics. Cash prices and hospital payment tables are separate from your estimate.</p>
    <div class="care-actions"><button class="link" data-community="guide">Hospital quality and fees</button><button class="link" data-community="aid">Financial assistance</button><button class="link" data-community="centers">Community clinics</button></div>
    <p><a href="https://www.wahealthcarecompare.com/procedures">Washington HealthCareCompare</a> uses commercial claims, including facility and professional payments. Compare the services included before comparing totals. <a href="https://wahealthalliance.org/wp-content/artifacts/community-checkup/community-checkup.html">Community Checkup</a> provides more local quality information.</p>
  </section>
  <section class="panel"><h2>Prices and coverage</h2><ul>
    <li><strong>Clinic prices</strong> come from the rate files insurers must publish by federal law. We matched them to ${plural(meta.clinics, localLabel + " clinic")} and suppliers, giving ${meta.prices.toLocaleString("en-US")} prices.</li>
    <li><strong>Plans and premiums</strong> are the ${meta.plans} ${localLabel} plans and 2027 rates approved by the <a href="https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums">state insurance commissioner</a>.</li>
    <li><strong>Family estimates</strong> track spending per person against the household limit. Assign each service to a person or split repeat visits evenly. Visits are spaced through the period. The order of visits can change what you could owe.</li>
    <li><strong>Close calls</strong> flag plans within $100 of the lowest estimated total. Lower and higher price scenarios use the same amount of care. These are examples, not guaranteed bounds.</li>
    <li><strong>Most matches</strong> counts each provider appearing in rate files, each verified pharmacy listing and each exact medicine with no flagged restrictions. A missing record can lower the count. Ties favor lower estimated cost.</li>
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
    <li>Hospital fees for emergencies, births and procedures use pooled rates and can differ from a particular hospital’s price.</li>
    <li>We mark whole hospital systems. Some of their sites are freestanding and don't charge a facility fee. Ask about the exact address.</li>
    <li><strong>Care locations</strong> come from carrier network maps, hospital lists, primary care directories and visiting-member guidance. Ambetter locations include facilities listed as clinics, health centers or hospitals for the plan year. The separate enrollment county lists come from state rate filings. Location guides don’t change ${localLabel} price estimates.</li>
    <li>Rate files sometimes list providers who aren't in a plan's network. Confirm the exact address and network before booking.</li>
    ${!isKing ? "<li>We assign provider records by practice ZIP. ZIPs can cross county lines. A billing group may have several offices. Missing rates can also mean care is available outside this county. Where local prices are missing we use a statewide benchmark.</li>" : ""}
    <li>Data is thin for some insurers. UnitedHealthcare and CHPW publish few local prices, so more of their estimates borrow from other insurers.</li>
    <li>We don’t estimate out-of-network bills. Ask your insurer about emergency coverage, referrals and exceptions.</li>
  </ul></section>`;
}

function resetCareSearch() {
  ui.group.have = items.get(state.item).group;
  ui.query.have = $("have-q").value = ui.clinicQuery = "";
  ui.moreClinics = 0;
  drawOptions("have");
}

let findView, findToken = 0;
async function loadFinder(token) {
  const { createFinder } = await import("./find.js?v=fc1ab16284");
  if (token !== findToken || state.mode !== "find") return;
  return findView ??= createFinder({ load, esc, usd, usd0, zips, miles:E.miles, community, pharmacies, storeKey,
    storeStatus, listed, finderMatch, clinicEvidence, offerSave, estimate(id, name, watch) {
      ui.apple = "";
      $("plan").value = myPlan().plan.id;
      const mapCode = parseMapCode(ui.mapCode);
      if (mapCode) {
        state.mode = "have";
        drawMode();
        ui.codeLookup = null;
        startCodeLookup(mapCode, null, watch);
        $("eob").tabIndex = -1;
        $("eob").focus();
        $("eob").scrollIntoView({block:"start"});
        return;
      }
      ui.codeLookup = null;
      state.item = id;
      state.clinic = name;
      state.mode = "have";
      resetCareSearch();
      drawMode();
      $("eob").tabIndex = -1;
      $("eob").focus();
      $("eob").scrollIntoView({block:"start"});
    } });
}

async function drawFind() {
  const token = ++findToken;
  // A new directory can load asynchronously. Hide stale matches immediately.
  $("map-list").replaceChildren();
  $("map-pins")?.replaceChildren();
  $("map-count").textContent = "Finding places…";
  // The public map has commercial schedules, even when a different kind
  // of coverage is active. Never imply those prices belong to that person.
  let mapHeading = $("map-heading");
  if (!mapHeading) {
    mapHeading = document.createElement("h2");
    mapHeading.id = "map-heading";
    mapHeading.className = "map-heading";
    $("find").prepend(mapHeading);
  }
  let mapCoverage = $("map-coverage");
  if (!mapCoverage) {
    mapCoverage = document.createElement("p");
    mapCoverage.id = "map-coverage";
    mapCoverage.className = "note";
    mapHeading.after(mapCoverage);
  }
  const person = currentPerson();
  const apple = personAppleEligible(person);
  const direct=person.coverage==="workplace" || person.coverage==="none";
  if (isMedicare(person) || apple || direct) {
    const coverage=apple ? "appleMember" : person.coverage;
    mapHeading.textContent = `Find care · ${activePlanTitle(person)}`;
    mapCoverage.hidden=false;
    if(apple) mapCoverage.innerHTML='<a href="../apple-health/">Apple Health directories</a> · Confirm participation with your plan.';
    else if(isMedicare(person)) mapCoverage.innerHTML=medicareDirectory;
    else mapCoverage.textContent=coverage==="none"?"Self-pay · Ask the location about cash prices and financial assistance.":"Workplace coverage · Network verification is unavailable. Confirm participation with each location.";
    $("map-zip").value = state.zip;
    save();
    try {
      const [view,listing]=await Promise.all([loadFinder(token),apple?load("apple-providerone").catch(()=>null):null]);
      const providerOne=listing && {clinics:new Set(listing.clinics),pharmacies:new Set(listing.npis),checked:listing.checked};
      if (!view || token !== findToken || state.mode !== "find" || currentPerson() !== person) return;
      view({
        current: person, clinics, locked: true, directoryOnly: true, coverage, providerOne,
        estimatePlace(name, kind) {
          if (currentPerson() !== person) return;
          state.mode = "have";
          if (apple || direct) {
            if (kind === "pharmacies" && items.get(state.item)?.group !== "rx") {
              ui.group.have = "rx";
              ui.query.have = $("have-q").value = "";
              drawOptions("have");
            }
            drawMode();
            $("have").scrollIntoView({block:"start"});
            return;
          }
          drawMode({name, kind});
          $("have").scrollIntoView({block:"start"});
        },
      });
    } catch {
      $("map-count").textContent = "Local listings unavailable. Check the coverage directory above.";
    }
    return;
  }
  mapCoverage.hidden = true;
  const { plan, design: baseDesign } = myPlan();
  mapHeading.textContent = `Find care · ${state.year} ${planLabel(plan)}`;
  const st = activeFamilyStanding(plan, baseDesign);
  const design = st.effectiveDesign;
  const current = items.get(state.item);
  const services = care.services.filter(s => s.clinics).sort((a,b) => a.name.localeCompare(b.name));
  const service = (current.clinics && (ui.userPickedCare || current.price[net(plan)]?.n))
    ? current
    : [items.get("mri_knee"), items.get("pcp"), ...services].find(s => s.clinics && s.price[net(plan)]?.n)
      || (current.clinics ? current : services[0]);

  $("map-year").value = state.year;
  $("map-plan").innerHTML = $("plan").innerHTML;
  $("map-plan").querySelector("[data-apple]")?.remove(); // the map compares commercial prices only
  $("map-plan").value = plan.id;
  $("map-zip").value = state.zip;
  $("map-care").innerHTML = services.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join("");
  $("map-care").value = service.id;
  $("map-code").value = ui.mapCode;
  save();
  try {
    const view = await loadFinder(token);
    if (!view) return;
    const year = state.year;
    const mapCode = parseMapCode(ui.mapCode) || ui.codeLookup?.code || "";
    if (mapCode && !ui.mapCode) $("map-code").value = ui.mapCode = mapCode;
    const activeService = mapCode ? { id: mapCode, name: `Billing code ${mapCode}`, clinics: true } : service;
    const cityZip = new Map();
    for (const c of clinics) for (const [z, city] of Object.entries(c.z || {})) if (city && !cityZip.has(city.toLowerCase()) && zips[z]) cityZip.set(city.toLowerCase(), z);
    const fallbackZip = Object.keys(zips)[0] || "";
    view({ plan, year, clinics, locked:careOnly, directoryOnly:careOnly && !mapCoverage.hidden, service: activeService, current: mapCode ? activeService : current, openClinics:ui.openClinics, directory:carrier(plan.carrier).find, yearNote:$("year-note").textContent,
      async prices() {
        const {paid, met} = mine();
        if (met > paid || !$("paid").validity.valid || !$("met").validity.valid ||
            renderProgress(design, mine(), service, ROW_NAMES, year + ":" + plan.id + ":" + mine().csr)) {
          throw new Error("Check your spending in Estimate care costs before comparing prices.");
        }
        if (mapCode) {
          const res = await codeReader.lookup(county, plan.id, year, mapCode);
          if (!res.found) return [];
          const rowKey = design.rules[guessBenefitRow(mapCode)] ? guessBenefitRow(mapCode) : "specialist";
          return res.rows.map(row => {
            const known = clinicByName.has(row.name) ? clinics[clinicByName.get(row.name)] : null;
            const city = row.city || "";
            const z = known?.z && Object.keys(known.z).length ? known.z : { [cityZip.get(city.toLowerCase()) || fallbackZip]: city || county };
            const clinic = known ? { ...known, z } : { n: row.name, c: city, z, p: "", h: false };
            const owe = E.claim(design, E.newYear(design, mine()), rowKey, row.minPrice).owe;
            return { clinic, owe, fee: 0, rate: { price: row.minPrice }, referral: row.referral, watch:codeWatch(plan,year,mapCode,row) };
          });
        }
        const table = await clinicPrices(service.id);
        const visits = await visitRates(service, plan);
        return table.flatMap(row => {
          const clinic = clinics[row[0]];
          const rate = rateFor(row, net(plan));
          if (!rate.price || rate.blueCard || clinic.ships) return [];
          const fee = clinic.h && service.hospital ? service.hospital.typical : 0;
          const owe = predict(service, rate.price, plan, design, mine(), fee, { visit: visits.get(row[0]) || 0 }).owe;
          return [{ clinic, owe, fee, rate, watch:clinicWatch(plan,year,service,clinic.n,rate), referral: covers(clinic.in, net(plan)) === "referral" }];
        });
      }
    });
    ui.openClinics = false;
  } catch (err) {
    console.error("Find care error:", err);
    $("map-count").textContent = "Find care couldn’t load. Refresh to try again.";
  }
}

const medicareDirectory='<a href="https://www.medicare.gov/care-compare/" target="_blank" rel="noreferrer">Medicare Care Compare ↗</a> · Local listings are unfiltered. Confirm assignment with the office.';
let medicareRates;
function medicareData() {
  return {rates:medicareRates,zip:state.zip,defaultLocality:county==="King"?"0240202":"0240299"};
}
function currentProgramYear(person) {
  if (medicareRates===undefined) {
    medicareRates=null;
    loadMedicare().then(rates=>{
      medicareRates=rates;
      drawHouseholdTotal();
      if(isMedicare(currentPerson()) && state.mode!=="find") drawMode();
    });
  }
  return medicareYear(person,items,medicareData(),personCompletedForYear(person,2027),chosenCash);
}

function drawProgram(program, person, place) {
  const estimating = state.mode === "have";
  const model = person.scenario ||= {};
  if(place?.kind==="pharmacies" && items.get(model.careId)?.group!=="rx") model.careId="rx_metformin";
  const selectedItem = estimating ? items.get(model.careId) || items.get(state.item) || items.get("pcp") : null;
  if (estimating) {
    if (selectedItem && state.item !== selectedItem.id) {
      state.item = selectedItem.id;
      resetCareSearch();
    }
    $("have").classList.remove("on-apple");
    $("eob").replaceChildren(program);
    drawHavePlanSummary(person);
    drawOptions("have");
    $("where").innerHTML = `<div class="panel"><h2>Where to go</h2>
      <p>${medicareDirectory}</p>
      <button type="button" class="btn secondary" data-program-find>Find care →</button></div>`;
  } else {
    $("my-plan").classList.remove("at-work", "on-apple");
    for (const id of ["uninsured-panel","workplace-benefits","market-plan-controls","saved-care","workplace-bar"]) $(id).hidden = true;
    $("my-benefits").replaceChildren(program);
    drawSelectedBanner(person);
    drawPlanChecklist(person);
    drawPlanYearEstimate(person);
  }
  save();
  const persist = () => {
    if (person.coverageSource === "age") person.coverageSource = "manual";
    if (estimating && selectedItem) person.scenario.careId = selectedItem.id;
    save();
    drawHouseholdTotal();
    if (state.mode === "plan") drawPlanYearEstimate(person);
  };
  showMedicare(program,person,medicareData(),selectedItem,persist,id=>{
    state.care[id]=Math.min(365,(state.care[id] || 0)+1);
    careExamples.edit(id,state.care[id]);
    persist();
  }, (it,checked)=>changeCash(person,it,checked));

}

function drawMode(place = null) {
  const blocked = careOnly && !careReady();
  document.body.classList.toggle("needs-coverage", blocked);
  $("coverage-required").hidden = !blocked;
  $("coverage-required").querySelector("a").hidden = !navigator.onLine;
  const program = $("program-panel");
  const special = isMedicare(currentPerson()) && !blocked;
  $("my-plan").before(program);
  program.hidden = !special || state.mode === "find";
  $("shop-different-plan").hidden = special;
  if (!special) $("my-plan").classList.remove("program-coverage");
  program.onchange = program.onclick = null;
  program.replaceChildren();
  if (blocked) return;
  if (currentPerson().coverage==="unresolved") {
    drawPeopleBar();
    for(const id of ["my-plan","choose","find","have"]) $(id).hidden=true;
    return;
  }
  if (!special && personAppleEligible() !== Boolean(ui.apple)) fillInputs();
  if (special) {
    ++drawToken;
    ++findToken;
    if (state.mode === "choose") state.mode = "plan";
  }
  if (careOnly && state.mode === "choose") state.mode = "have";
  if (!careOnly && state.mode === "plan" && !hasSelectedCoverage(currentPerson())) state.mode = "choose";
  if (careOnly) {
    const person = currentPerson();
    $("care-person").textContent = personLabel(person, state.people.indexOf(person)) + " · " + activePlanTitle(person);
  }
  const notice = document.querySelector(".workspace-notice");
  const banner = $("selected-plan-banner");
  const besideTabs = !careOnly && state.mode === "plan" && ["workplace", "none"].includes(currentPerson().coverage);
  notice.hidden = besideTabs;
  if (besideTabs) notice.after(banner);
  else $("enrollment-warning").before(banner);
  $("workspace")?.classList.toggle("is-choose", state.mode === "choose");
  $("workspace")?.classList.toggle("is-have", state.mode === "have");
  $("workspace")?.classList.toggle("is-find", state.mode === "find");
  if ($("place-types")) $("place-types").hidden = state.mode !== "find";
  if ($("guides")) $("guides").hidden = true;
  drawPeopleBar();
  drawModeTabs();
  for (const mode of ["have", "choose", "find"]) $(mode).hidden = state.mode !== mode;
  $("my-plan").hidden = state.mode !== "plan";
  if (special && state.mode !== "find") {
    $("my-plan").classList.add("program-coverage");
    return drawProgram(program, currentPerson(), place);
  }
  if (state.mode === "find") drawFind();
  else if (state.mode === "plan") drawPlan();
  else if (state.mode === "have") drawHave();
  else { drawKeep(); drawChoose(); }
}

function fillInputs() {
  const now = mine();
  const { plans } = books[state.year];
  for (const b of document.querySelectorAll("#year [data-year]")) b.setAttribute("aria-pressed", String(Number(b.dataset.year) === state.year));
  const person = currentPerson();
  const isAppleElig = careOnly ? person.selectedPlan?.kind === "apple" : personAppleEligible(person);
  const marketOpts = meta.carriers.filter((c) => plans.some((p) => p.carrier === c.id)).map((c) => `<optgroup label="${esc(c.full)}">${plans.filter((p) => p.carrier === c.id).sort((a, b) => a.name.localeCompare(b.name)).map((p) => `<option value="${p.id}">${esc(c.name)} ${esc(p.name)}${p.offExchange ? " (Off-exchange)" : ""}</option>`).join("")}</optgroup>`).join("");
  const ahOpts = appleOptions(appleHealth, county);
  $("plan").innerHTML = isAppleElig && ahOpts ? ahOpts : marketOpts;
  if (isAppleElig && !ui.apple && ahOpts) {
    const firstAh = $("plan").querySelector("option")?.value;
    if (firstAh) ui.apple = appleId(firstAh);
  } else if (!isAppleElig && ui.apple) {
    ui.apple = "";
  }
  $("plan").value = ui.apple ? appleValue(ui.apple) : now.plan;
  $("csr").value = now.csr;
  $("paid").value = now.paid || "";
  $("met").value = now.met ?? "";
  $("met-field").open = now.met !== null;
  if ($("zip")) $("zip").value = state.zip;
  $("ages").value = state.ages;
  $("income").value = state.income;
  $("size").min = String(state.people.length);
  $("size").placeholder = `Auto (${state.people.length})`;
  $("size").value = state.size > state.people.length ? String(state.size) : "";
  $("rewards").checked = state.rewards;
  $("video").checked = state.byVideo;
}

function wire() {
  $("person-coverage").insertAdjacentHTML("afterend", '<small id="program-hint" hidden></small>');
  $("my-plan").insertAdjacentHTML("beforebegin", '<section id="program-panel" hidden></section>');
  $("my-plan").addEventListener("click", event => {
    const person = currentPerson();
    if (!isMedicare(person) && !["none","workplace"].includes(person.coverage)) return;
    const id = event.target.closest("[data-price-item]")?.dataset.priceItem;
    if (items.has(id)) {
      if(isMedicare(person))person.scenario.careId = id;
      state.item = id;
      resetCareSearch();
      state.mode = "have";
      drawMode();
      document.querySelector(".modes").scrollIntoView({block:"start"});
    }
  });
  $("where").addEventListener("click", event => {
    if (event.target.closest("[data-program-find]")) {
      state.mode = "find";
      drawMode();
      document.querySelector(".modes").scrollIntoView({block:"start"});
    }
  });
  $("person-panel").insertAdjacentHTML("afterend", `
    <section id="coverage-required" class="panel" hidden>
      <h2>Set up offline care</h2>
      <p>Choose coverage for the people you want to save in the online calculator, or restore your saved file here.</p>
      <button class="btn" id="restore-coverage">Open offline setup</button>
      <a href="./" target="_blank" rel="noopener">Open online calculator ↗</a>
    </section>
    <div id="care-header"><strong id="care-person"></strong></div>`);
  $("my-benefits").insertAdjacentHTML("beforebegin", '<details id="saved-care" hidden></details>');
  if (careShortcut) document.title = "BenefitPredict · " + county + " County";
  $("restore-coverage").onclick = () => $("household-offline").click();
  const track = document.createElement("button");
  track.id = "track-household";
  track.type = "button";
  track.className = "link";
  track.textContent = "Track care →";
  $("care-header").append(track);
  track.onclick = trackCare;
  const drawActivePlanOrHave = () => {
    if (state.mode === "plan") drawPlan();
    else if (state.mode === "have") drawHave();
  };
  wireFamily(() => state, ui, drawChoose, mine, setMine, drawActivePlanOrHave);
  configureOptions();
  $("quality-year").onchange = qualityTable;
  $("eob").addEventListener("change", e => {
    if (e.target.id === "code-benefit" && ui.codeLookup) {
      ui.codeLookup.benefitRow = e.target.value;
      drawHave();
    }
  });
  $("eob").addEventListener("click", e => {
    const retryCode = e.target.closest("[data-r2-code]")?.dataset.r2Code;
    if (retryCode) { ui.codeLookup = null; startCodeLookup(retryCode); }
    if (e.target.closest("[data-rc-retry]")) { ui.rcRate = null; drawHave(); }
  });
  $("where").addEventListener("input", e => {
    if (e.target.id === "code-clinic-q" && ui.codeLookup) {
      ui.codeLookup.query = e.target.value;
      ui.codeLookup.more = 0;
      drawHave();
    }
  });
  $("where").addEventListener("click", e => {
    const pid = e.target.closest("[data-code-pid]")?.dataset.codePid;
    if (pid != null && ui.codeLookup) {
      const n = Number(pid);
      ui.codeLookup.pid = ui.codeLookup.pid === n ? null : n;
      drawHave();
      return;
    }
    if (e.target.closest("[data-code-more]") && ui.codeLookup) {
      ui.codeLookup.more += 25;
      drawHave();
    }
  });
  $("eob").addEventListener("submit", checkBill);
  $("eob").addEventListener("reset", e => { e.target.querySelector("[role=status]").textContent = ""; });
  $("guides").hidden = false;
  document.addEventListener("click", event => {
    if (event.target.closest("[data-retry-pdl]")) {
      pdlState = "idle";
      loadPdl(() => { if (state.mode === "have") drawHave(); else if (state.mode === "choose") drawChoose(); });
      if (state.mode === "have") drawHave();
      return;
    }
    if (event.target.closest("[data-open-map]")) {
      ui.openClinics = true;
      state.mode = "find";
      drawMode();
      document.querySelector("[data-mode=find]").focus();
      $("find").scrollIntoView();
      return;
    }
    const section = event.target.closest("[data-community]")?.dataset.community;
    if (section === "centers") return centerGuide(community,modal);
    if (section) return hospitalGuide(community,modal,section,household());
    const experience = event.target.closest("[data-experience]")?.dataset.experience;
    if (experience) {
      const plan = planById(experience);
      modal(planLabel(plan),cmsQualityPanel(marketplace,plan,2027));
      $("modal-content").querySelector("details").open = true;
      return;
    }
    if (event.target.closest("[data-appeal]")) showAppeals();
    const rules = event.target.closest("[data-drug-rules]");
    if (rules && !careOnly) showDrugRules(rules.dataset.drugRules);
    const button = event.target.closest("[data-guide]");
    if (button) showGuide(button.dataset.guide, button.dataset.forPlan, button.dataset.topic);
  });
  $("privacy").onclick = privacySettings;
  $("reset").onclick = () => {
    modal("Reset your estimates?", `<p>This clears both calculators and any details saved in this browser.</p><button class="btn" id="confirm-reset">Clear and start over</button>`);
    $("confirm-reset").onclick = () => {
      clearSavedHouseholds();
      history.replaceState(null, "", location.pathname);
      location.reload();
    };
  };
  document.querySelector(".modes").addEventListener("click", (e) => {
    const mode = e.target.closest("[data-mode]")?.dataset.mode;
    if (!mode) return;
    const person = currentPerson();
    if (
      mode === "find" &&
      state.mode === "choose" &&
      ui.rankedTop &&
      ui.rankedTop.personId === person.id &&
      !ui.userPickedPlans.get(person.id)?.manual &&
      !person.selectedPlan &&
      person.coverage === "market" &&
      !ui.apple
    ) {
      const targetYear = ui.rankedTop.year;
      const existing = mine(targetYear);
      state.year = targetYear;
      if (existing.plan !== ui.rankedTop.id) {
        setMine({ plan: ui.rankedTop.id, csr: ui.rankedTop.csr, firstVisits: [], visits: {}, rxDeductible: 0 }, targetYear);
      } else if (existing.csr !== ui.rankedTop.csr) {
        setMine({ csr: ui.rankedTop.csr }, targetYear);
      }
      ui.userPickedPlans.set(person.id, { plan: ui.rankedTop.id, year: targetYear, csr: ui.rankedTop.csr, manual: false });
      fillInputs();
    }
    state.mode = mode;
    drawMode();
  });
  function changePlan(id) {
    ui.apple = "";
    $("plan").value = id;
    setMine({ plan:id, firstVisits:[], visits:{}, rxDeductible:0 });
    $("year-note").textContent = "";
    if (!["standard","limits"].includes(myPlan().plan.csr)) {
      setMine({ csr:"" });
      $("csr").value = "";
    }
  }
  $("plan").addEventListener("change", e => {
    ui.apple = appleId(e.target.value);
    const person = currentPerson();
    if (!ui.apple) {
      changePlan(e.target.value);
      ui.userPickedPlans.set(person.id, { plan: e.target.value, year: state.year, csr: mine().csr || "", manual: true });
      if (person.selectedPlan) {
        person.selectedPlan = { kind: "market", id: e.target.value, year: state.year, csr: mine().csr || "" };
      }
    } else {
      $("year-note").textContent = "";
      if (person.selectedPlan) {
        person.selectedPlan = { kind: "apple", id: ui.apple };
      }
    }
    drawPeopleBar();
    drawModeTabs();
    drawActivePlanOrHave();
  });
  $("have-plan-summary").addEventListener("change", (e) => {
    if (e.target.id === "quick-plan") {
      $("plan").value = e.target.value;
      $("plan").dispatchEvent(new Event("change"));
    }
  });
  $("csr").addEventListener("change", (e) => { setMine({ csr: e.target.value, rxDeductible: 0, firstVisits: [] }); drawActivePlanOrHave(); });
  const dollars = (e) => Math.max(0, Number(e.target.value) || 0);
  $("paid").addEventListener("input", (e) => { setMine({ paid: dollars(e) }); drawActivePlanOrHave(); });
  $("met").addEventListener("input", (e) => { setMine({ met: e.target.value === "" ? null : dollars(e) }); drawActivePlanOrHave(); });
  $("my-plan").addEventListener("click", (e) => {
    if (e.target.closest("#mark-enrolled")) {
      const person = currentPerson();
      if (person.selectedPlan) {
        const planId = person.selectedPlan.id;
        const kind = person.selectedPlan.kind;
        for (const p of state.people) {
          if (p.selectedPlan?.kind === kind && p.selectedPlan?.id === planId) {
            p.selectedPlan.enrolled = true;
          }
        }
        drawSelectedBanner(person);
        save();
      }
      return;
    }
    const year = Number(e.target.closest("[data-year]")?.dataset.year);
    if (!year || year === state.year) return;
    changeYear(year);
    drawActivePlanOrHave();
    if (!$("year").contains(document.activeElement)) $("plan").focus();
  });
  $("plan-care-checklist").addEventListener("click", (e) => {
    const service = e.target.closest("[data-find-clinics]")?.dataset.findClinics;
    if (service) {
      openCareLocation("find", {type:"clinic",service});
      return;
    }
    const clAddBtn = e.target.closest("[data-cl-add]");
    if (clAddBtn) {
      const id = clAddBtn.dataset.clAdd;
      if (id && items.has(id)) {
        const person = currentPerson();
        state.care[id] = (state.care[id] || 0) + 1;
        person.care = { ...state.care };
        if ($("checklist-add-q")) $("checklist-add-q").value = "";
        drawPlanChecklist(person);
        drawPlanYearEstimate(person);
        drawHouseholdTotal();
        save();
        $("checklist-add-q")?.focus();
      }
      return;
    }
    const clStepBtn = e.target.closest("[data-cl-step]");
    if (clStepBtn) {
      const id = clStepBtn.dataset.clId;
      const delta = Number(clStepBtn.dataset.clStep);
      const person = currentPerson();
      const nextQty = (state.care[id] || 0) + delta;
      if (nextQty <= 0) {
        const comp = personCompletedMap(person, checklistYear(person));
        const prevItems = comp[id]?.items || [];
        const prevPaid = prevItems.reduce((a, x) => a + (x.cash ? 0 : Number(x?.paid) || 0), 0);
        adjustTrackedPaid(person, -prevPaid);
        delete state.care[id];
        delete comp[id];
      } else {
        state.care[id] = Math.min(365, nextQty);
        const comp = personCompletedMap(person, checklistYear(person));
        const curItems = comp[id]?.items;
        if (Array.isArray(curItems) && curItems.length > state.care[id]) {
          const removed = curItems.splice(state.care[id]);
          const removedPaid = removed.reduce((a, x) => a + (x.cash ? 0 : Number(x?.paid) || 0), 0);
          adjustTrackedPaid(person, -removedPaid);
          if (!curItems.length) delete comp[id];
        }
      }
      person.care = { ...state.care };
      drawPlan();
      drawHouseholdTotal();
      return;
    }
  });
  $("plan-care-checklist").addEventListener("change", (e) => {
    const person = currentPerson();
    const cashId = e.target.dataset.useCash;
    if (cashId) {
      if (!changeCash(person,items.get(cashId),e.target.checked)) e.target.checked=!e.target.checked;
      $("plan-care-checklist").querySelector(`[data-use-cash="${CSS.escape(cashId)}"]`)?.focus({preventScroll:true});
      return;
    }
    const comp = personCompletedMap(person, checklistYear(person));
    const checkId = e.target.dataset.checkDone;
    if (!checkId) return;
    const slotIdx = Number(e.target.dataset.checkIdx) || 0;
    const list = Array.isArray(comp[checkId]?.items) ? comp[checkId].items : [];
    if (e.target.checked) {
      const estPaid = estimateChecklistCost(person, checkId, 1);
      const cash = !!savedCash(person, items.get(checkId));
      list.push({ paid: estPaid, ...(cash ? {cash:true} : {}) });
      comp[checkId] = { items: list };
      if (!cash) adjustTrackedPaid(person, estPaid);
      drawPlanChecklist(person);
      drawPlanYearEstimate(person);
      drawHouseholdTotal();
      save();
      const input = $("plan-care-checklist").querySelector(`[data-check-paid="${checkId}"][data-check-idx="${list.length - 1}"]`);
      input?.focus();
      input?.select();
    } else {
      const removed = list.splice(Math.min(slotIdx, list.length - 1), 1)[0];
      const prevPaid = Number(removed?.paid) || 0;
      if (list.length) comp[checkId] = { items: list };
      else delete comp[checkId];
      if (!removed?.cash) adjustTrackedPaid(person, -prevPaid);
      drawPlan();
      drawHouseholdTotal();
    }
  });
  $("plan-care-checklist").addEventListener("input", (e) => {
    if (e.target.id === "checklist-add-q") {
      drawChecklistSearch(e.target.value);
      return;
    }
    const paidId = e.target.dataset.checkPaid;
    if (!paidId) return;
    const slotIdx = Number(e.target.dataset.checkIdx) || 0;
    const person = currentPerson();
    const list = personCompletedMap(person, checklistYear(person))?.[paidId]?.items;
    if (!Array.isArray(list) || !list[slotIdx]) return;
    const prev = Number(list[slotIdx].paid) || 0;
    const next = Math.max(0, Number(e.target.value) || 0);
    list[slotIdx].paid = isMedicare(person) && e.target.value === "" ? "" : next;
    const delta = next - prev;
    if (!list[slotIdx].cash) adjustTrackedPaid(person, delta);
    $("care-progress").innerHTML = careProgress(person).bar;
    drawPlanYearEstimate(person);
    drawHouseholdTotal();
    save();
  });
  $("go-estimate-costs").addEventListener("click", () => {
    state.mode = "have";
    drawMode();
    scrollTo({ top: 0, behavior: "smooth" });
  });
  $("have-plan-summary").addEventListener("click", (e) => {
    if (e.target.closest("[data-track-care]")) return trackCare();
    if (!careOnly && e.target.closest("[data-confirm-plan]")) {
      confirmEstimatePlan(currentPerson());
      drawMode();
      save();
      return;
    }
    if (!e.target.closest("[data-open-plan]")) return;
    state.mode = hasSelectedCoverage(currentPerson()) ? "plan" : "choose";
    drawMode();
    scrollTo({ top: 0, behavior: "smooth" });
  });
  function changeYear(year) {
    if (!year || year === state.year) return;
    state.year = year;
    if (!state.mine[year]) {
      // Start from the same plan if it's sold in both years, or the insurer's same-named one.
      const was = myPlan(year === 2026 ? 2027 : 2026).plan;
      const same = planById(was.id, year) || books[year].plans.find((p) => p.carrier === was.carrier && p.name === was.name);
      $("year-note").textContent = same ? "" : `${carrier(was.carrier).name} doesn't sell ${was.name} in ${localLabel} for ${year}. Choose a ${year} plan.`;
      if (same) setMine({ plan: same.id }, year);
    } else $("year-note").textContent = "";
    fillInputs();
  }
  $("map-year").onchange = e => {
    changeYear(Number(e.target.value));
    ui.userPickedPlans.set(currentPerson().id, { plan: myPlan().plan.id, year: state.year, csr: mine().csr || "", manual: true });
    drawFind();
  };
  $("map-plan").onchange = e => {
    changePlan(e.target.value);
    ui.userPickedPlans.set(currentPerson().id, { plan: e.target.value, year: state.year, csr: mine().csr || "", manual: true });
    drawFind();
  };
  $("map-care").onchange = e => {
    ui.userPickedCare = true;
    ui.codeLookup = null;
    ui.mapCode = "";
    $("map-code").value = "";
    state.item = e.target.value;
    state.clinic = null;
    resetCareSearch();
    drawFind();
  };
  function fillMapCodeList(val) {
    const dl = $("map-code-list");
    if (!dl) return;
    const matches = searchIndex(codeReader.getIndex(), val, { limit: 15 });
    dl.innerHTML = matches.map(m => {
      const label = cleanCodeGroupLabel(m.name);
      return `<option value="${esc(m.code)}${label ? ` · ${esc(label)}` : ""}"></option>`;
    }).join("");
  }
  $("map-code").oninput = e => {
    ui.mapCode = e.target.value;
    const val = ui.mapCode.trim();
    if (!val) ui.codeLookup = null;
    if (val.length >= 2) {
      if (!codeReader.getIndex()) codeReader.loadIndex().then(() => fillMapCodeList($("map-code").value.trim())).catch(() => {});
      else fillMapCodeList(val);
    }
    const code = parseMapCode(ui.mapCode);
    if (code || !val) drawFind();
  };
  $("map-zip").oninput = e => {
    state.zip = e.target.value.trim();
    if ($("zip")) $("zip").value = state.zip;
    if (!zips[state.zip]) ui.miles = "";
    save();
  };
  $("where").addEventListener("input", (e) => {
    if (e.target.id === "zip") {
      state.zip = e.target.value.trim();
      if (!zips[state.zip]) ui.miles = "";
      drawHave();
    }
  });
  $("eob").addEventListener("click", (e) => {
    const id = e.target.closest("[data-item]")?.dataset.item;
    if (!id) return;
    state.item = id;
    if (id === "combined_scopes") { state.clinic = null; resetCareSearch(); }
    else drawOptions("have");
    drawHave().then(() => { $("eob").setAttribute("tabindex", "-1"); $("eob").focus({ preventScroll: true }); });
  });
  $("where").addEventListener("input", (e) => { if (e.target.id === "clinic-q") { ui.clinicQuery = e.target.value; ui.moreClinics = 0; drawHave(); } });
  $("where").addEventListener("change", (e) => {
    if (e.target.id === "bluecard") { state.blueCard = e.target.checked; drawHave().then(() => $("bluecard")?.focus()); }
    if (e.target.id === "miles") { ui.miles = e.target.value; drawHave(); }
    if (e.target.id === "tier") { if (e.target.value) state.tier[tierKey(state.item)] = Number(e.target.value); else delete state.tier[tierKey(state.item)]; drawHave().then(() => $("tier").focus()); }
  });
  $("where").addEventListener("click", (e) => {
    if (e.target.closest("[data-view-estimate]")) {
      const estimate = $("eob");
      estimate.setAttribute("tabindex", "-1");
      estimate.focus({ preventScroll: true });
      estimate.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
      return;
    }
    const button = e.target.closest("[data-clinic]");
    if (button) {
      const i = Number(button.dataset.clinic);
      const top = button.getBoundingClientRect().top;
      state.clinic = state.clinic === clinics[i].n ? null : clinics[i].n;
      drawHave().then(() => {
        const row = $("where").querySelector(`[data-clinic="${i}"]`);
        if (!row || state.mode !== "have") return;
        if (!state.clinic) row.insertAdjacentHTML("afterend", clinicFeedback(false));
        // The estimate and the previously selected row can both change height.
        row.focus({ preventScroll: true });
        scrollBy({ top: row.getBoundingClientRect().top - top, behavior: "instant" });
        row.nextElementSibling.scrollIntoView({ block: "nearest", behavior: "instant" });
      });
      return;
    }
    if (e.target.closest("[data-more]")) { ui.moreClinics += 24; drawHave(); }
    if (e.target.closest("[data-retry]")) drawHave();
  });

  $("ages").addEventListener("input", (e) => {
    state.ages = e.target.value;
    const parsed = parseAges(state.ages);
    if (parsed?.length) {
      state.people = cleanPeople(null, state.ages);
      state.activePersonId = state.people[0].id;
    }
    const n = state.people.length;
    if (n > state.size) { state.size = n; $("size").value = n; }
    drawPeopleBar();
    drawChoose();
  });
  $("income").addEventListener("input", (e) => {
    state.income = e.target.value;
    drawPeopleBar();
    drawModeTabs();
    if (state.mode === "choose") drawChoose();
    else if (state.mode === "plan") { fillInputs(); drawPlan(); }
    else if (state.mode === "have") { fillInputs(); drawHave(); }
  });
  $("size").addEventListener("input", (e) => {
    const raw = e.target.value.trim();
    state.size = raw === "" ? state.people.length : Math.min(12, Math.max(1, Number(raw) || 1));
    drawPeopleBar();
    drawModeTabs();
    if (state.mode === "choose") drawChoose();
    else if (state.mode === "plan") { fillInputs(); drawPlan(); }
    else if (state.mode === "have") { fillInputs(); drawHave(); }
  });
  // People tabs & active person controls
  const refreshActivePerson = (switchToPlan = false) => {
    syncFromPeople();
    applyActivePersonPlan();
    if (switchToPlan) state.mode = "plan";
    fillInputs();
    drawMode();
  };
  let lastRemovedPerson = null;
  let undoTimer = null;
  const hideUndoToast = () => {
    const t = $("undo-person-toast");
    if (t) { t.hidden = true; t.innerHTML = ""; }
    if (undoTimer) { clearTimeout(undoTimer); undoTimer = null; }
  };
  const removePersonById = (pid) => {
    if (state.people.length <= 1) return;
    saveActivePersonCare();
    const prevLen = state.people.length;
    const idx = state.people.findIndex(p => p.id === pid);
    if (idx < 0) return;
    const removed = state.people[idx];
    const label = personLabel(removed, idx);
    lastRemovedPerson = { person: JSON.parse(JSON.stringify(removed)), idx };
    state.people.splice(idx, 1);
    if (Number(state.size) === prevLen) state.size = state.people.length;
    if (state.activePersonId === pid) {
      state.activePersonId = state.people[Math.max(0, idx - 1)].id;
    }
    loadActivePersonCare();
    ui.rcSearch = { loading: false, results: [], error: "", query: "" };
    ui.rcRate = null;
    drawOptions("choose");
    refreshActivePerson(false);
    const toast = $("undo-person-toast");
    if (toast) {
      toast.innerHTML = `<span>Removed <strong>${esc(label)}</strong>.</span> <button type="button" class="link" data-undo-remove="1">Undo</button> <button type="button" class="undo-dismiss" data-undo-dismiss="1" aria-label="Dismiss">×</button>`;
      toast.hidden = false;
      if (undoTimer) clearTimeout(undoTimer);
      undoTimer = setTimeout(hideUndoToast, 10000);
    }
  };
  $("undo-person-toast")?.addEventListener("click", (e) => {
    if (e.target.closest("[data-undo-dismiss]")) { hideUndoToast(); return; }
    if (e.target.closest("[data-undo-remove]") && lastRemovedPerson) {
      const { person: restored, idx } = lastRemovedPerson;
      lastRemovedPerson = null;
      hideUndoToast();
      saveActivePersonCare();
      const prevLen = state.people.length;
      state.people.splice(Math.min(idx, state.people.length), 0, restored);
      state.activePersonId = restored.id;
      loadActivePersonCare();
      if (Number(state.size) === prevLen || state.people.length > state.size) state.size = Math.min(12, state.people.length);
      drawOptions("choose");
      refreshActivePerson(false);
    }
  });
  $("people-tabs").addEventListener("keydown", (e) => {
    const removeBtn = e.target.closest("[data-tab-remove]");
    if (removeBtn && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      e.stopPropagation();
      removePersonById(removeBtn.dataset.tabRemove);
    }
  });
  $("people-tabs").addEventListener("click", (e) => {
    const removeBtn = e.target.closest("[data-tab-remove]");
    if (removeBtn) {
      e.stopPropagation();
      e.preventDefault();
      removePersonById(removeBtn.dataset.tabRemove);
      return;
    }
    let id = e.target.closest("[data-person]")?.dataset.person;
    if (!id) {
      const group = e.target.closest("[data-group-first]");
      if (group && !group.classList.contains("group-active")) {
        id = group.dataset.groupFirst;
      }
    }
    if (!id || id === state.activePersonId) return;
    saveActivePersonCare();
    state.activePersonId = id;
    loadActivePersonCare();
    ui.rcSearch = { loading: false, results: [], error: "", query: "" };
    ui.rcRate = null;
    applyActivePersonPlan();
    const person = currentPerson();
    if (hasSelectedCoverage(person) && state.mode === "choose") state.mode = "plan";
    else if (!hasSelectedCoverage(person) && state.mode === "plan") state.mode = "choose";
    fillInputs();
    drawOptions("choose");
    drawMode();
  });
  $("toggle-hero")?.addEventListener("click", () => {
    const hero = $("calculator-hero");
    const btn = $("toggle-hero");
    if (!hero || !btn) return;
    const collapsed = hero.classList.toggle("is-collapsed");
    btn.setAttribute("aria-expanded", String(!collapsed));
    btn.textContent = collapsed ? "Expand banner ▾" : "Collapse banner ▴";
  });
  $("open-wizard").addEventListener("click", () => {
    saveActivePersonCare();
    // The wizard updates live people even if the user closes it early.
    $("modal").addEventListener("close", drawMode, {once:true});
    openGuidedWizard({
      state,
      items,
      modal,
      onUpdate: () => {
        syncFromPeople();
        loadActivePersonCare();
        applyActivePersonPlan();
        fillInputs();
        drawPeopleBar();
        drawModeTabs();
      },
      onFinish: () => {
        syncFromPeople();
        loadActivePersonCare();
        applyActivePersonPlan();
        const active = currentPerson();
        state.mode = hasSelectedCoverage(active) ? "plan" : "choose";
        fillInputs();
        drawOptions("choose");
        drawMode();
        scrollTo({ top: 0, behavior: "smooth" });
      },
    });
  });
  $("add-person").addEventListener("click", () => {
    if (state.people.length >= 12) return;
    saveActivePersonCare();
    const prevLen = state.people.length;
    const next = createPerson({ id: `p${Date.now().toString(36)}${state.people.length}`, age: 35, care: { ...quick["Mostly healthy"] }, keep: [] }, state.people.length);
    state.people.push(next);
    state.activePersonId = next.id;
    loadActivePersonCare();
    if (Number(state.size) === prevLen || state.people.length > state.size) state.size = Math.min(12, state.people.length);
    ui.rcSearch = { loading: false, results: [], error: "", query: "" };
    ui.rcRate = null;
    drawOptions("choose");
    refreshActivePerson(false);
    $("person-name").focus();
  });
  $("remove-person").addEventListener("click", () => {
    removePersonById(state.activePersonId);
  });
  $("person-name").addEventListener("input", (e) => {
    currentPerson().name = e.target.value.slice(0, 40);
    updatePersonSectionHeaders();
    drawPeopleBar();
    if (isMedicare(currentPerson())) return save();
    if (state.mode === "plan") drawSelectedBanner(currentPerson());
    else if (state.mode === "have") drawHavePlanSummary(currentPerson());
    save();
  });
  $("person-age").addEventListener("input", (e) => {
    const val = e.target.value.trim();
    if (val === "") return;
    const age = Math.max(0, Math.min(120, Math.floor(Number(val) || 0)));
    const person = currentPerson();
    person.age = age;
    if (age < 19) person.pregnant = "none";
    if (applyAgeDefault(person)) {
      ui.apple = "";
      state.mode = person.coverage === "market" ? "choose" : "plan";
      refreshActivePerson();
      return;
    }
    syncFromPeople();
    drawPeopleBar();
    if (state.mode === "choose") drawChoose();
    else save();
  });
  $("person-coverage").addEventListener("click", e => chooseCoverage(e.target.closest("[data-cov]")?.dataset.cov));
  $("person-coverage").addEventListener("change", e => chooseCoverage(e.target.value));
  function chooseCoverage(cov) {
    if (!cov) return;
    const person = currentPerson();
    if (cov === "appleMember" && person.selectedPlan?.kind === "apple") return;
    chooseForPerson(person, cov);
    if (cov === "appleMember") state.mode = "choose";
    ui.apple = "";
    ui.rcRate = null;
    refreshActivePerson(person.coverage !== "market");
  }
  $("person-pregnant").addEventListener("change", (e) => {
    const person = currentPerson();
    if (person.age < 19) return;
    person.pregnant = e.target.checked ? ($("person-pregnant-when").value === "ended" ? "ended" : "now") : "none";
    syncFromPeople();
    drawPeopleBar();
    if (state.mode === "choose") drawChoose();
    else save();
  });
  $("person-pregnant-when").addEventListener("change", (e) => {
    const person = currentPerson();
    if (person.age < 19 || person.pregnant === "none") return;
    person.pregnant = e.target.value === "ended" ? "ended" : "now";
    syncFromPeople();
    drawPeopleBar();
    if (state.mode === "choose") drawChoose();
    else save();
  });
  async function runWorkplaceSearch() {
    const q = $("rc-query").value.trim();
    if (!navigator.onLine) {
      ui.rcSearch = {loading:false, results:[], error:"Connect to the internet to search for a new workplace plan.", query:q};
      drawPeopleBar();
      return;
    }
    if (q.length < 2) {
      ui.rcSearch = { loading: false, results: [], error: "Enter at least 2 characters to search RateCommons.", query: q };
      drawPeopleBar();
      return;
    }
    ui.rcSearch = { loading: true, results: [], error: "", query: q };
    drawPeopleBar();
    const res = await findWorkplacePlans(q);
    ui.rcSearch = { loading: false, results: res.plans, error: res.error, query: q };
    drawPeopleBar();
  }
  $("rc-search").addEventListener("click", runWorkplaceSearch);
  $("rc-query").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runWorkplaceSearch(); } });
  $("rc-results").addEventListener("click", (e) => {
    const idx = e.target.closest("[data-rc-pick]")?.dataset.rcPick;
    if (idx == null) return;
    const picked = ui.rcSearch.results[Number(idx)];
    if (!picked) return;
    const person = currentPerson();
    person.workplace = picked;
    ui.rcSearch = { loading: false, results: [], error: "", query: "" };
    ui.rcRate = null;
    $("rc-query").value = "";
    refreshActivePerson(true);
  });
  $("rc-selected").addEventListener("click", (e) => {
    if (!e.target.closest("#rc-clear")) return;
    currentPerson().workplace = null;
    ui.rcRate = null;
    drawPeopleBar();
    drawModeTabs();
    drawActivePlanOrHave();
    $("rc-query").focus();
  });
  $("workplace-benefits").insertAdjacentHTML("beforeend", `
    <label for="wp-annual">2027 annual household contribution ($)</label>
    <input id="wp-annual" type="number" min="0" max="99999999" step="0.01" inputmode="decimal" placeholder="Optional">
    <p class="small">Include this person's full year of premiums and care. Count a shared premium only once.</p>`);
  $("wp-annual").oninput = ({target}) => {
    const p = currentPerson();
    p.workplaceBenefits = {...p.workplaceBenefits, annual: target.validity.valid ? target.value : ""};
    save();
    drawHouseholdTotal();
  };
  for (const [id, key] of [["wp-deductible", "deductible"], ["wp-coinsurance", "coinsurance"], ["wp-oop", "oopMax"], ["wp-copay", "copay"]]) {
    $(id).addEventListener("input", (e) => {
      const person = currentPerson();
      person.workplaceBenefits = { ...person.workplaceBenefits, [key]: e.target.value === "" ? "" : Math.max(0, Number(e.target.value) || 0) };
      drawActivePlanOrHave();
    });
  }
  $("shop-different-plan").addEventListener("click", () => {
    const person = currentPerson();
    if (person.coverage !== "market") {
      chooseForPerson(person, "market");
      syncFromPeople();
    }
    state.mode = "choose";
    drawMode();
    scrollTo({ top: 0, behavior: "smooth" });
  });
  $("rewards").addEventListener("change", (e) => { state.rewards = e.target.checked; drawChoose(); });
  $("video").addEventListener("change", (e) => { state.byVideo = e.target.checked; drawChoose(); });
  $("review-pregnancy").onclick = () => {
    const adult = state.people.find(p => p.age >= 19);
    if (adult) {
      state.activePersonId = adult.id;
      drawPeopleBar();
      $("person-pregnant").focus({ preventScroll: true });
      $("household-bar").scrollIntoView({ block: "center" });
    }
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
  $("plans").addEventListener("toggle", (e) => {
    if (e.target.classList?.contains("travel-disclosure")) {
      ui.travelOpen = e.target.open;
    }
  }, true);
  $("plans").addEventListener("change", (e) => {
    if (e.target.id === "travel" && e.target.value) return changeTravel([...state.travel, e.target.value]);
    const id = e.target.dataset.select;
    if (id) {
      if (e.target.checked) selected.add(id); else selected.delete(id);
      updateSelection();
    }
    if (["sort", "metal", "market", "level", "insurer", "hsaOnly"].includes(e.target.id)) {
      const { id } = e.target;
      state[id] = id === "hsaOnly" ? e.target.checked : e.target.value;
      drawChoose();
      $(id).focus();
    }
  });
  $("plans").addEventListener("click", async (e) => {
    if (e.target.id === "clear-company-hsa") {
      state.insurer = "";
      state.market = "";
      state.hsaOnly = false;
      drawChoose();
      $("insurer").focus();
      return;
    }
    if (e.target.closest("[data-clear-travel]")) return changeTravel([]);
    const removeState = e.target.closest("[data-remove-state]")?.dataset.removeState;
    if (removeState) return changeTravel(state.travel.filter(code => code !== removeState));
    const chooseGroup = e.target.closest("[data-choose-group]")?.dataset.chooseGroup;
    if (chooseGroup) {
      ui.chooseGroup = chooseGroup;
      drawChoose();
      return;
    }
    if (e.target.closest("[data-back-to-plan]")) {
      state.mode = "plan";
      drawMode();
      scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    const selfPay = e.target.closest("[data-use-uninsured]");
    if (selfPay) {
      const targets = selfPay.dataset.useUninsured === "all"
        ? state.people.filter(p => p.coverage === "market" && !personAppleEligible(p))
        : [currentPerson()];
      for (const person of targets) {
        person.coverage = "none";
        person.selectedPlan = null;
      }
      ui.apple = "";
      syncFromPeople();
      state.mode = "plan";
      fillInputs();
      drawMode();
      scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    if (e.target.closest("#switch-to-market")) {
      chooseForPerson(currentPerson(), "market");
      syncFromPeople();
      drawMode();
      return;
    }
    const useApple = e.target.closest("[data-use-apple]")?.dataset.useApple;
    if (useApple && applePlan(appleHealth, county, useApple)) {
      const appleMembers = state.people.filter(p => p.coverage === "market" && personAppleEligible(p));
      const targets = appleMembers.length ? appleMembers : [currentPerson()];
      for (const p of targets) {
        p.coverage = "market";
        p.selectedPlan = { kind: "apple", id: useApple };
      }
      ui.apple = useApple;
      state.clinic = null; state.mode = "plan";
      const first = Object.keys(state.care)[0];
      if (first) state.item = first;
      ui.query.have = $("have-q").value = ui.clinicQuery = "";
      ui.group.have = items.get(state.item).group;
      ui.moreClinics = 0;
      $("year-note").textContent = "";
      syncFromPeople();
      fillInputs(); drawOptions("have"); drawMode();
      scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    const useAll = e.target.closest("[data-use-all]")?.dataset.useAll;
    const use = useAll || e.target.closest("[data-use]")?.dataset.use;
    if (use) {
      const { csr } = E.financialHelp(book.plans, household());
      state.year = 2027;
      const savings = ["standard", "limits"].includes(planById(use).csr) && csr ? String(csr) : "";
      if (mine().plan !== use || String(mine().csr) !== savings) {
        setMine({ plan: use, firstVisits: [], visits: {}, rxDeductible: 0, csr: savings, paid: 0, met: null });
      }
      const marketMembers = state.people.filter(p => p.coverage === "market" && !personAppleEligible(p));
      const targets = useAll && marketMembers.length ? marketMembers : [currentPerson()];
      for (const p of targets) {
        p.coverage = "market";
        p.selectedPlan = { kind: "market", id: use, year: 2027, csr: savings };
      }
      ui.apple = "";
      state.clinic = null; state.mode = "plan";
      const first = Object.keys(state.care)[0];
      if (first) state.item = first;
      ui.query.have = $("have-q").value = ui.clinicQuery = "";
      ui.group.have = items.get(state.item).group;
      ui.moreClinics = 0;
      $("year-note").textContent = "";
      syncFromPeople();
      fillInputs(); drawOptions("have"); drawMode();
      scrollTo({ top: 0, behavior: "smooth" });
    }
    if (e.target.closest("#toggle-filters")) {
      ui.filtersOpen = !ui.filtersOpen;
      drawChoose();
      $("toggle-filters")?.focus();
      return;
    }
    if (e.target.id === "toggle-stores") {
      state.listedOnly = !state.listedOnly;
      state.includeFinders = false;
      drawStores();
      drawChoose();
      $("toggle-stores")?.focus();
    }
    if (e.target.closest("[data-all]")) { ui.morePlans = true; drawChoose(); }
    const priority = e.target.closest("[data-priority]")?.dataset.priority;
    if (priority) { state.sort = priority; drawChoose(); $("plans").scrollIntoView(); }
    if (e.target.id === "top-plans") comparePlans(ranked.slice(0,3));
    if (e.target.id === "renew") comparePlans(selected.size >= 2 ? ranked.filter(r => selected.has(r.plan.id)) : ranked.slice(0,3), true);
    if (e.target.id === "compare") comparePlans();
    if (e.target.id === "share") sharePlans();
  });
}

let pricesLoaded = false;
try {
  let clinicRows, identity, scenarios, offExchange;
  [books, care, clinicRows, zips, meta, pharmacies, finders, areas, leads, complaints, marketplace, community, hospitalRates, identity, scenarios, appleHealth, offExchange, cashPrices] = await Promise.all([
    ...["plans", "services", "clinics", "zips", "meta"].map(load),
    load("pharmacies").catch(() => null),
    load("pharmacy-finders").catch(() => null),
    load("areas").catch(() => null),
    load("area-leads").catch(() => null),
    load("complaints").catch(() => null),
    ...["marketplace", "community", "hospital-prices", "rx-identity", "meps"].map(name => load(name).catch(() => null)),
    waJson("apple-health/plans.json").catch(() => null),
    waJson("data/off-exchange.json").catch(() => null),
    waJson("data/cash-prices.json").catch(() => null),
  ]);
  pricesLoaded = true;
  if (cashPrices?.drugs) {
    for (const d of care.drugs || []) {
      const extra = cashPrices.drugs[d.id];
      if (extra && !d.cash) {
        d.cash = extra.cash;
        d.cash_url = extra.url;
      }
    }
  }

  baseCarrierCount = meta.carriers.length;
  if (offExchange) {
    const addedCarriers = new Set();
    for (const y of [2026, 2027]) {
      const src = offExchange[y];
      const target = books[y];
      if (!src || !target) continue;
      const seen = new Set(target.plans.map(p => p.id));
      for (const rawPlan of src.plans || []) {
        if (seen.has(rawPlan.id)) continue;
        const area = Object.values(rawPlan.areas || {}).find(a => a.counties.includes(county));
        if (!area) continue;
        const { areas: _areas, ...rest } = rawPlan;
        target.plans.push({ ...rest, premiums: area.premiums });
        if (src.designs?.[rest.design] && !target.designs[rest.design]) {
          target.designs[rest.design] = src.designs[rest.design];
        }
        addedCarriers.add(rest.carrier);
      }
    }
    const haveCarrier = new Set(meta.carriers.map(c => c.id));
    for (const id of addedCarriers) {
      if (!haveCarrier.has(id) && offExchange.carriers?.[id]) {
        meta.carriers.push({ id, ...offExchange.carriers[id] });
      }
    }
  }

  for (const s of pharmacies?.rows || []) s.finders = finders?.matches[storeKey(s)];
  stores = new Map((pharmacies?.rows || []).map(s => [storeKey(s), s]));
  book = books[2027]; // the only year still for sale
  destinations = travelDestinations(areas, book.plans, 2027);
  clinics = clinicRows;
  clinicByName = new Map(clinics.map((c, i) => [c.n, i]));
  carrierIndex = Object.fromEntries(meta.carriers.map((c, i) => [c.id, i]));
  for (const extra of extraServices) {
    if (!care.services.some((s) => s.id === extra.id)) care.services.push(extra);
  }
  // Normalize legacy curated terminology without altering frozen snapshot JSON files.
  for (const svc of care.services) {
    if (svc.id === "freeze" && (svc.codes || []).includes("17000")) {
      svc.name = "Premalignant skin spot freeze";
      svc.words = String(svc.words || "").replace(/\b(?:wart|warts)\b/gi, "").trim();
    }
  }
  items = new Map([...care.services, ...care.drugs].map((it) => [it.id, it]));
  for (const it of items.values()) it.cashExample = cashExample(it,countySlug,hospitalRates,cashPrices);
  curatedCodes = new Set(care.services.filter(s => s.codes?.length === 1).map(s => s.codes[0]));
  // In-office procedures are billed on top of the visit they happen during: the visit at its own copay.
  const office = (id) => items.has(id) ? { id, row: items.get(id).benefit, price: items.get(id).price, name: items.get(id).name } : null;
  for (const it of care.services) {
    const at = it.visit && office(it.visit);
    if (!at) continue;
    Object.assign(it, { visitRow: at.row, visitPrice: at.price, visitName: at.name });
    if (it.alt) it.altVisit = office(it.alt);
  }
  care.identity = identity;
  installScenarios(scenarios);
  for (const it of care.drugs) {
    if (it.twin && identity?.drugs?.[it.id]?.equivalent === it.twin) it.twinItem = items.get(it.twin);
  }
  const fromLink = !careOnly && /^#%7b/i.test(location.hash);
  temporaryLink = fromLink;
  let raw = null;
  remember = savingAllowed();
  if ((standalone || appOnly) && remember) {
    try {
      imported = sessionStorage.getItem(STORE + '.imported') === '1';
      sessionStorage.removeItem(STORE + '.imported');
    } catch { /* Household storage may be unavailable. */ }
  }
  if (installPayload && standalone && careShortcut && !appOnly && remember) {
    try {
      imported = await receiveInstall(installPayload, {store:STORE, downloadStore, remembering}, reason => { installIssue = reason; });
    } catch { /* An expired or unsupported handoff opens file import. */ }
    remember = savingAllowed();
  }
  installPayload = '';
  if (fromLink) {
    try { raw = JSON.parse(decodeURIComponent(location.hash.slice(1))); } catch { /* use defaults */ }
    history.replaceState(null, "", location.pathname);
  } else if (remember) {
    try { raw = JSON.parse(localStorage.getItem(STORE)); } catch { /* storage unavailable */ }
  }
  const localSave = remember && !fromLink;
  restore(raw, localSave);
  await revalidateDoctors();
  if (doctors) loadPractices();
  $("demo").hidden = Boolean(raw && !raw.demo);
  if (raw?.demo) $("demo").textContent = "Example household. ";
  careExamples = restoreExamples(state.care, localSave ? raw?.grouping : null);
  loadActivePersonCare();
  // Only restore sensitive answers from local storage, never from a URL.
  if (localSave && typeof raw?.pregnancy?.ended === "boolean") {
    ui.pregnant = true;
    ui.pregnancyEnded = raw.pregnancy.ended;
    ui.pregnantAge = raw.pregnancy.age;
  }
  if (raw?.keepAll === false) ui.keepAll = false;
  if (localSave && typeof raw?.apple === "string" && applePlan(appleHealth, county, raw.apple)) ui.apple = raw.apple;
  ui.group.have = items.get(state.item).group;
  $("status").hidden = true;
  applyActivePersonPlan();
  activateCareView();
  const updated = await resumeUpdate();
  if (careOnly && !updated) state.mode = "have";
  fillInputs(); drawPicker("have"); drawPicker("choose"); drawAbout(); wire(); drawMode();
  firstLaunch(careReady(), imported, installIssue);
  if (document.body.classList.contains("household-app") && raw && localSave) $("toggle-hero").click();
  window.addEventListener("storage", e => {
    if (e.key === OPT_OUT || e.key === null) remember = savingAllowed();
    if (!remember || e.key === null || (e.key === rateStore && !e.newValue)) requestedRates.clear();
  });
  for (const event of ["online", "offline"]) window.addEventListener(event, () => {
    const next = Boolean(launchedApp || !navigator.onLine);
    if (careOnly !== next) {
      if ($("modal").open) $("modal").close();
      careOnly = next;
      activateCareView();
      fillInputs();
      drawMode();
    } else if (state.mode === "have" && currentPerson().coverage === "workplace") drawHave();
  });
  window.addEventListener("hashchange", showPage);
  showPage();
} catch (err) {
  console.error(err);
  $("status").hidden = false;
  const message = pricesLoaded ? "The calculator couldn’t start. Reload to try again." : "Prices didn’t load. Check your connection.";
  $("status").innerHTML = message + ' <button class="link">Try again</button>';
  $("status").querySelector("button").onclick = () => location.reload();
}

function modal(title, html) {
  $("modal-title").textContent = title;
  $("modal-content").innerHTML = html;
  $("modal").showModal();
  $("modal").scrollTop = 0;
}

function drawAppealHelp(root, initial = "medical") {
  const { plan, design } = myPlan();
  const label = planLabel(plan) + " · " + state.year;
  const doc = appealDocument(plan, state.year, design, marketplace);
  const benefitLink = doc ? [doc.label, doc.url] : documentAccess[plan.carrier];
  const link = (text, url) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)} ↗</a>`;
  root.innerHTML = `<div class="saving-tip">
      <strong>${esc(label)}</strong><br>
      ${[benefitLink && link(...benefitLink), care.lists[plan.drugs] && link("Drug list", care.lists[plan.drugs])].filter(Boolean).join(" · ")}
      <p class="small">Use the policy in effect on the date of care. ${!doc ? "We don’t have this plan’s own benefit document. " : ""}Get the full policy or Evidence of Coverage from your insurer’s member portal or the number on your card. Check your exact benefit version, limits and exclusions before quoting it.</p>
    </div>
    <p>Quote the section and page that support your request. Explain how your records meet each requirement and what you want corrected. Cite a law only if it fits the facts.</p>
    <label>What are you disputing?
      <select>${Object.entries(appealIssues).map(([id, issue]) => `<option value="${id}">${esc(issue.label)}</option>`).join("")}</select>
    </label>
    <div class="appeal-evidence" aria-live="polite"></div>
    <details class="topic"><summary>Sample appeal letter</summary>
      <p class="small">Copy this into a private document. Replace the brackets, remove anything that doesn’t apply and use your insurer’s required form or secure channel.</p>
      <textarea readonly rows="10" aria-label="Sample appeal letter"></textarea>
      <button type="button" class="btn">Copy letter</button> <span role="status"></span>
    </details>`;
  const picker = root.querySelector("select");
  const field = root.querySelector("textarea");
  const status = root.querySelector('[role="status"]');
  picker.value = initial;
  function update() {
    const issue = appealIssues[picker.value];
    root.querySelector(".appeal-evidence").innerHTML = `<p>${esc(issue.evidence)}</p>
      ${issue.laws.map(([name,url]) => link(name,url)).join(" · ")}`;
    field.value = appealLetter(label, picker.value);
    status.textContent = "";
  }
  picker.onchange = update;
  root.querySelector("button").onclick = () => copyText(field, status);
  update();
}

function showAppeals() {
  const { plan } = myPlan();
  const route = appealRoute(plan, state.year);
  const link = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${esc(label)} ↗</a>`;
  modal("Bill corrections and appeals", `<div class="guide appeal-guide">
    <p>Coverage depends on the plan in effect on the service date. A difference from this estimate alone doesn’t mean the bill is wrong.</p>
    <div class="guide-note">
      <b>${esc(planLabel(plan))} · ${state.year}</b>
      <p>${esc(route?.instructions || "Follow the filing instructions on your denial notice or call the member number on your insurance card.")}</p>
      ${route?.booklet ? `<p>Internal appeal deadline · <b>${route.deadlineDays} days</b> from receipt of the original adverse decision.</p>` : ""}
      ${route ? link(route.url, route.label) : ""}
      ${route?.booklet ? `<p>${link(route.booklet, "Your plan’s appeal instructions (PDF)")}</p>` : ""}
    </div>
    <p class="small">The insurer’s notice lists deadlines. Expedited review may have different timing.</p>
    <h3>What happened?</h3>
    <details class="topic"><summary>The bill has a mistake or looks too high</summary>
      <p>An itemized bill shows service dates, codes and quantities. An explanation of benefits (EOB) shows how the insurer processed the claim.</p>
      ${link("https://www.cms.gov/initiatives/your-patient-rights/medical-bill-rights/get-help/guides-resources/check-your-bill-errors", "Federal bill checklist")}
    </details>
    <details class="topic"><summary>My insurer denied care, a drug or payment</summary>
      <p>A denial notice identifies the reason for a decision and the insurer’s review process.</p>
      <div id="dialog-appeal"></div>
      ${link("https://www.insurance.wa.gov/insurance-resources/health-insurance/appealing-health-insurance-denial/how-appeal-health-insurance-denial", "Washington appeal guide")}
    </details>
    <details class="topic"><summary>I got a surprise out-of-network bill</summary>
      <p>Washington and federal billing protections may apply to emergency care and certain services at in-network facilities.</p>
      ${link("https://www.insurance.wa.gov/insurance-resources/health-insurance/how-health-insurance-works/what-consumers-need-know-about-surprise-or-balance-billing", "Washington surprise billing protections")}
    </details>
    <details class="topic"><summary>My appeal failed or the insurer isn’t responding</summary>
      <p>Final notices may include external review eligibility and deadlines.</p>
      ${link("https://www.healthcare.gov/using-marketplace-coverage/appealing-insurance-company-decisions/", "External and urgent reviews")}
      <p>Washington’s insurance commissioner accepts complaints. Complaint and appeal processes are separate.</p>
      ${link("https://www.insurance.wa.gov/complaints-appeals-fraud/complaints/file-complaint-or-check-your-complaint-status", "File a Washington insurance complaint")}
    </details>
    <p class="small muted">Send claim details only through official channels. Never post medical or insurance information in a public site report.</p>
  </div>`);
  drawAppealHelp($("dialog-appeal"), "medical");
}

function privacySettings() {
  const savingNow = !temporaryLink && remember && savingAllowed();
  modal("Your privacy", `<p>Washington marketplace, Apple Health, and hospital cash estimates run in this browser. Clinic prices download together, so the request doesn’t name the service. Its host can log file requests and IP addresses.</p>
    <p>Optional workplace plan searches and rate lookups only contact <a href="https://www.ratecommons.org" target="_blank" rel="noopener noreferrer">RateCommons ↗</a> when you explicitly click Search plans or Look up rate on RateCommons. Nothing is sent automatically.</p>
    <p>Map searches and distance calculations stay in your browser. Selecting Directions opens Google Maps with the facility address.</p>
    ${temporaryLink ? '<p class="note">You’re viewing a shared link. Your own saved details were left untouched. Check the box below if you want to save this comparison instead.</p>' : ""}
    <label class="check"><input type="checkbox" id="remember" ${savingNow ? "checked" : ""}> Remember my details on this device</label>
    <p class="small">Saved on this device by default so your entries stay if you refresh. Includes ages, income, pregnancy selection, Apple Health choice, selected examples, care assignments, timing, reward settings, care, saved provider prices, providers, pharmacies, travel states, ZIP code and spending. Turn this off on shared devices to remove saved details across all Washington counties and stop saving. The federal tax credit eligibility answer is never saved.</p>
    <p class="small">Manage offline access on your plan overview to update county data. Automatic Home Screen setup places an encrypted copy of the selected details in the app’s launch link. It may persist or sync. A separate key cookie expires after 10 minutes. Safari and an installed app can keep separate copies of your details. Remove them in each one. Removing saved details also clears saved workplace prices. Single-plan exports are separate. Manage them in the <a href="/offline/">offline app</a>. Delete downloaded files separately.</p>
    <button class="link" id="forget">Remove saved details</button>
    <p role="status" id="saved"></p><a href="./terms.html">Terms of use</a>`);
  $("forget").onclick = () => {
    $("remember").checked = false;
    $("remember").dispatchEvent(new Event("change"));
  };
  $("remember").onchange = e => {
    try {
      if (e.target.checked) {
        localStorage.removeItem(OPT_OUT);
        remember = true;
        temporaryLink = false;
        storeDetails();
      } else {
        requestedRates.clear();
        clearSavedHouseholds();
        localStorage.setItem(OPT_OUT, "1");
        remember = false;
        temporaryLink = false;
      }
      if (careOnly || state.mode!=="choose") drawMode();
      $("saved").textContent = remember ? "Saving enabled." : "Saved details removed across all counties. Saving disabled on this device.";
    } catch {
      e.target.checked = remember;
      $("saved").textContent = "Browser storage is unavailable.";
    }
  };
}

function comparisonOptions() {
  return { rewards: state.rewards, swap: state.swap, denied: state.denied,
    rewardCaps: state.customRewards ? Object.fromEntries(meta.carriers.map(c => [c.id, state.caps[c.id] || 0])) : undefined };
}

function configureOptions() {
  for (const key of ["swap", "denied"]) {
    $(key).checked = state[key];
    $(key).onchange = () => { state[key] = $(key).checked; drawChoose(); };
  }
  const programs = new Map(book.plans.map(p => [p.carrier, rewardProgram(p, 2027)]).filter(([,p]) => p));
  $("caps").innerHTML = `<p class="hint">Enter household amounts for activities you expect to complete. Blank means $0. We cap each at the estimated eligible reward.</p>` +
    [...programs].map(([id,p]) => `<label>${esc(carrier(id).name)} · <a href="${esc(p.source)}" target="_blank" rel="noreferrer">${esc(p.name)}</a> ($)<input type="number" min="0" data-cap="${id}" value="${state.caps[id] || ""}"></label>`).join("");
  $("caps").oninput = e => { state.caps[e.target.dataset.cap] = Math.max(0,e.target.valueAsNumber || 0); drawChoose(); };
  $("reward-mode").value = state.customRewards ? "custom" : "all";
  $("reward-mode").onchange = () => { state.customRewards = $("reward-mode").value === "custom"; drawChoose(); };
  $("hsa").oninput = () => drawChoose();
  $("profiles").onclick = () => {
    const profiles = [
      ["30", "Preventive only"], ["29", "Weekly therapy"], ["32, 34", "Having a baby"],
      ["40, 39, 8, 5", "Mostly healthy"], ["52", "Diabetes"], ["63", "Heart condition follow-ups"],
    ];
    modal("Try an example", `<p>Each opens in a new tab with sample ages and care. Income is blank. Your original tab and saved estimates stay as they are.</p>
      ${profiles.map(([ages,name]) => {
        const data = {mode:"choose", ages, size:parseAges(ages).length, care:examples[name], demo:true};
        return `<p><a target="_blank" rel="noopener" href="#${encodeURIComponent(JSON.stringify(data))}">${esc(name)} · ${ages} ↗</a></p>`;
      }).join("")}`);
  };
  $("choose").addEventListener("input", () => { $("demo").hidden = true; });
  $("feedback").onclick = () => {
    modal("Prepare feedback", `<p>Copy this template to reply where you found the site or <a href="https://github.com/timothycrosley/benefitpredict/issues/new/choose">open a public issue</a>. Leave out names, health details, IDs, screenshots and comparison links. Nothing is sent automatically.</p>
      <textarea rows="7" id="report" aria-label="Feedback">BenefitPredict · ${localLabel} · data build ${esc(meta.built)}
Page or feature
Steps using example inputs
What I expected
What happened
Public source if available</textarea>
      <button class="btn" id="copy-report">Copy feedback</button><p id="copied" role="status"></p>`);
    $("copy-report").onclick = () => copyText($("report"));
  };
}

function hsaText(r) {
  if (!r.plan.hsa || r.months < 12) return "";
  const [deposit, employer, balance, rate] = ["deposit","employer-funds","balance","rate"].map(k => $(k).valueAsNumber || 0);
  if (!(deposit || employer || balance)) return "";
  if ([deposit, employer, balance, rate].some(n => n < 0) || rate > 100) return "Check HSA amounts and tax rate.";
  const h = hsaEstimate({deposit, employer, balance, rate}, r.help.ages.length > 1, r.care);
  if (employer > h.limit) return "Employer funds exceed the modeled HSA limit.";
  return `${usd0(h.savings)} estimated federal tax savings on ${usd0(h.eligible)} of your deposits. ${usd0(h.remaining)} of care left if all costs qualify and you spend available funds.`;
}

function caution(r) {
  const e = evidence(r);
  const statewide = new Set(r.run.lines.filter(l => l.item.price?.[net(r.plan)]?.statewide).map(l => l.item.name));
  const borrowedAllowed = new Map();
  for (const l of r.run.lines) {
    if (l.item.price?.[net(r.plan)]?.est && !statewide.has(l.item.name)) {
      borrowedAllowed.set(l.item.name, (borrowedAllowed.get(l.item.name) || 0) + (l.allowed || 0));
    }
  }
  const meaningfulBorrowed = e.borrowed.filter(name => !statewide.has(name) && (borrowedAllowed.get(name) || 0) >= 75);
  const notes = [
    ["Silver savings terms unavailable. Uses base cost sharing", r.help.csr && r.plan.csr === "unknown" ? [planLabel(r.plan)] : []],
    ["Statewide price estimate", [...statewide], "We found no local rates for these services. Provider quotes may differ."],
    ["Limited pricing data", meaningfulBorrowed, pricingNote],
    ["Estimated benefit rules", e.assumed], ["Drug coverage needs review", e.risk],
  ].filter(([,list]) => list.length);
  return notes.map(([title,list,note]) => `<p class="small"><strong>${title}</strong> · ${esc(list.join(", "))}${note ? `<br>${note}` : ""}</p>`).join("");
}

function priorities(rows) {
  const fit = matches(rows[0]).total;
  return `<details class="priorities"><summary>Compare priorities</summary>
    <div class="priorities-grid">${[["total","Estimated cost"],["monthly","Monthly premium"],["worst","Highest modeled cost"],...(fit ? [["fit","Most matches"]] : [])].map(([k,title]) => {
      const r = [...rows].sort((a,b) => (k === "fit" ? matches(b).count - matches(a).count : a[k]-b[k]) || a.total-b.total)[0];
      return `<button type="button" data-priority="${k}"><span>${title} · ${k === "fit" ? matches(r).count + "/" + fit : usd0(r[k])}</span>${esc(planLabel(r.plan))}</button>`;
    }).join("")}</div>
    ${fit ? '<p class="hint">One point each for a provider in rate files, a pharmacy listed for this plan or an exact prescription without flagged restrictions. Ties favor lower costs. Missing data can reduce matches. Verify with the insurer.</p>' : ""}
    <p class="hint">Uses the current filters. Select a priority to reorder the list.</p></details>`;
}

function rationale(rows) {
  const [a,b] = rows;
  const cheaper = [...rows].sort((x,y) => x.total - y.total);
  const near = cheaper.filter(r => r.total - cheaper[0].total < 100);
  const key = state.sort;
  const gap = (x,y) => Math.abs(x-y) < .01 ? "the same" : `${usd(Math.abs(x-y))} ${x < y ? "less" : "more"}`;
  const changes = ["best","high"].some(k => rows.some(r => r[k] < a[k]));
  return `${key === "total" && near.length > 1 ? `<p class="note"><b>Close call</b> · ${near.length} plans within $100 for this period. Network fit and drug coverage are separate from this cost comparison.</p>` : ""}
    ${evidence(a).risk.length ? `<p class="small">With restricted or uncertain medicines priced outside coverage, estimated total ${usd0(alternateTotal(a,[],{denied:true}))}. With coverage, ${usd0(alternateTotal(a,[],{denied:false}))}.</p>` : ""}
    ${a.run.lines.some(l => l.item.insteadOf) ? '<p class="small">Includes a brand or generic substitution. Check the medicine in the plan breakdown.</p>' : ""}
    ${key === "total" && changes ? '<p class="small">Using lower or higher clinic prices changes which plan costs least.</p>' : ""}
    <details><summary>Cost breakdown and comparison${key === "fit" ? ` ${matches(a).count} of ${matches(a).total} matches` : ""}</summary>
    ${b ? `<p>Compared with ${esc(planLabel(b.plan))}, your premiums cost ${gap(a.premium,b.premium)} and expected care costs ${gap(a.care,b.care)}. The expected total is ${gap(a.total,b.total)}${state.rewards ? " after estimated rewards" : ""}.</p>` : "<p>Only one eligible plan matches these filters.</p>"}
    <p>At low and high prices for this care, totals are ${usd0(a.best)} and ${usd0(a.high)}. Your actual bills can fall outside that range.</p>
    ${a.videoSaves >= 1 ? `<p>Eligible video visits reduce estimated care by ${usd0(a.videoSaves)}.</p>` : ""}
    ${a.kept.length ? `<p>${a.kept.length-a.missing} of ${a.kept.length} provider names appear in rate files. Verify network participation.</p>` : ""}
    ${hsaText(a)} <a href="#quality">Check data sources</a></details>`;
}

function reviewBill(it, owe) {
  const fields = [["charge","Billed charge"],["allowed","Allowed amount"],["paid","Plan paid"],["deductible","Applied to deductible"],["share","Patient responsibility"]];
  return `<details class="bill-review"><summary>Check an actual bill against this estimate</summary>
    <p class="small">Use one service from your explanation of benefits. Enter dollars, including zeroes. Skip names and IDs. Changing the estimate clears this check.</p>
    <form id="bill-form" autocomplete="off" data-estimate="${Math.round(owe*100)}">
    <div class="mini-grid"><label>Service code (optional)<input name="code" maxlength="12" placeholder="${esc(it.codes?.[0] || "")}"></label>
    ${fields.map(([key,label]) => `<label>${label} ($)<input type="number" min="0" step="0.01" name="${key}" required></label>`).join("")}</div>
    <button class="btn">Check amounts</button><button type="reset" class="link">Clear</button>
    <p role="status"></p></form></details>`;
}

function checkBill(e) {
  e.preventDefault();
  const form = e.target;
  const data = Object.fromEntries([...new FormData(form)].map(([k,v]) => [k,k === "code" ? v : Math.round(Number(v)*100)]));
  const estimate = Number(form.dataset.estimate);
  const notes = reconcile(data, item(state.item).codes || [], estimate);
  const diff = data.share-estimate;
  form.querySelector('[role=status]').textContent = `${diff === 0 ? "Patient share matches the estimate." : `Patient share is ${usd(Math.abs(diff)/100)} ${diff < 0 ? "below" : "above"} the estimate.`} ${notes.join(" ") || "No arithmetic issues found."} A difference alone doesn’t prove an error. Use the appeal guide below to request a review.`;
}

async function copyText(field, status = $("copied")) {
  field.select();
  try { await navigator.clipboard.writeText(field.value); status.textContent = "Copied."; }
  catch { status.textContent = "Select the text and copy it manually."; }
}

function sharePlans() {
  modal("Share a comparison", `<p>For public posts, copy a short summary without your inputs. Costs may still reveal personal information.</p>
    <textarea id="summary-text" aria-label="Plan summary" rows="5" readonly>${esc([localLabel + " · 2027 · estimated totals for "+ranked[0].months+" months", ...ranked.slice(0,3).map(r => planLabel(r.plan)+" · "+usd0(r.total)), location.origin+location.pathname].join("\n"))}</textarea>
    <button id="copy-summary" class="btn">Copy summary</button>
    <details><summary>Choose what to include in a link</summary>
      <p class="small">Anyone with the link can read the selected details. Unchecked fields use one 40-year-old, no income estimate, one physical and no saved places. Eligibility answers, family assignments, custom rewards, HSA and timing are excluded. Rankings may change.</p>
      ${[["ages","Ages and household size"],["income","Income (requires ages)"],["care","Care and medicines"],["places","Providers, pharmacies and travel"]].map(([key,label]) => `<label class="check"><input type="checkbox" data-share="${key}">${label}</label>`).join("")}
      <input id="manual" aria-label="Comparison link" readonly><button class="btn" id="copy">Copy comparison link</button>
    </details><p role="status" id="copied"></p>`);
  const fields = [...document.querySelectorAll("[data-share]")];
  function update() {
    fields[1].disabled = !fields[0].checked;
    if (fields[1].disabled) fields[1].checked = false;
    const data = privateComparison(state, ui.keepAll, new Set(fields.filter(f => f.checked).map(f => f.dataset.share)));
    $("manual").value = `${location.origin}${location.pathname}#${encodeURIComponent(JSON.stringify(data))}`;
    $("copied").textContent = "";
  }
  fields.forEach(f => f.onchange = update);
  update();
  $("copy").onclick = () => copyText($("manual"));
  $("copy-summary").onclick = () => copyText($("summary-text"));
}

function updateSelection() {
  const count = selected.size;
  const btn = $("compare");
  if (btn) {
    btn.hidden = count === 0;
    btn.textContent = count ? `Compare (${count}/3)` : "Compare selected";
    btn.disabled = count < 2;
  }
  for (const box of $("plans").querySelectorAll("[data-select]")) box.disabled = count >= 3 && !box.checked;
}

function scenarioTools(plans, renew) {
  return `<details id="renewal" ${renew ? "open" : ""}><summary>Compare these plans with 2026</summary>
    <p class="small">Compare the same ages and care for ${plans[0].months} months, using full premiums before tax credits and rewards. Cost sharing uses the selected 2026 Silver level and estimated 2027 eligibility. Both years use the same clinic data. Check new networks and renewal terms separately.</p>
    <label>2026 plan<select id="previous">${books[2026].plans.map(p => `<option value="${p.id}" ${p.id === mine(2026).plan ? "selected" : ""}>${esc(planLabel(p))}</option>`).join("")}</select></label>
    <label id="previous-csr">2026 Silver savings<select id="previous-level"><option value="">None</option>${["73","87","94"].map(c => `<option ${mine(2026).csr===c?"selected":""}>${c}</option>`).join("")}</select></label>
    <label>Actual 2026 monthly household premium after aid ($, optional)<input id="previous-payment" type="number" step="0.01" min="0" autocomplete="off"></label>
    <div id="renewal-cost" aria-live="polite"></div></details>
    <details ${plans.length < 2 ? "hidden" : ""}><summary>What if I need more care?</summary>
      <p class="small">Add visits for person 1 to your existing care. Each scenario starts with the same household, premiums, discounts and selected care.</p>
      <label>Extra care<select id="extra-service">${["specialist","pcp","therapy","mri_knee","er","endoscopy","rx_generic"].map(id => `<option value="${id}">${esc(items.get(id).name)}</option>`).join("")}</select></label>
      <button class="btn" id="crossing">Find the break-even point</button><p role="status" id="cross-result"></p>
    </details>`;
}

// Keep the original benchmark and subsidies fixed when varying care.
function alternateTotal(r, extras, changes = {}) {
  const {basket, help, options} = comparison;
  const run = E.simulate(r.plan, r.design, [...basket, ...extras], {...options, ...changes, ages:help.ages});
  return Math.max(0, Math.round((r.premium + run.owe - r.reward)*100)/100);
}

function wireComparison(plans) {
  const table = $("compare-table");
  for (const tr of table.tBodies[0].rows) {
    const values = [...tr.querySelectorAll("td")].map(td => td.innerHTML);
    tr.classList.toggle("different", new Set(values).size > 1);
  }
  $("differences").onchange = e => table.classList.toggle("differences", e.target.checked);
  $("print").onclick = () => window.print();
  const {basket, help, options} = comparison;
  function renewal() {
    const p = planById($("previous").value,2026);
    $("previous-csr").hidden = !["limits","standard"].includes(p.csr);
    const d = E.designFor(p, books[2026].designs, $("previous-csr").hidden ? "" : $("previous-level").value);
    const run = E.simulate(p,d,basket,{...options,ages:help.ages});
    const full = E.fullPremium(p,help.ages);
    const cost = full * plans[0].months + run.owe;
    const change = n => Math.abs(n) < .005 ? "same" : `${n > 0 ? "+" : "−"}${usd(Math.abs(n))}`;
    const payment = $("previous-payment").valueAsNumber;
    const actual = payment >= 0 ? payment * plans[0].months + run.owe : null;
    // Preserve the current filters. Prefer confirmed matches, then comparable cost sharing.
    const alternatives = ranked.slice().sort((a,b) =>
      matches(b).count - matches(a).count ||
      Math.abs(a.design.deductible-d.deductible) - Math.abs(b.design.deductible-d.deductible) ||
      Math.abs(a.design.oop_max-d.oop_max) - Math.abs(b.design.oop_max-d.oop_max) ||
      a.total - b.total).slice(0,3);
    const drugCount = run => run.lines.filter(l => l.item.group === "rx" && (l.item.uncovered || l.item.found?.risk)).length;
    const providers = plans[0].kept.filter(k => covers(k.bits,net(p)) === "direct").length;
    const stores26 = plans[0].stores.filter(s => listed(pharmacies,s,p,2026)).length;
    $("renewal-cost").innerHTML = `<p>2026 · <b>${usd0(cost)}</b> (${usd(full)}/mo plus ${usd0(run.owe)} care). Individual deductible ${usd0(d.deductible)}, limit ${usd0(d.oop_max)}. ${drugCount(run)} prescription lines to check. ${d.partial_csr ? "Silver limits use CMS data with estimated base copays and coinsurance." : ""} <a href="${esc(p.source || d.source)}">Benefits</a></p>
      ${book.plans.some(q=>q.id===p.id) ? "This plan ID continues in 2027. Benefits can change." : "This plan ID is absent from the 2027 catalog. These are alternatives, not automatic replacements."}
      ${plans.map(r => {
        const next = r.savings.full * r.months + r.care;
        return `<p class="small"><b>${esc(planLabel(r.plan))} · ${usd0(next)} (${change(next-cost)})</b><br>
          Monthly premium ${change(r.savings.full-full)} · care ${change(r.care-run.owe)} · individual deductible ${change(r.design.deductible-d.deductible)} · limit ${change(r.design.oop_max-d.oop_max)} · ${drugCount(r.run)} prescription lines to check
          ${r.kept.length ? ` · rate file matches ${providers} → ${r.kept.length-r.missing}` : ""}
          ${r.stores.length ? ` · listed pharmacies ${stores26} → ${r.listedCount}` : ""}
          ${actual === null ? "" : `<br>After aid, before rewards · ${usd0(r.gross.total)} vs ${usd0(actual)} in 2026 (${change(r.gross.total-actual)})`}</p>`;
      }).join("")}
      <p class="small">Similarity is calculated within your filters using provider, pharmacy and medicine matches, then the closest individual deductible, spending limit and finally lower expected cost.</p>
      <button class="link" id="alternatives">Compare ${alternatives.length} closest ${alternatives.length === 1 ? "plan" : "plans"}</button>`;
    $("alternatives").onclick = () => {
      const old = [$("previous").value,$("previous-level").value,$("previous-payment").value];
      comparePlans(alternatives,true);
      [$("previous").value,$("previous-level").value,$("previous-payment").value] = old;
      $("previous-level").dispatchEvent(new Event("change"));
      $("previous").focus();
    };
  }
  $("previous").onchange = () => { $("previous-level").value = $("previous-payment").value = ""; renewal(); };
  $("previous-payment").oninput = renewal;
  $("previous-level").onchange = renewal;
  renewal();
  $("extra-service").onchange = () => { $("cross-result").textContent = ""; };
  $("crossing").onclick = () => {
    const item = items.get($("extra-service").value);
    const max = ["therapy","pcp","specialist"].includes(item.id) ? 52 : 12;
    const hit = crossing(plans.map(r => r.total), n => plans.map(r => alternateTotal(r,[{item,qty:n}])),max);
    $("cross-result").textContent = hit
      ? `At ${hit.n} additional visits or fills, ${planLabel(plans[hit.other].plan)} first shows a lower estimated cost than ${planLabel(plans[hit.winner].plan)} (${usd(hit.totals[hit.other])} vs ${usd(hit.totals[hit.winner])}). The order may change again.`
      : `No other compared plan has a lower estimated total with 1–${max} additional visits or fills.`;
  };
}

function comparePlans(plans = ranked.filter(r => selected.has(r.plan.id)), renew = false) {
  if (careOnly) return;
  const row = (label, value) => `<tr><th scope="row">${label}</th>${plans.map(r => `<td>${value(r)}</td>`).join("")}</tr>`;
  modal("Compare 2027 plans", `<div class="launch"><label class="check"><input type="checkbox" id="differences"> Only differences</label><button class="link" id="print">Print or save PDF</button></div>
    ${scenarioTools(plans,renew)}
    <p class="small">${plans[0].months} months · ${state.rewards ? "Includes estimated rewards" : "Before rewards"}. Extra care scenarios add services for person 1.</p>
    <div class="comparison" tabindex="0" role="region" aria-label="Plan differences"><table id="compare-table">
    <thead><tr><th>Plan</th>${plans.map(r => `<th scope="col">${esc(planLabel(r.plan))}</th>`).join("")}</tr></thead>
    <tbody>
      ${state.rewards ? row("Before rewards", r => usd0(r.gross.total)) +
        row("Estimated rewards", r => r.total < r.gross.total ? `−${usd0(r.gross.total - r.total)} · ${esc(r.program.name)}` : "None counted") : ""}
      ${row(state.rewards ? "After rewards" : "Expected cost", r => usd0(r.total))}
      ${plans.some(r => evidence(r).risk.length) ? row("Restricted or uncertain drugs without coverage", r => usd0(alternateTotal(r,[],{denied:true}))) +
        row("If those drugs are covered", r => usd0(alternateTotal(r,[],{denied:false}))) : ""}
      ${comparison.basket.some(l => l.item.hospital) ? row("With hospital fees", r => usd0(alternateTotal(r,[],{hospital:true}))) +
        row("At freestanding sites", r => usd0(alternateTotal(r,[],{hospital:false}))) : ""}
      ${row("Higher clinic prices", r => usd0(r.high))}
      ${row("Plus knee MRI", r => usd0(alternateTotal(r,[{item:items.get("mri_knee"),qty:1}])))}
      ${row("Plus ER and 2 follow-ups", r => usd0(alternateTotal(r,[{item:items.get("er"),qty:1},{item:items.get("pcp"),qty:2}])))}
      ${row("Data to check", r => caution(r) || "Confirm prices and coverage")}
      ${plans.some(r => hsaText(r)) ? row("HSA illustration", r => hsaText(r) || "—") : ""}
      ${plans[0].help.ages.length > 1 ? row("Family", r => familySummary(r)) : ""}
      ${plans.some(r => r.run.lines.some(l => l.item.group === "rx" && !l.item.any_generic)) ? row("Preapproval", r => {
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
      ${state.keep.some(k => !k.pharmacy) ? row("Provider rate matches", r => `${r.kept.length - r.missing} of ${r.kept.length}`) : ""}
      ${row("Where to get care", r => esc(areaInfo(areas, r.plan, 2027)?.summary || "Check with insurer"))}
      ${row("Quality &amp; experience", r => cmsQualityPanel(marketplace,r.plan,2027))}
      ${row("WA complaints", r => complaintSummary(complaints, r.plan))}
      ${row("Plan highlights", r => {
        const benefits = planHighlights(r.plan, 2027);
        return benefits.length ? benefitList(benefits) : "No verified highlights yet";
      })}
      ${plans[0].stores.map(s => row(esc(storeLabel(s)), r => storeStatus(s, r.plan, 2027))).join("")}
      ${row("Pharmacies", r => `<a href="${pharmacyRoutes[r.plan.carrier][0]}" target="_blank" rel="noopener noreferrer">Check network ↗</a>`)}
      ${row("Benefits", r => `<a href="${esc(r.plan.source || r.plan.summary || r.design.source)}">Summary</a>`)}
    </tbody></table></div><p class="small">Check coverage and network details before enrolling.</p>
    <p class="small">Complaint counts cover businesses of different sizes and can span products. They don’t measure claim denial rates.</p>`);
  wireComparison(plans);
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
    modal("Complaints and preapprovals", authorizationGuide(plan, state.mode === "have" ? state.year : 2027) + complaintGuide(complaints, plan));
    return;
  }
  const geography = kind === "areas";
  const pharmacy = kind === "pharmacy";
  const highlights = kind === "highlights";
  const current = state.mode !== "choose";
  const year = current ? state.year : 2027;
  modal(geography ? "Where to get care" : pharmacy ? "Find pharmacies" : "Plan highlights", `
    <div class="guide">
      <div class="guide-fields">
        <label>Year<select id="guide-year"><option>2026</option><option>2027</option></select></label>
        <label>Marketplace plan<select id="guide-plan"></select></label>
      </div>
      <div id="guide-benefits"></div>
      ${highlights ? '<p class="small muted">Selected benefits with published sources. Other plans may also cover these services. To include rewards in annual estimates, select “Include rewards in my estimate” when comparing plans.</p>' : ""}
      ${geography ? `<label for="area-mode">Show me</label>
        <select id="area-mode"><option value="care">Medical care locations</option><option value="sold">Where residents can enroll</option></select>` : ""}
      <label for="guide-search">${geography ? "Search listed locations" : pharmacy ? "Search local listings" : "Search benefits or plans"}</label>
      <input type="search" autocomplete="off" id="guide-search" placeholder="${geography ? "State, listed city or WA county" : pharmacy ? "Pharmacy, address, city or ZIP" : "Try travel, rewards or a plan name"}">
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
        ? "These filings show where residents can buy each plan. Members may have access to care beyond these counties. Prices are estimated for " + localLabel + "."
        : "The travel filter uses documented regional networks, visiting-member programs and specific primary care clinics. It excludes unconfirmed addresses. Check your provider and service at the destination before booking."}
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
    const local = pharmacies?.rows.length && (!plan || isCascadeSelect(plan) || plan.carrier === "ambetter" || pharmacies.rows.some(s => finderMatch(s, plan.carrier)));
    const selection = y + ":" + planSelect.value;
    const benefits = $("guide-benefits");
    if (benefits.dataset.selection !== selection) {
      benefits.dataset.selection = selection;
      benefits.innerHTML = networkGuide(plan, y);
    }
    if (pharmacy) {
      search.hidden = search.labels[0].hidden = !local;
      const extended = $("ninety");
      extended.closest("label").hidden = !local || Boolean(plan && !isCascadeSelect(plan));
      if (extended.closest("label").hidden) extended.checked = false;
      if (!local) {
        $("guide-results").innerHTML = "";
        $("guide-count").textContent = pharmacies ? "Network data not available for this state under this plan. No local listings in this directory." : "Network data not available for this state. Insurer directories are linked above.";
        return;
      }
      const leads = !plan && !extended.checked ? pharmacyLeads(books[y].plans, search.value) : [];
      const hits = searchStores(localStores(pharmacies, plan, y, extended.checked), search.value);
      const partial = plan && !isCascadeSelect(plan) && plan.carrier !== "ambetter";
      $("guide-count").textContent = hits.length ? plural(hits.length, "location") + (partial ? " in the finder · verify your plan" : "") : "Network data not available for this state with these search terms. The pharmacy may participate.";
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
          ${s.alias ? `<small class="muted">Also listed as ${esc(s.alias)}</small>` : ""}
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
  const regence = !plan || plan.carrier === "regence" ? regenceListing(s) : "";
  const ids = finderNames(s).filter(id => (!plan || plan.carrier === id) && !(regence && id === "regence"));
  if (!ids.length) return regence;
  return `${regence}<div class="finder-links">Finder matches · verify plan
    <div>${ids.map(id => `<a href="${esc(finderUrl(s, id))}" target="_blank" rel="noopener noreferrer">${esc(carrier(id).name)} ↗</a>`).join(" ")}</div></div>`;
}

function pharmacyRoute(id) {
  const route = pharmacyRoutes[id];
  if (!route) return `<p>Check <a href="${esc(carrier(id).find)}" target="_blank" rel="noopener noreferrer">${esc(carrier(id).name)}’s website ↗</a> for pharmacy participation.</p>`;
  const [url, hint, specialty] = route;
  const date = id === "wellpoint" && finders ? "Base West directory · " + formatDate(finders.wellpointPublished)
    : finders && ["regence", "bridgespan", "uhc"].includes(id) ? "Finder checked " + formatDate(finders.checked)
    : id === "kaiser" ? "Facility reference · verify plan"
    : ["lifewise", "premera", "molina"].includes(id) ? "Insurer lookup only · no directory date verified" : "";
  return `<p>${date ? `<b>${esc(carrier(id).name)} · ${date}</b><br>` : ""}${hint} <a href="${url}" target="_blank" rel="noopener noreferrer">${esc(carrier(id).name)} pharmacy information ↗</a>
      ${specialty ? `<a href="${specialty}" target="_blank" rel="noopener noreferrer">Specialty network ↗</a>` : ""}</p>`;
}

function networkGuide(plan, year) {
  const plans = books[year].plans;
  const others = [...new Set(plans.map(p => p.carrier))];
  return `<div class="guide-note">
    ${plan ? pharmacyRoute(plan.carrier) + regenceNetwork(plan, year) : `<details><summary>All insurer pharmacy lookups</summary>${others.map(pharmacyRoute).join("")}</details>`}
    ${pharmacies && (!plan || isCascadeSelect(plan)) ? `<p><a href="${directory(year)}" target="_blank" rel="noopener noreferrer">CHPW Cascade Select ↗</a>${pharmacies.chpwUpdated ? " · " + formatDate(pharmacies.chpwUpdated[year]) : ""}</p>` : ""}
    ${pharmacies && (!plan || plan.carrier === "ambetter") ? `<p><a href="${ambetterSource}" target="_blank" rel="noopener noreferrer">Ambetter facility directory ↗</a> · ${formatDate(pharmacies.updated)}</p>` : ""}
    ${!plan && finders ? `<p>Regence, BridgeSpan and UnitedHealthcare finders checked ${formatDate(finders.checked)}. Wellpoint Base West directory dated ${formatDate(finders.wellpointPublished)}.</p>` : ""}
    ${!plan || (!isCascadeSelect(plan) && !["ambetter", "regence"].includes(plan.carrier)) ? "<p>Finder matches are partial. They don’t confirm your plan or year.</p>" : ""}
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
    <details><summary>Preapproval records</summary><p>Requirements vary by plan, medicine and dose. Records may include treatment history, authorization dates and refill limits.</p></details>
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
    const checked = groups.filter(g => g.rule).length;
    $("rules-count").textContent = drug ? `Preapproval flagged on ${flagged} of ${checked} drug lists${checked < groups.length ? " · " + (groups.length - checked) + " unverified" : ""}` : "";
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
        ${rule?.conditional ? `<p>${esc(rule.conditional)}. Confirm eligibility before filling.</p>` : ""}
        ${rule?.ageLimit ? "<p>Age restrictions apply. Check the list for the applicable ages.</p>" : ""}
        ${listLink(first, "Verify in drug list ↗")} <span class="small muted">${esc(care.listDates?.[first.drugs] || year.value)}</span>
      </section>`;
    }).join("");
  }
  year.onchange = medicine.onchange = render;
  render();
}
