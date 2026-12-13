// A strength belongs to the published row, which may list several strengths.
// Match numbers as complete tokens so 20 mg doesn't return 120 mg.
function tokens(s) {
  return s.toLowerCase().match(/[a-z]+|\d+(?:\.\d+)?/g) || [];
}
export function findMedicines(rows, query) {
  const words = tokens(query);
  if (!words.length) return [];
  return rows
    .filter(([name, , notes]) => {
      const parts = tokens(name + ' ' + (notes.match(/Generic [^;]+/)?.[0] || ''));
      return words.every((w) =>
        parts.some((p) => (/^\d/.test(w) || ['mg', 'mcg', 'ml', 'gm'].includes(w) ? w === p : p.includes(w))),
      );
    })
    .sort(
      ([a], [b]) => Number(tokens(b)[0].startsWith(words[0])) - Number(tokens(a)[0].startsWith(words[0])),
    );
}

export function retailIndex(rows) {
  const groups = new Map();
  for (const [name, tier, note, page] of rows) {
    const key = name.toLowerCase();
    if (!groups.has(key)) groups.set(key, { name, tiers: new Set(), notes: new Set(), pages: new Set() });
    const group = groups.get(key);
    group.tiers.add(tier);
    for (const n of note
      .split(';')
      .map((s) => s.trim())
      .filter(Boolean))
      group.notes.add(n);
    group.pages.add(page);
  }
  return [...groups.values()].map(({ name, tiers, notes, pages }) => [
    name,
    tiers.size === 1 ? [...tiers][0] : null,
    [...notes].join('; '),
    [...pages],
  ]);
}

const labels = {
  PA: 'Preapproval required',
  ST: 'Step therapy',
  QL: 'Quantity limit',
  ACA: 'Check preventive exemption',
  WH: 'Check women’s preventive coverage',
  HSA: 'Check HSA preventive benefit',
  DIAB: 'Check diabetes cost limit',
};
function warnings(target, notes, el) {
  for (const note of notes.split('; ').filter(Boolean)) {
    const text =
      labels[note] ||
      note
        .replace(/^PA: Prior Authorization required for members /, 'Preapproval for ages ')
        .replace(/^QL:/, 'Quantity limit ·')
        .replace(/^AL /, 'Age limit ');
    target.append(el('span', text, /^(PA|ST|QL|AL)\b/.test(note) ? 'flag' : 'small'), ' ');
  }
}
export function renderMaineDrugs(box, data, add, { el, link, field }) {
  const index = retailIndex(data.rows);
  box.replaceChildren(
    el(
      'p',
      'Core ME 5-Tier · Updated ' +
        data.updated +
        '. Check the exact drug, strength and form. Prices assume an approved 30-day retail fill. Special benefits may lower your cost.',
      'hint',
    ),
  );
  const input = field(box, 'Medication and strength', el('input'));
  input.type = 'search';
  input.id = 'meDrug';
  input.autocomplete = 'off';
  const status = el('p', null, 'hint');
  status.setAttribute('role', 'status');
  const results = el('div', null, 'nmChoices');
  box.append(status, results, link('Full drug list (PDF) ↗', data.source));
  input.oninput = () => {
    results.replaceChildren();
    status.textContent = '';
    if (input.value.trim().length < 2) return;
    const found = findMedicines(index, input.value);
    status.textContent = found.length
      ? found.length + ' matching ' + (found.length === 1 ? 'entry' : 'entries')
      : 'No matching entry. Try the generic name or remove the strength. Confirm coverage with the plan.';
    let offset = 0;
    function more() {
      for (const [name, tier, notes, pages] of found.slice(offset, offset + 8)) {
        const row = el('div', null, 'panel');
        row.append(el('strong', name));
        const priceable = /^[1-5]$/.test(tier);
        row.append(
          el(
            'p',
            priceable
              ? 'Tier ' + tier
              : tier === 'MD'
                ? 'Medical benefit · check billing with the plan'
                : tier === '$0'
                  ? 'Potential $0 benefit · confirm eligibility'
                  : 'Multiple tiers listed · confirm the product with the plan',
          ),
        );
        warnings(row, notes, el);
        for (const page of pages)
          row.append(link('Page ' + page + ' ↗', data.source + '#page=' + page), ' ');
        if (priceable) {
          const button = el('button', 'Add tier ' + tier + ' to yearly care', 'secondary');
          button.setAttribute('aria-label', button.textContent + ' · ' + name);
          button.onclick = () => {
            const note = el('div');
            note.append(el('strong', name), ' ');
            warnings(note, notes, el);
            add(tier, note, data.choices?.[name]);
          };
          row.append(el('br'), button);
        }
        results.append(row);
      }
      offset += 8;
      if (offset < found.length) {
        const button = el('button', 'Show more medicines', 'secondary');
        button.onclick = () => {
          button.remove();
          more();
        };
        results.append(button);
      }
    }
    more();
  };
}
