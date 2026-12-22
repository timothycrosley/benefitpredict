// Shared by the national planner and the Washington care checklist.
// The entire reference is requested at once. Never send a ZIP or care selection.
export const medicarePath = "/releases/medicare-2027.1/US/fees.json";
export const medicareUrl = (host) =>
  (["localhost", "127.0.0.1"].includes(host) ? "" : "https://data.benefitpredict.org") + medicarePath;
export const isMedicare = (p) => p?.coverage === "medicare";
export const money = (n) =>
  n == null ? "Unavailable" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });
export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
export const rates2027 = Object.freeze({
  partB: 209.4,
  deductible: 292,
  inpatient: 1776,
  hospitalDay: 444,
  nursingDay: 222,
});
const round = (x) => Math.round(x * 100) / 100;
const number = (v, fallback = 0) => (v == null || v === "" ? fallback : Number(v));
let request;
export function loadMedicare() {
  return (request ||= fetch(medicareUrl(location.hostname))
    .then(async (response) => {
      if (!response.ok) throw Error("CMS fee file unavailable");
      const data = await response.json();
      if (data.year !== 2027 || !data.pfs || !data.zip || !data.dme) throw Error("Invalid CMS file");
      return data;
    })
    .catch(() => {
      request = null;
      return null;
    }));
}

export const fields = {
  deductible: ["Part B deductible left ($)", 292, 292],
  partBPremium: ["Monthly Part B premium ($)", 209.4, 10000],
  gapPremium: ["Monthly Medigap premium ($)", null, 10000],
  partAPremium: ["Monthly Part A premium ($)", 0, 10000],
  hospital: ["Hospital days in one benefit period", 0, 90],
  nursing: ["Covered skilled nursing days", 0, 100],
};
export function cleanMedicare(raw = {}) {
  const m = {};
  if (!raw || typeof raw !== "object") return m;
  for (const [key, [, , max]] of Object.entries(fields)) {
    const v = raw[key];
    if (
      ["number", "string"].includes(typeof v) &&
      v !== "" &&
      +v >= 0 &&
      +v <= max &&
      (["hospital", "nursing"].includes(key) ? Number.isInteger(+v) : Number.isFinite(+v))
    )
      m[key] = String(+v);
  }
  if (["none", "G", "F"].includes(raw.supplement)) m.supplement = raw.supplement;
  for (const k of ["homeZip", "providerZip"]) if (/^\d{5}(-?\d{4})?$/.test(raw[k])) m[k] = String(raw[k]);
  if (typeof raw.careId === "string" && /^[a-z0-9_]{1,80}$/.test(raw.careId)) m.careId = raw.careId;
  if (raw.careTerms?.physical?.visitType === "wellness") m.careTerms = { physical: { visitType: "wellness" } };
  for (const [id, r] of Object.entries(raw.careTerms || {})) {
    if (/^[a-z][a-z0-9_]{0,79}$/.test(id) && r?.setting === "1") (m.careTerms ||= {})[id] = { setting: "1" };
  }
  return m;
}

export function geography(data, zip) {
  const value = String(zip || "")
    .trim()
    .replace(/^(\d{5})-/, "$1");
  if (!/^\d{5}(\d{4})?$/.test(value)) return {};
  const zone = data?.zip[value.slice(0, 5)];
  if (!zone) return {};
  const [state, key, area] = zone;
  const suffix = value.length === 9 ? +value.slice(5) : -1;
  const locality = typeof key === "string" ? key : key.find(([lo, hi]) => suffix >= lo && suffix <= hi)?.[2];
  return { state, area, locality, split: !locality };
}

function equipment(data, zone, codes) {
  const lines = [];
  for (const entry of codes || []) {
    const [code, units = "1"] = entry.split("×");
    const choices = data?.dme[zone.area]?.[code] || data?.dme[zone.state + " (NR)"]?.[code];
    const price = choices?.NU || choices?.base || choices?.RR;
    if (!price || !/^[1-9]\d?$/.test(units)) return null;
    lines.push({ cost: price * Number(units), rental: !choices.NU && !choices.base });
  }
  if (!lines.length) return null;
  return { fee: lines.reduce((sum, r) => sum + r.cost, 0) / 100, rental: lines.some((r) => r.rental) };
}

const conditions = {
  chiro: "Only qualifying spinal manipulation.",
  acupuncture: "Only qualifying chronic low back pain within visit limits.",
  couples: "Requires medically necessary treatment of the member.",
  mole: "Cosmetic removal is excluded.",
  virtual: "Telehealth eligibility and payment vary by service and location.",
};
export function medicareQuote(it, model, data, count = 1) {
  const row = model.careTerms?.[it.id] || {};
  const wellness = it.id === "wellness" || (it.id === "physical" && row.visitType === "wellness");
  if (it.group === "rx")
    return {
      label: "Part D is separate",
      prompt: "Part D is separate",
      note: "Ordinary retail prescriptions are outside this Part A and B estimate. Compare your separate drug coverage or a cash price.",
    };
  if (it.id === "physical" && !wellness)
    return {
      excluded: true,
      label: "Routine physical excluded",
      note: "An annual physical is different from a Medicare wellness visit. Select the visit you scheduled.",
    };
  if (wellness || ["flu_shot", "covid_shot", "mammo", "colonoscopy", "pap"].includes(it.id)) {
    if (count > 1)
      return {
        label: "Check screening frequency",
        prompt: "Check frequency",
        note: "Only eligible screenings and vaccinations within Medicare frequency limits are free.",
      };
    return {
      total: 0,
      label: wellness ? "Medicare yearly wellness visit" : "Eligible prevention",
      note: "Assumes eligibility, assignment and timing requirements. Diagnostic work, treatment or additional tests can cost extra.",
    };
  }
  if (it.group === "lab")
    return {
      total: 0,
      label: "Covered diagnostic lab",
      note: "Assumes a medically necessary test ordered by your clinician. Other tests or visits can cost extra.",
    };
  const dme = it.group === "dme";
  const zip = dme ? model.homeZip : model.providerZip || model.homeZip;
  const zone = geography(data.rates, zip || data.zip);
  const locality = zone.locality || (!zip && !data.zip ? data.defaultLocality : null);
  const facility = it.id === "er" || !!it.facility || row.setting === "1";
  const schedule = data.rates?.pfs[locality];
  let fee, note;
  if (dme) {
    const order = equipment(data.rates, zone, it.codes);
    fee = order?.fee;
    note =
      (order?.rental ? "First rental month only. " : "One order. ") +
      (zone.area || "") +
      " · Confirm prescription, supplier assignment and quantities.";
  } else {
    const codes = it.id === "pt" && it.codes?.join(",") === "97110×2,97140" ? ["pt"] : it.codes || [];
    if (codes.length && !["virtual", "combined_scopes", "birth", "csection"].includes(it.id)) {
      const amounts = codes.map((line) => {
        const [code, units = "1"] = line.split("×");
        return schedule?.[code]?.[+facility] * Number(units);
      });
      if (amounts.every((n) => n > 0)) fee = amounts.reduce((a, b) => a + b) / 100;
    }
    note = facility
      ? "Clinician only. The hospital facility bill, anesthesia and other services are excluded."
      : "Assumes an independent office and Medicare assignment. Separate tests and other bills can add to your cost.";
    if (conditions[it.id]) note = conditions[it.id] + " " + note;
  }
  if (!fee) {
    const prompt = !data.rates
      ? "CMS rates unavailable"
      : dme && !zone.area
        ? "Enter home ZIP"
        : !dme && !locality
          ? zone.split
            ? "Enter provider ZIP+4"
            : "Enter provider ZIP"
          : "No matching fee";
    return { label: prompt, prompt, note: note + " " + prompt + ". No amount is included in your total." };
  }
  const left = number(model.deductible, rates2027.deductible);
  let applied = 0,
    total = 0;
  for (let i = 0; i < count; i++) {
    const used = Math.min(fee, round(left - applied));
    applied = round(applied + used);
    if (model.supplement !== "F")
      total = round(total + used + (model.supplement === "G" ? 0 : round((fee - used) * 0.2)));
  }
  return {
    total,
    applied,
    fee,
    component: facility,
    conditional: conditions[it.id],
    label: dme ? "Equipment" : "Part B",
    note,
  };
}

export function medicareYear(person, items, data, completed = {}, cash = () => null) {
  const m = { ...person.scenario };
  const gap = ["G", "F"].includes(m.supplement);
  const missing = [],
    partial = [],
    lines = [];
  if (gap && (m.gapPremium == null || m.gapPremium === "")) missing.push("Medigap premium");
  const premiums = round(
    12 * (number(m.partBPremium, rates2027.partB) + number(m.partAPremium) + (gap ? number(m.gapPremium) : 0)),
  );
  const extra = gap
    ? 0
    : (+m.hospital > 0 ? rates2027.inpatient + Math.max(+m.hospital - 60, 0) * rates2027.hospitalDay : 0) +
      Math.max(number(m.nursing) - 20, 0) * rates2027.nursingDay;
  let paid = 0,
    care = 0,
    spread = 0;
  for (const [id, quantity] of Object.entries(person.care || {})) {
    const item = items.get(id);
    if (!item) continue;
    const done = completed[id]?.items || [];
    if (done.some((d) => d.paid === "")) missing.push(item.name + " payment");
    paid += done.reduce((s, d) => s + number(d.paid), 0);
    const count = quantity - done.length;
    if (count < 1) continue;
    const q = cash(person, item, count) || medicareQuote(item, m, data, count);
    const name =
      id === "physical" && m.careTerms?.physical?.visitType === "wellness"
        ? "Medicare yearly wellness visit"
        : item.name;
    lines.push({ id, name, count, ...q });
    if (q.applied) m.deductible = round(number(m.deductible, 292) - q.applied);
    if (q.component || q.conditional) partial.push(name);
    if (q.total == null && q.low == null) missing.push(name);
    care += q.total ?? q.low ?? 0;
    if (q.high != null) spread += q.high - q.low;
  }
  const total = round(premiums + paid + care + extra);
  return {
    premiums,
    paid: round(paid),
    care: round(care),
    extra,
    lines,
    missing,
    partial,
    total,
    low: total,
    high: round(total + spread),
  };
}

// Ordinary (not high-deductible) policies only. Premiums stay separate from cost sharing.
export function medicareFields(model, zip = "") {
  const input = (key) => {
    const [label, initial, max] = fields[key];
    const days = ["hospital", "nursing"].includes(key);
    return `<label>${label}<input type="number" name="${key}" min="0" max="${max}" step="${days ? 1 : "0.01"}" placeholder="${initial ?? "Optional"}" value="${esc(model[key] ?? "")}"></label>`;
  };
  return `<div class="program-fields">
  <label>Home ZIP for equipment<input name="homeZip" autocomplete="off" pattern="[0-9]{5}" maxlength="5" placeholder="${esc(zip || "ZIP")}" value="${esc(model.homeZip || "")}"></label>
  <label>Provider ZIP for visits<input name="providerZip" autocomplete="off" pattern="[0-9]{5}(-?[0-9]{4})?" maxlength="10" placeholder="${esc(model.homeZip || zip || "ZIP or ZIP+4")}" value="${esc(model.providerZip || "")}"></label>
  <label>Standard Medicare supplement<select name="supplement">${["none", "G", "F"].map((key) => `<option value="${key}" ${model.supplement === key ? "selected" : ""}>${key === "none" ? "None" : "Medigap Plan " + key}</option>`).join("")}</select></label>
  ${["G", "F"].includes(model.supplement) ? input("gapPremium") : ""}
  ${input("deductible")}${input("partBPremium")}
  </div>
  <p class="small">These estimates assume Original Medicare (Parts A &amp; B). After the ${money(rates2027.deductible)} Part B deductible in 2027, your usual share is 20% for assigned services. Standard G covers that share. F also covers the deductible. Use only a policy you have. High-deductible versions differ.</p>
  <details><summary>Hospital and skilled nursing stays or Part A premium</summary><div class="program-fields">${input("hospital")}${input("nursing")}${input("partAPremium")}</div>
  <p class="small">One benefit period, up to 90 inpatient days and 100 covered skilled nursing days. Excludes lifetime reserve days, observation stays and separate clinician charges.</p></details>
  <p class="small"><a href="https://www.cms.gov/newsroom/fact-sheets/2027-medicare-parts-b-premiums-deductibles" target="_blank" rel="noreferrer">2027 Medicare costs</a> · <a href="https://www.medicare.gov/health-drug-plans/medigap/basics/compare-plan-benefits" target="_blank" rel="noreferrer">Medigap benefits</a> · <a href="https://www.medicare.gov/plan-compare/" target="_blank" rel="noreferrer">Part D is separate ↗</a></p>`;
}
