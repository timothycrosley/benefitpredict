// Appended at staging time. Never store inputs or put them in URLs.
// A worker keeps the main thread free and retains only a compiled engine.
var bpWorker;
var bpSequence;
var bpTimer;
function clearCandidate() {
  bpSequence = (bpSequence || 0) + 1;
  clearTimeout(bpTimer);
  if (bpWorker) bpWorker.onmessage = bpWorker.onerror = null;
  const panel = document.getElementById('bp-candidate');
  if (panel) {
    panel.hidden = true;
    panel.querySelector('ol').replaceChildren();
    panel.querySelector('p[role]').textContent = '';
    panel.querySelector('button').onclick = null;
    panel.querySelector('button').disabled = false;
    delete panel.dataset.engine;
  }
}

function showCandidate(anchor, washington, collect) {
  let panel = document.getElementById('bp-candidate');
  if (!panel) {
    panel = document.createElement('details');
    panel.id = 'bp-candidate';
    panel.style.cssText = 'margin:1rem 0;padding:1rem;border:1px solid currentColor;border-radius:.7rem;overflow-wrap:anywhere';
    const summary = document.createElement('summary');
    summary.textContent = 'Experimental Rust plan comparison';
    const note = document.createElement('p');
    note.textContent = 'Compare full marketplace premiums for the selected ages or household tier before assistance, filters or care. ' +
      'This separate local calculation excludes your saved basket and plan selections. The standard calculator below uses JavaScript.';
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Compare in WebAssembly';
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    panel.append(summary, note);
    if (washington) {
      const check = document.createElement('input');
      check.type = 'checkbox';
      const label = document.createElement('label');
      label.className = 'check';
      label.append(check, ' Include four primary care and two specialist visits for the first member at typical network prices');
      panel.append(label);
    }
    panel.append(button, status, document.createElement('ol'));
    if (washington) anchor.prepend(panel);
    else anchor.before(panel);
  }
  panel.hidden = false;
  const button = panel.querySelector('button');
  const checkbox = panel.querySelector('input');
  const status = panel.querySelector('p[role]');
  const list = panel.querySelector('ol');
  const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  const price = n => n == null ? 'unavailable' : money.format(n / 100);
  if (checkbox) checkbox.onchange = () => {
    bpSequence++;
    clearTimeout(bpTimer);
    button.disabled = false;
    status.textContent = '';
    list.replaceChildren();
    delete panel.dataset.engine;
  };
  button.onclick = () => {
    const id = ++bpSequence;
    button.disabled = true;
    list.replaceChildren();
    status.textContent = 'Running locally…';
    panel.dataset.engine = 'pending';
    function fail() {
      if (id !== bpSequence) return;
      panel.dataset.engine = 'failed';
      status.textContent = 'Rust comparison unavailable. The standard JavaScript calculator is still active.';
      button.disabled = false;
    }
    try {
      const { reference, ...input } = collect();
      bpWorker ??= new Worker('/candidate/worker.mjs', { type: 'module' });
      bpWorker.onerror = () => {
        clearTimeout(bpTimer);
        bpWorker.terminate();
        bpWorker = undefined;
        fail();
      };
      bpTimer = setTimeout(bpWorker.onerror, 20000);
      bpWorker.onmessage = ({ data: result }) => {
        if (id !== bpSequence || result.id !== id) return;
        clearTimeout(bpTimer);
        bpWorker.onmessage = bpWorker.onerror = null;
        if (!result.quotes?.length) return fail();
        const { quotes } = result;
        const valid = quotes.filter(q => q.status === 'complete');
        const differences = quotes.filter(q => reference[q.id] !== q.gross_monthly_cents);
        status.textContent = 'Rust WebAssembly compared ' + quotes.length + ' plans. ' +
          valid.length + ' complete. ' + differences.length + ' gross premium differences from JavaScript. ' +
          'Showing up to five plans in annual cost order.';
        panel.dataset.engine = 'wasm';
        for (const quote of quotes.slice(0, 5)) {
          const li = document.createElement('li');
          li.textContent = quote.name + ' · ' + price(quote.monthly_premium_cents) + ' per month · ' +
            (quote.status === 'complete' ? price(quote.annual_cost_cents) + ' for the year'
              : 'Incomplete calculation. ' + (quote.issues[0]?.message || 'Check plan details.'));
          list.append(li);
        }
        button.disabled = false;
      };
      bpWorker.postMessage({ id, input, visits: Boolean(checkbox?.checked) });
    } catch { clearTimeout(bpTimer); fail(); }
  };
}
