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
