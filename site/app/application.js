// The calculator owns the household controls and primary navigation. Source
// adapters supply panels and translate the original bookmarked mode names.
const $ = id => document.getElementById(id);
const peopleTabs = `    <div class="people-tabs-bar" id="people-tabs-bar" hidden>
      <div class="wrap">
        <div class="people-tabs-row">
          <div id="people-tabs" class="people-tabs" role="group" aria-label="People in household"></div>
          <button type="button" id="add-person" class="person-add">+ Add person</button>
        </div>
      </div>
    </div>
`;
const personPanel = `      <div id="person-panel" class="person-config" role="tabpanel" aria-label="Selected person details">
        <div class="person-fields">
          <div class="hh-field person-name-field">
            <label for="person-name">Name</label>
            <input id="person-name" type="text" maxlength="40" placeholder="Person 1" autocomplete="off" />
          </div>
          <div class="hh-field person-age-field">
            <label for="person-age">Age</label>
            <input id="person-age" type="number" min="0" max="120" inputmode="numeric" />
          </div>
          <div class="hh-field person-cov-field">
            <span class="field-label" id="person-coverage-label">Coverage</span>
            <div id="person-coverage" class="cov-segment" role="group" aria-labelledby="person-coverage-label">
              <button type="button" data-cov="market" aria-pressed="true">Marketplace</button>
              <button type="button" data-cov="workplace" aria-pressed="false">Workplace</button>
              <button type="button" data-cov="none" aria-pressed="false">Uninsured</button>
            </div>
          </div>
          <div class="person-preg-field" id="person-pregnant-wrap">
            <label class="check person-check"><input id="person-pregnant" type="checkbox" /> Pregnant or gave birth in past 12 mo</label>
            <select id="person-pregnant-when" aria-label="Pregnancy timing" hidden>
              <option value="now">Currently pregnant</option>
              <option value="ended">Ended in past 12 months</option>
            </select>
          </div>
          <button type="button" id="remove-person" class="link person-remove" hidden>Remove</button>
        </div>
      </div>
`;

export function mount({ modes, names = {}, host }) {
  if (host) {
    host.insertAdjacentHTML('afterbegin', peopleTabs + personPanel);
  } else {
    $('people-tabs-bar').outerHTML = peopleTabs;
    $('person-panel').outerHTML = personPanel;
  }
  modes.classList.add('modes');
  $("toggle-hero")?.addEventListener("click", () => {
    const hero = $("calculator-hero");
    const btn = $("toggle-hero");
    if (!hero || !btn) return;
    const collapsed = hero.classList.toggle("is-collapsed");
    btn.setAttribute("aria-expanded", String(!collapsed));
    btn.textContent = collapsed ? "Expand banner ▾" : "Collapse banner ▴";
  });

  function tabs(current, { careOnly, selfPay, title } = {}) {
    const modesEl = modes;
    if (careOnly) {
      modesEl.innerHTML = `
        <button type="button" data-mode="plan">${selfPay ? "Self-pay" : "Benefits"}</button>
        <button type="button" data-mode="have">Estimate costs</button>
        <button type="button" data-mode="find">Find care</button>`;
    } else if (title) {
      modesEl.innerHTML = `
        <button type="button" data-mode="plan" class="plan-selected-tab"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 4h7v16H3zM14 4h7v16h-7zM6 9h1m10 0h1M6 13h1m10 0h1"/></svg><span></span></button>
        <button type="button" data-mode="have"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 3h14v19l-4-2-3 2-3-2-4 2zM9 8h6m-6 4h6m-6 4h3"/></svg><span>Estimate <span class="wide-label">care </span>costs</span></button>
        <button type="button" data-mode="find"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>Find care</button>`;
    } else {
      modesEl.innerHTML = `
        <button type="button" data-mode="choose"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 4h7v16H3zM14 4h7v16h-7zM6 9h1m10 0h1M6 13h1m10 0h1"/></svg><span>Shop for plans</span></button>
        <button type="button" data-mode="have"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 3h14v19l-4-2-3 2-3-2-4 2zM9 8h6m-6 4h6m-6 4h3"/></svg><span>Estimate <span class="wide-label">care </span>costs</span></button>
        <button type="button" data-mode="find"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>Find care</button>`;
    }
    if (title && !careOnly) modesEl.querySelector(".plan-selected-tab span").textContent = title;
    for (const b of modesEl.querySelectorAll("[data-mode]")) {
      b.dataset.mode = names[b.dataset.mode] || b.dataset.mode;
      b.setAttribute("aria-pressed", String(b.dataset.mode === current));
    }
  }
  return { tabs };
}
