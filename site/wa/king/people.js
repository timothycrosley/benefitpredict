import { isMedicare, cleanMedicare } from "../../medicare.js?v=82d0c44bb3";
/**
 * Household people model: per-person age, coverage type,
 * pregnancy status (adults 19+ only), and selected plan. Tested in tests/people.test.mjs.
 */
import { parseAges } from "./inputs.js?v=17dc044e63";
import { povertyLine } from "./engine.js?v=20261218bb";
import { distribute } from "./family.js?v=050f6d3559";

export const COVERAGE_TYPES = ["market", "workplace", "none", "medicare"];

/**
 * Whether a household member is likely eligible for WA Apple Health (Medicaid)
 * given household income (MAGI) and tax household size.
 * - Under 19: <= 317% FPL (Apple Health for Kids)
 * - Pregnant / postpartum adult (19+): <= 215% FPL (counting unborn babies)
 * - Other adults 19-64: <= 138% FPL (Apple Health for Adults)
 */
export function isAppleHealthEligible(person, people, income, size) {
  if (!person || income === "" || income == null || !Number.isFinite(Number(income))) return false;
  const inc = Number(income);
  if (inc < 0) return false;
  const list = Array.isArray(people) && people.length ? people : [person];
  const baseSize = Math.max(Number(size) || 1, list.length);
  const fpl = (inc / povertyLine(baseSize)) * 100;
  if (person.age < 19) return fpl <= 317;
  if (person.age >= 19 && person.pregnant !== "none") {
    const unborn = list.filter((p) => p.age >= 19 && p.pregnant === "now").length;
    if ((inc / povertyLine(baseSize + unborn)) * 100 <= 215) return true;
  }
  if (person.age >= 19 && person.age < 65) return fpl <= 138;
  return false;
}

export function createPerson(overrides = {}, index = 0) {
  const age = overrides.age === "" || overrides.age == null
    ? (index === 0 ? 40 : 35)
    : Math.max(0, Math.min(120, Math.floor(Number(overrides.age) || 0)));
  // Migrate the short-lived standalone Apple Health calculator into the
  // original plan picker, including a member's existing managed care plan.
  const legacyApple = overrides.coverage === "appleMember";
  // Retired plans cannot be interpreted as requests for Marketplace enrollment.
  const retired = ["advantage","dual","va","tricare","champva","tribal","other","unresolved"].includes(overrides.coverage);
  const coverage = retired ? "unresolved" : COVERAGE_TYPES.includes(overrides.coverage) ? overrides.coverage : "market";
  const coverageSource = legacyApple ? "apple" : overrides.coverageSource;
  const pregnant = age >= 19 && ["now", "ended"].includes(overrides.pregnant) ? overrides.pregnant : "none";
  const selectedPlan = cleanSelectedPlan(legacyApple
    ? { kind: "apple", id: overrides.scenario?.apple, enrolled: true }
    : overrides.selectedPlan);
  const progress = cleanProgress(overrides.progress);
  const fallbackYear = selectedPlan?.kind === "market" ? (selectedPlan.year === 2026 ? 2026 : 2027) : 2027;
  const progressByYear = cleanProgressByYear(overrides.progressByYear, progress, fallbackYear);
  const completed = cleanCompleted(overrides.completed);
  const completedByYear = cleanCompletedByYear(overrides.completedByYear, completed, fallbackYear);
  return {
    id: typeof overrides.id === "string" && overrides.id ? overrides.id : `p${Date.now().toString(36)}${index}`,
    name: typeof overrides.name === "string" ? overrides.name.slice(0, 40) : "",
    age,
    coverage,
    ...(["age", "manual", "apple"].includes(coverageSource) ? {coverageSource} : {}),
    ...(isMedicare({coverage}) ? {scenario: cleanMedicare(overrides.scenario)} : {}),
    pregnant,
    selectedPlan,
    workplace: cleanWorkplace(overrides.workplace),
    workplaceBenefits: cleanWorkplaceBenefits(overrides.workplaceBenefits),
    progress: progressByYear[fallbackYear],
    progressByYear,
    care: overrides.care && typeof overrides.care === "object" ? { ...overrides.care } : null,
    careGrouping: overrides.careGrouping && typeof overrides.careGrouping === "object" ? overrides.careGrouping : null,
    completed: completedByYear[fallbackYear],
    completedByYear,
    keep: Array.isArray(overrides.keep) ? overrides.keep.map((k) => ({ ...k })) : null,
  };
}

export function cleanCompleted(raw) {
  if (!raw || typeof raw !== "object") return {};
  const out = {};
  for (const [id, v] of Object.entries(raw)) {
    if (!v || typeof v !== "object") continue;
    if (Array.isArray(v.items)) {
      const items = v.items
        .slice(0, 365)
        .map((x) => ({ paid: x?.paid === "" ? "" : Math.max(0, Math.min(99999, Number(x?.paid) || 0)), ...(x?.cash===true ? {cash:true} : {}) }));
      if (items.length) out[id] = { items };
      continue;
    }
    const done = Math.max(0, Math.min(365, Math.floor(Number(v.done) || 0)));
    const paid = Math.max(0, Math.min(99999, Number(v.paid) || 0));
    if (done > 0) {
      const per = Math.round((paid / done) * 100) / 100;
      out[id] = { items: Array.from({ length: done }, (_, i) => ({ paid: i === 0 ? Math.round((paid - per * (done - 1)) * 100) / 100 : per })) };
    }
  }
  return out;
}

export function cleanSelectedPlan(raw) {
  if (!raw || typeof raw !== "object") return null;
  if (raw.kind === "apple" && typeof raw.id === "string" && raw.id) {
    return { kind: "apple", id: raw.id, enrolled: raw.enrolled === true };
  }
  if (raw.kind === "market" && typeof raw.id === "string" && raw.id) {
    return {
      kind: "market",
      id: raw.id,
      year: raw.year === 2026 ? 2026 : 2027,
      csr: ["73", "87", "94"].includes(String(raw.csr || "")) ? String(raw.csr) : "",
      enrolled: raw.enrolled === true,
    };
  }
  return null;
}

export function cleanWorkplace(raw) {
  if (!raw || typeof raw !== "object" || !raw.payer) return null;
  return {
    id: String(raw.id || `${raw.payer}:${raw.label || raw.product || ""}`),
    payer: String(raw.payer),
    payerName: String(raw.payerName || raw.payer),
    product: String(raw.product || raw.label || ""),
    label: String(raw.label || raw.product || ""),
    matchingPlans: Array.isArray(raw.matchingPlans) ? raw.matchingPlans.slice(0, 3).map(String) : [],
    networkQuery: String(raw.networkQuery || raw.product || ""),
  };
}

export function cleanWorkplaceBenefits(raw) {
  const num = (v, max) => (v === "" || v == null || !Number.isFinite(Number(v)))
    ? ""
    : Math.max(0, Math.min(max, Number(v)));
  return {
    deductible: num(raw?.deductible, 99999),
    coinsurance: num(raw?.coinsurance, 100),
    oopMax: num(raw?.oopMax, 99999),
    copay: num(raw?.copay, 9999),
    annual: num(raw?.annual, 99999999),
  };
}

export function cleanCompletedByYear(rawByYear, fallbackCompleted = null, fallbackYear = 2027) {
  const out = { 2026: {}, 2027: {} };
  if (rawByYear && typeof rawByYear === "object") {
    if (rawByYear[2026]) out[2026] = cleanCompleted(rawByYear[2026]);
    if (rawByYear[2027]) out[2027] = cleanCompleted(rawByYear[2027]);
    return out;
  }
  if (fallbackCompleted && Object.keys(fallbackCompleted).length) {
    const yr = fallbackYear === 2026 ? 2026 : 2027;
    out[yr] = cleanCompleted(fallbackCompleted);
  }
  return out;
}

export function personCompletedForYear(person, year = 2027) {
  const yr = Number(year) === 2026 ? 2026 : 2027;
  if (person?.completedByYear?.[yr]) return person.completedByYear[yr];
  const selYr = person?.selectedPlan?.kind === "market" ? (person.selectedPlan.year === 2026 ? 2026 : 2027) : 2027;
  if (person?.completed && selYr === yr) return person.completed;
  return {};
}

export function cleanProgress(raw) {
  const dollars = (n) => Math.min(99999, Math.max(0, Number(n) || 0));
  const paid = dollars(raw?.paid);
  const met = raw?.met === "" || raw?.met == null ? null : Math.min(paid, dollars(raw.met));
  return {
    paid,
    met,
    rxDeductible: Math.min(paid, dollars(raw?.rxDeductible)),
    firstVisits: Array.isArray(raw?.firstVisits) ? raw.firstVisits.slice(0, 3).map((n) => Math.floor(dollars(n))) : [],
    visits: {
      pt: Math.floor(dollars(raw?.visits?.pt)),
      chiro: Math.floor(dollars(raw?.visits?.chiro)),
    },
  };
}

export function cleanPeople(rawPeople, fallbackAges = "40", fallbackPregnancy = null) {
  if (Array.isArray(rawPeople) && rawPeople.length) {
    return rawPeople.slice(0, 12).map((p, i) => createPerson(p, i));
  }
  const parsed = parseAges(fallbackAges);
  const ages = parsed?.length ? parsed : [40];
  let matchedPreg = false;
  return ages.map((age, i) => {
    let pregnant = "none";
    if (!matchedPreg && fallbackPregnancy && age >= 19 && (fallbackPregnancy.age == null || fallbackPregnancy.age === age)) {
      pregnant = fallbackPregnancy.ended ? "ended" : "now";
      matchedPreg = true;
    }
    return createPerson({ id: `p${i + 1}`, age, pregnant }, i);
  });
}

export function cleanProgressByYear(rawByYear, fallbackProgress = null, fallbackYear = 2027) {
  const out = { 2026: cleanProgress(null), 2027: cleanProgress(null) };
  if (rawByYear && typeof rawByYear === "object") {
    if (rawByYear[2026]) out[2026] = cleanProgress(rawByYear[2026]);
    if (rawByYear[2027]) out[2027] = cleanProgress(rawByYear[2027]);
    return out;
  }
  if (fallbackProgress) {
    const yr = fallbackYear === 2026 ? 2026 : 2027;
    out[yr] = cleanProgress(fallbackProgress);
  }
  return out;
}

export function personProgressForYear(person, year = 2027) {
  const yr = Number(year) === 2026 ? 2026 : 2027;
  if (person?.progressByYear?.[yr]) return person.progressByYear[yr];
  const selYr = person?.selectedPlan?.kind === "market" ? (person.selectedPlan.year === 2026 ? 2026 : 2027) : 2027;
  if (person?.progress && selYr === yr) return cleanProgress(person.progress);
  return cleanProgress(null);
}

/**
 * Migrate a legacy saved household (without `raw.people`) into per-person records
 * without losing saved spending progress, plan selection, or family care assignments.
 * Keeps 2026 and 2027 spending strictly isolated by plan year.
 */
export function migrateLegacyHousehold({ people, care = {}, keep = [], mine = null, year = 2027, mode = "choose", family = null, apple = "" }) {
  if (!Array.isArray(people) || !people.length) return people;
  const assigned = family?.assigned && typeof family.assigned === "object" ? family.assigned : null;
  const perCare = people.map(() => ({}));
  for (const [id, qty] of Object.entries(care || {})) {
    const n = Math.min(365, Math.round(Number(qty) || 0));
    if (n < 1) continue;
    for (const line of distribute(id, n, assigned?.[id], people.length)) {
      perCare[line.person][id] = (perCare[line.person][id] || 0) + line.qty;
    }
  }
  people.forEach((p, i) => {
    p.care = perCare[i];
    p.keep = i === 0 ? (Array.isArray(keep) ? keep.map((k) => ({ ...k })) : []) : [];
    p.progressByYear = { 2026: cleanProgress(null), 2027: cleanProgress(null) };
    p.progress = p.progressByYear[year === 2026 ? 2026 : 2027];
  });

  if (mine?.[2026]) people[0].progressByYear[2026] = cleanProgress(mine[2026]);
  if (mine?.[2027]) people[0].progressByYear[2027] = cleanProgress(mine[2027]);

  const activeYr = year === 2026 ? 2026 : 2027;
  const hasSpending = (pr) => pr.paid > 0 || pr.met != null || pr.rxDeductible > 0 || pr.firstVisits.length > 0;
  const savedYear = mine?.[activeYr] ? activeYr : (mine?.[2027] ? 2027 : (mine?.[2026] ? 2026 : null));
  const m = savedYear ? mine[savedYear] : null;
  people[0].progress = people[0].progressByYear[activeYr];
  if (m) {
    const pr = people[0].progressByYear[savedYear];
    if (apple) {
      people[0].selectedPlan = { kind: "apple", id: apple, enrolled: true };
    } else if (m.plan && (hasSpending(pr) || mode === "have" || mode === "plan")) {
      people[0].selectedPlan = {
        kind: "market",
        id: m.plan,
        year: savedYear === 2026 ? 2026 : 2027,
        csr: ["73", "87", "94"].includes(String(m.csr || "")) ? String(m.csr) : "",
        enrolled: true,
      };
    }
  } else if (apple) {
    people[0].selectedPlan = { kind: "apple", id: apple, enrolled: true };
  }
  if (Array.isArray(family?.progress)) {
    family.progress.forEach((fp, i) => {
      if (i > 0 && i < people.length && fp && typeof fp === "object") {
        people[i].progressByYear[activeYr] = cleanProgress(fp);
        people[i].progress = people[i].progressByYear[activeYr];
      }
    });
  }
  return people;
}

export function personLabel(person, index) {
  const name = person?.name?.trim();
  return name || `Person ${index + 1}`;
}

export function activePerson(people, activeId) {
  return people.find((p) => p.id === activeId) || people[0];
}

export function hasSelectedCoverage(person) {
  if (!person) return false;
  if (isMedicare(person) || person.coverage === "none" || person.coverage === "workplace") return true;
  return Boolean(person.selectedPlan);
}

/** People in the household who need Marketplace or Apple Health coverage. */
export function marketplacePeople(people) {
  return (people || []).filter((p) => p.coverage === "market" && Number.isInteger(p.age) && p.age >= 0 && p.age <= 120);
}

/** Adult (19+) pregnancies among people shopping for Marketplace / Apple Health. */
export function activePregnancies(people) {
  return marketplacePeople(people)
    .filter((p) => p.age >= 19 && p.pregnant !== "none")
    .map((p) => ({ age: p.age, ended: p.pregnant === "ended" }));
}

export function personStatusBadge(person) {
  if (!person) return "";
  if (isMedicare(person)) return "Medicare";
  if (person.coverage === "none") return "No insurance";
  if (person.coverage === "workplace") return person.workplace?.payerName || "Workplace";
  if (person.selectedPlan?.kind === "apple") return "Apple Health";
  if (person.selectedPlan?.kind === "market") return "Plan selected";
  return "Shopping";
}
