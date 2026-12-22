import { familyGuide } from '../us/eligibility.mjs?v=4c37bbd327';

const $ = id => document.getElementById(id);

export function mountPrograms({ pregnancyId, programName }) {
  $('coverage-tools').querySelector('h2').insertAdjacentHTML('afterend', `<details id="publicGuide">
              <summary>Check ${programName}</summary>
              <p class="hint">
                Check 2026 income guidelines for adults, children and pregnancy. This won’t change your
                plan prices.
              </p>
              <label
                >Household size<input
                  id="publicSize"
                  type="number"
                  min="1"
                  max="99"
                  inputmode="numeric"
                  autocomplete="off"
              /></label>
              <p class="hint">
                Include people who already have coverage. Leave out babies you’re expecting.
              </p>
              <label
                >Current monthly household income ($, optional)<input
                  id="publicIncome"
                  type="number"
                  min="0"
                  step="0.01"
                  inputmode="decimal"
                  autocomplete="off"
              /></label>
              <p class="hint">
                Use modified adjusted gross income (MAGI). Household size and income can differ for each
                applicant.
              </p>
              <label class="check"
                ><input id="${pregnancyId}" type="checkbox" autocomplete="off" /> Someone is pregnant</label
              >
              <label id="babiesField" hidden
                >Babies expected<input
                  id="babies"
                  type="number"
                  min="1"
                  max="10"
                  placeholder="1"
                  inputmode="numeric"
                  autocomplete="off"
              /></label>
              <button type="button" id="openMedicaid">View Medicaid plans and benefits</button>
              <div id="publicResult" role="status" aria-atomic="true"></div>
              <p class="hint">
                Adult guidelines cover people who aren’t pregnant and don’t have Medicare. Disability
                pathways have separate rules. Effective limits may be up to five percentage points higher.
                Rules can differ for teens 14–18 and children with other insurance. States may count
                expected babies differently for other family members.
              </p>
              <p class="hint">
                <a
                  href="https://www.healthcare.gov/medicaid-chip/getting-medicaid-chip/"
                  target="_blank"
                  rel="noopener"
                  >Apply any time or contact your state ↗</a
                >
                before changing coverage. If someone gets separate coverage, review who’s enrolling and
                keep your full tax household size for marketplace savings.
              </p>
              <a
                class="small"
                href="https://www.macpac.gov/wp-content/uploads/2026/12/MACSTATS_Dec2026_WEB-508.pdf#page=109"
                target="_blank"
                rel="noopener"
                >2026 state guidelines, Exhibits 35 and 36 ↗</a
              >
            </details>`);
  $('openMedicaid').onclick = openPrograms;
  return (state, name) => guidelines(pregnancyId, state, name);
}

function guidelines(pregnancyId, state, name) {
  const pregnant = $(pregnancyId).checked;
  $('babiesField').hidden = !pregnant;
  const result = $('publicResult');
  result.replaceChildren();
  const fields = ['publicIncome', 'publicSize', ...(pregnant ? ['babies'] : [])];
  if (fields.some((id) => !$(id).validity.valid)) {
    result.textContent = 'Check household size, income and the number of babies expected.';
    return;
  }
  const size = Number($('publicSize').value || $('publicSize').placeholder);
  const income = $('publicIncome').value === '' ? null : $('publicIncome').valueAsNumber;
  const babies = pregnant ? Number($('babies').value || 1) : 0;
  const rows = familyGuide(state, size, income, babies);
  if (!rows.length) {
    result.textContent = 'Enter a household size to see the guidelines.';
    return;
  }
  const title = document.createElement('strong');
  title.textContent = name + ' · 2026 monthly guidelines';
  result.append(title);
  for (const row of rows) {
    const p = document.createElement('p');
    p.className = 'small';
    p.textContent = row;
    result.append(p);
  }
}
function openPrograms() {
  const panel = $('medicaidPlans');
  if (panel.hidden || !panel.querySelector('summary')) return;
  panel.open = true;
  panel.querySelector('summary').focus();
  panel.scrollIntoView({ block: 'start' });
}

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

// The handbook, links and program-specific benefit rules are supplied by the source.
export function programComparison(panel, plans, draw) {
  const results = node('div', '');
  if (plans.length > 2) {
    const picker = node('details', '');
    const summary = node('summary', 'Choose plans to compare');
    picker.append(summary, node('p', 'Leave all unchecked to see every plan in this list.'));
    const selected = new Set();
    const update = () => {
      summary.textContent = 'Choose plans to compare' + (selected.size ? ' (' + selected.size + ' selected)' : '');
      draw(results, selected.size ? plans.filter(plan => selected.has(plan)) : plans);
    };
    for (const plan of plans) {
      const label = node('label', plan.name);
      const input = node('input', '');
      input.type = 'checkbox';
      input.onchange = () => {
        if (input.checked) selected.add(plan);
        else selected.delete(plan);
        update();
      };
      label.prepend(input);
      picker.append(label);
    }
    const clear = node('button', 'Clear selection');
    clear.type = 'button';
    clear.onclick = () => {
      selected.clear();
      picker.querySelectorAll('input').forEach(input => { input.checked = false; });
      update();
    };
    picker.append(clear);
    panel.append(picker);
  }
  panel.append(results);
  draw(results, plans);
}

export function programSection(plans, title, render, open = false) {
  const box = node('details', '');
  box.open = open;
  box.append(node('summary', title));
  const list = node('dl', '');
  for (const plan of plans) {
    const term = node('dt', '');
    term.append(node('strong', plan.name));
    const value = node('dd', '');
    render(value, plan);
    const pair = node('div', '');
    pair.append(term, value);
    list.append(pair);
  }
  box.append(list);
  return box;
}
