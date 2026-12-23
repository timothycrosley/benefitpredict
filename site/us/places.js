import { staticData } from './static-data.mjs?v=723789dc03';
import { pharmacyLink } from './pharmacy-finders.mjs';
import { distanceFilter, distanceLabel } from './distance.mjs?v=ecc22de711';
import { drawCounty } from './county-map.mjs?v=1a56bec1d3';
// Local-only directory. Nothing typed in the search box is sent to a provider.
import groupCounties from './places/groups.mjs';
import facilityCounties from './places/facilities.mjs';
let selectedNetworkAvailable = false;
const networkGap =
  'Network data not available for this state with the selected plan or search. Participation is unknown.';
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
let distance, distances, unverifiedPharmacies;
const levels = new WeakMap();
function indexLevels(source) {
  for (const [group, mask, indices] of source.pharmacyLevels || []) {
    const ids = source.matches[group];
    if (ids?.length !== mask.length) continue;
    const map = new Map(ids.map((pid, i) => [pid, mask[i]]));
    for (const index of indices) {
      const row = source.sites[index];
      if (row?.[0] === 'Pharmacy' && row[6] === group) levels.set(row, map);
    }
  }
  return source;
}
function matchedPlans(site, plans) {
  const tiers = levels.get(site);
  return new Map(plans.map((plan) => [plan.id, tiers?.get(planKey(plan))]));
}
function showLevels(row, site, matching) {
  const map = levels.get(site);
  if (!map) return;
  const selectedPlan = $('directoryPlan').value;
  const specific = $('kind').value === 'Pharmacy' && selectedPlan && selectedPlan !== 'any';
  const choices = specific ? matching.filter(({ plan }) => planKey(plan) === selectedPlan) : matching;
  for (const [code, title] of [
    ['p', 'Preferred'],
    ['n', 'Non-preferred'],
    ['?', 'Conflicting tier listings'],
  ]) {
    const count = choices.filter(({ plan }) => map.get(planKey(plan)) === code).length;
    if (!count) continue;
    const label = specific ? title : title + ' on ' + count + (count === 1 ? ' plan' : ' plans');
    row.append(node('div', label));
  }
}
let pendingSites, pendingDoctors;
const directories = new Map();
const unmapped = new WeakSet();
function cachedDirectory(name) {
  const county = id;
  if (!directories.has(name))
    directories.set(
      name,
      read(county + '/' + name)
        .then((directory) => {
          for (const i of directory.unmapped || []) unmapped.add(directory.sites[i]);
          return directory;
        })
        .catch((err) => {
          if (id === county) directories.delete(name);
          throw err;
        }),
    );
  return directories.get(name);
}
function listingLabel(type, name, address, city, z, facility) {
  return [facility ? type : '', name, address, city, z].filter(Boolean).join(' · ');
}
const planKey = (p) => p.directoryId || p.id;
function cachedSites() {
  const county = id;
  return (pendingSites ??= read(county)
    .then(indexLevels)
    .catch((err) => {
      if (id === county) pendingSites = null;
      throw err;
    }));
}
async function readDoctors(county) {
  const info = await read(county + '/index');
  // Fetch exactly the same county files for every search. No search input or
  // surname initial is sent to the server.
  const groups = await Promise.all(info.groups.map((g) => read(county + '/' + g)));
  info.rows = groups.flat();
  info.locations = info.places.map(([practice, city, zip, , street]) =>
    [practice, street, city, zip].join(' ').toUpperCase(),
  );
  info.markers = info.places.map(([, city, zip]) => ({ city, zip, key: info.points?.[zip]?.join(',') }));
  return info;
}
function cachedDoctors() {
  const county = id;
  return (pendingDoctors ??= readDoctors(county).catch((err) => {
    if (id === county) pendingDoctors = null;
    throw err;
  }));
}
function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
async function read(path) {
  const r = await staticData('places/' + path + '.json');
  if (!r.ok) throw new Error('Unavailable');
  return r.json();
}
export function clear() {
  id = data = doctors = selected = null;
  $('preferredOnly').checked = false;
  $('pharmacyLevelField').hidden = true;
  $('directoryDistance').replaceChildren();
  distance = distances = null;
  $('kind').disabled = $('find').disabled = true;
  limit = 15;
  pendingDoctors = pendingSites = null;
  directories.clear();
  $('groupOption').hidden = true;
  $('facilityField').hidden = $('facilityOption').hidden = true;
  $('facilityType').replaceChildren();
  results = [];
  $('directoryPlan').replaceChildren();
  $('networkField').hidden = $('directoryNote').hidden = true;
  version++;
  $('find').value = '';
  $('kind').selectedIndex = 0;
  $('remoteOnly').checked = false;
  $('remoteField').hidden = true;
  $('sites').replaceChildren();
  $('countyMap').replaceChildren();
  $('placesStatus').textContent = '';
  $('moreSites').hidden = $('geo').hidden = $('specialtyField').hidden = true;
}
export async function start(county, plans, choose, preset, search) {
  localPlans = plans;
  pick = choose;
  if (id !== county || search) {
    clear();
    id = county;
    distance = distanceFilter($('directoryDistance'), county, 'directory', () => {
      if (id !== county) return;
      selected = null;
      update();
    });
    $('groupOption').hidden = !groupCounties.has(county);
    $('facilityOption').hidden = !facilityCounties.has(county);
  }
  const filter = $('directoryPlan');
  const previous = preset ? planKey(preset) : filter.value;
  if (preset) {
    selected = null;
    $('kind').value = 'Clinician';
    $('find').value = '';
    $('specialty').value = '';
    $('remoteOnly').checked = false;
  }
  const options = localPlans.map(({ plan }) => new Option(plan.issuer + ' · ' + plan.name, planKey(plan)));
  options.sort((a, b) => a.text.localeCompare(b.text));
  filter.replaceChildren(
    new Option('All listings', ''),
    new Option('Listed by any local plan', 'any'),
    ...options,
  );
  if (previous && [...filter.options].some((o) => o.value === previous)) filter.value = previous;
  if (filter.value !== previous) selected = null;
  $('kind').disabled = $('find').disabled = false;
  if (search) {
    $('kind').value = search.kind;
    $('find').value = search.query;
    $('find').focus({ preventScroll: true });
  }
  if (preset) $('kind').focus({ preventScroll: true });
  await update();
}
function marker(site) {
  if (unmapped.has(site)) return {};
  // Clinician rows carry a practice index. Keep the compact rows until the
  // listing is visible, especially for large urban counties.
  if (typeof site[2] === 'number') return doctors.markers[site[3]];
  return { key: (site[7] || data.points[site[4]])?.join(','), city: site[3], zip: site[4] };
}
function listing(row, source = doctors) {
  if (typeof row[2] !== 'number') return row;
  const [l, f, s, i, group] = row;
  const [practice, city, zip, phone, street] = source.places[i];
  const address = [practice, street].filter(Boolean).join(' · ');
  return [
    source.specialties[s],
    f + ' ' + l,
    address,
    city,
    zip,
    phone,
    '',
    null,
    { group, remote: row[5] === 1 },
  ];
}
function draw(sites) {
  const svg = $('countyMap');
  svg.replaceChildren();
  const markers = new Map();
  for (const site of sites) {
    const { key, city, zip } = marker(site);
    if (!key) continue;
    if (!markers.has(key))
      markers.set(key, {
        xy: key.split(',').map(Number),
        count: 0,
        label: [city, zip].filter(Boolean).join(' · '),
      });
    markers.get(key).count++;
  }
  const border = data.border || [];
  const points = [...markers.values()].map((m) => m.xy);
  if (!markers.has(selected)) selected = null;
  const areas = [...markers].map(([key, m]) => new Option(m.label + ' (' + m.count + ')', key));
  areas.sort((a, b) => a.text.localeCompare(b.text));
  $('mapArea').replaceChildren(new Option('All locations', ''), ...areas);
  $('mapArea').value = selected || '';
  $('geo').hidden = !markers.size;
  if (!markers.size) return;
  const { shape, marker: addDot } = drawCounty(svg, border, points, id);
  for (const [key, m] of [...markers].sort((a, b) => b[1].count - a[1].count)) {
    const dot = addDot(m.xy, {
      r: Math.min(14, 5 + Math.sqrt(m.count)),
      class: key === selected ? 'picked' : '',
    });
    const title = shape('title', {});
    title.textContent = m.label + ' · ' + m.count + ' listings';
    dot.append(title);
    dot.onclick = () => {
      selected = selected === key ? null : key;
      update();
    };
  }
}
function list() {
  const fragment = document.createDocumentFragment();
  for (const result of results.slice(0, limit)) {
    const [type, name, address, city, z, phone, extra, , provider] = listing(result);
    const row = document.createElement('article');
    row.append(
      node('strong', name),
      node('div', [type, Number.isInteger(extra) ? '' : extra].filter(Boolean).join(' · ')),
      node('div', [address, city, z].filter(Boolean).join(', ')),
    );
    if (unmapped.has(result)) row.append(node('div', 'No confirmed street location · call for details'));
    else if (distances) row.append(node('div', distanceLabel(distances.get(result))));
    if (provider?.remote) row.append(node('div', 'Telehealth history · Medicare claims'));
    if (phone && phone.replace(/\D/g, '').length === 10) {
      const link = node('a', phone);
      link.href = 'tel:+1' + phone.replace(/\D/g, '');
      row.append(link);
    }
    const group = $('kind').value === 'Group';
    const facility = group || $('kind').value === 'Facility';
    if (type === 'Pharmacy' && unverifiedPharmacies) {
      row.append(node('p', 'Unverified for this plan · call before filling'));
    } else if (
      (provider || facility) &&
      $('directoryPlan').value &&
      !$('networkField').hidden &&
      !selectedNetworkAvailable
    ) {
      row.append(node('p', 'Participation unknown for this plan'));
    } else if (type === 'Pharmacy' || provider || facility) {
      const ids = provider ? doctors.matches?.[provider.group] || [] : data.matches[extra] || [];
      const preferred = type === 'Pharmacy' && $('kind').value === 'Pharmacy' && $('preferredOnly').checked;
      const matching = localPlans.filter(
        ({ plan }) =>
          ids.includes(planKey(plan)) && (!preferred || levels.get(result)?.get(planKey(plan)) === 'p'),
      );
      if (type === 'Pharmacy') showLevels(row, result, matching);
      if (matching.length) {
        const button = node(
          'button',
          'See ' +
            matching.length +
            (matching.length === 1 ? ' plan' : ' plans') +
            ' listing this ' +
            (provider
              ? 'clinician'
              : group
                ? 'practice group'
                : facility
                  ? 'facility'
                  : preferred
                    ? 'pharmacy as preferred'
                    : 'pharmacy'),
        );
        button.className = 'secondary';
        button.onclick = () =>
          pick(
            listingLabel(type, name, address, city, z, facility),
            matchedPlans(
              result,
              matching.map(({ plan }) => plan),
            ),
            group ? 'group' : facility ? 'facility' : preferred ? 'preferred' : !!provider,
          );
        row.append(document.createElement('br'), button);
      } else row.append(node('p', networkGap));
    }
    fragment.append(row);
  }
  $('sites').replaceChildren(fragment);
  $('moreSites').hidden = results.length <= limit;
  $('placesStatus').textContent = results.length
    ? results.length.toLocaleString() +
      (unverifiedPharmacies ? ' local pharmacies · network unverified' : ' matching listings') +
      (distances ? ' · nearest first' : '')
    : ['Clinician', 'Pharmacy', 'Facility', 'Group'].includes($('kind').value)
      ? networkGap + (distance?.limited ? ' No listings within that distance.' : '')
      : distance?.limited
        ? 'No listings within that distance. Try a wider radius.'
        : 'No listings found. Check the insurer’s directory for other options.';
}
async function update() {
  const current = ++version;
  limit = 15;
  const kind = $('kind').value,
    clinician = kind === 'Clinician',
    group = kind === 'Group',
    facility = kind === 'Facility';
  $('facilityField').hidden = !facility;
  const q = $('find').value.trim().toUpperCase();
  $('searchLabel').textContent = clinician
    ? 'Name, practice, street, city or ZIP'
    : facility
      ? 'Name, facility type, street, city or ZIP'
      : 'Name, street, city or ZIP';
  $('geo').hidden = $('moreSites').hidden = true;
  $('remoteField').hidden = $('specialtyField').hidden = !clinician;
  $('sites').replaceChildren();
  $('placesStatus').textContent = 'Loading local listings…';
  try {
    const [sites, info, facilities] = await Promise.all([
      cachedSites(),
      clinician ? cachedDoctors() : null,
      group ? cachedDirectory('groups') : facility ? cachedDirectory('facilities') : null,
    ]);
    if (current !== version) return;
    data = facilities ? { ...facilities, border: sites.border } : sites;
    if (facility && !$('facilityType').options.length) {
      $('facilityType').replaceChildren(
        new Option('All types', ''),
        ...[...new Set(data.sites.map((row) => row[0]))].sort().map((type) => new Option(type, type)),
      );
    }
    if (info && !doctors) {
      doctors = info;
      $('specialty').replaceChildren(
        new Option('All specialties', ''),
        ...[...doctors.specialties].sort().map((s) => new Option(s, s)),
      );
    }
    const network = clinician || facility || group || kind === 'Pharmacy';
    $('networkField').hidden = !network;
    const filter = network ? $('directoryPlan').value : '';
    const plan = localPlans.find(({ plan }) => planKey(plan) === filter)?.plan;
    const localIds = new Set(localPlans.map(({ plan }) => planKey(plan)));
    const isPreferred = (site) => {
      const map = levels.get(site);
      if (!map) return false;
      if (plan) return map.get(filter) === 'p';
      for (const [pid, level] of map) if (level === 'p' && localIds.has(pid)) return true;
      return false;
    };
    const hasPreferred = kind === 'Pharmacy' && sites.sites.some(isPreferred);
    // Keep an active filter visible if the next plan has no preferred matches.
    if (kind !== 'Pharmacy') $('preferredOnly').checked = false;
    $('pharmacyLevelField').hidden = !hasPreferred && !$('preferredOnly').checked;
    $('pharmacyLevelHint').textContent = !hasPreferred
      ? networkGap + ' No preferred listings found for this plan. Clear the filter to see other matches.'
      : (plan
          ? 'Uses the selected plan’s pharmacy tier.'
          : 'Includes pharmacies preferred by at least one local plan. Choose a plan to check its tier.') +
        ((plan ? plan.blueRetail : localPlans.some((row) => row.plan.blueRetail))
          ? ' Add a pharmacy to use its tier in eligible Blue Cross prescription estimates.'
          : ' Preferred pharmacies may cost less. The directory filter does not change drug prices.');
    const groups = (clinician ? doctors.matches : data.matches) || [];
    const listed = new Set();
    if (network)
      groups.forEach((ids, i) => {
        if (plan ? ids.includes(filter) : ids.some((id) => localIds.has(id))) listed.add(i);
      });
    selectedNetworkAvailable = listed.size > 0;
    unverifiedPharmacies = kind === 'Pharmacy' && !!plan && !listed.size;
    if (unverifiedPharmacies) {
      $('preferredOnly').checked = false;
      $('pharmacyLevelField').hidden = true;
    }
    const note = $('directoryNote');
    note.hidden = !network;
    if (network) {
      note.textContent = listed.size
        ? filter
          ? 'Showing directory matches only. Other locations may participate.'
          : 'Choose a plan or select a listing to compare plans that include it.'
        : networkGap + ' No local directory matches for ' + (plan ? plan.name : 'these plans') + '.';
      if (unverifiedPharmacies) {
        note.textContent =
          networkGap + ' These local registrations have no verified match for ' + plan.name + '.';
      } else if (filter && !listed.size) {
        const reset = node('button', 'Show all listings');
        reset.className = 'secondary';
        reset.onclick = () => {
          $('directoryPlan').value = '';
          selected = null;
          update();
        };
        note.append(' ', reset);
      }
      if (group || facility) {
        const keys = new Set(groups.flat());
        const sources = new Set(
          localPlans.filter(({ plan }) => keys.has(planKey(plan))).map(({ plan }) => plan.issuer),
        );
        if (sources.size) {
          note.append(
            ' ' +
              data.year +
              (group ? ' practice group matches for ' : ' facility matches for ') +
              new Intl.ListFormat('en').format([...sources].sort()) +
              '. Confirm the exact address, service and individual clinician before booking.',
          );
        } else {
          note.append(' This directory covers select ' + data.year + ' plans only.');
        }
      }
      if (group)
        note.append(' A group listing does not confirm that every doctor in the practice participates.');
      const [label, url] =
        clinician || group || facility
          ? ['Check the insurer’s directory ↗', plan?.links?.['Find providers']]
          : pharmacyLink(plan) || [];
      if (url) {
        const link = node('a', label);
        link.href = url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        note.append(' ', link);
      }
    }
    let matches;
    if (clinician) {
      const specialty = $('specialty').value;
      const remoteOnly = $('remoteOnly').checked;
      const [surname, first = ''] = q.split(',').map((s) => s.trim());
      const includeOffice = q.length >= 2;
      matches = [];
      for (const row of doctors.rows) {
        const [l, f, s, i, group] = row;
        if (remoteOnly && row[5] !== 1) continue;
        if (filter && listed.size && !listed.has(group)) continue;
        if (specialty && specialty !== doctors.specialties[s]) continue;
        if (
          q &&
          !(l.startsWith(surname) && f.startsWith(first)) &&
          !(
            includeOffice &&
            (doctors.locations[i].includes(q) || (f + ' ' + l).startsWith(q) || (l + ' ' + f).startsWith(q))
          )
        )
          continue;
        matches.push(row);
      }
    } else {
      matches = data.sites.filter(
        (s) =>
          (group ||
            (facility
              ? !$('facilityType').value || s[0] === $('facilityType').value
              : kind === 'All facilities' || s[0] === kind)) &&
          (!filter || (!listed.size && kind === 'Pharmacy') || listed.has(s[6])) &&
          (!$('preferredOnly').checked || isPreferred(s)) &&
          s
            .slice(facility ? 0 : 1, 5)
            .join(' ')
            .toUpperCase()
            .includes(q),
      );
    }
    const nearby = distance.apply(
      matches,
      (row) => {
        if (clinician) {
          const zip = doctors.markers[row[3]].zip;
          return doctors.points?.[zip] || zip;
        }
        if (unmapped.has(row)) return null;
        return row[7] || data.points?.[row[4]] || row[4];
      },
      true,
    );
    distances = nearby.distances;
    matches = nearby.rows;
    draw(matches);
    results = selected ? matches.filter((s) => marker(s).key === selected) : matches;
    $('allSites').hidden = !selected;
    list();
  } catch {
    if (current === version)
      $('placesStatus').textContent =
        (clinician || group || facility || kind === 'Pharmacy' ? networkGap + ' ' : '') +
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
$('preferredOnly').onchange =
  $('remoteOnly').onchange =
  $('facilityType').onchange =
  $('directoryPlan').onchange =
  $('specialty').onchange =
    () => {
      selected = null;
      update();
    };
$('mapArea').onchange = () => {
  selected = $('mapArea').value || null;
  update();
};

// Revalidate a saved listing against the latest county files. Group offsets
// and matching plan IDs can change with each directory refresh.
export async function restoreListings(county, plans, choices) {
  const matches = new Map();
  let pharmacies;
  for (const category of [false, 'preferred', true, 'facility', 'group']) {
    const group = category === 'group';
    const facility = group || category === 'facility';
    const clinician = category === true;
    if (facility && !(group ? groupCounties : facilityCounties).has(county)) continue;
    const wanted = new Set(choices.filter(([, value]) => value === category).map(([label]) => label));
    if (!wanted.size) continue;
    const source = clinician
      ? await readDoctors(county)
      : facility
        ? await read(county + (group ? '/groups' : '/facilities'))
        : (pharmacies ??= indexLevels(await read(county)));
    for (const row of clinician ? source.rows : source.sites) {
      const [type, name, address, city, z] = listing(row, source);
      if (!clinician && !facility && type !== 'Pharmacy') continue;
      const label = listingLabel(type, name, address, city, z, facility);
      if (!wanted.has(label)) continue;
      const ids = source.matches?.[row[clinician ? 4 : 6]] || [];
      const found = plans.filter(
        (plan) =>
          ids.includes(planKey(plan)) &&
          (category !== 'preferred' || levels.get(row)?.get(planKey(plan)) === 'p'),
      );
      // An ambiguous label cannot establish which listing was selected.
      matches.set(label, matches.has(label) ? new Map() : matchedPlans(row, found));
    }
  }
  return matches;
}
