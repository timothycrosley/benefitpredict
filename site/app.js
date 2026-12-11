/**
 * Full-Featured Static Seattle ACA Healthcare Cost Explorer
 * - Multi-category annual care basket with unified deductible & upfront-visit copay simulation
 * - Live leaderboard ranking all synced Seattle ACA plans (OOP or Premium + OOP)
 * - Instant client-side search across all 41 CPT/HCPCS codes & verified Seattle providers/DMEs
 * - Shareable URL hash state, CSV export, and dark mode
 */

const BUNDLE_LABELS = {
  all: "All Categories",
  visits: "Doctor & Virtual Care",
  medications: "Prescriptions & Meds",
  therapy: "Mental Health",
  labs: "Bloodwork & Labs",
  imaging: "X-Rays, MRIs & CTs",
  pt: "PT, Chiro & Acupuncture",
  womens: "Women's Health & OB-GYN",
  derm: "Dermatology & Allergy",
  procedures: "Procedures & Preventive",
  cpap: "CPAP & Sleep",
};

// Official CMS / Washington State ACA 3:1 age rating curve (normalized to age 40 = 1.278)
const ACA_AGE_FACTORS = {
  21: 1.000, 22: 1.000, 23: 1.000, 24: 1.000, 25: 1.004, 26: 1.024, 27: 1.048, 28: 1.087, 29: 1.119,
  30: 1.135, 31: 1.159, 32: 1.183, 33: 1.198, 34: 1.214, 35: 1.222, 36: 1.230, 37: 1.238, 38: 1.246, 39: 1.262,
  40: 1.278, 41: 1.302, 42: 1.325, 43: 1.357, 44: 1.397, 45: 1.444, 46: 1.500, 47: 1.563, 48: 1.635, 49: 1.706,
  50: 1.786, 51: 1.865, 52: 1.952, 53: 2.040, 54: 2.135, 55: 2.230, 56: 2.333, 57: 2.437, 58: 2.548, 59: 2.603,
  60: 2.714, 61: 2.810, 62: 2.873, 63: 2.952, 64: 3.000,
};

function getAgeMultiplier(age) {
  const clamped = Math.max(21, Math.min(64, Math.round(age || 40)));
  return (ACA_AGE_FACTORS[clamped] || 1.278) / 1.278;
}

function getNetMonthlyPremium(plan) {
  const base40 = plan.est_monthly_premium || 0;
  const ageAdj = base40 * getAgeMultiplier(state.userAge);
  return Math.max(0, ageAdj - (state.monthlySubsidy || 0));
}

const SCENARIOS = {
  healthy: {
    99395: 1,
    VIRTUAL_PCP: 3,
    99213: 1,
    85025: 1,
    80053: 1,
    80061: 1,
    90471: 1,
  },
  therapy: {
    90791: 1,
    VIRTUAL_MH: 12,
    90834: 12,
    99395: 1,
    VIRTUAL_PCP: 2,
  },
  mri_pt: {
    99204: 1,
    73721: 1,
    97162: 1,
    97110: 12,
    97140: 6,
  },
  prenatal: {
    76801: 1,
    76805: 1,
    59400: 1,
    85025: 2,
    81001: 4,
    VIRTUAL_PCP: 2,
  },
  derm_allergy: {
    99395: 1,
    99213: 1,
    11102: 1,
    95004: 10,
    95115: 6,
    RX_FLUTICASONE: 12,
    RX_AZELASTINE: 12,
    VIRTUAL_PCP: 2,
  },
  cpap_p30i: {
    A7034: 2,
    A7033: 6,
    A7035: 2,
    A4604: 2,
    A7038: 12,
    A7046: 2,
    99395: 1,
    99214: 2,
    VIRTUAL_PCP: 2,
  },
  clear: {},
};

const fmt = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const state = {
  meta: null,
  plans: [],
  catalog: null,
  allItems: [],
  allRates: {}, // code -> { carrier -> rateObj }
  providers: [],
  activeView: "ranker",
  activeCategory: "all",
  openBuilderCat: null,
  activeScenario: "healthy",
  planAId: "87718WA2150001", // Regence Bronze Essential 9000 (2027 King County)
  planBId: "49831WA1940003", // Premera Preferred Bronze EPO 6650 (2027 King County)
  deductibleMet: 0,
  userAge: 40,
  monthlySubsidy: 0,
  includePremiums: false,
  show2026Reference: false,
  metalFilter: "all",
  codeSearch: "",
  providerSearch: "",
  basket: {}, // code -> annual qty
};

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    el.hidden = true;
  }, 2400);
}

/**
 * Simulate an entire annual care basket against a single ACA plan,
 * properly tracking virtual care copays, upfront office-visit copays,
 * ACA $0 preventive care, cumulative deductible, post-deductible coinsurance, and OOP max.
 */
function simulatePlan(plan, basket) {
  let dedSpent = state.deductibleMet;
  let oopSpent = state.deductibleMet;
  let upfrontVisitsUsed = 0;
  let totalOop = 0;
  let totalAllowed = 0;
  let missingCodes = 0;

  const lineResults = {};

  for (const item of state.allItems) {
    const qty = Number(basket[item.code] || 0);
    const rateEntry = state.allRates[item.code]?.[plan.carrier];
    const unitRate = rateEntry ? rateEntry.rate : null;

    if (unitRate === null) {
      if (qty > 0) missingCodes++;
      lineResults[item.code] = { unitOop: null, annualOop: 0, negotiatedUnit: null };
      continue;
    }

    // Compute per-unit preview at current deductible state
    const unitPreview = calcSingleUnitOop(item, unitRate, plan, dedSpent, oopSpent, upfrontVisitsUsed);

    let itemAnnualOop = 0;
    for (let i = 0; i < qty; i++) {
      const step = calcSingleUnitOop(item, unitRate, plan, dedSpent, oopSpent, upfrontVisitsUsed);
      itemAnnualOop += step.patient;
      totalOop += step.patient;
      totalAllowed += unitRate;
      dedSpent = step.nextDedSpent;
      oopSpent = step.nextOopSpent;
      upfrontVisitsUsed = step.nextUpfrontUsed;
    }

    lineResults[item.code] = {
      unitOop: unitPreview.patient,
      annualOop: itemAnnualOop,
      negotiatedUnit: unitRate,
    };
  }

  const netMonthlyPremium = getNetMonthlyPremium(plan);
  const annualPremium = netMonthlyPremium * 12;
  return {
    plan,
    totalOop,
    netMonthlyPremium,
    annualPremium,
    totalWithPremium: totalOop + annualPremium,
    totalAllowed,
    finalDedSpent: Math.min(dedSpent, plan.deductible_individual),
    finalOopSpent: Math.min(oopSpent, plan.oop_max_individual),
    upfrontVisitsUsed,
    missingCodes,
    lineResults,
  };
}

function calcSingleUnitOop(item, unitRate, plan, dedSpent, oopSpent, upfrontUsed) {
  const remOop = Math.max(0, plan.oop_max_individual - oopSpent);
  if (item.aca_preventive || remOop <= 0) {
    return { patient: 0, nextDedSpent: dedSpent, nextOopSpent: oopSpent, nextUpfrontUsed: upfrontUsed };
  }

  // Prescription Medication Tiers (WA $35 insulin cap + Tier 1–4 + pharmacy "lesser-of" rule)
  if (item.is_medication) {
    const rx = plan.rx_tiers || {};
    if (item.insulin_cap) {
      const cap = rx.insulin_cap != null ? rx.insulin_cap : 35.0;
      const patient = Math.min(unitRate, cap, remOop);
      return {
        patient,
        nextDedSpent: dedSpent,
        nextOopSpent: oopSpent + patient,
        nextUpfrontUsed: upfrontUsed,
      };
    }
    const tier = rx[String(item.rx_tier || 1)];
    if (tier) {
      if (tier.ded_waived) {
        const raw = tier.type === "copay" ? Math.min(tier.val, unitRate) : unitRate * tier.val;
        const patient = Math.min(raw, remOop);
        return {
          patient,
          nextDedSpent: dedSpent,
          nextOopSpent: oopSpent + patient,
          nextUpfrontUsed: upfrontUsed,
        };
      }
      const remDed = Math.max(0, plan.deductible_individual - dedSpent);
      const dedApplied = Math.min(unitRate, remDed);
      const postDed = unitRate - dedApplied;
      const postShare =
        postDed > 0
          ? tier.type === "copay"
            ? Math.min(tier.val, postDed)
            : postDed * tier.val
          : 0;
      const patient = Math.min(dedApplied + postShare, remOop);
      return {
        patient,
        nextDedSpent: dedSpent + Math.min(dedApplied, patient),
        nextOopSpent: oopSpent + patient,
        nextUpfrontUsed: upfrontUsed,
      };
    }
  }

  // Dedicated Virtual Care benefit (e.g. Regence Bronze Essential 9000: $0 covered in full, deductible waived)
  if (
    item.is_virtual_care &&
    plan.virtual_care_copay !== null &&
    plan.virtual_care_copay !== undefined
  ) {
    const vCopay = Math.min(unitRate, plan.virtual_care_copay, remOop);
    return {
      patient: vCopay,
      nextDedSpent: dedSpent,
      nextOopSpent: oopSpent + vCopay,
      nextUpfrontUsed: upfrontUsed,
    };
  }

  // Upfront office-visit copay (e.g. Regence Bronze Essential 9000: 4 visits @ $60, deductible waived)
  if (
    item.is_office_visit &&
    plan.upfront_visit_copay !== null &&
    plan.upfront_visit_copay !== undefined &&
    upfrontUsed < (plan.upfront_visits_count || 0)
  ) {
    const copay = Math.min(unitRate, plan.upfront_visit_copay, remOop);
    return {
      patient: copay,
      nextDedSpent: dedSpent, // copay counts toward OOP max, not deductible
      nextOopSpent: oopSpent + copay,
      nextUpfrontUsed: upfrontUsed + 1,
    };
  }

  const remDed = Math.max(0, plan.deductible_individual - dedSpent);
  let patient = 0;
  let dedApplied = 0;
  if (plan.dme_subject_to_deductible) {
    dedApplied = Math.min(unitRate, remDed);
    const postDed = unitRate - dedApplied;
    patient = dedApplied + postDed * plan.dme_coinsurance;
  } else {
    patient = unitRate * plan.dme_coinsurance;
  }
  patient = Math.min(patient, remOop);
  return {
    patient,
    nextDedSpent: dedSpent + Math.min(dedApplied, patient),
    nextOopSpent: oopSpent + patient,
    nextUpfrontUsed: upfrontUsed,
  };
}

function calcRetailTotal(basket) {
  let total = 0;
  for (const item of state.allItems) {
    const qty = Number(basket[item.code] || 0);
    if (qty > 0 && item.retail_benchmark?.price != null) {
      total += item.retail_benchmark.price * qty;
    }
  }
  return total;
}

function applyScenario(key) {
  state.activeScenario = key;
  state.basket = { ...(SCENARIOS[key] || {}) };
  document.querySelectorAll("#scenario-bar .chip").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.scenario === key);
  });
}

function getVisiblePlans() {
  return state.plans.filter(
    (p) => state.show2026Reference || p.active_2027_king_county !== false
  );
}

function populatePlanSelects() {
  const visible = getVisiblePlans();
  const selA = document.getElementById("plan-a");
  const selB = document.getElementById("plan-b");
  selA.innerHTML = "";
  selB.innerHTML = "";
  if (!visible.some((p) => p.plan_id === state.planAId) && visible[0]) {
    state.planAId = visible[0].plan_id;
  }
  if (!visible.some((p) => p.plan_id === state.planBId) && visible[1]) {
    state.planBId = visible[1].plan_id;
  }
  for (const p of visible) {
    const tag = p.active_2027_king_county === false ? " [2026 Only]" : "";
    const label = `${p.carrier.toUpperCase()} — ${p.plan_name}${tag} ($${p.deductible_individual.toLocaleString()} ded)`;
    selA.add(new Option(label, p.plan_id, false, p.plan_id === state.planAId));
    selB.add(new Option(label, p.plan_id, false, p.plan_id === state.planBId));
  }
}

function renderCategoryTabs() {
  const nav = document.getElementById("category-tabs");
  nav.innerHTML = "";
  const keys = ["all", ...Object.keys(state.catalog.bundles)];
  for (const k of keys) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "tab-btn";
    btn.role = "tab";
    btn.dataset.category = k;
    btn.setAttribute("aria-selected", String(k === state.activeCategory));
    btn.textContent = BUNDLE_LABELS[k] || k;
    nav.appendChild(btn);
  }
}

function renderRanker(simA, simB, retailTotal) {
  const planA = simA.plan;
  const planB = simB.plan;

  const metricA = state.includePremiums ? simA.totalWithPremium : simA.totalOop;
  const metricB = state.includePremiums ? simB.totalWithPremium : simB.totalOop;

  document.getElementById("card-a-carrier").textContent = `${planA.carrier.toUpperCase()} · ${planA.metal_level}`;
  document.getElementById("card-a-name").textContent = planA.plan_name;
  document.getElementById("card-a-total").textContent = fmt.format(metricA);
  document.getElementById("card-a-sub").textContent = state.includePremiums
    ? `OOP ${fmt.format(simA.totalOop)} + Est. Premium ${fmt.format(simA.annualPremium)}/yr`
    : `Out-of-pocket for your care list${simA.upfrontVisitsUsed ? ` (${simA.upfrontVisitsUsed} upfront $${planA.upfront_visit_copay} visit copay${simA.upfrontVisitsUsed === 1 ? "" : "s"})` : ""}`;
  const pctA = planA.deductible_individual > 0 ? Math.min(100, (simA.finalDedSpent / planA.deductible_individual) * 100) : 100;
  document.getElementById("card-a-bar").style.width = `${pctA}%`;
  document.getElementById("card-a-ded-text").textContent =
    `Deductible progress: ${fmt.format(simA.finalDedSpent)} / ${fmt.format(planA.deductible_individual)} (${Math.round(pctA)}%)`;

  document.getElementById("card-b-carrier").textContent = `${planB.carrier.toUpperCase()} · ${planB.metal_level}`;
  document.getElementById("card-b-name").textContent = planB.plan_name;
  document.getElementById("card-b-total").textContent = fmt.format(metricB);
  document.getElementById("card-b-sub").textContent = state.includePremiums
    ? `OOP ${fmt.format(simB.totalOop)} + Est. Premium ${fmt.format(simB.annualPremium)}/yr`
    : `Out-of-pocket for your care list${simB.upfrontVisitsUsed ? ` (${simB.upfrontVisitsUsed} upfront $${planB.upfront_visit_copay} visit copay${simB.upfrontVisitsUsed === 1 ? "" : "s"})` : ""}`;
  const pctB = planB.deductible_individual > 0 ? Math.min(100, (simB.finalDedSpent / planB.deductible_individual) * 100) : 100;
  document.getElementById("card-b-bar").style.width = `${pctB}%`;
  document.getElementById("card-b-ded-text").textContent =
    `Deductible progress: ${fmt.format(simB.finalDedSpent)} / ${fmt.format(planB.deductible_individual)} (${Math.round(pctB)}%)`;

  document.getElementById("card-retail-total").textContent = fmt.format(retailTotal);

  const cardA = document.getElementById("card-plan-a");
  const cardB = document.getElementById("card-plan-b");
  const cardR = document.getElementById("card-retail");
  [cardA, cardB, cardR].forEach((c) => c.classList.remove("winner"));
  const minVal = Math.min(metricA, metricB, retailTotal);
  if (metricA + metricB + retailTotal > 0) {
    if (metricA === minVal) cardA.classList.add("winner");
    else if (metricB === minVal) cardB.classList.add("winner");
    else cardR.classList.add("winner");
  }

  // Basket summary text
  const activeLines = Object.entries(state.basket).filter(([, q]) => q > 0);
  const totalUnits = activeLines.reduce((acc, [, q]) => acc + q, 0);
  document.getElementById("basket-summary-text").textContent =
    activeLines.length > 0
      ? `${activeLines.length} services (${totalUnits} total units/yr) in your basket · Edit items in Tab 2.`
      : `Your basket is empty — pick a scenario above or add quantities in Tab 2.`;

  // Rank visible plans (active 2027 King County by default, + 2026 reference if toggled)
  const filteredPlans = getVisiblePlans().filter(
    (p) => state.metalFilter === "all" || p.metal_level === state.metalFilter
  );
  const sims = filteredPlans.map((p) => simulatePlan(p, state.basket));
  sims.sort((a, b) => {
    const va = state.includePremiums ? a.totalWithPremium : a.totalOop;
    const vb = state.includePremiums ? b.totalWithPremium : b.totalOop;
    return va - vb;
  });

  const maxCost = Math.max(
    1,
    ...sims.map((s) => (state.includePremiums ? s.totalWithPremium : s.totalOop))
  );

  const list = document.getElementById("ranker-list");
  list.innerHTML = "";
  sims.forEach((s, idx) => {
    const mainCost = state.includePremiums ? s.totalWithPremium : s.totalOop;
    const oopPct = (s.totalOop / maxCost) * 100;
    const premPct = state.includePremiums ? (s.annualPremium / maxCost) * 100 : 0;

    const upfrontNote =
      s.plan.upfront_visit_copay != null
        ? s.plan.upfront_visits_count >= 100
          ? `$${s.plan.upfront_visit_copay} office visit copay`
          : `${s.plan.upfront_visits_count} upfront $${s.plan.upfront_visit_copay} visits`
        : "Visits subj. to ded";
    const virtualNote =
      s.plan.virtual_care_copay === 0
        ? " · $0 Virtual Care"
        : s.plan.virtual_care_copay != null
        ? ` · $${s.plan.virtual_care_copay} Virtual`
        : "";
    const hsaNote = s.plan.hsa_eligible ? " · HSA" : "";
    const yearTag = s.plan.active_2027_king_county === false ? " [2026 Only — Exited King County]" : "";

    const row = document.createElement("div");
    row.className = `rank-row${idx === 0 && mainCost > 0 ? " rank-best" : ""}`;
    row.innerHTML = `
      <div>
        <div class="rank-plan-name">${idx + 1}. ${s.plan.carrier.toUpperCase()} — ${s.plan.plan_name}${yearTag}</div>
        <div class="rank-plan-sub">${s.plan.metal_level}${hsaNote} · $${s.plan.deductible_individual.toLocaleString()} ded · ${Math.round(s.plan.dme_coinsurance * 100)}% coins · ${upfrontNote}${virtualNote}</div>
      </div>
      <div class="rank-bar-track" title="OOP: ${fmt.format(s.totalOop)}${state.includePremiums ? ` | Est. Annual Premium: ${fmt.format(s.annualPremium)}` : ""}">
        <div class="rank-bar-oop" style="width:${oopPct.toFixed(1)}%"></div>
        ${state.includePremiums ? `<div class="rank-bar-prem" style="width:${premPct.toFixed(1)}%"></div>` : ""}
      </div>
      <div class="rank-cost">
        <div class="rank-cost-main">${fmt.format(mainCost)}</div>
        <div class="rank-cost-sub">${state.includePremiums ? `OOP ${fmt.format(s.totalOop)} + Prem ${fmt.format(s.annualPremium)}` : `Age ${state.userAge} Est. ~${fmt.format(s.netMonthlyPremium)}/mo`}</div>
      </div>
    `;
    list.appendChild(row);
  });
}

function matchesItemSearch(item, q) {
  if (!q) return true;
  const hay = [
    item.name,
    item.category,
    item.replacement_schedule || "",
    item.keywords || "",
    item.code,
  ]
    .join(" ")
    .toLowerCase();
  return q.split(/\s+/).every((tok) => hay.includes(tok));
}

function renderBuilderCategories() {
  const wrap = document.getElementById("builder-categories");
  if (!wrap || !state.catalog) return;
  wrap.innerHTML = "";

  for (const key of Object.keys(state.catalog.bundles)) {
    const bundle = state.catalog.bundles[key];
    const inBasketCount = bundle.items.filter((i) => Number(state.basket[i.code] || 0) > 0).length;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cat-card-btn";
    btn.dataset.cat = key;
    btn.setAttribute("aria-expanded", String(state.openBuilderCat === key));
    btn.setAttribute("aria-controls", "builder-cat-drawer");
    btn.innerHTML = `
      <span>${BUNDLE_LABELS[key] || key}</span>
      <span class="cat-card-count">${inBasketCount > 0 ? `${inBasketCount} added` : bundle.items.length}</span>
    `;
    wrap.appendChild(btn);
  }
  renderBuilderCatDrawer();
}

function formatCodeBadge(item) {
  if (item.is_medication) return item.rx_code || `Rx Tier ${item.rx_tier || 1}`;
  if (item.is_virtual_care) return `Virtual · CPT ${item.base_code}`;
  return `${item.code_type || "CPT"} ${item.code}`;
}

function renderBuilderCatDrawer() {
  const drawer = document.getElementById("builder-cat-drawer");
  if (!drawer) return;
  if (!state.openBuilderCat || !state.catalog?.bundles?.[state.openBuilderCat]) {
    drawer.hidden = true;
    drawer.innerHTML = "";
    return;
  }
  const key = state.openBuilderCat;
  const bundle = state.catalog.bundles[key];
  drawer.innerHTML = `
    <div class="cat-drawer-header">
      <h3>${BUNDLE_LABELS[key] || key} — ${bundle.description}</h3>
      <button type="button" class="pill-remove" id="btn-close-drawer" aria-label="Close category">×</button>
    </div>
    <div class="cat-drawer-grid">
      ${bundle.items
        .map((item) => {
          const qty = Number(state.basket[item.code] || 0);
          const tag = item.aca_preventive
            ? " · $0 ACA Preventive"
            : item.insulin_cap
            ? " · WA $35 Cap"
            : "";
          return `
            <div class="cat-drawer-item">
              <div>
                <div class="cat-drawer-item-title">${item.name} <span class="code-pill">${formatCodeBadge(item)}</span></div>
                <div class="cat-drawer-item-sub">${item.replacement_schedule || item.category}${tag}</div>
              </div>
              <button type="button" class="btn-add-mini" data-add-code="${item.code}">
                ${qty > 0 ? `+1 (${qty})` : "+ Add"}
              </button>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
  drawer.hidden = false;
}

function renderBuilderList() {
  const container = document.getElementById("basket-items-list");
  if (!container) return;
  container.innerHTML = "";

  const activeItems = state.allItems.filter((item) => Number(state.basket[item.code] || 0) > 0);
  const badge = document.getElementById("basket-count-badge");
  if (badge) {
    const totalVisits = activeItems.reduce((acc, it) => acc + Number(state.basket[it.code] || 0), 0);
    badge.textContent = `${activeItems.length} item${activeItems.length === 1 ? "" : "s"} (${totalVisits} total/yr)`;
  }

  if (activeItems.length === 0) {
    container.innerHTML =
      `<p class="section-hint">Your 2027 care list is empty — search above or click any category pill to add visits, prescriptions, tests, scans, or supplies.</p>`;
    return;
  }

  for (const item of activeItems) {
    const qty = Number(state.basket[item.code] || 0);
    const pill = document.createElement("div");
    pill.className = "basket-pill";
    pill.innerHTML = `
      <span class="basket-pill-name">${item.name}</span>
      <span class="code-pill">${formatCodeBadge(item)}</span>
      <span class="basket-pill-step">
        <button type="button" class="step-btn" data-step="-1" data-code="${item.code}" aria-label="Decrease ${item.name}">−</button>
        <span class="step-qty">${qty}</span>
        <button type="button" class="step-btn" data-step="1" data-code="${item.code}" aria-label="Increase ${item.name}">+</button>
      </span>
      <button type="button" class="pill-remove" data-remove="${item.code}" title="Remove from your year" aria-label="Remove ${item.name}">×</button>
    `;
    container.appendChild(pill);
  }
}

function renderBuilderSearchResults(query) {
  const box = document.getElementById("basket-add-results");
  if (!box) return;
  const q = query.trim().toLowerCase();
  if (!q) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }

  const hits = state.allItems.filter((item) => matchesItemSearch(item, q)).slice(0, 10);
  if (hits.length === 0) {
    box.innerHTML = `<div class="builder-result-row"><span class="builder-result-sub">No matching items found. Try "flonase", "astepro", "virtual doctor", "therapy", "MRI", or "CPAP".</span></div>`;
    box.hidden = false;
    return;
  }

  box.innerHTML = hits
    .map((item) => {
      const curQty = Number(state.basket[item.code] || 0);
      return `
        <div class="builder-result-row" data-add-code="${item.code}">
          <div>
            <div class="builder-result-title">${item.name} <span class="code-pill">${formatCodeBadge(item)}</span>${item.aca_preventive ? " · $0 ACA Preventive" : ""}</div>
            <div class="builder-result-sub">${item.category} · ${item.replacement_schedule || ""}</div>
          </div>
          <button type="button" class="btn-add-mini" data-add-code="${item.code}">
            ${curQty > 0 ? `+1 (${curQty} in list)` : "+ Add"}
          </button>
        </div>
      `;
    })
    .join("");
  box.hidden = false;
}

function renderExplorer(simA, simB) {
  const planA = simA.plan;
  const planB = simB.plan;
  document.getElementById("th-plan-a").textContent = `${planA.carrier.toUpperCase()} (1 fill/visit · Annual)`;
  document.getElementById("th-plan-b").textContent = `${planB.carrier.toUpperCase()} (1 fill/visit · Annual)`;

  const q = state.codeSearch.trim().toLowerCase();
  const visibleItems = state.allItems.filter((item) => {
    if (state.activeCategory !== "all" && item._bundle !== state.activeCategory) return false;
    return matchesItemSearch(item, q);
  });

  document.getElementById("table-heading").textContent =
    `${BUNDLE_LABELS[state.activeCategory] || "All Services & Meds"} (${visibleItems.length} items)`;

  const tbody = document.getElementById("rates-tbody");
  tbody.innerHTML = "";

  for (const item of visibleItems) {
    const qty = Number(state.basket[item.code] || 0);
    const resA = simA.lineResults[item.code] || {};
    const resB = simB.lineResults[item.code] || {};
    const retailUnit = item.retail_benchmark?.price ?? null;
    const annualRetail = retailUnit !== null && qty > 0 ? retailUnit * qty : 0;

    const opts = [];
    if (resA.unitOop != null) opts.push({ label: planA.carrier.toUpperCase(), val: resA.unitOop });
    if (resB.unitOop != null) opts.push({ label: planB.carrier.toUpperCase(), val: resB.unitOop });
    if (retailUnit != null) opts.push({ label: "Cash", val: retailUnit });
    opts.sort((a, b) => a.val - b.val);
    const winner = opts[0];

    const tr = document.createElement("tr");
    if (qty === 0) tr.style.opacity = "0.66";
    tr.innerHTML = `
      <td>
        <strong>${item.name}</strong>
        <span class="code-pill">${formatCodeBadge(item)}</span>
        ${item.aca_preventive ? `<span class="preventive-pill">$0 ACA Preventive</span>` : ""}
        ${item.insulin_cap ? `<span class="preventive-pill">WA $35 Cap</span>` : ""}
        <span class="item-sub">${item.replacement_schedule || item.category}</span>
      </td>
      <td class="num">
        <input
          type="number"
          min="0"
          max="52"
          value="${qty}"
          class="qty-input"
          aria-label="Annual quantity for ${item.name}"
          data-code="${item.code}"
        />
      </td>
      <td class="num">
        ${
          resA.unitOop != null
            ? `<span class="rate-primary">${fmt.format(resA.unitOop)}</span>
               <span class="rate-annual">${qty > 0 ? fmt.format(resA.annualOop) + "/yr" : `Negotiated ${fmt.format(resA.negotiatedUnit)}`}</span>`
            : `<span class="item-sub">N/A</span>`
        }
      </td>
      <td class="num">
        ${
          resB.unitOop != null
            ? `<span class="rate-primary">${fmt.format(resB.unitOop)}</span>
               <span class="rate-annual">${qty > 0 ? fmt.format(resB.annualOop) + "/yr" : `Negotiated ${fmt.format(resB.negotiatedUnit)}`}</span>`
            : `<span class="item-sub">N/A</span>`
        }
      </td>
      <td class="num">
        ${
          retailUnit != null
            ? `<span class="rate-primary">${fmt.format(retailUnit)}</span>
               <span class="rate-annual">${qty > 0 ? fmt.format(annualRetail) + "/yr" : "Self-pay est."}</span>`
            : `<span class="item-sub">N/A</span>`
        }
      </td>
      <td>${winner ? `<span class="win-pill">${winner.label}</span>` : "—"}</td>
    `;
    tbody.appendChild(tr);
  }
}

function renderProviders() {
  const grid = document.getElementById("providers-grid");
  const q = state.providerSearch.trim().toLowerCase();
  const matches = state.providers.filter((p) => {
    if (!q) return true;
    return (
      p.name.toLowerCase().includes(q) ||
      p.specialty.toLowerCase().includes(q) ||
      p.carrier.toLowerCase().includes(q) ||
      p.city.toLowerCase().includes(q) ||
      p.network.toLowerCase().includes(q)
    );
  });

  grid.innerHTML = "";
  for (const p of matches) {
    const card = document.createElement("article");
    card.className = "provider-card";
    const rateRows = Object.entries(p.rates || {})
      .map(
        ([code, val]) => `
        <div class="provider-rate-item">
          <span class="code-pill">${code}</span>
          <strong>${fmt.format(val)}</strong>
        </div>`
      )
      .join("");
    card.innerHTML = `
      <span class="card-kicker">${p.carrier.toUpperCase()} · ${p.network}</span>
      <h3>${p.name}</h3>
      <p class="provider-meta">${p.specialty} · ${p.city} · TIN ${p.tin}</p>
      <p class="provider-notes">${p.notes}</p>
      <div class="provider-rates">${rateRows}</div>
    `;
    grid.appendChild(card);
  }
}

function renderAll() {
  const planA = state.plans.find((p) => p.plan_id === state.planAId) || state.plans[0];
  const planB = state.plans.find((p) => p.plan_id === state.planBId) || state.plans[1] || planA;

  document.getElementById("deductible-met-label").textContent = fmt.format(state.deductibleMet);
  const ageLabel = document.getElementById("user-age-label");
  if (ageLabel) ageLabel.textContent = String(state.userAge);
  const subLabel = document.getElementById("monthly-subsidy-label");
  if (subLabel) subLabel.textContent = `$${state.monthlySubsidy}/mo`;

  document.getElementById("plan-a-meta").textContent =
    `Ded: ${fmt.format(planA.deductible_individual)} · Coins: ${Math.round(planA.dme_coinsurance * 100)}% · OOP Max: ${fmt.format(planA.oop_max_individual)}`;
  document.getElementById("plan-b-meta").textContent =
    `Ded: ${fmt.format(planB.deductible_individual)} · Coins: ${Math.round(planB.dme_coinsurance * 100)}% · OOP Max: ${fmt.format(planB.oop_max_individual)}`;

  const simA = simulatePlan(planA, state.basket);
  const simB = simulatePlan(planB, state.basket);
  const retailTotal = calcRetailTotal(state.basket);

  renderBuilderCategories();
  renderBuilderList();
  renderRanker(simA, simB, retailTotal);
  renderExplorer(simA, simB);
  renderProviders();
}

function switchView(viewId) {
  state.activeView = viewId;
  document.querySelectorAll("#main-nav .nav-tab").forEach((btn) => {
    btn.setAttribute("aria-selected", String(btn.dataset.view === viewId));
  });
  ["ranker", "explorer", "providers"].forEach((v) => {
    document.getElementById(`view-${v}`).hidden = v !== viewId;
  });
}

function encodeShareUrl() {
  const params = new URLSearchParams();
  params.set("v", state.activeView);
  params.set("a", state.planAId);
  params.set("b", state.planBId);
  params.set("d", String(state.deductibleMet));
  if (state.userAge !== 40) params.set("age", String(state.userAge));
  if (state.monthlySubsidy > 0) params.set("sub", String(state.monthlySubsidy));
  if (state.includePremiums) params.set("p", "1");
  if (state.show2026Reference) params.set("r", "1");
  const nonZero = Object.entries(state.basket)
    .filter(([, q]) => q > 0)
    .map(([c, q]) => `${c}:${q}`)
    .join(",");
  if (nonZero) params.set("k", nonZero);
  return `${window.location.origin}${window.location.pathname}#${params.toString()}`;
}

function loadFromHash() {
  const raw = window.location.hash.replace(/^#/, "");
  if (!raw) return false;
  const params = new URLSearchParams(raw);
  if (params.get("v")) state.activeView = params.get("v");
  if (params.get("a")) state.planAId = params.get("a");
  if (params.get("b")) state.planBId = params.get("b");
  if (params.get("d")) state.deductibleMet = Number(params.get("d")) || 0;
  if (params.get("age")) state.userAge = Math.max(21, Math.min(64, Number(params.get("age")) || 40));
  if (params.get("sub")) state.monthlySubsidy = Math.max(0, Number(params.get("sub")) || 0);
  if (params.get("p") === "1") state.includePremiums = true;
  if (params.get("r") === "1") state.show2026Reference = true;
  if (params.get("k")) {
    const b = {};
    for (const pair of params.get("k").split(",")) {
      const [c, q] = pair.split(":");
      if (c && Number(q) > 0) b[c.toUpperCase()] = Number(q);
    }
    state.basket = b;
    state.activeScenario = "";
    return true;
  }
  return false;
}

function exportCsv() {
  const planA = state.plans.find((p) => p.plan_id === state.planAId) || state.plans[0];
  const planB = state.plans.find((p) => p.plan_id === state.planBId) || state.plans[1] || planA;
  const simA = simulatePlan(planA, state.basket);
  const simB = simulatePlan(planB, state.basket);

  const lines = [
    ["Code", "Service", "Qty/Yr", `${planA.plan_name} Unit`, `${planA.plan_name} Annual`, `${planB.plan_name} Unit`, `${planB.plan_name} Annual`, "Cash Unit"].join(","),
  ];
  for (const item of state.allItems) {
    const qty = Number(state.basket[item.code] || 0);
    if (qty === 0) continue;
    const rA = simA.lineResults[item.code] || {};
    const rB = simB.lineResults[item.code] || {};
    lines.push(
      [
        item.code,
        `"${item.name.replace(/"/g, '""')}"`,
        qty,
        rA.unitOop ?? "",
        rA.annualOop ?? "",
        rB.unitOop ?? "",
        rB.annualOop ?? "",
        item.retail_benchmark?.price ?? "",
      ].join(",")
    );
  }
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "benefitpredict-2027-estimate.csv";
  a.click();
  showToast("Exported benefitpredict-2027-estimate.csv");
}

function initTheme() {
  const saved = localStorage.getItem("benefitpredict_theme") || localStorage.getItem("costcare_theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const theme = saved || (prefersDark ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
}

async function init() {
  initTheme();
  const [meta, plans, catalog, providers] = await Promise.all([
    fetch("./data/meta.json").then((r) => r.json()),
    fetch("./data/plans.json").then((r) => r.json()),
    fetch("./data/catalog.json").then((r) => r.json()),
    fetch("./data/providers.json").then((r) => r.json()),
  ]);

  // Load all 6 tiny rate shards (~38 KB total!) in parallel for instant multi-category ranking
  const bundleIds = Object.keys(catalog.bundles);
  const shardResults = await Promise.all(
    bundleIds.map((id) => fetch(`./data/rates/${id}.json`).then((r) => (r.ok ? r.json() : {})))
  );

  const mergedRates = {};
  const flatItems = [];
  bundleIds.forEach((id, i) => {
    Object.assign(mergedRates, shardResults[i]);
    for (const item of catalog.bundles[id].items) {
      flatItems.push({ ...item, _bundle: id });
    }
  });

  state.meta = meta;
  state.plans = plans;
  state.catalog = catalog;
  state.allItems = flatItems;
  state.allRates = mergedRates;
  state.providers = providers;

  const carrierSummary = meta.carriers
    .map((c) => `${c.carrier.toUpperCase()} (${c.last_updated_on || "latest"})`)
    .join(" · ");
  document.getElementById("meta-freshness").textContent = `Live MRFs: ${carrierSummary}`;

  const hadHashBasket = loadFromHash();
  if (!hadHashBasket) {
    applyScenario("healthy");
  }

  document.getElementById("deductible-met").value = String(state.deductibleMet);
  document.getElementById("toggle-premiums").checked = state.includePremiums;
  const toggle2026 = document.getElementById("toggle-2026");
  if (toggle2026) toggle2026.checked = state.show2026Reference;
  const ageInput = document.getElementById("user-age");
  if (ageInput) ageInput.value = String(state.userAge);
  const subInput = document.getElementById("monthly-subsidy");
  if (subInput) subInput.value = String(state.monthlySubsidy);

  populatePlanSelects();
  renderCategoryTabs();
  switchView(state.activeView);
  renderAll();

  // Event listeners
  const addSearch = document.getElementById("basket-add-search");
  const addResults = document.getElementById("basket-add-results");
  const basketList = document.getElementById("basket-items-list");
  const catWrap = document.getElementById("builder-categories");
  const catDrawer = document.getElementById("builder-cat-drawer");

  if (catWrap) {
    catWrap.addEventListener("click", (e) => {
      const btn = e.target.closest(".cat-card-btn[data-cat]");
      if (!btn) return;
      const key = btn.dataset.cat;
      state.openBuilderCat = state.openBuilderCat === key ? null : key;
      renderBuilderCategories();
    });
  }

  if (catDrawer) {
    catDrawer.addEventListener("click", (e) => {
      if (e.target.closest("#btn-close-drawer")) {
        state.openBuilderCat = null;
        renderBuilderCategories();
        return;
      }
      const addBtn = e.target.closest("[data-add-code]");
      if (addBtn) {
        const code = addBtn.dataset.addCode;
        state.basket[code] = (Number(state.basket[code]) || 0) + 1;
        document.querySelectorAll("#scenario-bar .chip").forEach((b) => b.classList.remove("active"));
        renderAll();
      }
    });
  }

  if (ageInput) {
    ageInput.addEventListener("input", (e) => {
      state.userAge = Number(e.target.value) || 40;
      renderAll();
    });
  }

  if (subInput) {
    subInput.addEventListener("input", (e) => {
      state.monthlySubsidy = Number(e.target.value) || 0;
      renderAll();
    });
  }

  if (addSearch && addResults) {
    addSearch.addEventListener("input", (e) => {
      renderBuilderSearchResults(e.target.value);
    });
    addSearch.addEventListener("focus", (e) => {
      if (e.target.value.trim()) renderBuilderSearchResults(e.target.value);
    });
    addResults.addEventListener("click", (e) => {
      const target = e.target.closest("[data-add-code]");
      if (!target) return;
      const code = target.dataset.addCode;
      state.basket[code] = (Number(state.basket[code]) || 0) + 1;
      document.querySelectorAll("#scenario-bar .chip").forEach((b) => b.classList.remove("active"));
      renderAll();
      renderBuilderSearchResults(addSearch.value);
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".builder-search-wrap")) {
        addResults.hidden = true;
      }
    });
  }

  if (basketList) {
    basketList.addEventListener("click", (e) => {
      const stepBtn = e.target.closest("[data-step]");
      if (stepBtn) {
        const code = stepBtn.dataset.code;
        const delta = Number(stepBtn.dataset.step);
        const next = Math.max(0, (Number(state.basket[code]) || 0) + delta);
        if (next === 0) delete state.basket[code];
        else state.basket[code] = next;
        document.querySelectorAll("#scenario-bar .chip").forEach((b) => b.classList.remove("active"));
        renderAll();
        return;
      }
      const remBtn = e.target.closest("[data-remove]");
      if (remBtn) {
        delete state.basket[remBtn.dataset.remove];
        document.querySelectorAll("#scenario-bar .chip").forEach((b) => b.classList.remove("active"));
        renderAll();
      }
    });
  }

  document.getElementById("main-nav").addEventListener("click", (e) => {
    const btn = e.target.closest(".nav-tab");
    if (btn) switchView(btn.dataset.view);
  });

  document.getElementById("scenario-bar").addEventListener("click", (e) => {
    const btn = e.target.closest(".chip[data-scenario]");
    if (btn) {
      applyScenario(btn.dataset.scenario);
      renderAll();
    }
  });

  document.getElementById("plan-a").addEventListener("change", (e) => {
    state.planAId = e.target.value;
    renderAll();
  });

  document.getElementById("plan-b").addEventListener("change", (e) => {
    state.planBId = e.target.value;
    renderAll();
  });

  document.getElementById("deductible-met").addEventListener("input", (e) => {
    state.deductibleMet = Number(e.target.value);
    renderAll();
  });

  document.getElementById("toggle-premiums").addEventListener("change", (e) => {
    state.includePremiums = e.target.checked;
    renderAll();
  });

  if (toggle2026) {
    toggle2026.addEventListener("change", (e) => {
      state.show2026Reference = e.target.checked;
      populatePlanSelects();
      renderAll();
    });
  }

  document.getElementById("filter-metal").addEventListener("change", (e) => {
    state.metalFilter = e.target.value;
    renderAll();
  });

  document.getElementById("category-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".tab-btn");
    if (btn) {
      state.activeCategory = btn.dataset.category;
      renderCategoryTabs();
      renderAll();
    }
  });

  document.getElementById("code-search").addEventListener("input", (e) => {
    state.codeSearch = e.target.value;
    renderAll();
  });

  document.getElementById("provider-search").addEventListener("input", (e) => {
    state.providerSearch = e.target.value;
    renderProviders();
  });

  document.getElementById("rates-tbody").addEventListener("input", (e) => {
    if (e.target.matches(".qty-input")) {
      const code = e.target.dataset.code;
      state.basket[code] = Math.max(0, Number(e.target.value) || 0);
      document.querySelectorAll("#scenario-bar .chip").forEach((b) => b.classList.remove("active"));
      renderAll();
    }
  });

  document.getElementById("btn-share").addEventListener("click", async () => {
    const url = encodeShareUrl();
    window.history.replaceState(null, "", url);
    try {
      await navigator.clipboard.writeText(url);
      showToast("Shareable comparison link copied!");
    } catch {
      showToast("URL updated — copy from address bar!");
    }
  });

  document.getElementById("btn-csv").addEventListener("click", exportCsv);

  document.getElementById("btn-theme").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("costcare_theme", next);
  });
}

init().catch((err) => {
  document.getElementById("meta-freshness").textContent = `Error loading data: ${err.message}`;
  console.error(err);
});
