// The regulator's table has no HIOS IDs. Keep this separate from the CMS archive.
export function priceTable(box, data, age) {
  const node = (tag, text) => {
    const e = document.createElement(tag);
    e.textContent = text;
    return e;
  };
  const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  const label = node('label', 'Metal level');
  const metal = document.createElement('select');
  metal.append(
    new Option('All standard levels', ''),
    ...['Gold', 'Silver', 'Bronze', 'Catastrophic'].map((m) => new Option(m, m)),
  );
  label.append(metal);
  const results = node('div', '');
  function refresh() {
    if (!age.validity.valid) {
      results.replaceChildren(node('p', 'Enter your age to compare monthly premiums.'));
      return;
    }
    const factor = data.factors[Math.min(64, age.valueAsNumber) - 18];
    results.replaceChildren();
    if (metal.value === 'Catastrophic')
      results.append(
        node('p', 'Catastrophic plans have eligibility restrictions. Check with Get Covered New Jersey.'),
      );
    for (const limited of [false, true]) {
      const rows = data.plans
        .filter((p) => p[5] === limited && (metal.value ? p[1] === metal.value : p[1] !== 'Catastrophic'))
        .sort((a, b) => a[3] - b[3]);
      if (!rows.length) continue;
      const section = node('details', '');
      section.append(
        node(
          'summary',
          (limited ? 'Limited counties · verify availability' : 'Statewide listings') +
            ' (' +
            rows.length +
            ')',
        ),
      );
      if (limited)
        section.append(
          node(
            'p',
            'The state flags these plans as limited to certain counties. Confirm availability for your address before comparing.',
          ),
        );
      const list = node('dl', '');
      for (const [issuer, level, name, base, hsa] of rows) {
        const row = node('div', '');
        row.append(
          node('dt', issuer + ' · ' + name + (hsa ? ' · HSA eligible' : '')),
          node('dd', money.format(Math.round((base * factor) / 1000) / 100) + '/mo'),
        );
        list.append(row);
      }
      section.append(list);
      results.append(section);
    }
  }
  const source = node('a', 'New Jersey rate sheet (PDF) ↗');
  source.href = data.source;
  box.replaceChildren(
    node('h2', '2027 New Jersey premiums'),
    node(
      'p',
      'One person at the age entered above, before savings. These rates are separate from the 2026 benefits below. The state rate sheet does not identify individual plans by ID.',
    ),
    label,
    results,
    source,
  );
  metal.onchange = refresh;
  age.addEventListener('input', refresh, { signal: box.controller.signal });
  refresh();
  box.hidden = false;
}
