import { medicareQuote, medicareFields, money, esc } from "../../medicare.js?v=82d0c44bb3";
import { cashControl, chosenCash } from "./cash-alternatives.js?v=5da5814536";
import { quoteText, showCashPrice } from "./program-estimate.js?v=7b031cd5dc";

export function showMedicare(root, person, data, item, persist, add, setCash) {
  const m = person.scenario;
  function render() {
    if (!item) {
      root.innerHTML = `<div class="plan-overview-card"><h2>Medicare · 2027</h2>
      ${medicareFields(m, data.zip)}
      <p class="small">${data.rates ? "The checklist uses Medicare assignment and January CMS fees. Enter your remaining deductible after any recorded payments." : "The CMS fee file is unavailable. Location-based services are missing from your estimate."}</p></div>`;
      return;
    }
    const q = medicareQuote(item, m, data);
    const cash = chosenCash(person, item);
    const row = m.careTerms?.[item.id] || {};
    const controls =
      item.id === "physical"
        ? `<label>Scheduled visit<select name="visitType">
    <option value="physical">Routine physical</option><option value="wellness" ${row.visitType === "wellness" ? "selected" : ""}>Eligible yearly wellness visit</option></select></label>`
        : !item.facility && item.group !== "dme" && (q.fee || row.setting)
          ? `<label>Where will you go?<select name="setting">
    <option value="0">Office or independent clinic</option><option value="1" ${row.setting === "1" ? "selected" : ""}>Hospital outpatient · clinician only</option></select></label>`
          : "";
    const count = person.care?.[item.id] || 0;
    root.innerHTML = `<article class="eob"><header><div><h2>${esc(item.name)}</h2><p>Medicare · 2027</p></div></header>
    <p class="owe"><span data-cost-label>You could owe</span><strong data-cost>${esc(quoteText(q))}</strong></p>
    ${cashControl(person, item, q)}
    ${cash ? `<p>With your plan · ${esc(quoteText(q))}</p>` : ""}
    ${q.fee ? `<p>Medicare amount ${money(q.fee)} · ${money(q.applied)} applied to the deductible.</p>` : ""}
    <p>${esc(q.note)}</p>${controls}
    <div class="program-actions"><button type="button" class="btn" data-add-program>${count ? "Add another (" + count + " planned)" : "Add to care checklist"}</button>
    <button type="button" class="link" data-settings>Coverage, ZIP and deductible →</button></div></article>`;
    if (cash) showCashPrice(root, cash);
  }
  render();
  root.onchange = ({ target: t }) => {
    if (t.dataset.useCash) {
      if (setCash(item, t.checked)) render();
      else t.checked = !t.checked;
      root.querySelector("[data-use-cash]")?.focus({ preventScroll: true });
      return;
    }
    if (!t.name || !t.reportValidity()) return;
    if (item) {
      const terms = (m.careTerms ||= {});
      (terms[item.id] ||= {})[t.name] = t.value;
    } else if (t.value === "") delete m[t.name];
    else m[t.name] = t.value;
    persist();
    if (item || t.name === "supplement") render();
  };
  root.onclick = ({ target }) => {
    if (target.closest("[data-add-program]")) {
      add(item.id);
      render();
    }
    if (target.closest("[data-settings]")) document.querySelector('.modes [data-mode="plan"]').click();
  };
}
