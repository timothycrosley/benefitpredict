// Public labels and rule values are text. The comparison adapter can also
// supply already-rendered sections (links, scenarios and quality evidence).
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

export function planSummary({ title, year, description, stats = [] }) {
  return `<h2>${esc(title)} <span class="muted small">· ${esc(year)}</span></h2>
    <p class="small muted">${esc(description)}</p>
    <div class="plan-key-stats">${stats.filter(Boolean).map(([name, value, hint]) =>
      `<div class="plan-stat"${hint ? ` title="${esc(hint)}"` : ''}><small>${esc(name)}</small><b>${esc(value)}</b></div>`
    ).join('')}</div>`;
}

export function benefitRows(rows) {
  return rows.map(([name, value, source]) => `<div>
    <dt>${esc(name)}</dt><dd>${esc(value)}${source ? ` <a href="${esc(source)}" target="_blank" rel="noopener noreferrer">Source ↗</a>` : ''}</dd>
  </div>`).join('');
}

export function benefitTable(rows, className = '') {
  if (!rows.length) return '';
  return `<dl class="benefit-table ${className}">${benefitRows(rows)}</dl>`;
}

export function benefitDisclosure(contents, open = false) {
  return `<details class="plan-rule-list"${open ? ' open' : ''}>
    <summary>Check in-network costs and visit limits</summary>${contents}
  </details>`;
}

export function planGuides(actions = '') {
  return `<div class="plan-guides-bar" role="group" aria-label="Plan guides">
    <button type="button" class="chip" data-documents>Plan documents</button>
    ${actions}
  </div>`;
}

export function comparisonRow(label, cells, { markup = false } = {}) {
  const text = markup ? value => value : esc;
  return `<tr><th scope="row">${text(label)}</th>${cells.map(value => `<td>${text(value)}</td>`).join('')}</tr>`;
}

export function comparisonTable({ year, titles, rows, context = '' }) {
  return `<div class="launch compare-actions">
    <label class="check"><input type="checkbox" id="differences"> Only differences</label>
    <button type="button" class="link" id="print">Print or save PDF</button>
  </div>
  ${context}
  <div class="comparison" tabindex="0" role="region" aria-label="Plan differences">
    <table id="compare-table">
      <caption>Selected plans · ${esc(year)}</caption>
      <thead><tr><th scope="col">Plan</th>${titles.map(title => `<th scope="col">${esc(title)}</th>`).join('')}</tr></thead>
      <tbody>${rows}</tbody>
    </table>
  </div>
  <p class="small">${titles.length > 1 ? 'Scroll across to see more plans. ' : ''}Check coverage and network details before enrolling.</p>`;
}

export function bindComparison(root) {
  const table = root.querySelector('#compare-table');
  for (const tr of table.tBodies[0].rows) {
    const values = [...tr.querySelectorAll('td')].map(td => td.innerHTML);
    tr.classList.toggle('different', new Set(values).size > 1);
  }
  root.querySelector('#differences').onchange = e => table.classList.toggle('differences', e.target.checked);
  root.querySelector('#print').onclick = () => window.print();
}
