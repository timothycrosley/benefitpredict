// Local-only directory. Nothing typed in the search box is sent to a provider.
const $ = (id) => document.getElementById(id);
let localPlans = [],
  pick,
  id,
  data,
  doctors,
  limit = 15,
  selected,
  version = 0,
  results = [];
const groups = new Map();
function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
async function read(path) {
  const r = await fetch('./places/' + path + '.json');
  if (!r.ok) throw new Error('Unavailable');
  return r.json();
}
export function clear() {
  id = data = doctors = selected = null;
  $('kind').disabled = $('find').disabled = true;
  limit = 15;
  groups.clear();
  version++;
  $('find').value = '';
  $('kind').selectedIndex = 0;
  $('sites').replaceChildren();
  $('countyMap').replaceChildren();
  $('placesStatus').textContent = '';
  $('moreSites').hidden = $('geo').hidden = $('specialtyField').hidden = true;
}
export async function start(county, plans, choose) {
  localPlans = plans;
  pick = choose;
  if (id === county) return update();
  clear();
  id = county;
  $('kind').disabled = $('find').disabled = false;
  await update();
}
function draw(sites) {
  const svg = $('countyMap');
  svg.replaceChildren();
  const markers = new Map();
  for (const site of sites) {
    const xy = site[7] || data.points[site[4]];
    if (!xy) continue;
    const key = xy.join(',');
    if (!markers.has(key)) markers.set(key, { xy, sites: [] });
    markers.get(key).sites.push(site);
  }
  const border = data.border || [];
  const points = [...border.flat(), ...[...markers.values()].map((m) => m.xy)];
  $('geo').hidden = !markers.size;
  if (!markers.size) return;
  const lat = points.map((p) => p[0]),
    lon = points.map((p) => p[1]);
  const north = Math.max(...lat),
    south = Math.min(...lat);
  const west = Math.min(...lon),
    east = Math.max(...lon);
  const cos = Math.cos(((north + south) * Math.PI) / 360);
  const scale = Math.min(590 / Math.max(0.01, (east - west) * cos), 290 / Math.max(0.01, north - south));
  const position = ([y, x]) => [
    320 + (x - (east + west) / 2) * scale * cos,
    167 - (y - (north + south) / 2) * scale,
  ];
  function shape(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    svg.append(el);
    return el;
  }
  for (const ring of border) shape('path', { d: 'M' + ring.map(position).join('L') + 'Z' });
  for (const [key, m] of [...markers].sort((a, b) => b[1].sites.length - a[1].sites.length)) {
    const [cx, cy] = position(m.xy);
    const dot = shape('circle', {
      cx,
      cy,
      r: Math.min(14, 5 + Math.sqrt(m.sites.length)),
      class: key === selected ? 'picked' : '',
    });
    const title = shape('title', {});
    title.textContent = m.sites[0][3] + ' · ' + m.sites[0][4] + ' · ' + m.sites.length + ' listings';
    dot.append(title);
    dot.onclick = () => {
      selected = key;
      update();
    };
  }
}
function list() {
  const fragment = document.createDocumentFragment();
  for (const [type, name, address, city, z, phone, extra, point, provider] of results.slice(0, limit)) {
    const row = document.createElement('article');
    row.append(
      node('strong', name),
      node('div', [type, Number.isInteger(extra) ? '' : extra].filter(Boolean).join(' · ')),
      node('div', [address, city, z].filter(Boolean).join(', ')),
    );
    if (phone && phone.replace(/\D/g, '').length === 10) {
      const link = node('a', phone);
      link.href = 'tel:+1' + phone.replace(/\D/g, '');
      row.append(link);
    }
    if (type === 'Pharmacy' || provider) {
      const ids = provider ? doctors.matches?.[provider.group] || [] : data.matches[extra] || [];
      const matching = localPlans.filter(({ plan }) => ids.includes(plan.directoryId || plan.id));
      if (matching.length) {
        const button = node(
          'button',
          'See ' + matching.length + ' plans listing this ' + (provider ? 'clinician' : 'pharmacy'),
        );
        button.className = 'secondary';
        button.onclick = () =>
          pick(
            name + ' · ' + (address || city),
            matching.map((row) => row.plan.id),
          );
        row.append(document.createElement('br'), button);
      } else row.append(node('p', 'Plan participation unverified', 'hint'));
    }
    fragment.append(row);
  }
  $('sites').replaceChildren(fragment);
  $('moreSites').hidden = results.length <= limit;
  $('placesStatus').textContent = results.length
    ? results.length.toLocaleString() + ' matching listings'
    : 'No listings found. Check the insurer’s directory for other options.';
}
async function update() {
  const current = ++version;
  limit = 15;
  const kind = $('kind').value,
    clinician = kind === 'Clinician';
  const q = $('find').value.trim().toUpperCase();
  $('searchLabel').textContent = clinician ? 'Last name or last name, first name' : 'Name, city or ZIP';
  $('geo').hidden = $('moreSites').hidden = true;
  $('specialtyField').hidden = !clinician;
  $('sites').replaceChildren();
  $('placesStatus').textContent = 'Loading local listings…';
  try {
    if (clinician) {
      if (!doctors) {
        const info = await read(id + '/index');
        if (current !== version) return;
        // Request the same files for this county, independent of the name typed.
        const all = await Promise.all(info.groups.map((g) => read(id + '/' + g)));
        if (current !== version) return;
        info.groups.forEach((key, i) => groups.set(key, all[i]));
        doctors = info;
        $('specialty').replaceChildren(
          new Option('All specialties', ''),
          ...[...doctors.specialties].sort().map((s) => new Option(s, s)),
        );
      }
      const [surname, first = ''] = q.split(',').map((s) => s.trim());
      const large = !doctors.groups.includes('all');
      if (large && !surname && doctors.count) {
        $('placesStatus').textContent =
          'Enter the first letter of a last name to search ' + doctors.count.toLocaleString() + ' listings.';
        return;
      }
      const key = large ? (/^[A-Z]/.test(surname) ? surname[0] : 'other') : 'all';
      const specialty = $('specialty').value;
      results = (groups.get(key) || [])
        .filter(
          ([l, f, s]) =>
            l.startsWith(surname) &&
            f.startsWith(first) &&
            (!specialty || specialty === doctors.specialties[s]),
        )
        .map(([l, f, s, i, group]) => [
          doctors.specialties[s],
          f + ' ' + l,
          ...doctors.places[i].slice(0, 3),
          doctors.places[i][3] || '',
          '',
          null,
          { group },
        ]);
    } else {
      if (!data) {
        const local = await read(id);
        if (current !== version) return;
        data = local;
      }
      const matches = data.sites.filter(
        (s) =>
          (kind === 'All facilities' || s[0] === kind) && s.slice(1, 5).join(' ').toUpperCase().includes(q),
      );
      draw(matches);
      results = matches.filter((s) => !selected || (s[7] || data.points[s[4]])?.join(',') === selected);
    }
    $('allSites').hidden = !selected;
    list();
  } catch {
    if (current === version)
      $('placesStatus').textContent =
        'Could not load these listings. Try again or use the official directory.';
  }
}
$('moreSites').onclick = () => {
  limit += 25;
  list();
};
$('allSites').onclick = () => {
  selected = null;
  update();
};
$('kind').onchange = () => {
  selected = null;
  $('find').value = '';
  update();
};
$('find').oninput = () => {
  selected = null;
  update();
};
$('specialty').onchange = update;
