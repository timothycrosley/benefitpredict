// Only public geography and plan years go into paths and history. Old ZIP
// fragments are consumed once by the picker, never copied into new links.
export function countyRoute(code, county, historical = false) {
  if (!/^[A-Z]{2}$/.test(code || '')) return '/us/';
  let path = '/' + code.toLowerCase() + '/';
  if (county) {
    const slug = county.replace(/ (County|Parish|Borough|Census Area|Municipality)$/, '')
      .normalize('NFKD').replace(/[^\x00-\x7F]/g, '').toLowerCase()
      .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    if (slug) path += slug + '/';
  }
  return path + (historical ? '?year=2026' : '');
}

export function routeInput(data, { hash, search }) {
  const legacy = /^#[A-Z]{2}(?:\/|$)/.test(hash);
  const [code, id, year] = legacy ? hash.slice(1).split('/') :
    [data.state, data.county, new URLSearchParams(search).get('year')];
  const example = /^#example-(\d)-(\d{5})?$/.exec(hash);
  const postal = /^#\d{5}$/.test(hash) ? hash.slice(1) : example?.[2] || '';
  return { code, id, year, postal, legacy, example };
}

export function stateOptions(select, states, selected = '') {
  select.replaceChildren(new Option('Choose a state', ''));
  for (const [code, [name]] of Object.entries(states).sort((a, b) => a[1][0].localeCompare(b[1][0])))
    select.add(new Option(name, code));
  select.value = Object.hasOwn(states, selected) ? selected : '';
}

export function stateLink(header, initial) {
  // Also available on the county map. Keep the plain directory link usable
  // before load, when offline, or if an index cannot be opened.
  const link = header.querySelector(':scope > a[href="../"]');
  if (!link) return;
  fetch('/us/data/states.json').then(response => {
    if (!response.ok) throw Error();
    return response.json();
  }).then(states => {
    const select = document.createElement('select');
    select.id = 'state';
    select.setAttribute('aria-label', 'State or district');
    stateOptions(select, states, initial);
    select.onchange = () => location.assign(countyRoute(select.value));
    link.replaceWith(select);
  }).catch(() => {});
}

// The catalog already has a state list and local area IDs. A service book
// instead links to its public county directory. Keep that link usable until
// both menus load, and leave it intact if either index is unavailable.
export function locationPicker(header, directory) {
  const fallback = header.querySelector('a.county');
  const controls = header.querySelector('#areaSelectors') || document.createElement('div');
  controls.id = 'areaSelectors';
  controls.insertAdjacentHTML('afterbegin', `
    <a class="county" aria-label="Browse counties" hidden>
      <svg aria-hidden="true" width="17" height="20" viewBox="0 0 24 24"><path d="M12 22S4 14 4 10a8 8 0 1 1 16 0c0 4-8 12-8 12ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0"/></svg>
      <span></span>
    </a>
    <label><span>State or district</span><select id="state"><option value="">Choose a state</option></select></label>
    <label><span>County or area</span><select id="county" disabled><option value="">Choose a county</option></select></label>`);
  const state = controls.querySelector('#state');
  const county = controls.querySelector('#county');
  const browse = controls.querySelector('a.county');
  function refresh() {
    const code = state.value;
    controls.classList.toggle('local', Boolean(code));
    browse.hidden = !code || !county.value || county.parentElement.hidden;
    browse.href = countyRoute(code);
    const label = county.selectedOptions[0]?.textContent || '';
    browse.querySelector('span').textContent = label;
    browse.setAttribute('aria-label', label + ', ' + code + '. Browse counties');
  }
  if (fallback && directory) {
    const load = async url => {
      const response = await fetch(url, { credentials: 'omit', referrerPolicy: 'no-referrer' });
      if (!response.ok || response.redirected) throw Error('Directory unavailable');
      return response;
    };
    Promise.all([load('/us/data/states.json').then(r => r.json()), load(fallback.href).then(r => r.text())])
      .then(([states, html]) => {
        stateOptions(state, states, directory);
        const index = new DOMParser().parseFromString(html, 'text/html');
        const links = index.querySelectorAll('[data-wa-counties] a');
        for (const link of links) {
          const path = new URL(link.getAttribute('href'), fallback.href);
          if (path.origin !== location.origin || !path.pathname.startsWith(countyRoute(directory))) continue;
          const name = link.firstChild.textContent.trim() + ' County';
          county.add(new Option(name, path.pathname));
        }
        county.value = location.pathname.replace(/index\.html$/, '');
        if (!state.value || !county.value) return;
        county.disabled = false;
        state.onchange = () => location.assign(countyRoute(state.value));
        county.onchange = () => location.assign(county.value || countyRoute(state.value));
        refresh();
        fallback.replaceWith(controls);
      }).catch(() => { /* The original directory link still works. */ });
  }
  return refresh;
}
