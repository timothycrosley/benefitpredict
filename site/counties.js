// Filter the existing links. Washington renders them at build time, other states
// create them from the same local records as the calculator's county dropdown.
export function key(text) {
  return text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
    .replace(/\bsaint\b/g, 'st').replace(/[^a-z0-9]/g, '');
}

export function countySearch(nav, {labelText, placeholder, lookup} = {}) {
  const tools = document.createElement('div');
  tools.className = 'county-search';
  const label = document.createElement('label');
  label.textContent = labelText || 'Find your county or area';
  const input = document.createElement('input');
  input.id = 'countySearch';
  input.type = 'search';
  input.placeholder = placeholder || 'Search by name';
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
    const result = lookup?.(query, input.value.trim());
    let count = 0;
    for (const [link, name] of names) {
      link.hidden = result ? !result.links.has(link) : !name.includes(query);
      if (!link.hidden) {
        count++;
        single = link;
      }
    }
    if (count !== 1 || result?.incomplete) single = null;
    status.textContent = result?.message || (count === 0 ? 'No matches. Try part of the name.'
      : count === 1 ? '1 match' : count + (query ? ' matches' : ' areas'));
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
