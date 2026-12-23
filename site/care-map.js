import { drawCounty } from './us/county-map.mjs?v=5998ee2c0a';
import { waJson } from './wa/data-base.js?v=6d6d09de78';

const $ = id => document.getElementById(id);
const cityKey = value => value?.trim().toLowerCase();
const valid = xy => Array.isArray(xy) && xy.length === 2 && xy.every(Number.isFinite);

async function washington(slug) {
  // The WA billing records identify a city, not a service address. Use one
  // approximate center per city, never replicate a group rate at each office.
  const load = name => waJson(slug + '/data/' + name + '.json');
  const [{default: counties}, clinics, zips, extra] = await Promise.all([
    import('./wa/geography.js'), load('clinics'), load('zips'), load('clinic-locations').catch(() => ({})),
  ]);
  const cities = new Map();
  for (const clinic of clinics) {
    for (const [zip, city] of Object.entries(clinic.z || {})) {
      const xy = extra[zip] ?? zips[zip];
      if (!city || !valid(xy)) continue;
      const key = cityKey(city);
      if (!cities.has(key)) cities.set(key, new Map());
      cities.get(key).set(zip, xy);
    }
  }
  const points = new Map();
  for (const [key,locations] of cities) {
    const coords = [...locations.values()];
    const xy = [0,1].map(i => coords.reduce((sum,p) => sum+p[i],0)/coords.length);
    points.set(key,xy);
  }
  // Invert the directory's compact Census projection (directory_geography.py).
  const rings = county => county.path.match(/M[^Z]+/g).map(path =>
    path.slice(1).split(' ').map(pair => {
      const [x,y] = pair.split(',').map(Number);
      return [49.05-y/147,x/100-124.8];
    }));
  const layers = { land:Object.values(counties).flatMap(rings), county:rings(counties[slug]) };
  return { key:row => cityKey(row.city), point:key => points.get(key), layers };
}

async function geography(area) {
  if (area[0].startsWith('wa/')) return washington(area[0].slice(3));
  async function load(folder) {
    const response = await fetch('./us/' + folder + '/' + area[3] + '.json');
    if (!response.ok) throw Error('Map unavailable');
    return response.json();
  }
  const [{points,border},layers] = await Promise.all([
    load('prices/maps'), load('basemaps').catch(() => null),
  ]);
  return { key:row => row.postal, point:key => points[key], border, layers };
}

export function priceView(areas, money, refresh, highlight) {
  const toggle = $('map-toggle'), panel = $('price-view'), county = $('map-county');
  const picker = $('map-point'), canvas = $('map-canvas'), svg = $('rate-map');
  const status = $('map-status'), note = $('map-note');
  let local, rows = [], generation = 0, preference, cached, cachedCode, geo;
  let pins = new Map();
  function selection() {
    return pins.get(picker.value);
  }
  function showPin(pin = selection()) {
    for (const item of pins.values()) item.dot.classList.toggle('picked',pin === item);
    if (!pins.size) return;
    status.textContent = pin ? pin.text + ' · ' + pin.rows.length + (pin.rows.length === 1 ? ' rate' : ' rates') :
      'Lowest by area · Select a price or dot to filter the list.';
  }
  function choose(key) {
    picker.value = key;
    showPin();
    refresh(selection()?.rows[0]);
  }
  function reset() {
    generation++;
    pins = new Map();
    picker.replaceChildren();
    picker.hidden = canvas.hidden = true;
    note.textContent = status.textContent = '';
    svg.replaceChildren();
  }
  async function draw() {
    reset();
    if (panel.hidden) return;
    if (!rows.length) {
      status.textContent = 'No prices match the filter.';
      return;
    }
    const current = generation;
    const area = local || areas.find(a => a[3] === county.value);
    if (!area) return;
    const code = area[3], wa = code.startsWith('53');
    status.textContent = 'Loading local map…';
    try {
      if (cachedCode !== code) {
        cachedCode = code;
        cached = geography(area);
      }
      const map = await cached;
      if (current !== generation) return;
      geo = map;
      let skipped = 0;
      for (const row of rows) {
        if (!local && row.county !== code) continue;
        const key = geo.key(row), xy = geo.point(key);
        if (!key || !valid(xy)) { skipped++; continue; }
        if (!pins.has(key)) {
          const name = wa ? row.city : [row.city,key].filter(Boolean).join(' ');
          pins.set(key,{ key, xy, rows:[], text:name + ' · from ' + money(row.price) });
        }
        pins.get(key).rows.push(row);
      }
      if (!pins.size) {
        status.textContent = 'No matching locations could be mapped. See available rates below.';
        return;
      }
      picker.hidden = canvas.hidden = false;
      const items = [...pins.values()];
      picker.replaceChildren(new Option(local ? 'All areas · ' + area[1] : 'All ZIP areas',''), ...items.map(pin => new Option(pin.text,pin.key)));
      const {marker,shape} = drawCounty(svg, geo.border || [], items.map(pin => pin.xy), code, geo.layers);
      for (const pin of items.reverse()) {
        const dot = pin.dot = marker(pin.xy,{r:8});
        dot.dataset.amount = money(pin.rows[0].price);
        if (wa) dot.dataset.place = pin.rows[0].city;
        const title = shape('title', {});
        title.textContent = pin.text;
        dot.append(title);
        dot.onclick = () => choose(selection() === pin ? '' : pin.key);
        dot.onpointerenter = () => { showPin(pin); highlight(pin.rows[0]); };
        dot.onpointerleave = () => { showPin(); highlight(selection()?.rows[0]); };
      }
      showPin();
      note.textContent = (wa ? 'Approximate city centers based on clinic ZIPs.' :
        'Approximate ZIP centers. Billing addresses may differ from care locations.') +
        ' Confirm the service location with the provider.' +
        (skipped ? ' ' + skipped + ' rates without coordinates remain in the list.' : '');
    } catch {
      if (current !== generation) return;
      cachedCode = null;
      reset();
      status.textContent = 'Map unavailable for this county. Provider prices are still listed below.';
    }
  }
  function open(value) {
    panel.hidden = !value;
    toggle.setAttribute('aria-expanded',String(value));
    toggle.querySelector('span').textContent = value ? 'Hide map' : 'Show map';
  }
  toggle.onclick = () => {
    preference = panel.hidden;
    open(preference);
    draw();
    refresh();
  };
  county.onchange = () => { draw(); refresh(); };
  picker.onchange = () => choose(picker.value);
  return {
    clear:reset,
    start(area) {
      local = area;
      open(preference ?? Boolean(local));
    },
    update(matches) {
      rows = matches;
      const counts = new Map();
      if (!local) for (const row of rows) counts.set(row.county, (counts.get(row.county) || 0) + 1);
      const choices = local ? [] : areas.filter(a => counts.has(a[3]));
      const previous = county.value;
      county.hidden = !choices.length;
      county.replaceChildren(...choices.map(a => new Option(a[1] + ', ' + a[0].slice(0,2).toUpperCase(),a[3])));
      if (counts.has(previous)) county.value = previous;
      else if (choices.length) county.value = choices.reduce((best,a) =>
        counts.get(a[3]) > counts.get(best[3]) ? a : best)[3];
      draw();
    },
    filter(matches) {
      if (panel.hidden) return matches;
      if (selection()) return selection().rows.slice();
      return local || !county.value ? matches : matches.filter(row => row.county === county.value);
    },
    unselect(row) {
      if (panel.hidden) return;
      if (!local && row.county && row.county !== county.value) {
        county.value = row.county;
        draw();
      }
      picker.value = '';
      showPin();
    },
    hover(row) {
      if (pins.size) showPin(row ? pins.get(geo.key(row)) : selection());
    },
  };
}
