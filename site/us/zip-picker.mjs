import { staticData } from './static-data.mjs?v=d024747df9';
// Plan service areas can be narrower than rating areas. Census ZIP areas
// help with discovery only, and never decide whether a typed ZIP is accepted.
export function zipSuggestions(plans, area, centers = {}) {
  const listed = new Set();
  let countywide = false;
  for (const plan of plans) {
    if (!plan.zips) countywide = true;
    else for (const code of plan.zips) listed.add(code);
  }
  const ratings = typeof area === 'string' ? null : area;
  const exact = Object.keys(ratings || {}).filter((code) => code.length === 5);
  const needCenters = countywide && (!ratings || Object.keys(ratings).some((code) => code.length === 3));
  const candidates = new Set(listed);
  if (countywide) for (const code of exact) candidates.add(code);
  if (needCenters) for (const code of Object.keys(centers)) candidates.add(code);
  const codes = [...candidates]
    .filter((code) => /^\d{5}$/.test(code) && (!ratings || ratings[code] || ratings[code.slice(0, 3)]))
    .sort();
  return { codes, listed, needCenters };
}

export function zipPicker(get) {
  const input = get('zip'),
    panel = get('zipSuggestions'),
    list = get('zipList'),
    status = get('zipStatus'),
    more = get('zipMore'),
    toggle = get('zipToggle');
  let version = 0,
    data,
    pending = false,
    failed = false,
    limit = 12,
    matches = [],
    previous,
    expanded = false;
  function choose(code) {
    previous = undefined;
    input.value = code;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    toggle.focus({ preventScroll: true });
  }
  function refresh(force = false) {
    const raw = input.value.trim();
    if (!data) return;
    if (raw !== previous) {
      previous = raw;
      limit = 12;
      expanded = false;
    } else if (!force) return;
    const full = /^\d{5}$/.test(raw);
    const browse = full && expanded;
    const query = browse ? '' : raw;
    panel.hidden = full && !browse;
    toggle.hidden = !full;
    toggle.textContent = browse ? 'Close ZIP list' : 'Browse ZIPs';
    toggle.setAttribute('aria-expanded', String(!panel.hidden));
    if (panel.hidden) return;
    matches = data.codes.filter((code) => code.startsWith(query));
    status.textContent = matches.length
      ? matches.length +
        (matches.length === 1 ? ' ZIP' : ' ZIPs') +
        (query ? ' starting with ' + query : '') +
        (pending ? ' · Loading more…' : '')
      : pending
        ? 'Loading ZIP areas…'
        : 'No matching suggestions. Check the county or enter your full ZIP.';
    list.replaceChildren();
    list.scrollTop = 0;
    for (const code of matches.slice(0, limit)) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = code;
      if (code === raw) button.setAttribute('aria-current', 'true');
      if (data.needCenters && !data.listed.has(code)) {
        button.dataset.census = 'true';
        button.setAttribute('aria-label', code + ' · Census ZIP area');
      }
      button.onclick = () => choose(code);
      list.append(button);
    }
    more.hidden = matches.length <= limit;
    more.textContent = 'Show more ZIPs (' + Math.max(0, matches.length - limit) + ' left)';
    get('zipSource').textContent = failed
      ? 'County ZIP suggestions could not load completely. You can still enter your ZIP.'
      : data.needCenters
        ? '* Census ZIP areas can cross county lines. Suggestions don’t confirm eligibility.'
        : 'From local plan and rating area files. Your address determines eligibility.';
  }
  more.onclick = () => {
    const next = limit;
    limit += 36;
    refresh(true);
    list.children[next]?.focus();
  };
  toggle.onclick = () => {
    expanded = !expanded;
    limit = 12;
    refresh(true);
    if (expanded) {
      input.focus();
      input.select();
    }
  };
  input.addEventListener('keydown', (event) => {
    if (event.isComposing || panel.hidden) return;
    if (event.key === 'Enter' && matches.length === 1 && !pending) {
      event.preventDefault();
      choose(matches[0]);
    } else if (event.key === 'ArrowDown' && list.firstChild) {
      event.preventDefault();
      list.firstChild.focus();
    } else if (event.key === 'Escape' && expanded) toggle.click();
  });
  list.onkeydown = (event) => {
    if (event.key === 'Escape') {
      if (expanded) toggle.click();
      input.focus();
    }
  };
  function clear() {
    version++;
    data = previous = undefined;
    expanded = pending = failed = false;
    matches = [];
    panel.hidden = toggle.hidden = true;
    list.replaceChildren();
  }
  function start(county, plans, area) {
    clear();
    const token = version;
    data = zipSuggestions(plans, area);
    pending = data.needCenters;
    refresh();
    if (!pending) return;
    staticData('places/centers/' + county + '.json')
      .then((r) => {
        if (!r.ok) throw Error('Missing centers');
        return r.json();
      })
      .then((centers) => {
        if (token === version) data = zipSuggestions(plans, area, centers);
      })
      .catch(() => {
        if (token === version) failed = true;
      })
      .finally(() => {
        if (token !== version) return;
        pending = false;
        refresh(true);
      });
  }
  return { start, clear, refresh };
}
