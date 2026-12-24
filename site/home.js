// Keep previously shared King County estimates local to the browser.
if (/^#(?:%7b|about-h$|quality$|contribute$)/i.test(location.hash)) {
  location.replace('./wa/king/' + location.hash);
}
// National reminder only. Individual state deadlines may be earlier.
// https://content.govdelivery.com/accounts/USCMSHIM/bulletins/4367295
const enrollmentStart = Date.parse('2026-11-01T00:00:00-04:00');
const enrollmentEnd = Date.parse('2027-02-01T05:00:00-05:00');
let enrollmentTimer;
function updateEnrollmentNotice() {
  clearTimeout(enrollmentTimer);
  const now = Date.now();
  document.getElementById('enrollment-notice').hidden = now < enrollmentStart || now >= enrollmentEnd;
  if (now < enrollmentEnd) {
    const next = now < enrollmentStart ? enrollmentStart : enrollmentEnd;
    enrollmentTimer = setTimeout(updateEnrollmentNotice, Math.min(next - now, 86400000));
  }
}
updateEnrollmentNotice();
window.addEventListener('pageshow', updateEnrollmentNotice);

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
// Fetch the same static index for every ZIP. Never send the input to a lookup service.
let zipIndex;
function loadAreas() {
  if (!zipIndex) {
    zipIndex = fetch('./zip-areas.txt').then(async response => {
      if (!response.ok) throw new Error('ZIP index unavailable');
      return (await response.text()).trim().split('\n').map(line => line.split('|'));
    });
  }
  return zipIndex;
}
async function findZip(code) {
  const rows = await loadAreas();
  return rows.filter(([, , codes]) => codes.includes(code));
}

async function filterStates() {
  const query = search.value.trim().toLowerCase().replaceAll('.', '');
  const numeric = /^\d/.test(query);
  const abbreviation = states.some((row) => row.dataset.code.toLowerCase() === query);
  const matches = new Map();
  for (const row of states) {
    const name = row.querySelector('strong').textContent.toLowerCase();
    row.hidden = numeric ? false : abbreviation ? row.dataset.code.toLowerCase() !== query : !name.includes(query);
    if (!row.hidden) matches.set(row.dataset.code, row);
  }
  const count = matches.size;
  for (const tile of tiles) {
    tile.classList.toggle('found', !numeric && Boolean(query) && matches.has(tile.textContent));
  }
  document.getElementById('count').textContent = !query || numeric
    ? '50 states and the District of Columbia'
    : count
      ? count + (count === 1 ? ' result' : ' results')
      : 'No matching state. Try a two-letter abbreviation.';
  jump.replaceChildren();
  if (numeric) {
    const code = search.value.trim();
    if (!/^\d{5}$/.test(code)) {
      jump.textContent = 'Enter a 5-digit ZIP code.';
      return;
    }
    jump.textContent = 'Finding your county…';
    let results;
    try {
      results = await findZip(code);
    } catch {
      zipIndex = null;
      if (search.value.trim() === code) jump.textContent = 'ZIP search unavailable. Choose your state below.';
      return;
    }
    if (search.value.trim() !== code) return;
    jump.textContent = !results.length ? 'ZIP code not found. Try your state name.'
      : results.length > 1 ? 'This ZIP area spans counties. Choose your home county.'
      : 'Approximate ZIP match. Confirm your home county.';
    for (const [path, name] of results) {
      const link = document.createElement('a');
      link.href = './' + path + '/';
      link.textContent = name + ', ' + path.slice(0, 2).toUpperCase() + ' →';
      jump.append(link);
    }
  } else if (count === 1) {
    const row = matches.values().next().value;
    const link = document.createElement('a');
    link.href = row.querySelector('a').href;
    link.textContent = 'Explore ' + row.querySelector('strong').textContent + ' →';
    jump.append(link);
  } else if (query) {
    jump.textContent = document.getElementById('count').textContent;
  }
}
let pending;
function update() { pending = filterStates(); }
search.addEventListener('keydown', async event => {
  if (event.key !== 'Enter' || event.isComposing) return;
  event.preventDefault();
  const current = pending;
  await current;
  if (current === pending) jump.querySelector('a:only-child')?.click();
});
document.getElementById('filter').hidden = false;
search.addEventListener('input', update);
update();
document.getElementById('care').hidden = false;
import('./care-home.js?v=d925fa550e').then(({ start }) => start({ loadAreas, customized })).catch(() => {
  document.getElementById('care').hidden = true;
});

// Washington auto-saves even an untouched starter household. Only offer to
// resume if the household, coverage, expected care or estimate was customized.
function customized(saved, starter) {
  if (!saved || saved.demo || saved.remember === false) return false;
  const people = Array.isArray(saved.people) ? saved.people : [];
  const person = people[0];
  const care = person?.care || saved.care;
  const changedCare = care && (Object.keys(care).length !== Object.keys(starter).length ||
    Object.entries(starter).some(([id, count]) => care[id] !== count));
  return changedCare || people.length > 1 || person?.name || (person?.age != null && person.age !== 40) ||
    (person?.coverage && person.coverage !== 'market') || person?.selectedPlan || person?.keep?.length ||
    person?.progress?.paid || (saved.ages && saved.ages !== '40') || saved.size > 1 || saved.income ||
    saved.zip || saved.clinic || saved.keep?.length || saved.pregnancy || saved.apple ||
    (saved.item && saved.item !== 'mri_knee');
}

const resume = document.getElementById('resume');
let revision = 0;
async function showSaved() {
  const current = ++revision;
  resume.hidden = true;
  resume.replaceChildren();
  const links = [];
  function add(label, href) {
    const link = document.createElement('a');
    link.href = href;
    link.textContent = 'Continue estimating care in ' + label + ' →';
    links.push(link);
    return link;
  }
  try {
    if (localStorage.getItem('benefitpredict.no_remember') === '1') return;
    const keys = Object.keys(localStorage);
    if (keys.some(k => k.startsWith('benefitpredict.wa.') || k === 'benefitpredict.v2')) {
      const [{default: areas}, {quick}] = await Promise.all([
        import('./wa/geography.js'), import('./wa/king/examples.js?v=8831ecc9ed'),
      ]);
      for (const slug of Object.keys(areas)) {
        const raw = localStorage.getItem('benefitpredict.wa.' + slug + '.v2') ??
          (slug === 'king' && localStorage.getItem('benefitpredict.v2'));
        if (!raw) continue;
        let saved;
        try { saved = JSON.parse(raw); } catch { continue; }
        if (!customized(saved, quick['Mostly healthy'])) continue;
        const county = slug.split('-').map(word => word[0].toUpperCase() + word.slice(1)).join(' ');
        add(county + ' County, WA', './wa/' + slug + '/');
      }
    }
    if (keys.includes('benefitpredict.us.comparison.v1')) {
      const {storageKey, decode} = await import('./us/saved.mjs?v=e3cd7163a0');
      const saved = decode(localStorage.getItem(storageKey));
      const area = (await loadAreas()).find(([path,,, id]) =>
        id === saved.county && path.startsWith(saved.state.toLowerCase() + '/'));
      if (area) {
        const link = add(area[1] + ', ' + saved.state, './' + area[0] + '/');
        link.addEventListener('click', event => {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          // One-use request for the existing Reopen action. No personal inputs in the URL.
          try { sessionStorage.setItem('benefitpredict.reopen', link.pathname); } catch {}
        });
      }
    }
  } catch { /* Unavailable storage or an invalid comparison must not block search. */ }
  if (current !== revision || !links.length) return;
  if (links.length === 1) resume.append(links[0]);
  else {
    const more = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = 'Continue estimating care (' + links.length + ' saved locations)';
    more.append(summary, ...links);
    resume.append(more);
  }
  resume.hidden = false;
}
window.addEventListener('household-change', showSaved);
window.addEventListener('storage', showSaved);
window.addEventListener('pageshow', showSaved);

// Discover the captioned tutorials from the small WebVTT files. Leave
// media requests to the player after the visitor chooses a walkthrough.
const offlineHelp = document.querySelector('.offline');
for (const video of offlineHelp.querySelectorAll('video[data-clip]')) {
  const row = video.closest('details');
  const release = ['localhost', '127.0.0.1'].includes(location.hostname)
    ? '.' : 'https://data.benefitpredict.org/releases/care-2026.12.23.4';
  const base = release + '/tutorials/' + video.dataset.clip;
  video.crossOrigin = 'anonymous';
  const format = video.canPlayType('video/mp4; codecs="avc1.64001f"') ? 'mp4' : 'webm';
  const url = base + '.' + format;
  offlineHelp.addEventListener('toggle', async () => {
    if (!offlineHelp.open) {
      video.pause();
    } else if (row.hidden) {
      try {
        const response = await fetch(base + '.vtt');
        if (response.ok && (await response.text()).startsWith('WEBVTT')) {
          row.hidden = row.parentElement.hidden = false;
        }
      } catch { /* Written instructions work without media. */ }
    }
  });
  video.addEventListener('error', () => {
    video.hidden = true;
    const note = document.createElement('p');
    note.textContent = 'Video unavailable. Follow the written steps above.';
    row.append(note);
  }, {once:true});
  row.addEventListener('toggle', () => {
    if (!row.open || !offlineHelp.open) return video.pause();
    if (!video.src) {
      video.src = url;
      const captions = document.createElement('track');
      captions.kind = 'captions';
      captions.srclang = 'en';
      captions.label = 'English';
      captions.src = base + '.vtt';
      video.append(captions);
    }
    video.play().catch(() => {}); // Native controls remain available.
  });
}

// Keep the published totals in the HTML and animate each visible row once.
const stats = document.querySelector('.overview dl');
if (stats && 'IntersectionObserver' in window) {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const numbers = new Intl.NumberFormat('en-US');
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const item = entry.target;
      observer.unobserve(item);
      if (reduced.matches) continue;

      const value = item.querySelector('dd');
      const total = value.textContent;
      const match = total.match(/^([\d,]+(?:\.\d+)?)(.*)$/);
      if (!match) continue;
      const end = Number(match[1].replaceAll(',', ''));
      const suffix = match[2]; // Keep B+ and + DC visible throughout.
      const start = performance.now();
      value.setAttribute('aria-label', total);
      item.classList.add('entered');
      function count(now) {
        const progress = Math.max(0, (now - start) / 1400);
        if (progress >= 1 || reduced.matches) {
          value.textContent = total;
          value.removeAttribute('aria-label');
          return;
        }
        const eased = 1 - (1 - progress) ** 3;
        value.textContent = (Number.isInteger(end) ? numbers.format(Math.floor(end * eased)) : (end * eased).toFixed(2)) + suffix;
        requestAnimationFrame(count);
      }
      count(start);
    }
  });
  for (const item of stats.children) observer.observe(item);
}
