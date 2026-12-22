import { fuzzyTokenMatch, synonymIdsForQuery } from "./care-search.js?v=a5c820fc0e";

// Built-in preventive immunizations merged into the service catalog if not already present.
export const extraServices = [
  {
    id: "flu_shot",
    name: "Annual flu shot",
    group: "doctor",
    benefit: "preventive",
    per: "shot",
    codes: ["90686"],
    price: 45,
    cash: 45,
    words: "influenza vaccine immunization shot preventive pharmacy",
    preventive: true,
    note: "Covered at $0 in-network as preventive care. Uninsured cash prices vary by pharmacy.",
  },
  {
    id: "covid_shot",
    name: "Annual COVID-19 shot",
    group: "doctor",
    benefit: "preventive",
    per: "shot",
    codes: ["91320"],
    price: 130,
    cash: 130,
    words: "covid-19 coronavirus vaccine immunization shot preventive pharmacy",
    preventive: true,
    note: "Covered at $0 in-network as preventive care. Confirm coverage and pharmacy network.",
  },
];

// Illustrative annual budgets. These are editable examples, not clinical schedules.
export const quick = {
  "Mostly healthy": { physical: 1, flu_shot: 1, covid_shot: 1, pcp: 2, urgent: 1, specialist: 1, panel: 1 },
  "Preventive only": { physical: 1 },
  "Two primary care visits": { pcp: 2 },
  "One regular prescription": { rx_generic: 12 },
  "Weekly therapy": { therapy: 45, pcp: 2, physical: 1 },
  "Knee injury": { specialist_new: 1, mri_knee: 1, pt_new: 1, pt: 12, injection: 1 },
  "Having a baby": { birth: 1, us_early: 1, us_20wk: 1, panel: 2, breast_pump: 1 },
  "Diabetes": { pcp: 4, a1c: 4, cgm: 12, rx_lantus: 12, rx_metformin: 12, rx_jardiance: 12 },
  "Sleep apnea": { specialist: 2, cpap_kit: 4, pcp: 1, physical: 1 },
};

// Keep established procedure names as keys so saved examples still reopen.
const digestiveYears = [
  ["Barrett’s esophagus", "Barrett’s esophagus with upper endoscopy",
    { specialist: 1 }, { endoscopy: 1 }, "barretts barret esophageal surveillance egd"],
  ["Inflammatory bowel disease", "Inflammatory bowel disease follow-ups",
    { specialist: 4, cbc: 3, cmp: 3 }, { colonoscopy_dx: 1 }, "crohn crohns ulcerative colitis ibd"],
  ["Acid reflux", "Acid reflux and upper endoscopy",
    { specialist: 2, rx_generic: 12 }, { endoscopy: 1 }, "gerd egd"],
  ["Ongoing GI care", "Repeat colonoscopies and upper endoscopies",
    { specialist: 4 }, { colonoscopy_dx: 2, endoscopy: 2 }, "egd scopes gastroenterology gastroenterologist"],
];

const digestive = {};
const alternate = new Map();
const searchTerms = new Map();
export const yearLabels = new Map();
for (const [condition, procedure, visits, tests, keywords] of digestiveYears) {
  const maintenance = condition + " · Maintenance year";
  digestive[procedure] = { ...visits, ...tests };
  digestive[maintenance] = visits;
  alternate.set(procedure, maintenance);
  alternate.set(maintenance, procedure);
  yearLabels.set(procedure, condition + " · Procedure year");
  yearLabels.set(maintenance, maintenance);
  for (const name of [maintenance, procedure]) {
    searchTerms.set(name, [condition, keywords, procedure, "maintenance procedure year"].join(" "));
  }
}

export const groups = {
  "Heart and circulation": {
    "Heart condition follow-ups": { specialist: 4, ekg: 2, echo: 1, cmp: 2, lipid: 1 },
    "First cardiology evaluation": { specialist_new: 1, ekg: 1, echo: 1, specialist: 1 },
    "High blood pressure": { pcp: 3, cmp: 1, rx_generic: 12 },
    "High cholesterol": { pcp: 2, lipid: 2, rx_generic: 12 },
  },
  "Digestion and GI care": {
    ...digestive,
    "Digestive symptoms and testing": { specialist_new: 1, specialist: 1, cbc: 1, cmp: 1, us_abd: 1 },
    "Same-day colonoscopy and upper endoscopy": { combined_scopes: 1 },
    "Screening colonoscopy": { colonoscopy: 1 },
  },
  "Mental health": {
    "Anxiety or depression with therapy": { therapy_new: 1, therapy: 24, psych_new: 1, psych: 4 },
    "ADHD medication visits": { psych_new: 1, psych: 4, rx_generic: 12 },
    "Monthly counseling": { therapy: 12 },
    "Couples or family counseling": { couples: 12 },
  },
  "Pain, injuries and recovery": {
    "Back pain with physical therapy": { pcp: 2, pt_new: 1, pt: 10, mri_back: 1 },
    "Shoulder injury": { specialist_new: 1, specialist: 2, mri_shoulder: 1, pt_new: 1, pt: 8 },
    "Arthritis and joint injections": { specialist: 3, injection: 2, pt: 6 },
    "Foot injury": { urgent: 1, xray_foot: 1, boot: 1, specialist: 2 },
    "Migraines with imaging": { specialist_new: 1, specialist: 2, mri_brain: 1 },
  },
  "Breathing, allergies and skin": {
    "Asthma and inhaler refills": { pcp: 2, specialist: 2, rx_albuterol: 3 },
    "Allergy testing and shots": { specialist_new: 1, allergy_test: 1, allergy_shot: 24 },
    "Sleep study and CPAP rental": { specialist_new: 1, sleep_home: 1, specialist: 1, cpap_machine: 10 },
    "Dermatology and skin biopsy": { specialist: 2, biopsy: 1, freeze: 1 },
  },
  "Ongoing care and lab work": {
    "Thyroid monitoring": { pcp: 2, tsh: 2, rx_generic: 12 },
    "Anemia and iron testing": { pcp: 2, cbc: 3, ferritin: 2 },
    "Diabetes with oral medication": { pcp: 3, a1c: 3, rx_metformin: 12 },
    "Kidney monitoring": { specialist: 3, cmp: 3, urine: 3 },
  },
  "Reproductive health and family care": {
    "Pelvic pain evaluation": { specialist_new: 1, us_pelvis: 1, specialist: 1 },
    "Breast imaging follow-up": { mammo_dx: 1, specialist: 1 },
    "Birth by C-section": { csection: 1, us_early: 1, us_20wk: 1, panel: 2, breast_pump: 1 },
    "Frequent sick visits": { pcp: 5, urgent: 2 },
    "Emergency visit and follow-up": { er: 1, pcp: 1 },
  },
};

const aliases = {
  "Same-day colonoscopy and upper endoscopy": "combined scopes egd diagnostic biopsy together",
  "Heart condition follow-ups": "cardiology cardiologist cardiac afib arrhythmia",
  "High blood pressure": "hypertension",
  "Birth by C-section": "cesarean pregnancy baby",
  "Frequent sick visits": "kids children family",
  "Migraines with imaging": "headache neurology",
};

export const examples = { ...quick, ...Object.assign({}, ...Object.values(groups)) };

// These examples count only visits linked to the named condition and specialty.
// Keep them separate from illustrative budgets that include tests or medicines.
export const surveyGroup = "Office visits from the U.S. survey";
export const surveySamples = new Map();
export function installScenarios(data) {
  if (data?.year !== 2023 || !Array.isArray(data.cohorts)) return;
  const entries = {};
  for (const { code, label, service, n, median, p75 } of data.cohorts) {
    if (!["pcp", "specialist"].includes(service) || typeof label !== "string" ||
        ![n, median, p75].every(Number.isInteger) || n < 100 || median < 1 || p75 < median || p75 > 99) continue;
    const names = [];
    for (const [kind, count] of [["Median", median], ["75th percentile", p75]]) {
      if (names.length && median === p75) break;
      const name = label + " · " + kind;
      entries[name] = { [service]: count };
      surveySamples.set(name, { code, n });
      names.push(name);
    }
    if (names.length === 2) {
      alternate.set(names[0], names[1]);
      alternate.set(names[1], names[0]);
    }
  }
  if (Object.keys(entries).length) {
    groups[surveyGroup] = entries;
    Object.assign(examples, entries);
  }
}

export function searchExamples(query, items, category = "") {
  const normalize = text => text.toLowerCase().replace(/['’]/g, "");
  const words = normalize(query).trim().split(/\s+/).filter(Boolean);
  const direct = Object.entries(groups).filter(([name]) => !category || name === category).map(([group, entries]) => {
    const names = Object.keys(entries).filter(name => {
      const serviceIds = Object.keys({ ...entries[name], ...entries[alternate.get(name)] });
      if (!words.length) return true;
      const services = serviceIds.map(id => items.get(id).name);
      const text = normalize([group, name, aliases[name], searchTerms.get(name), ...services].join(" "));
      const tokens = text.split(/[^a-z0-9]+/).filter(Boolean);
      return words.every(word => text.includes(word) || fuzzyTokenMatch(word, tokens));
    });
    return [group, names];
  }).filter(([, names]) => names.length);
  if (direct.length || !words.length) return direct;
  const synIds = synonymIdsForQuery(query);
  synIds.delete("pcp");
  synIds.delete("specialist");
  if (!synIds.size) return [];
  return Object.entries(groups).filter(([name]) => !category || name === category).map(([group, entries]) => {
    const names = Object.keys(entries).filter(name => {
      const serviceIds = Object.keys({ ...entries[name], ...entries[alternate.get(name)] });
      return serviceIds.some(id => synIds.has(id));
    });
    return [group, names];
  }).filter(([, names]) => names.length);
}

// Keep each example's contribution separate. An explicit quantity edit takes
// ownership of that line so removing an example can't undo a user's changes.
export class CareExamples {
  active = new Map();
  constructor(care) {
    this.manual = { ...care };
  }

  edit(id, qty) {
    for (const [name, lines] of this.active) {
      delete lines[id];
      if (!Object.keys(lines).length) this.active.delete(name);
    }
    if (qty > 0) this.manual[id] = qty;
    else delete this.manual[id];
  }

  toggle(name) {
    if (!this.active.delete(name)) {
      const other = alternate.get(name);
      const lines = { ...examples[name] };
      if (this.active.has(other)) {
        // Leave manually edited or removed shared visits alone when switching.
        for (const id of Object.keys(lines)) {
          if (examples[other][id] && !this.active.get(other)[id]) delete lines[id];
        }
        this.active.delete(other);
      }
      if (Object.keys(lines).length) this.active.set(name, lines);
    }
    return this.quantities();
  }

  snapshot() {
    return { active: Object.fromEntries(this.active), manual: this.manual };
  }

  quantities() {
    const care = { ...this.manual };
    for (const lines of this.active.values()) {
      for (const [id, qty] of Object.entries(lines)) care[id] = Math.max(care[id] || 0, qty);
    }
    return care;
  }
}

// Shared links carry only quantities. Restore grouping from local opt-in saves
// only when it exactly reproduces the validated quantities.
export function restoreExamples(care, saved) {
  const basket = new CareExamples({});
  const matches = (other) => Object.keys(other).length === Object.keys(care).length &&
    Object.entries(other).every(([id, qty]) => care[id] === qty);
  if (saved?.active && saved.manual) {
    const restored = new CareExamples(saved.manual);
    for (const [name, lines] of Object.entries(saved.active)) {
      if (!Object.hasOwn(examples, name) || !lines || typeof lines !== "object") return new CareExamples(care);
      for (const [id, qty] of Object.entries(lines)) {
        if (examples[name][id] !== qty) return new CareExamples(care);
      }
      restored.active.set(name, { ...lines });
    }
    if (Object.values(restored.manual).every(n => Number.isInteger(n) && n > 0) &&
        matches(restored.quantities())) return restored;
  } else if (matches(quick["Mostly healthy"])) {
    basket.toggle("Mostly healthy");
    return basket;
  }
  return new CareExamples(care);
}
