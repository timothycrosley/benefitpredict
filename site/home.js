// Keep previously shared King County estimates local to the browser.
if (/^#(?:%7b|about-h$|quality$|contribute$)/i.test(location.hash)) {
  location.replace('./wa/king/' + location.hash);
}
const search = document.getElementById('search');
const states = [...document.querySelectorAll('#markets li')];
function filterStates() {
  const query = search.value.trim().toLowerCase().replaceAll('.', '');
  const abbreviation = states.some((row) => row.dataset.code.toLowerCase() === query);
  let count = 0;
  for (const row of states) {
    const name = row.querySelector('strong').textContent.toLowerCase();
    row.hidden = abbreviation ? row.dataset.code.toLowerCase() !== query : !name.includes(query);
    if (!row.hidden) count++;
  }
  document.getElementById('count').textContent = !query
    ? '50 states and the District of Columbia'
    : count
      ? count + (count === 1 ? ' result' : ' results')
      : 'No matching state. Try a two-letter abbreviation.';
}
document.getElementById('filter').hidden = false;
search.addEventListener('input', filterStates);
filterStates();
