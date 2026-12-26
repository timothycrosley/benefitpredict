import { getProcedureInfo, parseCodeQuery, renderCodeClinics, searchIndex } from '../wa/king/code-lookup.js?v=8be76e9413';
import { matchLabel, requestScope } from './releases.js?v=886bf3532f';

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const $ = id => document.getElementById(id);
const usd = value => money.format(value);
const categories = {
  pcp: 'Primary care', specialist: 'Specialist', lab: 'Lab tests', imaging: 'Imaging',
  mental: 'Outpatient mental health', er: 'Emergency room', xray: 'X-rays',
  dme: 'Medical equipment', inpatient: 'Inpatient hospital stay',
  pt: 'Rehabilitative PT and OT', chiro: 'Chiropractic care', acupuncture: 'Acupuncture',
  surgery: 'Outpatient surgery professional fee',
};

// Reuse the procedure vocabulary and provider list from the service books.
// Explicit choice is required before transferring a billing unit to a bill.
export function priceSearch(client, context, apply) {
  const scope = requestScope();
  const results = $('unit-results');
  const status = $('unit-status');
  const query = $('unit-query');
  let view, index, identity;
  function reset() {
    scope.cancel();
    view = undefined;
    status.textContent = '';
    results.replaceChildren();
    $('unit-use').hidden = true;
  }
  const key = () => JSON.stringify(context());
  function render(focus = false) {
    results.innerHTML = renderCodeClinics({
      state: view, code: view.result.code, localLabel: 'county', usd, practiceEstimates: true,
    });
    if (focus && $('code-clinic-q')) {
      $('code-clinic-q').focus({ preventScroll: true });
      $('code-clinic-q').setSelectionRange(view.query.length, view.query.length);
    }
  }
  async function search(code) {
    reset();
    const signal = scope.start();
    const location = context();
    identity = key();
    if (!location.planId) {
      status.textContent = 'Choose a plan and confirm your location first.';
      return;
    }
    status.textContent = 'Checking published prices…';
    try {
      const result = await client.lookup({ ...location, code }, signal);
      if (signal.aborted || identity !== key()) return;
      if (!result.found) {
        status.textContent = 'No matching price for this plan, year and county. Ask the insurer for an allowed price and enter it below. Coverage is unknown.';
        return;
      }
      view = { result, query: '', more: 0, pid: null };
      const info = getProcedureInfo(code);
      const match = matchLabel(result.evidence);
      const n = result.comparableOrganizations;
      const choice = n > 1
        ? n + ' billing organizations have estimates based on negotiated rates for the same billing role and modifier.'
        : n === 1 ? 'Only one billing organization per billing unit has an estimate based on negotiated rates.'
          : 'No estimates based on negotiated rates for this code.';
      status.textContent = [result.year === 2026 ? 'Historical 2026' : result.year, match, choice,
        info?.unit, info?.scope, info?.caution,
        'A practice estimate can summarize multiple rates. Confirm the allowed amount for your clinician, benefit category, units, other fees and network participation before care.',
      ].filter(Boolean).join(' · ');
      render();
    } catch {
      if (!signal.aborted) status.textContent = 'Prices could not be verified. Try again or use an insurer quote below.';
    }
  }
  function suggest() {
    reset();
    if (!index) return;
    if (!query.value.trim()) {
      const count = Object.keys(index.codes).length.toLocaleString('en-US');
      status.textContent = count + ' billing codes with prices across all available years in ' +
        index.state + '. Results depend on your plan, year and county.';
      return;
    }
    const choices = searchIndex(index, query.value, { limit: 8 });
    for (const { code, name } of choices) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'link';
      button.textContent = [code, name].filter(Boolean).join(' · ');
      button.onclick = () => { query.value = code; search(code); };
      results.append(button);
    }
    if (query.value.trim().length > 1 && !choices.length)
      status.textContent = 'No published match. Try a billing code or a different description.';
  }
  async function start() {
    reset();
    const signal = scope.start();
    status.textContent = 'Loading the billing code index…';
    try {
      const data = await client.index(context().state, signal);
      if (signal.aborted) return;
      index = data;
      suggest();
    } catch {
      if (!signal.aborted) status.textContent = 'Price index unavailable. Close and reopen to retry.';
    }
  }
  $('unit-prices').ontoggle = () => {
    if ($('unit-prices').open) start();
    else { reset(); index = null; }
  };
  query.oninput = () => { if (index) suggest(); };
  $('unit-search').onclick = () => {
    const code = parseCodeQuery(query.value);
    if (code) search(code);
    else if (!index) start();
    else suggest();
  };
  query.onkeydown = e => {
    if (e.key === 'Enter') { e.preventDefault(); $('unit-search').click(); }
  };
  results.oninput = e => {
    if (e.target.id !== 'code-clinic-q') return;
    view.query = e.target.value;
    view.more = 0;
    render(true);
  };
  results.onclick = event => {
    const button = event.target.closest('button');
    if (!button || !view || identity !== key()) return;
    if (button.hasAttribute('data-code-more')) {
      view.more += 12;
      render();
      return;
    }
    if (!button.hasAttribute('data-code-pid')) return;
    const pid = Number(button.dataset.codePid);
    view.pid = view.pid === pid ? null : pid;
    $('unit-use').hidden = view.pid == null;
    render();
    if (view.pid == null) return;
    const row = view.result.rows.find(item => item.pid === pid);
    const label = ['Practice estimate', row.name, row.basis, row.mode].filter(Boolean).join(' · ');
    $('unit-label').textContent = label;
    const values = $('unit-value');
    $('unit-apply').disabled = Boolean(row.setting);
    values.replaceChildren(...row.prices.map(v => new Option(usd(v), v)));
    if (row.setting) {
      $('unit-label').textContent += ' · This billing unit cannot estimate a whole stay or an outpatient visit.';
      $('unit-apply').onclick = null;
      return;
    }
    $('unit-apply').onclick = () => {
      if (identity !== key() || view?.pid !== pid) return;
      const result = view.result;
      const source = [result.year === 2026 ? 'Historical 2026' : '2027', matchLabel(result.evidence), result.code, label,
        'participation unverified'].join(' · ');
      apply(Number(values.value), source, result.code, categories);
    };
    $('unit-apply').focus();
  };
  return { reset() { reset(); index = null; query.value = ''; $('unit-prices').open = false; } };
}
