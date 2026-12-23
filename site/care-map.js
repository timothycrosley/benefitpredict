import { json } from './care-rates.js?v=a847bb9cbf';
import { priceTypes } from './care-groups.js?v=bd24d6a997';
import { drawUSA, drawState } from './care-usa.js?v=87d063ec83';
import { drawCounty } from './us/county-map.mjs?v=1a56bec1d3';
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
  const load = folder => json(folder + '/' + area[3]);
  const [layers, directory] = await Promise.all([
    load('basemaps').catch(() => null), load('places').catch(() => null),
  ]);
  // Public provider tables give city and county only. Average distinct
  // directory coordinates in the county, falling back to named town centers.
  const cities = new Map();
  for (const site of directory?.sites || []) {
    const city = cityKey(site[3]), xy = site[7];
    if (!city || !valid(xy)) continue;
    if (!cities.has(city)) cities.set(city, new Map());
    cities.get(city).set(xy.join(','), xy);
  }
  const points = new Map();
  for (const [key, locations] of cities) {
    const coords = [...locations.values()];
    points.set(key, [0,1].map(i => coords.reduce((sum,p) => sum+p[i],0)/coords.length));
  }
  for (const [name, lat, lon] of layers?.towns || []) {
    if (!points.has(cityKey(name))) points.set(cityKey(name), [lat,lon]);
  }
  return { key:row => cityKey(row.city), point:key => points.get(key), layers };
}

export function priceView(areas, money, refresh, highlight, locate, serviceTitle) {
  const toggle = $('map-toggle'), panel = $('price-view'), county = $('map-county');
  const picker = $('map-point'), canvas = $('map-canvas'), svg = $('rate-map');
  const status = $('map-status'), note = $('map-note');
  let local, rows = [], generation = 0, preference, cached, cachedCode, geo;
  let pins = new Map();
  const national = $('national-map'), state = $('map-state'), back = $('map-back');
  const focus = $('map-focus');
  let samples = [], regions, sampled = false, zoomed = '', lastHit, focusedPin;
  const names = new Map([...document.querySelectorAll('#markets li')].map(li =>
    [li.dataset.code.toUpperCase(),li.querySelector('strong').textContent]));
  state.replaceChildren(new Option('United States',''), ...Array.from(names,([id,name]) => new Option(name,id)));

  function describe(code, short = false) {
    const range = regions?.[code];
    const name = short ? code : names.get(code);
    return name + (range ? (short ? '' : ' · ' + priceTypes[range.kind]) + ' · ' + money(range.low/100) + '–' + money(range.high/100) : ' · No matching rates');
  }
  function markNational(code) {
    status.textContent = zoomed && !local ? describe(zoomed) :
      code ? describe(code) : state.value ?
      'Choose a county in ' + names.get(state.value) + ' for local prices and plans.' :
      'Select a state for its range. Double-click to zoom in. Colors show the price type for each state.';
  }
  // The first click replaces the paths and may remove a price callout.
  // Remember its location on the stable SVG instead of relying on the old node.
  national.addEventListener('click', event => {
    if (zoomed) return;
    const {clientX:x, clientY:y, timeStamp:time} = event;
    const target = event.target.closest('[data-state],[data-region]');
    if (lastHit && time-lastHit.time < 500 && state.value === lastHit.code &&
        Math.hypot(x-lastHit.x,y-lastHit.y) < 12) {
      event.stopPropagation();
      zoomed = lastHit.code;
      lastHit = null;
      draw();
      return;
    }
    lastHit = target ? {x,y,time,code:target.dataset.state || target.dataset.region} : null;
  }, true);
  focus.onclick = () => {
    lastHit = null;
    if (local) {
      zoomed = state.value;
      chooseState(zoomed);
    } else {
      zoomed = zoomed ? '' : state.value;
      draw();
    }
  };
  function chooseState(code) {
    locate({state:code});
  }
  function chooseCounty(id) {
    const area = areas.find(a => a[3] === id);
    if (area) locate({area});
  }
  function exampleLabel(area) {
    return area[1] + ' · example ' + money(rows.find(r => r.county === area[3]).price);
  }
  function overview() {
    national.removeAttribute('hidden');
    const kinds = new Set((zoomed ? [regions?.[zoomed]] : Object.values(regions || {})).map(r => r?.kind));
    for (const [kind, label] of Object.entries(priceTypes)) {
      if (!kinds.has(kind)) continue;
      const swatch = document.createElement('span');
      swatch.dataset.kind = kind;
      swatch.textContent = label;
      $('price-legend').append(swatch);
    }
    national.classList.toggle('zoomed', !!zoomed);
    if (zoomed) {
      national.setAttribute('aria-label', names.get(zoomed) + ' · published prices');
      const examples = new Map(samples.map(area => {
        const row = rows.find(r => r.county === area[3]);
        return [area[3], {label:exampleLabel(area), price:money(row.price)}];
      }));
      drawState(national, zoomed, areas.filter(a => a[0].startsWith(zoomed.toLowerCase()+'/')),
        examples, chooseCounty, text => {
          if (text) status.textContent = text;
          else markNational();
        }, names.get(zoomed), regions?.[zoomed], money);
      if (zoomed === 'WA') {
        const guide = document.createElement('div');
        guide.textContent = 'Select a county for local results. Green counties show sample prices.';
        note.append(guide);
      }
    } else {
      national.setAttribute('aria-label','US price ranges. Choose a state or open the comparison list below.');
      drawUSA(national,regions,state.value,describe,chooseState,markNational);
    }
    markNational();
    if (!state.value) {
      const entries = [...names.keys()].filter(code => regions?.[code]);
      if (!entries.length) return;
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = entries.length === 1 ? 'See the available state range' : 'Compare all ' + entries.length + ' state ranges';
      details.append(summary);
      for (const code of entries) {
        const button = document.createElement('button');
        button.textContent = describe(code);
        button.onclick = () => chooseState(code);
        details.append(button);
      }
      note.append(details);
      return;
    }
    for (const area of samples.slice(0,5)) {
      const row = rows.find(r => r.county === area[3]);
      const button = document.createElement('button');
      button.textContent = exampleLabel(area);
      button.onclick = () => chooseCounty(area[3]);
      button.onpointerenter = button.onfocus = () => highlight(row);
      button.onpointerleave = button.onblur = () => highlight();
      note.append(button);
    }
  }
  state.onchange = () => chooseState(state.value);
  back.onclick = () => chooseState('');
  county.onchange = () => county.value ? chooseCounty(county.value) : chooseState(state.value);
  function selection() {
    return pins.get(picker.value);
  }
  function showPin(pin = selection()) {
    for (const item of pins.values()) item.dot?.classList.toggle('picked',pin === item);
    if (!pins.size) return;
    const unit = sampled ? 'example' : 'rate';
    status.textContent = priceTypes[rows[0].kind] + ' · ' + (pin ? pin.text + ' · ' + serviceTitle(pin.rows[0].code) + ' · ' + pin.rows.length + ' ' + unit + (pin.rows.length === 1 ? '' : 's') :
      (sampled ? 'Example prices' : 'Lowest by area') + ' · Select a price or dot to filter the list.');
  }
  function choose(key) {
    if (focusedPin && focusedPin !== key) {
      focusedPin = '';
      const pending = draw();
      const current = generation;
      pending.then(() => { if (current === generation) choose(key); });
      return;
    }
    picker.value = key;
    showPin();
    refresh(selection()?.rows[0]);
  }
  function reset() {
    generation++;
    national.setAttribute('hidden','');
    national.replaceChildren();
    $('price-legend').replaceChildren();
    pins = new Map();
    picker.replaceChildren();
    picker.hidden = canvas.hidden = true;
    note.textContent = status.textContent = '';
    svg.replaceChildren();
  }
  async function draw() {
    reset();
    if (panel.hidden) return;
    focus.hidden = !state.value;
    focus.textContent = local ? '← ' + names.get(state.value) : zoomed ? 'Show US map' : 'Zoom into ' + names.get(state.value);
    if (!local) {
      overview();
      return;
    }
    if (!rows.length) {
      status.textContent = $('provider-filter').value ? 'No prices match the filter.' : '';
      return;
    }
    const current = generation;
    const area = local;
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
        const key = geo.key(row), xy = geo.point(key);
        if (!key || !valid(xy)) { skipped++; continue; }
        if (!pins.has(key)) {
          const name = row.city;
          pins.set(key,{ key, xy, rows:[], text:name + (sampled ? ' · ' : ' · from ') + money(row.price) });
        }
        pins.get(key).rows.push(row);
      }
      if (!pins.size) {
        status.textContent = 'No matching locations could be mapped. See available rates below.';
        return;
      }
      picker.hidden = canvas.hidden = false;
      const items = [...pins.values()];
      picker.replaceChildren(new Option('All areas · ' + area[1],''), ...items.map(pin => new Option(pin.text,pin.key)));
      const focused = pins.get(focusedPin);
      const visible = focused ? [focused] : items;
      if (focused) picker.value = focused.key;
      const {marker,shape} = drawCounty(svg, geo.border || [], visible.map(pin => pin.xy), code, geo.layers);
      for (const pin of visible.reverse()) {
        const dot = pin.dot = marker(pin.xy,{r:8});
        dot.dataset.amount = money(pin.rows[0].price);
        dot.dataset.place = pin.rows[0].city;
        const title = shape('title', {});
        title.textContent = pin.text + ' · ' + serviceTitle(pin.rows[0].code);
        dot.append(title);
        dot.onclick = event => {
          if (event.detail === 2) {
            focusedPin = pin.key;
            draw();
          } else choose(selection() === pin ? '' : pin.key);
        };
        dot.onpointerenter = () => { showPin(pin); highlight(pin.rows[0]); };
        dot.onpointerleave = () => { showPin(); highlight(selection()?.rows[0]); };
      }
      showPin();
      if (focused) refresh(focused.rows[0]);
      note.textContent = (wa ? 'Approximate city centers based on clinic ZIPs.' :
        'Approximate city centers based on local directories and town locations.') +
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
  picker.onchange = () => choose(picker.value);
  return {
    start(area, region) {
      regions = null;
      local = area;
      state.value = area ? area[0].slice(0,2).toUpperCase() : region || '';
      const choices = state.value ? areas.filter(a => a[0].startsWith(state.value.toLowerCase()+'/')) : [];
      county.replaceChildren(new Option('Choose county',''), ...choices.map(a => new Option(a[1],a[3])));
      county.value = area?.[3] || '';
      if (state.value !== zoomed) zoomed = '';
      if (local || !state.value) lastHit = null;
      county.hidden = back.hidden = !state.value;
      open(preference ?? true);
      this.update([]);
    },
    update(matches, summaries = regions, examples = sampled) {
      focusedPin = '';
      sampled = examples;
      regions = summaries;
      rows = matches;
      const ids = new Set(rows.map(row => row.county));
      samples = local ? [] : areas.filter(a => ids.has(a[3]));
      draw();
    },
    filter(matches) {
      return selection()?.rows.slice() ?? matches;
    },
    unselect() {
      if (focusedPin) {
        focusedPin = '';
        draw();
      }
      picker.value = '';
      showPin();
    },
    hover(row) {
      if (!national.hasAttribute('hidden')) markNational(row?.state);
      if (pins.size) showPin(row ? pins.get(geo.key(row)) : selection());
    },
  };
}
