// Filter the existing links. Washington renders them at build time, other states
// create them from the same local records as the calculator's county dropdown.
function key(text) {
  return text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
    .replace(/\bsaint\b/g, 'st').replace(/[^a-z0-9]/g, '');
}

export function countySearch(nav) {
  const tools = document.createElement('div');
  tools.className = 'county-search';
  const label = document.createElement('label');
  label.textContent = 'Find your county or area';
  const input = document.createElement('input');
  input.id = 'countySearch';
  input.type = 'search';
  input.placeholder = 'Search by name';
  input.autocomplete = 'off';
  input.spellcheck = false;
  const status = document.createElement('span');
  status.setAttribute('role', 'status');
  label.append(input);
  tools.append(label, status);
  nav.before(tools);
  const names = [...nav.querySelectorAll('a')].map(link => [link, key(link.textContent)]);
  let single;
  function filter() {
    const query = key(input.value.replace(/\s+county\s*$/i, ''));
    let count = 0;
    for (const [link, name] of names) {
      link.hidden = !name.includes(query);
      if (!link.hidden) {
        count++;
        single = link;
      }
    }
    if (count !== 1) single = null;
    status.textContent = count === 0 ? 'No matches. Try part of the name.'
      : count === 1 ? '1 match' : count + (query ? ' matches' : ' areas');
  }
  input.addEventListener('input', filter);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.isComposing && single) {
      event.preventDefault();
      single.click();
    }
  });
  filter();
  return input;
}

const washington = document.querySelector('nav[data-wa-counties]');
if (washington) {
  const search = countySearch(washington);
  if (!location.hash && document.activeElement === document.body) search.focus({ preventScroll: true });
}
