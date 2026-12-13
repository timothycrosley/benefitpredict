// ZIP centers are estimates. Never send a typed ZIP or a search term to a server.
let cached;
function centers(county) {
  if (cached?.county !== county) {
    const request = fetch('./places/centers/' + county + '.json')
      .then((r) => {
        if (!r.ok) throw new Error('Missing ZIP centers');
        return r.json();
      })
      .catch((error) => {
        if (cached?.request === request) cached = null;
        throw error;
      });
    cached = { county, request };
  }
  return cached.request;
}

export function miles([a, b], [c, d]) {
  const rad = Math.PI / 180;
  const h =
    Math.sin(((c - a) * rad) / 2) ** 2 +
    Math.cos(a * rad) * Math.cos(c * rad) * Math.sin(((d - b) * rad) / 2) ** 2;
  return 7918 * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function distanceLabel(value) {
  if (value == null) return 'Distance unavailable';
  if (value === 0) return 'Same ZIP area';
  return value < 1 ? 'Under 1 mile' : 'About ' + Math.round(value) + ' mi';
}

export function distanceFilter(container, county, prefix, refresh) {
  const fields = document.createElement('div');
  fields.className = 'fields distanceFields';
  const zip = document.createElement('input');
  zip.type = 'text';
  zip.inputMode = 'numeric';
  zip.autocomplete = 'off';
  zip.maxLength = 5;
  zip.placeholder = 'Optional';
  zip.id = prefix + 'Origin';
  const radius = document.createElement('select');
  radius.id = prefix + 'Miles';
  radius.add(new Option('Any distance', ''));
  for (const n of [5, 10, 25, 50, 100]) radius.add(new Option(n + ' miles', n));
  radius.disabled = true;
  for (const [text, control] of [
    ['Starting ZIP', zip],
    ['Within', radius],
  ]) {
    const label = document.createElement('label');
    label.append(text, control);
    fields.append(label);
  }
  const note = document.createElement('p');
  note.className = 'hint';
  note.id = prefix + 'DistanceNote';
  note.setAttribute('role', 'status');
  zip.setAttribute('aria-describedby', note.id);
  container.replaceChildren(fields, note);
  let origin,
    lookup,
    version = 0;
  zip.oninput = async () => {
    const token = ++version;
    const value = zip.value.trim();
    const active = !!origin;
    origin = null;
    radius.disabled = true;
    if (!value) radius.value = '';
    note.textContent = value ? 'Enter a five-digit ZIP in this county.' : '';
    if (active) refresh();
    if (!/^\d{5}$/.test(value)) return;
    note.textContent = 'Looking up the ZIP in this county…';
    try {
      const points = await centers(county);
      if (token !== version) return;
      if (!points[value]) {
        radius.value = '';
        note.textContent = 'ZIP center unavailable in this county. Showing all distances.';
        return;
      }
      lookup = points;
      origin = points[value];
      radius.disabled = false;
      note.textContent =
        'Approximate straight-line miles from the ZIP center. Results stay within this county. A distance limit hides locations without coordinates.';
      refresh();
    } catch {
      if (token === version)
        note.textContent = 'Distance lookup unavailable. Showing all distances. Re-enter the ZIP to retry.';
    }
  };
  radius.onchange = refresh;
  return {
    get limited() {
      return !!origin && !!radius.value;
    },
    apply(rows, location, nearest = false) {
      if (!origin) return { rows, distances: null };
      return nearby(rows, location, origin, lookup, Number(radius.value) || Infinity, nearest);
    },
  };
}

export function nearby(rows, location, origin, lookup, max, nearest) {
  const distances = new Map();
  const byPoint = new Map();
  const included = [];
  for (const row of rows) {
    const target = location(row);
    const xy = typeof target === 'string' ? lookup[target] : target;
    if (Array.isArray(xy) && xy.length === 2 && xy.every(Number.isFinite)) {
      if (!byPoint.has(xy)) byPoint.set(xy, miles(origin, xy));
      distances.set(row, byPoint.get(xy));
    }
    if ((distances.get(row) ?? Infinity) <= max) included.push(row);
  }
  if (nearest) included.sort((a, b) => (distances.get(a) ?? Infinity) - (distances.get(b) ?? Infinity));
  return { rows: included, distances };
}
