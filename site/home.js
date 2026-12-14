// Keep previously shared King County estimates local to the browser.
if (/^#(?:%7b|about-h$|quality$|contribute$)/i.test(location.hash)) {
  location.replace('./wa/king/' + location.hash);
}
const search = document.getElementById('search');
const states = [...document.querySelectorAll('#markets li')];
const tiles = [...document.querySelectorAll('.tiles a')];
const readout = document.getElementById('readout');
const hint = readout.textContent;
const jump = document.getElementById('jump');
for (const tile of tiles) {
  const describe = () => { readout.textContent = tile.getAttribute('aria-label'); };
  const reset = () => { readout.textContent = hint; };
  tile.addEventListener('mouseenter', describe);
  tile.addEventListener('focus', describe);
  tile.addEventListener('mouseleave', reset);
  tile.addEventListener('blur', reset);
}
function filterStates() {
  const query = search.value.trim().toLowerCase().replaceAll('.', '');
  const abbreviation = states.some((row) => row.dataset.code.toLowerCase() === query);
  const matches = new Map();
  for (const row of states) {
    const name = row.querySelector('strong').textContent.toLowerCase();
    row.hidden = abbreviation ? row.dataset.code.toLowerCase() !== query : !name.includes(query);
    if (!row.hidden) matches.set(row.dataset.code, row);
  }
  const count = matches.size;
  for (const tile of tiles) {
    tile.classList.toggle('found', Boolean(query) && matches.has(tile.textContent));
  }
  document.getElementById('count').textContent = !query
    ? '50 states and the District of Columbia'
    : count
      ? count + (count === 1 ? ' result' : ' results')
      : 'No matching state. Try a two-letter abbreviation.';
  jump.replaceChildren();
  if (count === 1) {
    const row = matches.values().next().value;
    const link = document.createElement('a');
    link.href = row.querySelector('a').href;
    link.textContent = 'Explore ' + row.querySelector('strong').textContent + ' →';
    jump.append(link);
  } else if (query) {
    jump.textContent = document.getElementById('count').textContent;
  }
}
search.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.isComposing) jump.querySelector('a')?.click();
});
document.getElementById('filter').hidden = false;
search.addEventListener('input', filterStates);
filterStates();
if (!location.hash && document.activeElement === document.body) search.focus({ preventScroll: true });
