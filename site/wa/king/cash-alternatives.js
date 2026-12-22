// Cash is an optional planning scenario. Only the choice is user state.
// Re-price from the current catalog and never count it as an insured claim.
import { workplaceYear } from "./wa-estimates.js?v=014eb4c9e1";
import { collectLocalCash } from "./hospital-prices.js?v=008df52289";
import { money, esc, isMedicare } from "../../medicare.js?v=82d0c44bb3";

const cents = (n) => Math.round(n * 100) / 100;

// Use every unit from a single hospital. Avoid combining unrelated providers
// or treating a negotiated amount as a cash price. Prefer a local example.
function facilityExample(it, county, rates, cash) {
  if (!it.codes?.length) return null;
  const parts = it.codes.map((code) => /^([A-Z0-9]{5})(?:×([1-9]\d?))?$/.exec(code));
  if (parts.some((p) => !p)) return null;
  function candidates(slug) {
    const rows = parts.map(([, code]) => collectLocalCash(slug === county ? rates : null, cash, slug, code));
    const matches = [];
    for (const row of rows[0]) {
      if (!row.name || !row.source?.startsWith("https://")) continue;
      const bundle = rows.map((lines) => lines.find((x) => x.name === row.name));
      if (bundle.some((x) => !x)) continue;
      const sum = (key) => bundle.reduce((n, x, i) => n + x[key] * Number(parts[i][2] || 1), 0) / 100;
      matches.push({
        label: row.name,
        source: row.source,
        low: sum("min"),
        high: sum("max"),
        component: true,
        note:
          "Hospital charges only" +
          (row.updated ? " · " + row.updated : "") +
          ". Clinician, supplies and other fees can add to the bill.",
      });
    }
    return matches;
  }
  let prices = candidates(county);
  if (!prices.length)
    prices = Object.keys(cash?.hospitals || {})
      .filter((s) => s !== county)
      .flatMap(candidates);
  if (!prices.length) return null;
  // Pick an observed hospital around the middle of the available prices.
  prices.sort((a, b) => a.low + a.high - (b.low + b.high) || a.label.localeCompare(b.label));
  return prices[Math.floor(prices.length / 2)];
}

export function cashExample(it, county, rates, cash) {
  if (it.group === "rx") {
    if (it.cash > 0 && it.cash_url?.startsWith("https://"))
      return {
        low: it.cash,
        high: it.cash,
        label: "Cost Plus Drugs",
        source: it.cash_url,
        note: "Published cash example with shipping. Confirm product and quantity.",
      };
    const extra = cash?.drugs?.[it.id];
    if (extra?.cash > 0 && extra.url?.startsWith("https://"))
      return {
        low: extra.cash,
        high: extra.cash,
        source: extra.url,
        label: "Cost Plus Drugs",
        note: "Published cash example with shipping. Confirm the exact product and quantity.",
      };
    // The drug catalog's numeric price is the existing NADAC-based fill
    // estimate. A medical item price can never be used as a cash rate.
    if (Number.isFinite(it.price) && it.price > 0)
      return {
        low: it.price,
        high: it.price,
        estimated: true,
        label: "Pharmacy cost estimate",
        source: "https://www.medicaid.gov/medicaid/nadac",
        note: "No retail quote on file. Uses the national pharmacy cost estimate plus a dispensing fee. Your pharmacy may charge more or less.",
      };
    return null;
  }
  const facility = facilityExample(it, county, rates, cash);
  if (facility) return facility;
  const vax = cash?.vaccines?.[it.id];
  if (vax?.low > 0 && vax.url?.startsWith("https://"))
    return {
      low: vax.low,
      high: vax.high >= vax.low ? vax.high : vax.low,
      component: true,
      doseOnly: true,
      estimated: true,
      label: "CDC Vaccine Price List",
      source: vax.url,
      note: vax.source || "Private-sector dose cost only; pharmacy or clinic administration fee may be extra.",
    };
  return null;
}

// Conservative self-pay benchmark when no published cash quote exists for an uninsured person.
// Never used for insured "Use cash" comparisons (cashExample stays strictly cash/NADAC/CDC).
// Distinguishes observed local 90th-percentile insurer rates from modeled statewide estimates.
export function uninsuredFallback(it) {
  if (!it || it.group === "rx") return null;
  if (it.price && typeof it.price === "object") {
    const entries = Object.values(it.price).filter((v) => v && typeof v === "object");
    const observed = entries.filter((v) => !v.est && !v.statewide && (v.n == null || v.n > 0));
    const pool = observed.length ? observed : entries;
    const modeled = !observed.length;
    let p90 = 0;
    for (const v of pool) {
      const rate = Number.isFinite(v.high) && v.high > 0 ? v.high : Number.isFinite(v.mid) && v.mid > 0 ? v.mid : 0;
      if (rate > p90) p90 = rate;
    }
    if (p90 > 0) {
      const rounded = cents(p90);
      return {
        low: rounded,
        high: rounded,
        fallback: true,
        modeled,
        label: modeled ? "Modeled WA insurer estimate" : "Local insurer benchmark (90th pct)",
        note: modeled
          ? "No local cash quote or local insurer claims on file. Uses a modeled statewide insurer estimate — actual self-pay charges may differ significantly. Ask for a written Good Faith Estimate."
          : "No published local cash quote on file. Uses the highest 90th-percentile commercial insurer rate observed locally as a conservative self-pay benchmark; ask for a written Good Faith Estimate.",
      };
    }
  }
  return null;
}

// Accurate aggregate disclosure for annual uninsured self-pay comparisons.
export function uninsuredSummary(uninsured) {
  const lines = uninsured?.lines || [];
  let cashTotal = 0,
    observedTotal = 0,
    modeledTotal = 0;
  let hasComponent = false,
    hasDoseOnly = false;
  for (const l of lines) {
    if (l.component) hasComponent = true;
    if (l.doseOnly) hasDoseOnly = true;
    if (l.owe == null) continue;
    if (l.fallback && l.modeled) modeledTotal += l.owe;
    else if (l.fallback) observedTotal += l.owe;
    else cashTotal += l.owe;
  }
  cashTotal = cents(cashTotal);
  observedTotal = cents(observedTotal);
  modeledTotal = cents(modeledTotal);
  const benchmarkTotal = cents(observedTotal + modeledTotal);
  const hasFallback = !!(uninsured?.hasFallback || benchmarkTotal > 0);
  const hasModeled = !!(uninsured?.hasModeled || modeledTotal > 0);

  let explanation;
  if (hasModeled && observedTotal > 0) {
    explanation =
      "No published cash price was available for some of your care. This estimate includes local commercial insurer benchmarks (90th pct) and modeled Washington insurer rates. Actual self-pay charges may be higher or lower.";
  } else if (hasModeled) {
    explanation =
      "No published cash price was available for some of your care. This estimate includes modeled Washington insurer rates (no local cash quote or local insurer claims on file). Actual self-pay charges may be higher or lower.";
  } else if (hasFallback) {
    explanation =
      "No published cash price was available for some of your care. This estimate includes local commercial insurer benchmarks (90th pct). Actual self-pay charges may be higher or lower.";
  } else if (hasDoseOnly || hasComponent) {
    explanation =
      "Self-pay estimates use published cash prices where available; hospital facility and vaccine dose prices may exclude clinician or administration fees.";
  } else {
    explanation = "Self-pay estimates use published cash prices for the care you entered.";
  }

  const parts = [];
  if (observedTotal > 0) parts.push(`${money(observedTotal)} from local insurer benchmarks`);
  if (modeledTotal > 0) parts.push(`${money(modeledTotal)} from modeled WA insurer estimates`);
  const breakdown =
    benchmarkTotal > 0
      ? `${money(benchmarkTotal)} of this estimate comes from insurer benchmarks (${parts.join(" and ")}), not published cash prices. Confirm self-pay prices with your providers.`
      : "";

  return {
    cashTotal,
    observedTotal,
    modeledTotal,
    benchmarkTotal,
    hasFallback,
    hasModeled,
    explanation,
    breakdown,
  };
}

export function cashChoice(person, it) {
  const { coverage, scenario: m = {} } = person;
  if (!isMedicare(person) && coverage !== "workplace") return null;
  // A wellness visit is a different service from a routine physical.
  if (it.id === "physical" && m.careTerms?.physical?.visitType === "wellness") return null;
  const wp = person.workplace;
  const key = coverage === "workplace" ? [wp?.payer, wp?.networkQuery, wp?.product] : m.supplement || "none";
  return { kind: "wa", year: 2027, plan: JSON.stringify([coverage, key]), item: it.id };
}

export function savedCash(person, it) {
  if (!person.cashCare?.length) return null;
  const c = cashChoice(person, it);
  return (
    c &&
    person.cashCare.find((x) => x.kind === c.kind && x.plan === c.plan && x.year === c.year && x.item === it.id)
  );
}

export function cashReason(person, it, q) {
  if (q.excluded) return "Not covered by this benefit";
  if (it.group === "rx" && isMedicare(person)) return "Part D is separate";
  if (q.conditional) return q.conditional;
  if (q.component) return "Only part of the bill is priced";
  if (q.reason || q.prompt || (q.total == null && q.owe == null)) return "Coverage or price is unconfirmed";
  if (person.coverage === "workplace" || q.applied > 0 || it.group === "dme") return "Compare with self-pay";
  return null;
}

export function chosenCash(person, it, count = 1) {
  if (!savedCash(person, it)) return null;
  const example = it.cashExample;
  if (!example)
    return {
      cash: true,
      label: "Cash rate unavailable",
      prompt: "No cash rate",
      note: "No current cash price is available. Remove the cash choice to use the plan estimate.",
    };
  const { component, estimated, label, note } = example;
  const low = cents(example.low * count),
    high = cents(example.high * count);
  return {
    cash: true,
    component,
    estimated,
    label: "Cash · " + label,
    note,
    ...(low === high ? { total: low } : { low, high, range: money(low) + "–" + money(high) }),
  };
}

// Keep the cash part separate from insured charges and all plan limits.
export function workplaceWithCash(person, basket, progress, paid, lookup) {
  const insured = [],
    cashLines = [];
  for (const entry of basket) {
    const line = chosenCash(person, entry.item, entry.qty);
    if (line) cashLines.push({ ...entry, ...line, owe: line.total ?? line.low, reason: line.prompt });
    else insured.push(entry);
  }
  const year = workplaceYear(insured, person.workplaceBenefits, progress, paid, lookup);
  for (const line of cashLines) {
    if (line.owe == null || line.component) year.missing.push(line.item.name);
    year.low = cents(year.low + (line.owe ?? 0));
    year.high = cents(year.high + (line.high ?? line.owe ?? 0));
  }
  year.total = year.low;
  year.lines.push(...cashLines);
  return year;
}

function source(url, label) {
  return /^https:\/\//.test(url || "")
    ? `<a href="${esc(url)}" target="_blank" rel="noreferrer">${esc(label)} ↗</a>`
    : esc(label);
}

export function cashControl(person, it, quote, compact = false) {
  if (!cashChoice(person, it)) return "";
  const saved = !!savedCash(person, it);
  const reason = cashReason(person, it, quote);
  if (!saved && (!reason || !it.cashExample)) return "";
  const p = it.cashExample;
  const value = p ? money(p.low) + (p.high > p.low ? "–" + money(p.high) : "") : "Unavailable";
  const scope = p?.component
    ? " · facility only"
    : p?.estimated
      ? it.group === "rx"
        ? " · pharmacy cost estimate"
        : " · estimated"
      : "";
  const status = quote.cash ? "Applies to remaining care" : reason || "Cash selected for this service";
  const terms = compact
    ? ""
    : `<p class="small">${p ? [source(p.source, p.label), ...(p.sources || []).map(([label, url]) => source(url, label))].join(" · ") + " · " + esc(p.note) : "No current cash price on file."}</p>
 <p class="small">This estimate keeps cash spending separate from your deductible and plan limits. Confirm that your provider can accept self-pay and verify the price first.</p>`;
  return `<div class="cash-option${compact ? " compact" : ""}">
 <label class="cash-choice"><input type="checkbox" ${compact ? "" : 'id="pay-cash"'} data-use-cash="${esc(it.id)}" aria-label="Use cash for ${esc(it.name)} · ${value}${scope}" ${saved ? "checked" : ""} ${!p && !saved ? "disabled" : ""}>
 <span>Use cash · ${value} per ${esc(p?.per || (it.group === "rx" ? "fill" : it.per || "service"))}${scope}<small>${esc(status)}</small></span></label>${terms}</div>`;
}
