const $ = id => document.getElementById(id);
const clean = text => text.toLowerCase().replace(/[^a-z0-9]/g, '');
const region = area => area[0].slice(0,2).toUpperCase();
const countyName = area => area[1] + ', ' + region(area);
const unique = values => [...new Set(values.filter(Boolean))].sort();

export function matchingAreas(areas, query, state = '') {
  const q = query.trim();
  const numeric = /^\d/.test(q);
  return areas.filter(area => (!state || region(area) === state) &&
    (numeric ? area[2].split(' ').includes(q) : clean(countyName(area)).includes(clean(q))));
}

// Keep this draft separate from the chart and saved household until the user
// chooses a plan. Reuse the same county book and price rules as the chart.
export function planPicker(areas, load, apply) {
  const dialog = $('plan-picker');
  const location = $('plan-place'), state = $('plan-state'), search = $('plan-search');
  const year = $('plan-year'), issuer = $('plan-issuer'), metal = $('plan-metal');
  const prices = $('plan-priced'), results = $('plan-results'), status = $('plan-status');
  let generation = 0, original, draft, rows = [];

  function item(text, action) {
    const node = document.createElement('button');
    node.type = 'button';
    node.textContent = text;
    node.onclick = action;
    results.append(node);
    return node;
  }
  function step(local) {
    $('plan-location').hidden = local;
    $('plan-controls').hidden = !local;
    $('plan-heading').textContent = local ? 'Find your plan' : 'Where is your plan offered?';
    results.replaceChildren();
    results.scrollTop = 0;
    status.textContent = '';
  }
  function counties() {
    results.replaceChildren();
    const query = location.value.trim();
    if (!query && !state.value) {
      status.textContent = areas.length ? '' : 'Locations unavailable. Reload the page to try again.';
      return;
    }
    if (query && !clean(query)) {
      status.textContent = 'Enter a ZIP or county name.';
      return;
    }
    const matches = matchingAreas(areas,query,state.value);
    const zip = /^\d{5}$/.test(query) ? query : undefined;
    status.textContent = matches.length ? 'Choose your county' :
      'No match. Check the state, or enter a five-digit ZIP or county name.';
    for (const area of matches) {
      item(countyName(area),() => showPlans({area,zip}));
    }
  }
  function showLocations(code) {
    generation++;
    step(false);
    $('plan-reset').hidden = true;
    state.value = code;
    location.value = '';
    counties();
    location.focus();
  }
  function choices(select, placeholder, values) {
    select.replaceChildren(new Option(placeholder,''), ...values.map(v => new Option(v,v)));
  }
  function filter() {
    const terms = search.value.trim().split(/\s+/).map(clean);
    const matches = rows.filter(({plan, text, priced}) =>
      (!year.value || String(plan.year) === year.value) &&
      (!issuer.value || plan.issuer === issuer.value) &&
      (!metal.value || plan.metal === metal.value) &&
      (!prices.checked || priced) && terms.every(term => text.includes(term)));
    results.replaceChildren();
    results.scrollTop = 0;
    const count = matches.length + (matches.length === 1 ? ' plan' : ' plans');
    status.textContent = matches.length ? count + (prices.disabled ? ' · Price check unavailable' :
      ' · ' + matches.filter(m => m.priced).length + ' with prices') : 'No plans match these filters.';
    $('plan-reset').hidden = !(year.value || issuer.value || metal.value || prices.checked || search.value);
    for (const {plan,priced,current} of matches) {
      const row = item('',() => commit(plan));
      const name = document.createElement('strong');
      name.textContent = plan.name;
      const detail = document.createElement('span');
      detail.textContent = [plan.year === 2026 ? '2026 reference' : plan.year,plan.issuer,plan.metal].filter(Boolean).join(' · ');
      const id = document.createElement('small');
      id.textContent = [plan.id,plan.network].filter(Boolean).join(' · ');
      const badge = document.createElement('small');
      badge.className = priced ? 'has-price' : '';
      badge.textContent = prices.disabled ? 'Prices unavailable' : priced ? 'Prices available' : 'No matching prices';
      if (current) {
        row.setAttribute('aria-current','true');
        name.textContent = '✓ ' + name.textContent;
      }
      row.append(detail,name,id,badge);
    }
  }
  function commit(plan) {
    dialog.close();
    apply({area:draft.area,zip:draft.zip,id:plan?.id,year:plan?.year},draft.market);
  }
  async function showPlans(query) {
    const current = ++generation;
    step(true);
    draft = {...query};
    $('plan-change').textContent = [countyName(query.area),query.zip,'Change'].filter(Boolean).join(' · ');
    $('plan-for').textContent = original.service;
    $('plan-clear').hidden = !original.id && !original.unavailable;
    $('plan-fields').hidden = $('plan-reset').hidden = true;
    $('plan-retry').hidden = true;
    $('plan-change').focus();
    status.textContent = 'Checking local plans and prices…';
    try {
      draft.market = query.market || load(query.area,query.zip);
      const book = await draft.market;
      if (current !== generation) return;
      if (!book.plans.length) {
        status.textContent = 'No plans listed for this location. Try another ZIP or county.';
        return;
      }
      const read = await book.read(original.code,original.kind).catch(() => null);
      if (current !== generation) return;
      prices.disabled = !read;
      $('plan-retry').hidden = !!read;
      rows = book.plans.map(plan => ({
        plan, priced:!!read?.(plan),
        text:clean([plan.year,plan.issuer,plan.name,plan.id,plan.network,plan.metal].join(' ')),
        current:original.area === query.area && original.id === plan.id && original.year === plan.year,
      })).sort((a,b) => b.current-a.current || b.priced-a.priced || b.plan.year-a.plan.year ||
        String(a.plan.issuer).localeCompare(String(b.plan.issuer)) || a.plan.name.localeCompare(b.plan.name));
      choices(year,'All years',unique(rows.map(r => r.plan.year)).reverse());
      choices(issuer,'All insurers',unique(rows.map(r => r.plan.issuer)));
      choices(metal,'All tiers',unique(rows.map(r => r.plan.metal)));
      $('plan-fields').hidden = false;
      search.value = '';
      prices.checked = false;
      filter();
      search.focus();
    } catch {
      if (current !== generation) return;
      status.textContent = 'Could not check local plans. Retry or change location.';
      $('plan-retry').hidden = false;
    }
  }

  for (const field of [year,issuer,metal,prices]) field.onchange = filter;
  search.oninput = filter;
  location.oninput = state.onchange = counties;
  for (const field of [search,location]) field.onkeydown = event => {
    const first = results.firstElementChild;
    if (event.isComposing || !first) return;
    if (event.key === 'Enter' && results.childElementCount === 1) { event.preventDefault(); first.click(); }
    if (event.key === 'ArrowDown') { event.preventDefault(); first.focus(); }
  };
  $('plan-reset').onclick = () => {
    search.value = year.value = issuer.value = metal.value = '';
    prices.checked = false;
    filter();
    search.focus();
  };
  $('plan-retry').onclick = () => showPlans({area:draft.area,zip:draft.zip});
  $('plan-change').onclick = () => showLocations(region(draft.area));
  $('plan-clear').onclick = () => {
    dialog.close();
    apply({area:original.area,zip:original.zip}, original.market);
  };
  $('plan-close').onclick = () => dialog.close();
  dialog.onclose = () => { if (!dialog.open) generation++; };
  return query => {
    original = query;
    state.replaceChildren(...Array.from($('map-state').options, o => new Option(o.value ? o.text : 'All states',o.value)));
    if (query.area) showPlans(query);
    else showLocations(query.state || '');
    dialog.showModal();
    (query.area ? $('plan-change') : location).focus();
  };
}
