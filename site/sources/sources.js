'use strict';

const byId = (id) => document.getElementById(id);
const repo = 'https://github.com/timothycrosley/benefitpredict/blob/main/';
function element(tag, text, style) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (style) el.className = style;
  return el;
}
function link(title, url) {
  const el = element('a', title + ' ↗');
  el.href = url;
  el.target = '_blank';
  el.rel = 'noopener noreferrer';
  return el;
}

function start({rows, uses, plans, states, methods}) {
  const form = byId('filters');
  const results = byId('results');
  const more = byId('more');
  const topic = byId('topic');
  const state = byId('state');
  const origin = byId('origin');
  const query = byId('query');
  for (const key of Object.keys(uses).sort()) topic.add(new Option(key, key));
  for (const [code, name] of Object.entries(states).sort((a,b) => a[1].localeCompare(b[1]))) {
    state.add(new Option(name, code));
  }
  for (const type of [...new Set(rows.map(row => row.origin))].sort()) {
    origin.add(new Option(type, type));
  }
  for (const path of methods) {
    byId('scripts').append(link(path.replace(/^(scripts|src\/benefitpredict)\//, ''), repo + path));
  }

  // Keep full URLs and all plan associations searchable, even for shared filings.
  for (const row of rows) {
    row.host = new URL(row.url).hostname.replace(/^www\./, '');
    row.plans = row.plans.map(i => plans[i]);
    const filename = row.url.split(/[?#]/)[0].split('/').pop()?.replace(/%20/g, ' ');
    row.title = row.label || row.plans[0] || filename || row.host;
    row.search = [row.url, row.title, ...row.plans, ...row.topics, ...row.years,
      ...row.states.map(code => states[code]), row.ref, row.use].join(' ').toLowerCase();
  }
  rows.sort((a,b) => Number(!!b.use) - Number(!!a.use) || a.host.localeCompare(b.host));
  function card(row) {
    const item = element('article');
    const heading = element('h3');
    heading.append(link(row.title, row.url));
    const area = row.shared ? 'Shared reference' : row.states.length > 4 ? row.states.length + ' states / districts'
      : row.states.map(code => states[code]).join(', ');
    item.append(element('p', [row.origin, ...row.topics, area, ...row.years].filter(Boolean).join(' · '), 'meta'), heading);
    if (row.plans.length && row.title !== row.plans[0]) item.append(element('p', row.plans[0]));
    const kind = topic.value || row.topics[0];
    const use = row.use || (row.origin === 'Documentation'
      ? 'Background and review material. ' + uses[kind] : uses[kind]);
    item.append(element('p', use));
    const info = element('p', row.host + ' · ', 'meta');
    info.append(link('Project reference', repo + row.ref));
    item.append(info);
    if (row.plans.length > 1 || row.states.length > 4) {
      const details = element('details');
      details.append(element('summary', 'Associated plans and states'));
      details.addEventListener('toggle', () => {
        if (!details.open || details.childElementCount > 1) return;
        if (row.states.length) details.append(element('p', row.states.map(code => states[code]).join(', ')));
        for (const plan of row.plans) details.append(element('p', plan));
      });
      item.append(details);
    }
    return item;
  }
  let matches = [], shown = 0;
  function next() {
    const batch = matches.slice(shown, shown + 20);
    results.append(...batch.map(card));
    shown += batch.length;
    more.hidden = shown === matches.length;
    byId('matches').textContent = shown
      ? 'Showing ' + shown.toLocaleString() + ' of ' + matches.length.toLocaleString() + ' links'
      : 'No matching links. Try fewer filters or a shorter search.';
  }
  function search() {
    const words = query.value.toLowerCase().trim().split(/\s+/);
    matches = rows.filter(row =>
      (!topic.value || row.topics.includes(topic.value)) &&
      (!state.value || row.states.includes(state.value)) &&
      (!origin.value || row.origin === origin.value) &&
      words.every(word => row.search.includes(word)));
    results.replaceChildren();
    shown = 0;
    next();
  }
  form.hidden = false;
  // The directory is below the source guide. Only focus it when explicitly requested.
  function focusDirectory() {
    if (location.hash === '#directory' &&
        (document.activeElement === document.body || document.activeElement === byId('directory') ||
          document.activeElement.matches('a[href="#directory"]')))
      byId('query').focus({preventScroll:true});
  }
  window.addEventListener('hashchange', focusDirectory);
  focusDirectory();
  form.addEventListener('submit', event => event.preventDefault());
  form.addEventListener('input', search);
  form.addEventListener('reset', () => requestAnimationFrame(search));
  more.addEventListener('click', () => {
    const first = shown;
    next();
    results.children[first].querySelector('a').focus();
  });
  search();
}
// Reading the guide needs no plan-level link index.
const loadButton = byId('loadDirectory');
let requested = false;
async function loadDirectory() {
  if (requested) return;
  requested = true;
  loadButton.disabled = true;
  byId('matches').textContent = 'Loading the directory…';
  try {
    const response = await fetch('./directory.json');
    if (!response.ok) throw Error('Directory request failed');
    const data = await response.json();
    loadButton.hidden = true;
    start(data);
    if (!location.hash || location.hash === '#directory') byId('query').focus({preventScroll:true});
  } catch {
    requested = false;
    loadButton.hidden = loadButton.disabled = false;
    byId('matches').textContent = 'Could not load the directory. Try again or use the guide and reports.';
  }
}
loadButton.hidden = false;
loadButton.onclick = loadDirectory;
function followDirectoryLink() {
  if (location.hash === '#directory') loadDirectory();
}
window.addEventListener('hashchange', followDirectoryLink);
followDirectoryLink();
