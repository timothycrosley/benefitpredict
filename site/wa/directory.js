import {countySearch, key} from '../counties.js?v=69996fea38';
import geography from './geography.js';

import { stateLink } from '../app/location.js?v=921aa18d84';
stateLink(document.querySelector('header .wrap'), 'WA');

const nav = document.querySelector('[data-wa-counties]');
const counties = [...nav.querySelectorAll('a')].map(link => {
  const slug = link.getAttribute('href').split('/')[1];
  const name = link.firstChild.textContent.trim();
  const {path, cities, zips} = geography[slug];
  return {link, slug, name, path, zips, places: [name, ...cities].map(place => [key(place), place])};
});

function lookup(query, raw) {
  const zip = /^\d/.test(raw);
  const matches = new Set();
  const names = new Set();
  const exact = counties.some(c => c.places.some(([value]) => value === query));
  for (const county of counties) {
    const place = county.places.find(([value]) => exact ? value === query : value.includes(query));
    const found = zip ? /^\d{1,5}$/.test(raw) && county.zips.some(z => z.startsWith(raw)) : !!place;
    if (found) {
      matches.add(county.link);
      if (!zip && place[1] !== county.name) names.add(place[1]);
    }
    county.region.classList.toggle('match', found && !!query);
    county.region.classList.toggle('dim', !found);
  }
  const count = matches.size;
  const place = names.size === 1 ? [...names][0] + ' · ' : '';
  let message = count === 1 ? '1 county' : count + ' counties';
  if (!count) message = 'No Washington match. Try another city, county or ZIP code.';
  else if (zip && raw.length !== 5) message = 'Enter a 5-digit ZIP code.';
  else if (zip) message = count === 1 ? 'Approximate ZIP match. Confirm your home county.'
    : 'This ZIP area spans counties. Choose your home county.';
  else if (query) message = place + (exact && count > 1 ? 'Choose your home county.' : message);
  return {links: matches, message, incomplete: zip && raw.length !== 5};
}

const layout = document.createElement('div');
layout.className = 'wa-layout';
layout.innerHTML = `
  <details class="wa-map">
    <summary>Choose on a map</summary>
    <div class="map-caption">Washington counties</div>
    <svg viewBox="0 0 800 526" role="group" aria-label="Washington county map"></svg>
  </details>`;
const details = layout.querySelector('details');
const caption = layout.querySelector('.map-caption');
const svg = layout.querySelector('svg');
const desktop = matchMedia('(min-width: 850px)');
function resize() { details.open = desktop.matches; }
desktop.addEventListener('change', resize);
resize();

for (const county of counties) {
  const {link, path, name} = county;
  const region = document.createElementNS(svg.namespaceURI, 'a');
  region.setAttribute('href', link.getAttribute('href'));
  region.setAttribute('aria-label', name + ' County');
  // Each destination already has a full-size keyboard link in the directory.
  region.setAttribute('tabindex', '-1');
  const shape = document.createElementNS(svg.namespaceURI, 'path');
  shape.setAttribute('d', path);
  region.append(shape);
  svg.append(region);
  county.region = region;
  wireHighlight(county, [region, link]);
}

function wireHighlight({name, region, link}, items) {
  function highlight(active) {
    caption.textContent = active ? name + ' County' : 'Washington counties';
    for (const item of [region, link]) item.classList.toggle('highlight', active);
  }
  for (const item of items) {
    item.addEventListener('mouseenter', () => highlight(true));
    item.addEventListener('mouseleave', () => highlight(false));
    item.addEventListener('focus', () => highlight(true));
    item.addEventListener('blur', () => highlight(false));
  }
}

// City landmarks orient visitors without crowding the small coastal counties.
for (const [name, x, y, left] of [
  ['Bellingham', 232, 44], ['Seattle', 247, 211], ['Olympia', 190, 300, true],
  ['Vancouver', 213, 503], ['Yakima', 430, 360], ['Wenatchee', 449, 239],
  ['Spokane', 738, 207, true], ['Pasco', 570, 406],
]) {
  // Text can extend into a neighboring county. Give the entire label its own link.
  const county = counties.find(c => c.places.some(([, place]) => place === name));
  const marker = county.region.cloneNode(false);
  marker.setAttribute('aria-label', name + ', ' + county.name + ' County');
  marker.innerHTML = `<g aria-hidden="true"><circle cx="${x}" cy="${y}" r="5"/>
    <text x="${x + (left ? -12 : 12)}" y="${y + 6}" text-anchor="${left ? 'end' : 'start'}">${name}</text></g>`;
  svg.append(marker);
  wireHighlight(county, [marker]);
}

const search = countySearch(nav, {
  labelText: 'Find your home county',
  placeholder: 'County, city or ZIP code',
  lookup,
});
nav.before(layout);
layout.append(nav);
if (!location.hash && document.activeElement === document.body) search.focus({preventScroll: true});
