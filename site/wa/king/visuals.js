/**
 * Pure HTML/CSS visual components for BenefitPredict WA:
 * - FPL eligibility thermometer
 * - Stacked annual cost composition bar (premiums vs care paid vs remaining care)
 * - Deductible -> Out-of-pocket max spending journey track
 * - EOB Plan-pays vs You-owe split bar
 * - Care checklist progress bar
 *
 * Pure functions, no DOM. Tested in tests/visuals.test.mjs.
 */
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/** Horizontal FPL eligibility thermometer (0% to 450% FPL) with WA program thresholds. */
export function fplThermometer({ fpl, hasKids = false, hasPregnant = false, compact = false, prefix = "" }) {
  if (fpl == null || !Number.isFinite(fpl) || fpl < 0) return "";
  const MAX = 450;
  const pct = (v) => clamp((v / MAX) * 100, 0, 100).toFixed(1);
  const rounded = Math.round(fpl);
  const pinLeft = pct(fpl);

  const ticks = [
    { val: 138, label: "138%", title: "Apple Health Adults (≤138%)", active: fpl <= 138 },
    ...(hasPregnant ? [{ val: 215, label: "215%", title: "Apple Health Pregnancy (≤215%)", active: fpl <= 215 }] : []),
    { val: 250, label: "250%", title: "Silver CSR & Cascade Care (≤250%)", active: fpl <= 250 },
    ...(hasKids ? [{ val: 317, label: "317%", title: "Apple Health Kids (≤317%)", active: fpl <= 317 }] : []),
    { val: 400, label: "400%", title: "Federal Tax Credits (≤400%)", active: fpl <= 400 },
  ];

  const statusParts = [];
  if (fpl <= 138) statusParts.push("Apple Health (Medicaid) range");
  else {
    if (hasKids && fpl <= 317) statusParts.push("Kids: Apple Health");
    if (hasPregnant && fpl <= 215) statusParts.push("Pregnancy: Apple Health");
    if (fpl <= 250) statusParts.push("Silver savings + WA Cascade Care");
    else if (fpl <= 400) statusParts.push("Federal tax credits");
    else statusParts.push("Full marketplace prices (>400% FPL)");
  }

  const badgeText = prefix ? `${prefix} · ~${rounded}% FPL` : `${rounded}% FPL`;

  return `<div class="viz-fpl${compact ? " is-compact" : ""}" aria-label="Household income is approximately ${rounded}% of the federal poverty line: ${esc(statusParts.join(", "))}">
    <div class="viz-fpl-head">
      <span class="viz-fpl-badge"><strong>${esc(badgeText)}</strong></span>
      <span class="viz-fpl-status">${esc(statusParts.join(" · "))}</span>
    </div>
    <div class="viz-fpl-track">
      <div class="viz-fpl-zone zone-ah" style="left:0;width:${pct(138)}%" title="≤138% FPL: Apple Health Adults"></div>
      <div class="viz-fpl-zone zone-csr" style="left:${pct(138)}%;width:${(Number(pct(250)) - Number(pct(138))).toFixed(1)}%" title="138–250% FPL: Silver CSR & Cascade Care Savings"></div>
      <div class="viz-fpl-zone zone-aptc" style="left:${pct(250)}%;width:${(Number(pct(400)) - Number(pct(250))).toFixed(1)}%" title="250–400% FPL: Federal Premium Tax Credits"></div>
      <div class="viz-fpl-zone zone-full" style="left:${pct(400)}%;width:${(100 - Number(pct(400))).toFixed(1)}%" title=">400% FPL: Full price"></div>
      ${ticks.map((t) => `<span class="viz-fpl-tick${t.active ? " is-hit" : ""}" style="left:${pct(t.val)}%" title="${esc(t.title)}"><em>${esc(t.label)}</em></span>`).join("")}
      <span class="viz-fpl-pin" style="left:${pinLeft}%" title="Your household: ${rounded}% FPL"></span>
    </div>
  </div>`;
}

/** Stacked horizontal cost composition bar: Premiums vs Care paid vs Remaining care. */
export function costCompositionBar({ premium = 0, paid = 0, remaining = 0, reward = 0, usd0 }) {
  const gross = Math.max(0, premium) + Math.max(0, paid) + Math.max(0, remaining);
  if (gross <= 0) return "";
  const pPct = (Math.max(0, premium) / gross) * 100;
  const paidPct = (Math.max(0, paid) / gross) * 100;
  const remPct = Math.max(0, 100 - pPct - paidPct);

  return `<div class="viz-comp" aria-label="Cost breakdown: premiums ${usd0(premium)}, care paid ${usd0(paid)}, remaining care ${usd0(remaining)}">
    <div class="viz-comp-bar">
      ${pPct > 0 ? `<span class="viz-seg seg-prem" style="width:${pPct.toFixed(1)}%" title="Premiums: ${usd0(premium)}"></span>` : ""}
      ${paidPct > 0 ? `<span class="viz-seg seg-paid" style="width:${paidPct.toFixed(1)}%" title="Care paid so far: ${usd0(paid)}"></span>` : ""}
      ${remPct > 0 ? `<span class="viz-seg seg-rem" style="width:${remPct.toFixed(1)}%" title="Estimated remaining care: ${usd0(remaining)}"></span>` : ""}
    </div>
    <div class="viz-comp-legend">
      ${premium > 0 ? `<span><i class="swatch seg-prem"></i>Premiums <b>${usd0(premium)}</b> (${Math.round(pPct)}%)</span>` : ""}
      ${paid > 0 ? `<span><i class="swatch seg-paid"></i>Paid <b>${usd0(paid)}</b></span>` : ""}
      ${remaining > 0 ? `<span><i class="swatch seg-rem"></i>Remaining care <b>${usd0(remaining)}</b></span>` : ""}
      ${reward > 0 ? `<span class="viz-reward">Est. rewards <b>−${usd0(reward)}</b></span>` : ""}
    </div>
  </div>`;
}

/** Unified Deductible -> Out-of-Pocket Max spending journey visual track. */
export function spendingJourney({ label, deductible = 0, oopMax = 0, paid = 0, deductibleMet = 0, projectedRemaining = 0, estimated = false, usd0 }) {
  if (!oopMax || oopMax <= 0) return "";
  const paidClamped = clamp(paid, 0, oopMax);
  const projClamped = clamp(paidClamped + Math.max(0, projectedRemaining), paidClamped, oopMax);
  const paidPct = (paidClamped / oopMax) * 100;
  const projPct = ((projClamped - paidClamped) / oopMax) * 100;
  const dedPct = deductible > 0 && deductible < oopMax ? (deductible / oopMax) * 100 : null;
  const dedDone = deductible > 0 && deductibleMet >= deductible;
  const oopDone = paidClamped >= oopMax;

  return `<div class="viz-journey" aria-label="${esc(label)}: ${usd0(paidClamped)} paid of ${usd0(oopMax)} out-of-pocket limit">
    <div class="viz-journey-head">
      <strong>${esc(label)}${estimated ? ' <span class="muted small">(est.)</span>' : ""}</strong>
      <span class="viz-journey-nums"><b>${usd0(paidClamped)}</b> / ${usd0(oopMax)}${oopDone ? " ✓ Limit met" : ""}</span>
    </div>
    <div class="viz-journey-track">
      <div class="viz-journey-paid" style="width:${paidPct.toFixed(1)}%"></div>
      ${projPct > 0.2 ? `<div class="viz-journey-proj" style="left:${paidPct.toFixed(1)}%;width:${projPct.toFixed(1)}%" title="Projected remaining care: +${usd0(projClamped - paidClamped)}"></div>` : ""}
      ${dedPct != null ? `<span class="viz-journey-ded${dedDone ? " is-met" : ""}" style="left:${dedPct.toFixed(1)}%" title="Deductible: ${usd0(deductibleMet)} of ${usd0(deductible)}"></span>` : ""}
    </div>
    <div class="viz-journey-foot">
      <span>$0</span>
      ${dedPct != null ? `<span class="viz-ded-label${dedDone ? " is-met" : ""}">Deductible ${usd0(deductibleMet)}/${usd0(deductible)}${dedDone ? " ✓" : ""}</span>` : (deductible > 0 ? `<span>Deductible ${usd0(deductibleMet)}/${usd0(deductible)}${dedDone ? " ✓" : ""}</span>` : "")}
      <span>OOP max ${usd0(oopMax)}</span>
    </div>
  </div>`;
}

/** EOB horizontal split bar showing Plan pays vs You owe. */
export function billSplitBar({ allowed, owe, planPays, usd }) {
  const total = Math.max(0, Number(allowed) || 0);
  if (total <= 0) return "";
  const you = clamp(Number(owe) || 0, 0, total);
  const plan = clamp(Number(planPays) || 0, 0, total);
  const planPct = Math.round((plan / total) * 100);
  const youPct = Math.max(0, 100 - planPct);

  return `<div class="viz-split" aria-label="Bill split: plan pays ${usd(plan)} (${planPct}%), you owe ${usd(you)} (${youPct}%)">
    <div class="viz-split-bar">
      ${planPct > 0 ? `<span class="viz-seg seg-plan" style="width:${planPct}%"></span>` : ""}
      ${youPct > 0 ? `<span class="viz-seg seg-you" style="width:${youPct}%"></span>` : ""}
    </div>
    <div class="viz-split-legend">
      <span><i class="swatch seg-plan"></i>Plan pays <b>${usd(plan)}</b> (${planPct}%)</span>
      <span><i class="swatch seg-you"></i>You owe <b>${usd(you)}</b> (${youPct}%)</span>
    </div>
  </div>`;
}

/** Compact care checklist progress bar. */
export function checklistProgressBar({ done = 0, total = 0, paid = 0, usd0 }) {
  if (total <= 0) return "";
  const pct = Math.round((clamp(done, 0, total) / total) * 100);
  return `<div class="viz-cl-prog" aria-label="${done} of ${total} planned visits completed">
    <div class="viz-cl-head">
      <span><b>${done}</b> of <b>${total}</b> completed (${pct}%)</span>
      ${paid > 0 ? `<span><b>${usd0(paid)}</b> recorded</span>` : ""}
    </div>
    <div class="meter"><i style="width:${pct}%"></i></div>
  </div>`;
}
