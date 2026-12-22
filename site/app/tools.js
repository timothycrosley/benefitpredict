import { mountPrograms } from './programs.js?v=fd42cf12e4';

const $ = id => document.getElementById(id);

function toolScreen(workspace, id, name, heading, controls, output, content) {
  const section = document.createElement('section');
  section.id = id;
  section.className = 'toolSplit catalog-fields';
  section.setAttribute('aria-label', name);
  section.hidden = true;
  section.innerHTML = `<div class="panel toolControls">
    <h2>${heading}</h2>${controls}
  </div><div class="panel toolOutput">
    <h2>${output}</h2>${content}
  </div>`;
  workspace.append(section);
  return section;
}

export function mountTools(workspace, options) {
  if (!$('county-tools')) workspace.insertAdjacentHTML('afterend', `<div id="county-tools">
    <section id="coverage-tools" class="panel"><h2>Coverage options</h2></section>
    <details id="medicaidPlans" class="panel" hidden></details>
  </div>`);
  const guidelines = mountPrograms(options);
  $('modes').insertAdjacentHTML('afterend', `<nav id="extraModes" aria-label="More plan tools">
              <button data-mode="medicines"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 12 12 4a5.66 5.66 0 0 1 8 8l-8 8a5.66 5.66 0 0 1-8-8ZM8 8l8 8"/></svg><span class="modeFull">Check prescriptions</span><span class="modeShort">Prescriptions</span></button>
              <button data-mode="guide"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 5h6"/></svg><span class="modeFull">Plan documents</span><span class="modeShort">Plan documents</span></button>
            </nav>`);
  toolScreen(workspace, 'medicines', 'Check prescriptions',
    'Find a prescription', `<label>Drug name and strength<input type="search" id="drug"
      autocomplete="off" placeholder="${options.drugExample}" disabled></label>
      <div id="drugChoices"></div>`,
    'Prescription costs and rules', `<p>Check the exact strength and form. Insurer lists can change. A missing match leaves coverage unknown. ${options.drugNote}</p>
      <p id="drugStatus" role="status"></p><div id="drugPlans"></div>`);
  const guide = toolScreen(workspace, 'guide', 'Plan documents',
    'Plan benefits and documents', `<label id="documentYearField" hidden>Plan year<select id="documentYear"></select></label>
    <label>Plan to check<select id="guidePlan"></select></label>
    <div class="guideActions">
      <button class="btn" id="guideEstimate">Estimate care costs</button>
      <button class="btn secondary" id="guideFind">Find care for this plan</button>
    </div>`,
    'Coverage and claims', '<div id="guideBenefits" aria-live="polite"></div>');
  const documents = $('guide-documents');
  if (documents) {
    guide.querySelector('.toolOutput').append(...documents.content.childNodes);
    documents.remove();
  }
  return { menu: $('extraModes'), guidelines };
}

// Copy legal plan choices rather than changing a person's active estimate while browsing.
export function guideYears(years, year, load) {
  const select = $('documentYear');
  $('documentYearField').hidden = years.length < 2;
  select.replaceChildren(...years.map(value => new Option(String(value), String(value))));
  select.value = String(year);
  select.onchange = () => load(Number(select.value));
  load(year);
}

export function guideChoices(options, current, render) {
  const select = $('guidePlan');
  select.replaceChildren(...Array.from(options, option => new Option(option.text, option.value)));
  select.value = current;
  if (select.selectedIndex === -1 && select.options.length) select.selectedIndex = 0;
  select.onchange = render;
  render();
}

// The formulary index determines which products match. Never merge a dose
// with an unspecified listing or infer that a missing listing is covered.
export function medicineMatches(list, matches, choose, limit = matches.length, more) {
  for (const { label, value } of matches.slice(0, limit)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'secondary';
    button.textContent = label;
    button.onclick = () => choose(value);
    list.append(button);
  }
  if (more && matches.length > limit) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Show more matches';
    button.onclick = () => more(limit + 20);
    list.append(button);
  }
}

export function drugRule(title, detail) {
  const row = document.createElement('article');
  row.className = 'drug-rule';
  const heading = document.createElement('strong');
  heading.textContent = title;
  const note = document.createElement('p');
  note.className = 'small muted';
  note.textContent = detail;
  row.append(heading, note);
  return row;
}
