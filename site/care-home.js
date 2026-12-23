import { catalog, county, households, label, rates, starter, summary } from './care-rates.js?v=8f1920f18b';

const $ = id => document.getElementById(id);
const money = value => value.toLocaleString('en-US', {style:'currency', currency:'USD',
  minimumFractionDigits: value % 1 ? 2 : 0});
const normalize = s => s.toLowerCase().replace(/[^a-z0-9]/g, '');
const aliases = {99213:'doctor visit primary care pcp checkup', 90834:'counseling mental health',
  85025:'cbc blood test', 80061:'cholesterol', 83036:'diabetes', 73721:'knee scan'};

function choice(parent, name, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = name;
  button.onclick = action;
  parent.append(button);
}

function scatter(sorted, count) {
  const field = $('quotes');
  const next = new Set();
  const distinct = [...new Set(sorted)];
  const size = Math.min(count, distinct.length);
  for (let i=0; i<size; i++) next.add(money(distinct[Math.floor((i+.5)*distinct.length/size)]));
  for (const node of field.querySelectorAll('span:not(.out)')) {
    if (next.delete(node.textContent)) continue;
    node.classList.add('out');
    setTimeout(() => node.remove(), 750);
  }
  const used = new Set([...field.querySelectorAll('span:not(.out)')].map(n => +n.dataset.slot));
  let slot = 0;
  for (const price of next) {
    while (used.has(slot)) slot++;
    const node = document.createElement('span');
    node.dataset.slot = slot;
    node.textContent = price;
    const side = slot % 2 ? 'right' : 'left';
    const row = Math.floor(slot/2);
    node.style[side] = (2 + (slot*37 % 15)) + '%';
    node.style.top = (6 + ((row*7 % 12)*7.5) + slot%2*3) + '%';
    node.style.setProperty('--dx', slot%2 ? '35vw' : '-35vw');
    node.style.setProperty('--dy', (slot*41%80-40)+'vh');
    node.style.setProperty('--delay', slot*73%240+'ms');
    node.style.fontSize = (14 + slot*7%15)+'px';
    field.append(node);
    slot++;
  }
}

function plot(data, base, local, filtered) {
  const {sorted, min, median, max} = data;
  const low = Math.min(min, base?.min ?? min, local.min);
  const high = Math.max(max, base?.max ?? max, local.max);
  const fraction = value => high === low ? .5 : (value-low)/(high-low);
  const chart = $('plot');
  chart.hidden = false;
  chart.querySelectorAll('b').forEach((node,i) => node.textContent = money([min,median,max][i]));
  for (const [key,val] of Object.entries({min,median,max})) chart.style.setProperty('--'+key, fraction(val)*100+'%');
  const bins = Array(80).fill(0);
  for (const value of sorted) bins[Math.round(fraction(value)*79)]++;
  const peak = Math.max(...bins);
  $('distribution').replaceChildren(...bins.map(n => {
    const bar = document.createElement('i');
    bar.style.height = Math.sqrt(n/peak)*100+'%';
    return bar;
  }));
  scatter(sorted, filtered ? 8 : data === base ? 24 : 16);
}

export async function start({loadAreas, customized}) {
  const input = $('procedure'), plan = $('plan'), person = $('person');
  const [index, groups, areas] = await Promise.all([catalog(), starter(), loadAreas().catch(() => [])]);
  if (!areas.length) {
    $('where').textContent = 'Locations unavailable';
    $('where').disabled = true;
  }
  const items = Object.entries(index.codes).filter(([code]) => /^\d{5}$/.test(code));
  const title = code => code === '99213' ? 'Doctor visit · 99213' : index.codes[code][1];
  let code = '73721', profiles, profile, area, market, revision = 0;
  let custom = {};
  function close() {
    $('matches').hidden = $('locations').hidden = true;
    $('where').setAttribute('aria-expanded', 'false');
  }
  function empty(message) {
    $('plot').hidden = true;
    $('sample').textContent = message;
    if (area) {
      $('county-link').href = './' + area[0] + '/';
      $('county-link').hidden = false;
    }
    scatter([],0);
  }
  async function update() {
    const current = ++revision;
    $('county-link').hidden = true;
    const base = summary(rates(groups, code, index.codes));
    $('caption').textContent = title(code) + ' · Negotiated price';
    $('context').textContent = '';
    const requested = profile || custom;
    try {
      let data = base, local = base;
      if (area) {
        $('sample').textContent = 'Checking local prices…';
        $('plot').hidden = true;
        const book = await market;
        if (revision !== current) return;
        const plans = book.plans.sort((a,b) => b.year-a.year || String(a.issuer).localeCompare(String(b.issuer)));
        const selected = plans.find(p => p.id === requested.id && p.year === requested.year);
        plan.replaceChildren(new Option('All local plans',''), ...plans.map((p,i) =>
          new Option([p.year, p.issuer, p.name, p.id].join(' · '), i)));
        plan.value = selected ? String(plans.indexOf(selected)) : '';
        plan.disabled = !plans.length;
        if (profile) $('context').textContent = selected ?
          (profile.shortlist ? 'Using comparison · ' : 'Using saved plan · ') + selected.issuer + ' ' + selected.name + ' (' + selected.year + ')' :
          'Using saved household location · ' + label(area);
        if (requested.unavailable || (requested.id && !selected))
          return empty('Saved plan unavailable here. Choose a custom search to explore other plans.');
        const read = await book.read(code);
        if (revision !== current) return;
        // Keep option values stable when a new service changes the grouping.
        const options = Array.from(plan.options).slice(1);
        const withPrices = document.createElement('optgroup');
        const withoutPrices = document.createElement('optgroup');
        withPrices.label = 'With prices for ' + code;
        withoutPrices.label = 'No published match for ' + code;
        for (const [i,p] of plans.entries()) {
          (read(p).length ? withPrices : withoutPrices).append(options[i]);
        }
        for (const group of [withPrices, withoutPrices]) {
          if (group.children.length) plan.append(group);
        }
        plan.value = selected ? String(plans.indexOf(selected)) : '';
        local = summary(read());
        data = selected ? summary(read(selected)) : local;
      }
      if (!data) return empty('No matching negotiated prices. Try another service, location or plan.');
      plot(data, base, local, !!requested.id);
      $('sample').textContent = data.sorted.length.toLocaleString('en-US') +
        (data.sorted.length === 1 ? ' rate' : ' rates') + ' · ' + (area ? label(area) : 'Multi-state sample') +
        ' · Before insurance';
    } catch {
      if (revision !== current) return;
      if (plan.disabled) plan.replaceChildren(new Option('Plans unavailable',''));
      empty('Prices could not load. Try selecting your location again.');
    }
  }
  function select(next) {
    close();
    code = next;
    input.value = title(code).split(' · ')[0];
    if ($('matches').contains(document.activeElement)) input.focus({preventScroll:true});
    for (const b of $('popular').children) b.setAttribute('aria-pressed', b.value === code);
    update();
  }
  function suggest() {
    close();
    const box = $('matches');
    box.replaceChildren();
    const tokens = input.value.trim().split(/\s+/).map(normalize);
    for (const [id, [category,name]] of items.filter(([id,[category,name]]) =>
      tokens.every(t => normalize([name,category,aliases[id] || ''].join(' ')).includes(t))).slice(0,8)) {
      choice(box, category + ' · ' + name, () => select(id));
    }
    if (!box.children.length) box.textContent = 'No match. Try a billing code or one of the examples.';
    box.hidden = false;
  }
  input.oninput = suggest;
  input.onclick = () => { input.select(); suggest(); };
  input.onkeydown = e => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      suggest();
      $('matches').querySelector('button')?.focus();
    }
  };
  $('lookup').onsubmit = e => {
    e.preventDefault();
    suggest();
    if (normalize(input.value)) $('matches').querySelector('button')?.click();
    else input.focus();
  };
  for (const b of $('popular').children) b.onclick = () => select(b.value);
  function locate() {
    close();
    const query = profile || custom;
    area = query.area;
    $('where').textContent = area ? label(area) + ' ▾' : '＋ Add location';
    plan.disabled = true;
    plan.replaceChildren(new Option(area ? 'Loading plans…' : '＋ Add plan',''));
    market = area && county(area,index,query.zip);
    update();
  }
  function useCustom(query) {
    profile = null;
    person.value = '';
    custom = query;
    locate();
  }
  function locations() {
    const list = $('counties');
    list.replaceChildren();
    const q = $('area').value.trim();
    choice(list, 'All locations', () => useCustom({}));
    if (!q) return;
    const numeric = /^\d/.test(q);
    const found = areas.filter(a => numeric ? a[2].split(' ').includes(q) :
      normalize(label(a)).includes(normalize(q))).slice(0,10);
    for (const a of found) choice(list,label(a),() => useCustom({area:a,zip:numeric?q:undefined}));
    if (!found.length) list.append('Enter a five-digit ZIP or county name.');
  }
  $('where').onclick = () => {
    const open = $('locations').hidden;
    close();
    if (!open) return;
    $('locations').hidden = false;
    $('where').setAttribute('aria-expanded','true');
    $('area').value = '';
    locations();
    $('area').focus();
  };
  $('area').oninput = locations;
  $('area').onkeydown = e => {
    if (e.key === 'Enter' && $('counties').children.length === 2) $('counties').lastElementChild.click();
  };
  plan.onchange = async () => {
    const current = revision;
    const selected = (await market).plans[plan.value];
    if (current !== revision) return;
    custom = {area, zip:(profile || custom).zip, id:selected?.id, year:selected?.year};
    profile = null;
    person.value = '';
    update();
  };
  person.onchange = () => { profile = profiles[person.value]; locate(); };
  function restore() {
    profiles = households(areas,customized);
    person.hidden = !profiles.length;
    person.replaceChildren(new Option('Custom search',''), ...profiles.map((p,i) => new Option(p.name,i)));
    const first = profiles.findIndex(p => !p.shortlist);
    person.value = first < 0 ? '' : String(first);
    profile = profiles[first];
    locate();
  }
  document.addEventListener('click', e => { if (!e.target.closest('#lookup,.place')) close(); });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (!$('locations').hidden) $('where').focus();
    if (!$('matches').hidden) input.focus();
    close();
  });
  window.addEventListener('storage', e => {
    if (!e.key || e.key.startsWith('benefitpredict.')) restore();
  });
  window.addEventListener('pageshow', e => { if (e.persisted) restore(); });
  $('popular').firstElementChild.setAttribute('aria-pressed','true');
  restore();
  if (!location.hash && document.activeElement === document.body) {
    input.focus({preventScroll:true});
  }
}
