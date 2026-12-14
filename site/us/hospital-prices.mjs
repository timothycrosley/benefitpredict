// These disclosures lack verified individual plan IDs.
// Keep these outside the estimator's services, group, benchmark and map inputs.
export function renderHospitalPrices(panel, data) {
  panel.hidden = !data;
  panel.open = false;
  panel.replaceChildren();
  if (!data) return;
  const add = (parent, tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  };
  const office = data.kind === 'office';
  add(panel, 'summary', (office ? 'CDPHP office fees' : 'Vermont hospital prices') + ' · plan match unverified');
  add(
    panel,
    'p',
    office
      ? 'These published CDPHP professional fees lack plan IDs. They do not establish network participation, show your share or affect your estimate. Ranges reflect multiple reported fees. Facility fees are separate.'
      : 'These outpatient prices are for commercial contracts. We could not verify your plan or network. Each amount covers one billing category and may exclude other fees. It does not show your share or affect your estimate.',
  );
  const label = add(panel, 'label', 'Procedure or billing code');
  const select = add(panel, 'select', '');
  select.id = label.htmlFor = 'hospitalService';
  select.style.maxWidth = '100%';
  for (const service of Object.keys(data.services).sort()) add(select, 'option', service);
  const list = add(panel, 'div', '');
  list.setAttribute('aria-live', 'polite');
  const price = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  function show() {
    list.replaceChildren();
    const rows = data.services[select.value];
    for (const kind of ['facility', 'professional']) {
      const entries = rows.filter((row) => row[1] === kind).sort((a, b) => a[3] - b[3]);
      if (!entries.length) continue;
      add(list, 'h3', kind === 'facility' ? 'Facility charges' : 'Professional charges');
      for (const [id, , contract, low, high] of entries) {
        const site = (data.providers || data.hospitals)[id];
        const block = add(list, 'p', '');
        add(block, 'strong', price.format(low / 100) + (high > low ? ' – ' + price.format(high / 100) : ''));
        block.append(
          ' · ' + site.name,
          document.createElement('br'),
          site.address,
          document.createElement('br'),
          contract + ' · ' + site.updated,
        );
        if (navigator.onLine && site.url.startsWith('https://')) {
          block.append(' · ');
          const link = add(block, 'a', 'Source file ↗');
          link.href = site.url;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
        }
      }
    }
  }
  select.onchange = show;
  show();
}
