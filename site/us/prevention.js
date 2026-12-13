import markets from './filings/markets.mjs';

const files = new Map();
function el(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}
function link(label, url) {
  const a = el('a', label);
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}
function entry([, name, status, explanation, exclusions]) {
  const item = el('details');
  item.append(el('summary', name));
  if (status) item.append(el('strong', 'Filed coverage status · ' + status));
  // Leave advice in the original document. Keep the filed status and source link.
  const display = (text) =>
    /\b(recommended|you should|we suggest|consider)\b/i.test(text)
      ? 'See the linked insurer filing for the full terms and criteria.'
      : text;
  if (explanation) item.append(el('p', display(explanation)));
  if (exclusions) item.append(el('strong', 'Exclusions'), el('p', display(exclusions)));
  return item;
}

export async function renderNotes(box, plan, market, preventive, query) {
  const id = plan && plan.id + '-' + (plan.suffix || '01');
  const unknown =
    'No matching filing notes here. Check the plan documents above or ask the insurer about this exact benefit.';
  box.replaceChildren(el('p', unknown));
  if (!plan || plan.missingReduction || !markets.includes(market)) return;
  box.textContent = 'Loading benefit notes…';
  if (!files.has(market))
    files.set(
      market,
      fetch('./filings/' + market + '.json')
        .then((response) => {
          if (!response.ok) throw new Error(market);
          return response.json();
        })
        .catch(() => {
          files.delete(market);
          return null;
        }),
    );
  const file = await files.get(market);
  if (!file) {
    box.textContent = 'Filing notes could not load. Close and reopen to retry.';
    return;
  }
  const rows = (file.plans[id] || [])
    .map((i) => file.notes[i])
    .filter(
      (row) =>
        !preventive || /prevent|well (baby|child)|screening|mammogra|contracept|immunization/i.test(row[1]),
    )
    .sort((a, b) => a[1].localeCompare(b[1]));
  box.replaceChildren();
  if (!rows.length) {
    box.append(el('p', unknown));
    return;
  }
  const results = el('div');
  const count = el('p');
  count.setAttribute('role', 'status');
  const show = (text) => {
    const words = text.toLowerCase().trim().split(/\s+/);
    const selected = rows.filter((row) => words.every((w) => row.join(' ').toLowerCase().includes(w)));
    results.replaceChildren(...selected.map(entry));
    count.textContent = selected.length
      ? selected.length + (selected.length === 1 ? ' benefit with notes' : ' benefits with notes')
      : 'No match. Try a shorter term or check the policy.';
  };
  if (!preventive) {
    const label = el('label', 'Search benefit names, explanations and exclusions');
    const input = el('input');
    input.type = 'search';
    input.placeholder = 'Try MRI, therapy or vaccine';
    input.value = query.value;
    input.oninput = () => {
      query.value = input.value;
      show(input.value);
    };
    label.append(input);
    box.append(label, count);
  }
  show(preventive ? '' : query.value);
  box.append(results, link('CMS benefits file (ZIP) · ' + id, file.source));
}
