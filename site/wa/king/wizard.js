import { isMedicare } from "../../medicare.js?v=82d0c44bb3";
import { applyAgeDefault, appleShopper, chooseForPerson, coverageHint, wizardChoices } from "./coverage-picker.js?v=8a30f06f74";
/**
 * Optional 4-step Guided Setup wizard shared across catalog and service books.
 * Renders inside the existing #modal dialog and mutates live household state cleanly.
 */
import { createPerson, personLabel } from "./people.js?v=4a681fedb6";
import { fplThermometer } from "./visuals.js?v=6fa2d576a9";
import { povertyLine } from "./engine.js?v=e696fe12aa";
import { quick } from "./examples.js?v=7c77fde525";

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const PRESETS = [
  { id: "single", label: "Just me", sub: "1 adult (age 40)", people: [{ age: 40 }] },
  { id: "couple", label: "Couple", sub: "2 adults (40 & 38)", people: [{ age: 40 }, { age: 38 }] },
  { id: "family", label: "Family with kids", sub: "2 adults + 2 kids", people: [{ age: 40 }, { age: 38 }, { age: 8 }, { age: 5 }] },
  { id: "baby", label: "Expecting a baby", sub: "2 adults (1 pregnant)", people: [{ age: 32, pregnant: "now" }, { age: 34 }] },
];

const CARE_DESCRIPTIONS = {
  "Mostly healthy": "Physical, flu & COVID shots, 2 PCP visits, urgent care, specialist & blood panel",
  "Preventive only": "Annual physical only ($0 in-network)",
  "One regular prescription": "12 monthly fills of a generic medicine",
  "Weekly therapy": "45 therapy sessions, 2 PCP visits & annual physical",
  "Knee injury": "Specialist, knee MRI, 13 physical therapy visits & injection",
  "Having a baby": "Delivery, 2 ultrasounds, lab panels & breast pump",
  "Diabetes": "4 PCP visits, A1c labs, CGM & 3 monthly medications",
  "Sleep apnea": "2 specialist visits, CPAP supplies, PCP & physical",
};

const STEPS = [
  "Household",
  "Income",
  "Expected care",
  "Ready",
];

export function openGuidedWizard({ state, items, modal, onUpdate, onFinish, market = {} }) {
  const {
    code = "WA", program = "Apple Health", guideline = povertyLine, gauge = fplThermometer,
    incomeHelp = "Household income determines Apple Health eligibility, federal tax credits, and Washington Cascade Care Savings for everyone.",
    options = wizardChoices, publicShopper = appleShopper, choose = chooseForPerson,
    starters = quick, descriptions = CARE_DESCRIPTIONS,
  } = market;
  let step = 0;
  let carePersonId = state.activePersonId || state.people[0]?.id;

  const ensureCarePerson = () => {
    if (!state.people.some((p) => p.id === carePersonId)) {
      carePersonId = state.people[0]?.id;
    }
    return state.people.find((p) => p.id === carePersonId) || state.people[0];
  };

  const renderStepNav = () => `<ol class="wiz-steps" aria-label="Setup steps">${STEPS.map((name, i) => `
    <li class="wiz-step${i === step ? " is-current" : i < step ? " is-done" : ""}">
      <button type="button" data-wiz-step="${i}" ${i === step ? 'aria-current="step"' : ""}>
        <span class="wiz-num">${i < step ? "✓" : i + 1}</span>
        <span>${esc(name)}</span>
      </button>
    </li>`).join("")}</ol>`;

  const renderStep1 = () => `
    <p class="small muted">Start from a common household or customize each person below.</p>
    <div class="wiz-presets" role="group" aria-label="Quick household presets">
      ${PRESETS.map((pr) => `<button type="button" class="wiz-preset" data-wiz-preset="${pr.id}"><strong>${esc(pr.label)}</strong><span>${esc(pr.sub)}</span></button>`).join("")}
    </div>
    <div class="wiz-people-list">
      ${state.people.map((p, i) => `
        <div class="wiz-person-card" data-wiz-pid="${esc(p.id)}">
          <div class="wiz-person-grid">
            <label>Name <input type="text" maxlength="40" data-wiz-field="name" value="${esc(p.name || "")}" placeholder="Person ${i + 1}" /></label>
            <label>Age <input type="number" min="0" max="120" inputmode="numeric" data-wiz-field="age" value="${p.age}" /></label>
            <label>Coverage
              <select data-wiz-field="coverage">
                ${options(p, state)}
              </select>
            </label>
          </div>
          <small data-coverage-hint>${coverageHint(p)}</small>
          <div class="wiz-person-foot">
            <label class="check" ${p.age < 19 ? "hidden" : ""}><input type="checkbox" data-wiz-field="pregnant" ${p.pregnant !== "none" ? "checked" : ""} /> Pregnant or gave birth in past 12 mo</label>
            <span class="small muted" data-wiz-kids ${p.age >= 19 ? "hidden" : ""}>Under 19: check ${esc(program)} eligibility.</span>
            ${state.people.length > 1 ? `<button type="button" class="link" data-wiz-remove="${esc(p.id)}">Remove</button>` : ""}
          </div>
        </div>`).join("")}
    </div>
    <p><button type="button" class="btn secondary" id="wiz-add-person" ${state.people.length >= 12 ? "disabled" : ""}>+ Add another person</button></p>`;

  const eligibilityRows = () => state.people.map((p, i) => {
      let badge = "Marketplace";
      if (isMedicare(p)) badge = "Medicare";
      else if (p.coverage === "workplace") badge = "Workplace plan";
      else if (p.coverage === "none") badge = "Uninsured (self-pay)";
      else if (publicShopper(p, state)) badge = "Check " + program + " eligibility";
      return `<li><b>${esc(personLabel(p, i))}</b> (age ${p.age}) → <span class="tag">${esc(badge)}</span></li>`;
    }).join("");

  const renderStep2 = () => {
    const baseSize = Math.max(Number(state.size) || 1, state.people.length);
    const hasIncome = state.income !== "" && Number.isFinite(Number(state.income));
    const fpl = hasIncome ? (Number(state.income) / guideline(baseSize)) * 100 : null;
    const hasKids = state.people.some((p) => p.age < 19);
    const hasPregnant = state.people.some((p) => p.age >= 19 && p.pregnant !== "none");
    const eligRows = eligibilityRows();
    const customSize = baseSize > state.people.length;
    return `
      <p class="small muted">${esc(incomeHelp)}</p>
      <div class="field">
        <label for="wiz-income">2027 household income (MAGI)</label>
        <div class="money"><input id="wiz-income" type="number" min="0" step="any" inputmode="decimal" value="${esc(state.income)}" placeholder="Optional (leave blank for full prices)" /></div>
      </div>
      <details class="wiz-tax-size"${customSize ? " open" : ""} style="margin-top:10px">
        <summary class="small">More people on your tax return than listed above? <span class="muted">(currently ${baseSize})</span></summary>
        <div class="field" style="margin-top:8px">
          <label for="wiz-size">Tax household size</label>
          <input id="wiz-size" type="number" min="${state.people.length}" max="12" inputmode="numeric" value="${customSize ? baseSize : ""}" placeholder="Auto (${state.people.length})" />
          <p class="hint">Leave blank to match the ${state.people.length} ${state.people.length === 1 ? "person" : "people"} listed in Step 1.</p>
        </div>
      </details>
      <div id="wiz-fpl-live" style="margin-top:14px">
        ${fpl != null ? gauge({ fpl, hasKids, hasPregnant }) : '<p class="small muted">Enter an annual income above to see your eligibility gauge, or leave blank to compare full prices.</p>'}
      </div>
      <div class="wiz-elig-preview">
        <h3>Estimated coverage path</h3>
        <ul class="ticks">${eligRows}</ul>
      </div>`;
  };

  const renderStep3 = () => {
    const active = ensureCarePerson();
    const careMap = active.care || {};
    const personPills = state.people.length > 1
      ? `<div class="chips" role="group" aria-label="Choose person to set care">${state.people.map((p, i) => `<button type="button" class="chip" data-wiz-care-person="${esc(p.id)}" aria-pressed="${p.id === active.id}">${esc(personLabel(p, i))} (${Object.keys(p.care || {}).length})</button>`).join("")}</div>`
      : "";

    const careMatches = (name, starter) => {
      const activeEntries = Object.entries(careMap).filter(([, q]) => q > 0);
      if (name === "Preventive only") {
        return activeEntries.length === Object.keys(starter).length
          && Object.entries(starter).every(([id, q]) => (careMap[id] || 0) === q);
      }
      return Object.entries(starter).every(([id, q]) => (careMap[id] || 0) >= q);
    };
    const starterCards = Object.entries(starters).map(([name, lines]) => {
      const on = careMatches(name, lines);
      return `<button type="button" class="wiz-care-card" data-wiz-starter="${esc(name)}" aria-pressed="${on}">
        <strong>${on ? "✓ " : ""}${esc(name)}</strong>
        <span>${esc(descriptions[name] || Object.keys(lines).map((id) => items.get(id)?.name || id).join(", "))}</span>
      </button>`;
    }).join("");

    const currentItems = Object.entries(careMap)
      .filter(([id, q]) => items.has(id) && q > 0)
      .map(([id, q]) => `${items.get(id).name} ×${q}`)
      .join(" · ");

    return `
      <p class="small muted">Pick one or more typical situations for each person. You can fine-tune exact services and doctors afterward.</p>
      ${personPills}
      <div class="wiz-care-grid">${starterCards || '<p class="small">Care examples are unavailable for this location. You can still review plans and enter individual quotes.</p>'}</div>
      <p class="small muted" style="margin-top:10px"><b>${esc(personLabel(active, state.people.findIndex((p) => p.id === active.id)))}’s care:</b> ${esc(currentItems || "None selected yet")}</p>`;
  };

  const renderStep4 = () => {
    const baseSize = Math.max(Number(state.size) || 1, state.people.length);
    const incText = state.income !== "" && Number.isFinite(Number(state.income))
      ? `$${Math.round(Number(state.income)).toLocaleString("en-US")}/yr (tax size ${baseSize})`
      : `Not entered (full prices · tax size ${baseSize})`;
    const summaryRows = state.people.map((p, i) => {
      const cov = isMedicare(p) ? "Medicare" : p.coverage === "workplace"
        ? (p.workplace?.payerName || "Workplace plan")
        : p.coverage === "none"
          ? "Uninsured (self-pay)"
          : publicShopper(p, state)
            ? program
            : "Marketplace";
      const count = Object.keys(p.care || {}).length;
      return `<li><b>${esc(personLabel(p, i))}</b> · age ${p.age} · <span class="tag">${esc(cov)}</span> · ${count} expected care item${count === 1 ? "" : "s"}</li>`;
    }).join("");

    return `
      <div class="later small">
        <p><strong>Your household is ready!</strong> You can adjust any detail, add doctors/pharmacies, or check off visits anytime.</p>
      </div>
      <p class="small"><strong>2027 income:</strong> ${esc(incText)}</p>
      <ul class="ticks">${summaryRows}</ul>`;
  };

  function draw() {
    const body = [renderStep1, renderStep2, renderStep3, renderStep4][step]();
    const html = `<div class="wiz">
      <aside class="wiz-side" aria-label="Setup progress">
        <div class="wiz-side-top">
          <p class="wiz-eyebrow">BenefitPredict · ${esc(code)}</p>
          <h2 class="wiz-title">Guided household setup</h2>
        </div>
        ${renderStepNav()}
      </aside>
      <div class="wiz-main">
        <div class="wiz-main-head">
          <h3>${esc(STEPS[step])}</h3>
          <button type="button" class="wiz-close" id="wiz-close" aria-label="Close">×</button>
        </div>
        <div class="wiz-body">${body}</div>
        <div class="wiz-foot">
          ${step > 0 ? '<button type="button" class="btn secondary" id="wiz-back">← Back</button>' : '<button type="button" class="link" id="wiz-skip">Skip wizard</button>'}
          ${step < STEPS.length - 1
            ? '<button type="button" class="btn" id="wiz-next">Next →</button>'
            : '<button type="button" class="btn" id="wiz-done">Show my personalized plans →</button>'}
        </div>
      </div>
    </div>`;
    const isOpen = document.getElementById("modal")?.open;
    if (!isOpen) modal("Guided household setup", html);
    else {
      document.getElementById("modal-title").textContent = "Guided household setup";
      document.getElementById("modal-content").innerHTML = html;
    }
    bind();
  }

  function bind() {
    const root = document.getElementById("modal-content");
    if (!root) return;

    root.querySelectorAll("[data-wiz-step]").forEach((btn) => {
      btn.onclick = () => { step = Number(btn.dataset.wizStep); draw(); };
    });
    const back = root.querySelector("#wiz-back");
    if (back) back.onclick = () => { step = Math.max(0, step - 1); draw(); };
    const next = root.querySelector("#wiz-next");
    if (next) next.onclick = () => { step = Math.min(STEPS.length - 1, step + 1); draw(); };
    const skip = root.querySelector("#wiz-skip");
    if (skip) skip.onclick = () => { document.getElementById("modal").close(); };
    const closeBtn = root.querySelector("#wiz-close");
    if (closeBtn) closeBtn.onclick = () => { document.getElementById("modal").close(); };
    const done = root.querySelector("#wiz-done");
    if (done) done.onclick = () => { document.getElementById("modal").close(); onFinish(); };

    // Step 1: presets & person edits
    root.querySelectorAll("[data-wiz-preset]").forEach((btn) => {
      btn.onclick = () => {
        const preset = PRESETS.find((pr) => pr.id === btn.dataset.wizPreset);
        if (!preset) return;
        state.people = preset.people.map((spec, idx) =>
          createPerson({
            id: `p${Date.now().toString(36)}${idx}`,
            age: spec.age,
            pregnant: spec.pregnant || "none",
            care: spec.pregnant === "now" ? { ...quick["Having a baby"] } : { ...quick["Mostly healthy"] },
            keep: [],
          }, idx),
        );
        state.activePersonId = state.people[0].id;
        carePersonId = state.activePersonId;
        state.size = state.people.length;
        onUpdate();
        draw();
      };
    });
    const addBtn = root.querySelector("#wiz-add-person");
    if (addBtn) addBtn.onclick = () => {
      if (state.people.length >= 12) return;
      const p = createPerson({ id: `p${Date.now().toString(36)}${state.people.length}`, age: 35, care: { ...quick["Mostly healthy"] }, keep: [] }, state.people.length);
      state.people.push(p);
      if (state.people.length > state.size) state.size = state.people.length;
      onUpdate();
      draw();
    };
    root.querySelectorAll("[data-wiz-remove]").forEach((btn) => {
      btn.onclick = () => {
        if (state.people.length <= 1) return;
        const prevLen = state.people.length;
        const id = btn.dataset.wizRemove;
        state.people = state.people.filter((p) => p.id !== id);
        if (Number(state.size) === prevLen) state.size = state.people.length;
        if (!state.people.some((p) => p.id === state.activePersonId)) state.activePersonId = state.people[0].id;
        onUpdate();
        draw();
      };
    });
    root.querySelectorAll(".wiz-person-card").forEach((card) => {
      const pid = card.dataset.wizPid;
      const person = state.people.find((p) => p.id === pid);
      if (!person) return;
      card.addEventListener("input", (e) => {
        const field = e.target.dataset.wizField;
        if (field === "name") { person.name = e.target.value.slice(0, 40); onUpdate(); }
        if (field === "age" && e.target.value !== "") {
          person.age = Math.max(0, Math.min(120, Math.floor(Number(e.target.value) || 0)));
          if (person.age < 19) person.pregnant = "none";
          const pregnancy = card.querySelector("[data-wiz-field=pregnant]");
          pregnancy.checked = person.pregnant !== "none";
          pregnancy.closest("label").hidden = person.age < 19;
          card.querySelector("[data-wiz-kids]").hidden = person.age >= 19;
          applyAgeDefault(person);
          card.querySelector("[data-wiz-field=coverage]").innerHTML = options(person, state);
          card.querySelector("[data-coverage-hint]").textContent = coverageHint(person);
          onUpdate();
        }
      });
      card.addEventListener("change", (e) => {
        const field = e.target.dataset.wizField;
        if (field === "coverage") {
          choose(person, e.target.value);
          e.target.innerHTML = options(person, state);
          card.querySelector("[data-coverage-hint]").textContent = coverageHint(person);
          onUpdate();
        }
        if (field === "pregnant") {
          person.pregnant = e.target.checked ? "now" : "none";
          onUpdate();
        }
      });
    });

    // Step 2: income & size
    const incEl = root.querySelector("#wiz-income");
    if (incEl) incEl.oninput = (e) => {
      state.income = e.target.value;
      onUpdate();
      const live = root.querySelector("#wiz-fpl-live");
      const baseSize = Math.max(Number(state.size) || 1, state.people.length);
      const hasIncome = state.income !== "" && Number.isFinite(Number(state.income));
      const fpl = hasIncome ? (Number(state.income) / guideline(baseSize)) * 100 : null;
      const hasKids = state.people.some((p) => p.age < 19);
      const hasPregnant = state.people.some((p) => p.age >= 19 && p.pregnant !== "none");
      if (live) live.innerHTML = fpl != null ? gauge({ fpl, hasKids, hasPregnant }) : '<p class="small muted">Enter an annual income above to see your eligibility gauge, or leave blank to compare full prices.</p>';
      const eligUl = root.querySelector(".wiz-elig-preview ul");
      if (eligUl) eligUl.innerHTML = eligibilityRows();
    };
    const sizeEl = root.querySelector("#wiz-size");
    if (sizeEl) sizeEl.oninput = (e) => {
      const raw = e.target.value.trim();
      state.size = raw === "" ? state.people.length : Math.min(12, Math.max(state.people.length, Number(raw) || state.people.length));
      const note = root.querySelector(".wiz-tax-size summary span");
      if (note) note.textContent = `(currently ${state.size})`;
      onUpdate();
      if (incEl) incEl.dispatchEvent(new Event("input"));
    };

    // Step 3: care starters per person
    root.querySelectorAll("[data-wiz-care-person]").forEach((btn) => {
      btn.onclick = () => { carePersonId = btn.dataset.wizCarePerson; draw(); };
    });
    root.querySelectorAll("[data-wiz-starter]").forEach((btn) => {
      btn.onclick = () => {
        const name = btn.dataset.wizStarter;
        const lines = starters[name];
        const active = ensureCarePerson();
        if (!lines || !active) return;
        const nextCare = { ...(active.care || {}) };
        if (name === "Preventive only") {
          const activeKeys = Object.entries(nextCare).filter(([, q]) => q > 0);
          const isExact = activeKeys.length === Object.keys(lines).length
            && Object.entries(lines).every(([id, q]) => (nextCare[id] || 0) === q);
          active.care = isExact ? {} : { ...lines };
        } else {
          const already = Object.entries(lines).every(([id, q]) => (nextCare[id] || 0) >= q);
          if (already) {
            for (const id of Object.keys(lines)) delete nextCare[id];
          } else {
            for (const [id, q] of Object.entries(lines)) nextCare[id] = Math.max(nextCare[id] || 0, q);
          }
          active.care = nextCare;
        }
        onUpdate();
        draw();
      };
    });
  }

  draw();
}
