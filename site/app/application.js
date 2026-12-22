// The calculator owns the household controls and primary navigation. Source
// adapters supply panels and translate the original bookmarked mode names.
const $ = id => document.getElementById(id);
const income = `<div class="hh-income-row">
            <div class="hh-field hh-income-field" id="incomeFields">
              <label for="income">2027 household income (<a target="_blank" rel="noopener noreferrer" href="https://www.healthcare.gov/income-and-household-information/how-to-report/">MAGI</a>)</label>
              <div class="money"><input id="income" type="number" min="0" step="any" inputmode="decimal" placeholder="Optional" /></div>
            </div>
            <div class="hh-summary-col">
              <div id="hh-summary" class="hh-summary small" aria-live="polite"></div>
              <button type="button" id="open-wizard" class="person-wizard">Guided setup</button>
            </div>
          </div>`;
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

export function mount({ modes, names = {}, host, extra, launch }) {
  $('income-row').outerHTML = income;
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
  // Only the shell owns primary panel visibility, keyboard navigation and
  // pressed state. Adapters can add local tools without adding a router.
  const panels = new Map(['choose', 'have', 'find'].map(mode => {
    const id = names[mode] || mode;
    return [id, $(id)];
  }));
  if ($('my-plan')) panels.set('plan', $('my-plan'));
  for (const button of extra?.querySelectorAll('[data-mode]') || [])
    panels.set(button.dataset.mode, $(button.dataset.mode));

  function show(id) {
    if (!panels.has(id)) return;
    for (const [mode, panel] of panels) panel.hidden = mode !== id;
    for (const menu of [modes, extra]) {
      for (const button of menu?.querySelectorAll('[data-mode]') || [])
        button.setAttribute('aria-pressed', String(button.dataset.mode === id));
    }
    for (const name of ['choose', 'have', 'find'])
      $('workspace').classList.toggle('is-' + name, (names[name] || name) === id);
  }
  function navigate(callback) {
    for (const menu of [modes, extra]) {
      if (!menu) continue;
      menu.onclick = event => {
        const id = event.target.closest('button[data-mode]')?.dataset.mode;
        if (panels.has(id)) callback(id);
      };
      menu.onkeydown = event => {
        const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
        if (!keys.includes(event.key)) return;
        const buttons = [...menu.querySelectorAll('button[data-mode]:enabled')];
        const i = buttons.indexOf(event.target);
        if (i < 0) return;
        event.preventDefault();
        const next = [i - 1, i + 1, 0, buttons.length - 1][keys.indexOf(event.key)];
        buttons[(next + buttons.length) % buttons.length].focus();
      };
    }
  }
  return { tabs, show, navigate, drawPeople, launch };
}

const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

export function drawPeople(state, person, {
  careOnly = false, singleId, personGroupInfo, personLabel, coverage, coverageHint, limit = 12,
}) {
  const idx = state.people.findIndex(p => p.id === person.id);
  const tabs = $("people-tabs");
  if (!tabs) return;
  const multi = state.people.length > 1 && !(careOnly && singleId);
  if ($("demo") && (multi || person.age !== 40 || person.name)) $("demo").hidden = true;
  const bar = $("people-tabs-bar");
  const add = $("add-person");
  const host = multi ? tabs.parentElement : $("person-panel").querySelector(".person-fields");
  if (add.parentElement !== host) host.append(add);
  bar.hidden = !multi;
  bar.classList.toggle("is-multi", multi);
  $("person-panel").setAttribute("role", multi ? "tabpanel" : "group");
  const renderTab = p => {
    const i = state.people.findIndex(x => x.id === p.id);
    const selectedTab = p.id === person.id;
    const pregTag = p.age >= 19 && p.pregnant !== "none"
      ? `<span class="p-badge">${p.pregnant === "now" ? "Pregnant" : "Postpartum"}</span>`
      : "";
    const closeBtn = selectedTab && !careOnly
      ? `<button type="button" class="tab-close" data-tab-remove="${esc(p.id)}" aria-label="Remove ${esc(personLabel(p, i))}" title="Remove ${esc(personLabel(p, i))}">×</button>`
      : "";
    return `<div class="person-tab-wrap has-close">
      <button type="button" class="person-tab" data-person="${esc(p.id)}" aria-pressed="${selectedTab}">
        <span>${esc(personLabel(p, i))}</span>
        <span class="p-meta">age ${p.age}</span>
        ${pregTag}
      </button>${closeBtn}
    </div>`;
  };
  if (multi) {
    const groupMap = new Map();
    for (const p of state.people) {
      const info = personGroupInfo(p);
      if (!groupMap.has(info.key)) groupMap.set(info.key, { ...info, members: [] });
      groupMap.get(info.key).members.push(p);
    }
    const groupList = [...groupMap.values()];
    tabs.innerHTML = groupList.map(g => {
      const isActive = g.members.some(m => m.id === person.id);
      return `<div class="people-group ${g.cls}${isActive ? " group-active" : ""}" data-group-first="${esc(g.members[0].id)}" aria-label="${esc(g.label)} group">
        <span class="group-pill">${esc(g.label)}</span>
        <div class="people-group-tabs">${g.members.map(renderTab).join("")}</div>
      </div>`;
    }).join("");
  } else {
    tabs.replaceChildren();
  }
  add.disabled = state.people.length >= limit;

  if (document.activeElement !== $("person-name")) {
    $("person-name").value = person.name || "";
    $("person-name").placeholder = `Person ${idx + 1}`;
  }
  if (document.activeElement !== $("person-age")) {
    $("person-age").value = person.age;
  }
  coverage($("person-coverage"), person, state);
  const hint = $("program-hint");
  if (hint) {
    hint.textContent = coverageHint(person);
    hint.hidden = careOnly || !hint.textContent;
  }
  const canPreg = person.age >= 19;
  $("person-pregnant-wrap").hidden = !canPreg;
  $("person-pregnant").checked = canPreg && person.pregnant !== "none";
  $("person-pregnant-when").hidden = !canPreg || person.pregnant === "none";
  $("person-pregnant-when").value = person.pregnant === "ended" ? "ended" : "now";
  $("remove-person").hidden = state.people.length <= 1;

  return multi;
}
