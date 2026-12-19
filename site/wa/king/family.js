/** Household and bill-progress controls. Only store assignments for an exact match of covered ages. */
const field = id => document.getElementById(id);
const dollars = n => n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const member = (age, i) => `Person ${i + 1} · age ${age}`;
const selected = (value, current) => String(value) === String(current) ? " selected" : "";

export function cleanFamily(data, care) {
  const assigned = Object.fromEntries(Object.entries(data?.assigned || {}).filter(([id, p]) =>
    Object.hasOwn(care, id) && (p === "split" || (Number.isInteger(p) && p >= 0 && p < 12))));
  return { assigned, roster: typeof data?.roster === "string" ? data.roster : "",
    months: Number.isInteger(data?.months) && data.months >= 1 && data.months <= 12 ? data.months : 12,
    hospital: data?.hospital === true };
}

export const familyOptions = ({ family }) => ({ months: family.months, hospital: family.hospital });

/**
 * Compute shared family deductible/OOP standing and the effective design for one member
 * when multiple people share the same marketplace plan.
 */
export function familyStanding(design, memberProgressList, activeIndex, E) {
  const count = Math.max(1, memberProgressList.length);
  const family = E.familyLimits(design, count);
  const years = memberProgressList.map((p) => E.newYear(design, p));
  const totals = {
    deductible: Math.min(family.deductible, years.reduce((s, y) => s + y.deductible, 0)),
    rxDeductible: Math.min(family.rxDeductible || 0, years.reduce((s, y) => s + y.rxDeductible, 0)),
    oop: Math.min(family.oop, years.reduce((s, y) => s + y.oop, 0)),
  };
  if (count < 2) {
    return { count, family, years, totals, effectiveDesign: design };
  }
  const active = years[activeIndex] || years[0];
  const others = {
    deductible: totals.deductible - active.deductible,
    rxDeductible: totals.rxDeductible - active.rxDeductible,
    oop: totals.oop - active.oop,
  };
  const effectiveDesign = {
    ...design,
    deductible: Math.min(family.aggregate ? family.deductible : design.deductible, Math.max(0, family.deductible - others.deductible)),
    rx_deductible: design.rx_deductible ? Math.min(design.rx_deductible, Math.max(0, (family.rxDeductible || 0) - others.rxDeductible)) : 0,
    oop_max: Math.min(design.oop_max, Math.max(0, family.oop - others.oop)),
  };
  return { count, family, years, totals, effectiveDesign };
}

export function distribute(item, qty, target, count) {
  if (target === "split" && count > 1) {
    return Array.from({ length: count }, (_, person) => ({
      item, person, qty: Math.floor(qty / count) + Number(person < qty % count),
    })).filter(line => line.qty);
  }
  return [{ item, qty, person: Number.isInteger(target) && target >= 0 && target < count ? target : 0 }];
}

export function enrollmentDate(date = new Date(), compact = false) {
  const local = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Los_Angeles" }).format(date);
  if (local >= "2026-11-01" && local <= "2027-01-15") {
    const december = local <= "2026-12-31";
    if (compact) return december ? "Enroll by Dec 31 for Jan 1 coverage" : "Enroll by Jan 15 for Feb 1 coverage";
    return december ? "Pick a plan by Dec 31, 2026 for Jan 1 coverage, or by Jan 15, 2027 for Feb 1"
      : "Pick a plan by Jan 15, 2027 for Feb 1 coverage";
  }
  if (compact) return "";
  if (local < "2026-11-01") return "Check 2027 enrollment dates";
  if (local <= "2027-12-31") return "2027 open enrollment ended. Check special enrollment or Apple Health eligibility";
  return "These estimates use past plan years. Check current coverage";
}

export function renderFamily(state, ui, help, items, skip) {
  const { ages } = help;
  const f = state.family = cleanFamily(state.family, state.care);
  const roster = ages.join(",");
  const changed = f.roster !== roster && Object.keys(f.assigned).length;
  if (changed) {
    f.assigned = {};
    field("assignment-reset").hidden = false;
  }
  f.roster = roster;
  field("medicare").hidden = !help.medicareCheck && !ui.medicareClear;
  field("medicare-clear").checked = !!ui.medicareClear;
  field("employer").checked = !!ui.employer;
  field("months").value = f.months;
  field("partial-year").hidden = f.months === 12;
  field("hospital-scenario").checked = f.hospital;
  field("facility-choice").hidden = !f.hospital && !Object.keys(state.care).some(id => items.get(id)?.hospital);
  field("assign-hint").hidden = ages.length < 2 || !Object.keys(state.care).length;
  for (const li of field("cart").querySelectorAll("[data-line]")) {
    const id = li.dataset.line;
    if (skip.includes(id)) {
      li.insertAdjacentHTML("beforeend", '<span class="assign hint">Outside the estimate · possible Apple Health coverage</span>');
      continue;
    }
    if (ages.length < 2) continue;
    const p = f.assigned[id] ?? 0;
    const select = document.createElement("select");
    select.dataset.assign = id;
    select.className = "assign";
    select.setAttribute("aria-label", "Who needs " + items.get(id).name + "?");
    select.innerHTML = ages.map((age, i) => `<option value="${i}"${selected(i, p)}>${member(age, i)}</option>`).join("") +
      (state.care[id] > 1 ? `<option value="split"${selected("split", p)}>Split evenly</option>` : "");
    li.append(select);
  }
}

export function familyNote(help) {
  if (help.medicareCheck) return '<p class="note"><b>Check Medicare eligibility first.</b> These are full prices. Review the age question in Your household before relying on this comparison.</p>';
  if (help.medicaid || help.nobodyLeft) return '<p class="note"><b>Check Apple Health first.</b> These marketplace estimates are for comparison. Review the eligibility notes below.</p>';
  if (help.ages.length < 2) return "";
  return '<p class="small">Assign care to each person in Expected care. We start with person 1 and estimate separate spending toward a shared family limit.</p>';
}

export function familySummary({ family, run, design }) {
  let over = run.lines.filter(line => line.beyondLimit).map(line => `<p class="note">Person ${line.person + 1} · ${line.beyondLimit} ${line.item.benefit === "pt" ? "rehab" : "chiropractic"} visit${line.beyondLimit > 1 ? "s" : ""} above the assumed ${design.visits[line.item.benefit]}-visit allowance. We count ${dollars(line.uncovered)} outside the spending limit. Confirm shared limits and exceptions.</p>`).join("");
  if (run.lines.some(line => line.item.benefit === "acupuncture" && line.qty > 12))
    over += '<p class="note">We priced every acupuncture visit as covered. Check referral requirements and any visit limits after the first 12.</p>';
  if (over) over += '<p class="small"><a href="https://app.leg.wa.gov/WAC/default.aspx?cite=284-43-5642" target="_blank" rel="noopener noreferrer">Washington benchmark visit limits</a></p>';
  const delivery = run.lines.some(line => ["birth", "csection"].includes(line.item.facility));
  const fees = run.lines.some(line => line.item.facility)
    ? `<p class="small">Facility estimates use county prices. ${delivery ? "Delivery fees use just six observations. Newborn care may be billed separately. " : ""}Anesthesia, pathology and tests may cost extra.</p>` : "";
  if (run.people.length < 2) return over + fees;
  return `<div class="small family-summary"><strong>Family spending</strong>
    <p>${dollars(family.deductible)} family deductible${family.rxDeductible ? " plus " + dollars(family.rxDeductible) + " for drugs" : ""} · ${dollars(family.oop)} family out-of-pocket limit.</p>
    <p>${family.aggregate ? "The family deductible must be met before deductible-based benefits begin." : "Benefits begin when the individual or family deductible is met for services subject to it."}
    ${family.estimated ? "We assume twice the individual amounts. Verify the family terms." : ""}</p>
    ${run.people.map(({ age, year, owe }, i) => `<p><b>${member(age, i)}</b> · ${dollars(owe)} in bills · ${dollars(year.deductible + year.rxDeductible)} toward deductibles · ${dollars(year.oop)} toward the spending limit</p>`).join("")}</div>${over}${fees}`;
}

export function renderProgress(design, current, it, names, key) {
  const root = field("progress-fields");
  const limit = design.visits?.[it.benefit];
  const signature = [key, current.csr, limit ? it.benefit : ""].join(":");
  // Preserve focus and partial input while estimating each keystroke.
  if (root.dataset.design !== signature) {
    root.dataset.design = signature;
    root.innerHTML = [
      design.rx_deductible ? `<label>Drug deductible met (included in what you paid)<input type="number" data-progress="rx" min="0" max="${design.rx_deductible}" step="any" inputmode="decimal" placeholder="0" value="${current.rxDeductible || ""}"></label>` : "",
      ...(design.first || []).map((offer, i) => `<label>Discounted visits used (up to ${offer.count}) · ${offer.rows.map(r => names[r]).join(", ")}
        <input type="number" data-progress="first" data-index="${i}" min="0" max="${offer.count}" step="1" inputmode="numeric" placeholder="0" value="${current.firstVisits?.[i] || ""}"></label>`),
      limit ? `<label>${it.benefit === "pt" ? "Outpatient rehab" : "Chiropractic"} visits used this year
        <input data-progress="visits" data-row="${it.benefit}" type="number" min="0" max="999" step="1" inputmode="numeric" placeholder="0" value="${current.visits?.[it.benefit] || ""}"></label>
        <p class="hint">We assume ${limit} visits per year. Verify any exceptions and shared limits with your plan.</p>` : "",
    ].join("");
    root.hidden = !root.innerHTML;
  }
  if (root.querySelector(":invalid")) return "Check the amounts and visit counts for this plan.";
  if ((current.met || 0) + (current.rxDeductible || 0) > current.paid + 0.0001) return "The two deductibles together can’t exceed what you’ve paid.";
  return "";
}

export function wireFamily(stateOf, ui, drawChoose, mine, setMine, drawHave) {
  field("months").innerHTML = Array.from({ length: 12 }, (_, i) =>
    `<option value="${12 - i}">${new Date(2027, i, 1).toLocaleDateString("en-US", {month:"long"})} · ${12 - i} month${i === 11 ? "" : "s"}</option>`).join("");
  field("months").onchange = e => { stateOf().family.months = Number(e.target.value); drawChoose(); };
  field("hospital-scenario").onchange = e => { stateOf().family.hospital = e.target.checked; drawChoose(); };
  field("employer").onchange = e => { ui.employer = e.target.checked; drawChoose(); };
  field("medicare-clear").onchange = e => { ui.medicareClear = e.target.checked; drawChoose(); };
  field("ages").addEventListener("input", () => { ui.medicareClear = false; });
  field("cart").addEventListener("change", e => {
    const id = e.target.dataset.assign;
    if (!id) return;
    stateOf().family.assigned[id] = e.target.value === "split" ? "split" : Number(e.target.value);
    field("assignment-reset").hidden = true;
    drawChoose();
    field("cart").querySelector(`[data-assign="${id}"]`)?.focus({ preventScroll: true });
  });
  field("progress-fields").oninput = ({ target }) => {
    const amount = Math.max(0, Number(target.value) || 0);
    const { progress, index, row } = target.dataset;
    if (progress === "rx") setMine({ rxDeductible: amount });
    if (progress === "first") {
      const firstVisits = [...(mine().firstVisits || [])];
      firstVisits[index] = amount;
      setMine({ firstVisits });
    }
    if (progress === "visits") setMine({ visits: { ...mine().visits, [row]: amount } });
    drawHave();
  };
}
