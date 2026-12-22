const escapeText = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

// Coordinates can come from the local service book or an on-demand index.
export function distanceFields(zipId, radiusId) {
  const fields = document.createElement('div');
  fields.className = 'fields distanceFields';
  const zip = document.createElement('input');
  zip.type = 'text';
  zip.inputMode = 'numeric';
  zip.autocomplete = 'off';
  zip.maxLength = 5;
  zip.placeholder = 'Optional';
  zip.id = zipId;
  const radius = document.createElement('select');
  radius.id = radiusId;
  radius.add(new Option('Any', ''));
  for (const n of [5, 10, 25, 50, 100]) radius.add(new Option(n + ' miles', n));
  radius.disabled = true;
  for (const [text, control] of [
    ['Your ZIP', zip],
    ['Distance', radius],
  ]) {
    const label = document.createElement('label');
    label.append(text, control);
    fields.append(label);
  }
  return { fields, zip, radius };
}

// Keep the original IDs for deep links and the two price indexes. The year
// picker and distance fields are populated from the available geography.
export function mountDirectory(root, { plan, care, code, query, count, reset, toggle, list, zip, radius }) {
  const fields = root.querySelector('.map-fields');
  const distance = fields.querySelector('[data-distance]');
  const year = fields.querySelector('[data-plan-years]');
  fields.insertAdjacentHTML('beforeend', `
    <label class="plan-field">Plan<select id="${plan}"></select></label>
    <label class="service-field">In-person care<select id="${care}"></select></label>
    <label class="code-field">Or any code / procedure<input type="search" id="${code}" list="${code}-list" placeholder="e.g. 99214, spine care" autocomplete="off"><datalist id="${code}-list"></datalist></label>
    <label>Search places<input type="search" id="${query}" placeholder="Name, city or ZIP" autocomplete="off"></label>`);
  if (year) fields.prepend(year);
  if (zip && radius) distance.replaceChildren(distanceFields(zip, radius).fields);
  fields.append(distance);
  const grid = root.querySelector('.map-grid');
  grid.insertAdjacentHTML('beforebegin', `
    <div class="map-header">
      <strong id="${count}" role="status"></strong>
      <button class="link" id="${reset}">Show all</button>
      <button class="chip" id="${toggle}">List view</button>
    </div>`);
  grid.insertAdjacentHTML('beforeend', `
    <div id="${list}" class="location-list" tabindex="0" role="region" aria-label="Matching locations"></div>`);
}

// Prices are already formatted by the caller. For rows with price information
// only, omit the button when the source cannot offer a patient estimate.
export function placeRow({ index, name, address, price, summary, expanded, details, estimate, interactive = true }) {
  const tag = interactive ? 'button' : 'div';
  return `<div class="map-row">
    <${tag} class="clinicRow"${interactive ? ` type="button" data-row="${index}" aria-expanded="${!!expanded}"` : ''}>
      ${price ? `<b>${escapeText(price)}</b>` : ''}<strong>${escapeText(name)}</strong>
      <span>${escapeText(address)}</span>
      ${summary ? `<span>${escapeText(summary)}</span>` : ''}
    </${tag}>
    <div class="place-detail"${expanded ? '' : ' hidden'}>
      ${details || ''}
      ${estimate ? '<button type="button" class="link" data-estimate-place>Estimate costs →</button>' : ''}
    </div>
  </div>`;
}
