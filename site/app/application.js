import { mountCare } from './care.js?v=a386be7267';
import { mountTools } from './tools.js?v=d30a0f4496';
import { mountDialog, planBackup } from './dialogs.js?v=ac3ac6de53';
import { locationPicker } from './location.js?v=ca7a05b4ab';
import { mountDirectory } from './directory.js?v=3d8dafae8a';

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

// Preserve the fragment-based methodology and the inline guide. The header
// actions use the same labels, symbols and keyboard order for both.
function header({ about, privacy, reset, updates }) {
  const icon = path => `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${path}"/></svg>`;
  const help = icon('M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20M9 9a3 3 0 1 1 4 3q-1 .5-1 2m0 3h.01');
  const lock = icon('M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v2');
  const clear = icon('M3 4v6h6M4 9a9 9 0 1 1 0 7');
  const update = icon('M21 3v6h-6M3 21v-6h6M3.5 9a9 9 0 0 1 14.86-3.36L21 9M3 15l2.64 3.36A9 9 0 0 0 20.5 15');
  const how = about
    ? `<a id="how-link" href="${about}">${help}How it works</a>
       <a id="return-link" href="#home" hidden>← Calculator</a>`
    : `<button type="button" id="howLink" aria-label="How it works">${help}<span>How it works</span></button>`;
  $('workspace-actions').outerHTML = `${how}
    ${updates ? `<button type="button" id="app-update" aria-haspopup="dialog" hidden>${update}Update</button>` : ''}
    <button id="${privacy}" type="button" aria-label="Privacy and saved details">${lock}<span>Privacy</span></button>
    <button id="${reset}" type="button" aria-label="Reset calculator">${clear}<span>Reset</span></button>`;
}

// Give both editors the same folding behavior. Keep the input nodes alive across
// viewport changes so folding a section never resets a search or selection.
function editorPanel(id, heading, singleColumn) {
  heading.id = id + "-h";
  const panel = heading.parentElement;
  const content = document.createElement("div");
  content.id = `${id}-content`;
  while (heading.nextSibling) content.append(heading.nextSibling);
  panel.append(content);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "editor-toggle";
  button.setAttribute("aria-controls", content.id);
  let expanded = false;
  function renderEditor() {
    if (singleColumn.matches && !button.parentElement) {
      button.append(...heading.childNodes);
      heading.append(button);
    } else if (!singleColumn.matches && button.parentElement) {
      button.replaceWith(...button.childNodes);
    }
    button.setAttribute("aria-expanded", String(expanded));
    content.hidden = singleColumn.matches && !expanded;
  }
  button.addEventListener("click", () => {
    expanded = !expanded;
    renderEditor();
  });
  singleColumn.addEventListener("change", renderEditor);
  renderEditor();
  return () => {
    if (singleColumn.matches && !expanded) button.click();
  };
}

// Use a routine year when one is supported. Never pick an illness, a pregnancy
// or a specific medication simply because a release contains its costs.
function initialCare(available) {
  return ['Mostly healthy', 'Routine care', 'Two primary care visits']
    .find(name => available.includes(name));
}

// Local examples vary by release. Keep their checkmarks, button labels,
// ordering and clear action consistent even when prices load on demand.
function careStarters(host, names, activate, clear) {
  host.classList.add('chips');
  host.setAttribute('role', 'group');
  host.setAttribute('aria-label', 'Start from an example');
  const buttons = names.map(name => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'chip big';
    button.dataset.starter = name;
    button.setAttribute('aria-pressed', 'false');
    button.textContent = name;
    button.onclick = () => activate(name, button);
    return button;
  });
  const reset = document.createElement('button');
  reset.type = 'button';
  reset.className = 'link';
  reset.dataset.clear = '';
  reset.textContent = 'Clear all';
  reset.onclick = clear;
  host.replaceChildren(...buttons, reset);
}

function bindProfiles(modal, profiles, examplePath) {
  $('profiles').onclick = () => {
    const links = profiles.map(([ages, name], index) => {
      const href = examplePath({ ages, name, index });
      return `<p><a target="_blank" rel="noopener" href="${esc(href)}">${esc(name)} · ${esc(ages)} ↗</a></p>`;
    });
    modal('Try an example', `<p>Each example opens in a new tab with sample ages and care. Income starts blank. Your original tab and saved estimates stay as they are.</p>${links.join('')}`);
  };
}

function enrollmentNotice(instructions, onEnrolled) {
  const notice = $('enrollment-warning');
  notice.hidden = !instructions;
  notice.replaceChildren();
  if (!instructions) return;
  const heading = document.createElement('strong');
  heading.textContent = 'Not enrolled yet?';
  const confirm = document.createElement('button');
  confirm.id = 'mark-enrolled';
  confirm.type = 'button';
  confirm.className = 'link';
  confirm.textContent = 'I already enrolled';
  confirm.onclick = () => {
    onEnrolled();
    $('plan').focus({ preventScroll: true });
  };
  notice.append(heading, ' Selecting a plan here only estimates costs. ', ...instructions, ' ', confirm);
}

function spendingHint(prescriptions = false) {
  const service = prescriptions ? 'prescriptions' : 'care';
  $('paid-hint').textContent = 'For one person’s covered ' + service + ', including copays. Exclude premiums.';
}

// The shell owns layout. Source documents provide location/eligibility controls,
// notices and the panels that can be populated from their release.
export function mount({ names = {}, tools, launch, actions, directory, illustration, directoryState }) {
  const slots = $('calculator-slots');
  const postal = $('zipPicker');
  const workspace = $('workspace');
  const main = $('calculator');
  const title = 'What could care cost?';
  slots.insertAdjacentHTML('beforebegin', `
    <header class="top">
      <div class="wrap">
        <p class="brand"><a href="/" aria-label="BenefitPredict home"><img src="/wa/king/mark.svg" alt="" width="34" height="34"/>BenefitPredict</a></p>
        <span id="workspace-actions" hidden></span>
      </div>
    </header>
    <div class="hero" id="calculator-hero">
      <div class="wrap">
        <div class="location">
          <button type="button" id="toggle-hero" class="hero-toggle" aria-expanded="true" aria-controls="household-bar">Collapse banner ▴</button>
        </div>
        <h1 id="calculator-title" tabindex="-1"><span id="introTitle">${title}</span></h1>
        <p class="hero-sub" id="introCopy"><span class="hero-intro">Compare plans, estimate costs, and find providers.</span> <span class="hero-notice">Estimates only. Confirm prices and coverage with your insurer and provider. <a href="/terms.html">Terms</a></span></p>
        <section id="household-bar" class="household-bar" aria-label="Household income">${income}</section>
      </div>
    </div>
    ${peopleTabs}`);
  header(actions);
  const countyInfo = $('county-info');
  const refreshLocation = locationPicker(countyInfo, directoryState);
  const desktop = matchMedia('(min-width: 1160px)');
  function placeLocation() {
    const target = desktop.matches ? $('how-link') || $('howLink') : $('toggle-hero');
    target.before(countyInfo);
  }
  placeLocation();
  desktop.addEventListener('change', placeLocation);
  if (postal) $('household-bar').before(postal);
  const art = document.createElement('img');
  art.id = 'stateArt';
  art.alt = '';
  art.hidden = !illustration;
  if (illustration) art.src = illustration;
  $('calculator-title').after(art);
  $('household-bar').append(...slots.childNodes);
  $('household-bar').querySelector('.hh-bar-foot').insertAdjacentHTML('beforeend', `
    <div class="hh-examples-row small">
      <span id="${names.demo || 'demo'}" class="muted">Example for one 40-year-old. </span>
      <button type="button" class="link" id="profiles">Try an example ↗</button>
    </div>`);
  slots.remove();
  main.insertAdjacentHTML('afterbegin', `<div id="member-editor">${personPanel}</div>`);
  $('household-bar').hidden = $('member-editor').hidden = $('toggle-hero').hidden = workspace.hidden;
  workspace.insertAdjacentHTML('afterbegin', `
    <div class="mode-toolbar" id="toolBar">
      <nav id="modes" class="modes" aria-label="What do you need?"></nav>
      <aside class="notice workspace-notice"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20M12 11v5m0-9v.5"/></svg><span>Estimates only. Confirm prices and coverage with your insurer and provider. <a href="/terms.html">Terms</a></span></aside>
    </div>`);
  const { menu: extra, guidelines } = mountTools(workspace, tools);
  const modes = $('modes');
  const singleColumn = matchMedia('(max-width: 900px)');
  // Sources supply the available categories and matches. Keep typed matches
  // outside the collapsed category list, even when resizing during a search.
  function estimatePicker(root, { id, results, feedback, rules, receipt, editors = [] }) {
    const panel = root.closest('.panel');
    const desktopColumn = panel.parentElement;
    const categories = root.querySelector('.chips');
    categories.setAttribute('role', 'group');
    categories.setAttribute('aria-label', 'Type of care');
    root.classList.add('estimate-picker');
    root.insertAdjacentHTML('afterbegin', `
      <label for="${id}">What care do you need?</label>
      <input id="${id}" type="search" autocomplete="off">`);
    const input = $(id);
    const more = document.createElement('details');
    more.id = 'have-more';
    more.innerHTML = '<summary>More care options</summary>';
    function placeResults() {
      if (!singleColumn.matches) return;
      if (input.value.trim()) more.before(results);
      else categories.after(results);
    }
    // Put a ready estimate immediately below the picker on phones. Keep
    // manual entry first when a price is missing. Avoid moving the receipt
    // across an editor while someone is typing or using its controls.
    let ready = false;
    function showEstimate(available) {
      ready = available;
      if (!singleColumn.matches || !editors.length ||
          editors.some(editor => editor.contains(document.activeElement))) return;
      const preceding = ready ? panel : editors.at(-1);
      if (receipt.previousElementSibling !== preceding) preceding.after(receipt);
    }
    function layout() {
      input.placeholder = singleColumn.matches ? 'Try knee MRI or 99214' : 'Try knee MRI, spine care, CPAP or code 99214';
      if (singleColumn.matches) {
        receipt.before(panel, ...editors);
        showEstimate(ready);
        root.append(more);
        more.append(categories);
        if (rules) more.append(rules);
        placeResults();
      } else {
        desktopColumn.prepend(panel, ...editors);
        input.after(categories);
        (feedback || categories).after(results);
        if (rules) results.after(rules);
        more.remove();
      }
    }
    layout();
    singleColumn.addEventListener('change', layout);
    input.addEventListener('input', placeResults);
    return {
      refresh: placeResults, showEstimate,
      close() {
        more.open = false;
        input.value = '';
        placeResults();
      },
    };
  }
  const examples = $('starters') || $('quickCare');
  const intro = document.createElement('p');
  intro.className = 'small muted';
  intro.textContent = 'Choose examples, then adjust how many times you expect each service this year.';
  examples.before(intro);
  examples.classList.add('care-starters');
  $('care-h').innerHTML = `
    <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 4v6a5 5 0 0 0 10 0V4M3 4h4m6 0h4M10 15a5 5 0 0 0 10 0v-3m2-2a2 2 0 1 1-4 0 2 2 0 1 1 4 0"/></svg>
    <span id="${names.careTitle || 'care-title'}">Expected care in 2027</span>
    <span id="${names.careCount || 'care-count'}" class="count"></span>
    <span id="care-summary" class="editor-summary"></span>`;
  $('keep-h').innerHTML = `
    <span><span id="keep-title">Keep your doctors</span><span class="keep-suffix">, clinics, and pharmacies</span></span>
    <span id="keep-summary" class="editor-summary"></span>`;
  mountCare();
  const openCare = editorPanel('care', $('care-h'), singleColumn);
  const openKeep = editorPanel('keep', $('keep-h'), singleColumn);
  const shopping = $(names.choose || 'choose');
  const estimate = $(names.have || 'have');
  const places = $(names.find || 'find');
  mountDirectory(places, directory);
  const kinds = $('place-types') || $('placeTypes');
  shopping.classList.add('split', 'choose', 'shopping');
  estimate.classList.add('split', 'estimate');
  places.classList.add('care-directory');
  kinds.classList.add('place-types');
  if (places.contains(kinds)) places.before(kinds);
  shopping.querySelector(':scope > div').classList.add('shopping-editor');
  shopping.querySelector(':scope > section').classList.add('shopping-results');
  const editor = shopping.querySelector('.shopping-editor');
  const results = shopping.querySelector('.shopping-results');
  // One set of phone shortcuts for both data sources. IDs in the links
  // are stable actions, independent of the backing panel names.
  shopping.insertAdjacentHTML('afterbegin', `<nav id="compareJumps" aria-label="Jump to comparison section">
    <button data-jump="householdPanel">Household</button>
    <button data-jump="expectedPanel">Care</button>
    <button data-jump="keepPanel">Network</button>
    <button data-jump="planResults">Plans</button>
    <button data-jump="filters">Filters</button>
  </nav>`);
  $('compareJumps').addEventListener('click', event => {
    const action = event.target.closest('button')?.dataset.jump;
    if (!action) return;
    if (action === 'householdPanel') {
      if ($('toggle-hero').getAttribute('aria-expanded') === 'false') $('toggle-hero').click();
      $('hh-more').open = true;
    }
    if (action === 'expectedPanel') openCare();
    if (action === 'keepPanel') openKeep();
    if (action === 'filters' && $('toggle-filters')?.getAttribute('aria-expanded') === 'false') {
      $('toggle-filters').click();
    }
    const target = {
      householdPanel: $('hh-more'), expectedPanel: $('care-h').parentElement,
      keepPanel: $('keep-h').parentElement, planResults: results, filters: $('filters-drawer'),
    }[action] || results;
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: 'start' });
  });
  editor.insertAdjacentHTML('beforeend', `<button id="planJump" type="button"><span></span><b>See plans ↓</b></button>`);
  $('planJump').onclick = () => $('compareJumps').querySelector('[data-jump="planResults"]').click();
  $('market-plan-controls').querySelector('.inputs').insertAdjacentHTML('afterbegin', `
                <div class="field wide">
                  <label for="plan">Your plan</label>
                  <select id="plan"></select>
                </div>`);
  const paidField = $('spendingError') || $('spending-error');
  paidField.insertAdjacentHTML('beforebegin', `
              <h3 style="margin-top:18px">Spending &amp; visits used this year</h3>
              <div class="inputs">
                <div class="field">
                  <label for="paid">You've paid this year</label>
                  <div class="money"><input id="paid" type="number" min="0" step="any" inputmode="decimal" placeholder="0" aria-describedby="paid-hint" /></div>
                  <p class="hint" id="paid-hint"></p>
                </div>
              </div>`);
  spendingHint();
  // Keep local coverage guides and save controls within reach on wide
  // screens without inserting a second toolbar above the primary tasks.
  function placeTools() {
    const tools = $('county-tools');
    if (!tools) return;
    if (!workspace.hidden && !shopping.hidden && !singleColumn.matches) {
      if (tools.parentElement !== editor) editor.append(tools);
    } else if (tools.parentElement !== main) workspace.after(tools);
  }
  singleColumn.addEventListener('change', placeTools);
  new MutationObserver(placeTools).observe(workspace, { attributes: true, attributeFilter: ['hidden'] });
  const overview = $('enrollment-warning').parentElement;
  overview.insertAdjacentHTML('afterbegin', `<div id="selected-plan-banner" class="selected-banner">
              <div id="selected-plan-info"></div>
              <div class="plan-actions">
                <button type="button" class="btn secondary" id="shop-different-plan">Shop for a different plan</button>
              </div>
            </div>`);
  // The offline updater also verifies this control in the original HTML.
  overview.querySelector('.plan-actions').append($('household-offline'));
  overview.insertAdjacentHTML('beforeend', `<p style="margin:16px 0 0"><button type="button" class="btn" id="go-estimate-costs">Estimate care costs on this plan →</button></p>`);
  const { modal, present, compare, offline } = mountDialog();
  const backup = $('offlineTools').dataset;
  planBackup({ title: backup.title, description: backup.description });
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
    } else {
      modesEl.innerHTML = `
        <button type="button" data-mode="choose"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 4h7v16H3zM14 4h7v16h-7zM6 9h1m10 0h1M6 13h1m10 0h1"/></svg><span>Shop for plans</span></button>
        <button type="button" data-mode="have"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 3h14v19l-4-2-3 2-3-2-4 2zM9 8h6m-6 4h6m-6 4h3"/></svg><span>Estimate <span class="wide-label">care </span>costs</span></button>
        <button type="button" data-mode="find"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>Find care</button>`;
    }
    if (title && !careOnly) {
      const first = modesEl.querySelector('button');
      first.dataset.mode = 'plan';
      first.classList.add('plan-selected-tab');
      first.querySelector('span').textContent = title;
    }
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
  panels.set('plan', $('my-plan'));
  for (const button of extra?.querySelectorAll('[data-mode]') || [])
    panels.set(button.dataset.mode, $(button.dataset.mode));

  function show(id) {
    if (!panels.has(id)) return;
    for (const [mode, panel] of panels) panel.hidden = mode !== id;
    kinds.hidden = panels.get(id) !== places;
    placeTools();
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
  function keptSummary(providers, pharmacies) {
    $('keep-summary').textContent = [
      providers && (providers === 1 ? '1 provider' : `${providers} providers`),
      pharmacies && (pharmacies === 1 ? '1 pharmacy' : `${pharmacies} pharmacies`),
    ].filter(Boolean).join(' · ') || 'No providers or pharmacies selected';
  }
  return {
    tabs, show, navigate, drawPeople, bindPeople, initialCare, careStarters, keptSummary,
    estimatePicker, enrollmentNotice, spendingHint,
    modal, present, compare, offline, guidelines, bindProfiles: bindProfiles.bind(null, modal), refreshLocation, launch, singleColumn, openCare, openKeep,
  };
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

// Household actions have one set of semantics regardless of rate source.
// The backing model controls which benefits and accumulators to recalculate.
function bindPeople({ current, select, add, remove, rename, age, choose, pregnancy }) {
  $('add-person').onclick = () => {
    add();
    $('person-name').focus();
  };
  $('remove-person').onclick = () => remove(current().id);
  $('people-tabs').onclick = event => {
    const close = event.target.closest('[data-tab-remove]');
    if (close) {
      event.preventDefault();
      event.stopPropagation();
      return remove(close.dataset.tabRemove);
    }
    const group = event.target.closest('[data-group-first]:not(.group-active)');
    const id = event.target.closest('[data-person]')?.dataset.person || group?.dataset.groupFirst;
    if (id && id !== current().id) select(id);
  };
  // Native buttons already dispatch a click on Enter and Space.
  $('person-name').oninput = event => {
    current().name = event.target.value.slice(0, 40);
    rename();
  };
  $('person-age').oninput = event => {
    const value = event.target.valueAsNumber;
    if (Number.isInteger(value) && value >= 0 && value <= 120) age(value);
  };
  $('person-age').onchange = event => {
    if (!event.target.value || !event.target.validity.valid) event.target.value = current().age;
  };
  $('person-coverage').onclick = event => {
    const coverage = event.target.closest('[data-cov]')?.dataset.cov;
    if (coverage) choose(coverage);
  };
  $('person-coverage').onchange = event => choose(event.target.value);
  $('person-pregnant').onchange = $('person-pregnant-when').onchange = () => {
    const person = current();
    if (person.age < 19) return;
    person.pregnant = $('person-pregnant').checked ? $('person-pregnant-when').value : 'none';
    pregnancy();
  };
}
