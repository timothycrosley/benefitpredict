import { placeRow } from '../app/directory.js?v=3d8dafae8a';
import { clinicCatalog } from './rates.js?v=dca2756bbe';
import { priceMap } from './price-map.js?v=55309c9652';
import { distanceFilter, distanceLabel } from './distance.mjs?v=9678f6e1e2';

const get = (id) => document.getElementById('clinic' + id);
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
let generation = 0;
export async function start({ fips, zip, plans, year, preferred, preferredCode, spending, quote, choose }) {
  const current = ++generation;
  const notice = get('Notice'),
    contents = get('Contents'),
    plan = get('Plan'),
    care = get('Care'),
    query = get('Query'),
    place = get('Location'),
    map = get('Geography'),
    list = get('List'),
    count = get('Count');
  contents.hidden = true;
  notice.textContent = 'Checking local price files…';
  get('Year').textContent = year;
  get('Estimate').onclick = () => choose(preferred);
  const catalog = await clinicCatalog(fips, zip, plans);
  if (current !== generation) return;
  const available = plans
    .filter((p) => catalog.menus.has(p.id))
    .sort((a, b) => (a.issuer + a.name).localeCompare(b.issuer + b.name));
  if (!available.length) {
    notice.textContent =
      'No provider prices matched to local plans for this area and year. Use Estimate care costs for available examples or a quote, or use the tabs above to find locations.';
    return;
  }
  plan.replaceChildren(...available.map((p) => new Option(p.issuer + ' · ' + p.name, p.id)));
  if (catalog.menus.has(preferred)) plan.value = preferred;
  notice.textContent =
    'Showing ' +
    available.length +
    ' of ' +
    plans.length +
    ' plans with local prices. Missing prices don’t establish network status.';
  contents.hidden = false;
  query.value = place.value = '';
  map.hidden = false;
  map.replaceChildren();
  get('Toggle').textContent = 'List view';
  let draw,
    version = 0,
    rows = [],
    selected,
    procedure,
    limit = 15;
  const distance = distanceFilter(get('Distance'), fips, 'clinic', reset);
  get('Estimate').onclick = () => choose(plan.value);
  get('Toggle').onclick = () => {
    map.hidden = !map.hidden;
    get('Toggle').textContent = map.hidden ? 'Map view' : 'List view';
    if (!map.hidden) render();
  };
  function reset() {
    if (get('Area')) get('Area').value = '';
    limit = 15;
    render();
  }
  get('Reset').onclick = () => {
    place.value = get('Origin').value = get('Miles').value = '';
    get('Origin').dispatchEvent(new Event('input'));
    reset();
  };
  place.oninput = reset;
  function render() {
    if (current !== generation || !procedure) return;
    const search = place.value.trim().toLowerCase();
    const filtered = rows.filter(
      (row) =>
        !search ||
        [row.name, row.street, row.city, row.postal].some((s) => s?.toLowerCase().includes(search)),
    );
    const nearby = distance.apply(filtered, (row) => row.postal);
    const cost = (amount) => quote(selected, procedure.service, amount);
    const matches = draw ? draw(nearby.rows, cost) : nearby.rows;
    count.textContent = matches.length
      ? matches.length +
        ' matching ' +
        (matches.length === 1 ? 'listing' : 'listings') +
        ' · From ' +
        money.format(matches[0].price / 100)
      : rows.length
        ? 'No matching locations. Try a wider search.'
        : 'No local listings for this procedure.';
    list.replaceChildren();
    const priced = matches.slice(0, limit);
    list.innerHTML = priced.map((row, index) => {
      const price = row.price / 100;
      const share = cost(price);
      const allowed = (procedure.file.derived ? 'Derived price ' : 'Allowed ') + money.format(price);
      const address = [row.street, row.city, row.postal,
        nearby.distances && distanceLabel(nearby.distances.get(row))].filter(Boolean).join(' · ');
      return placeRow({
        index, name: row.name, address, price: share == null ? '' : money.format(share),
        summary: allowed, interactive: share != null, estimate: share != null,
      });
    }).join('');
    list.onclick = event => {
      const estimate = event.target.closest('[data-estimate-place]');
      if (estimate) {
        const card = estimate.closest('.map-row').querySelector('[data-row]');
        choose(selected.id, procedure, priced[Number(card.dataset.row)]);
        return;
      }
      const card = event.target.closest('[data-row]');
      if (!card) return;
      const expand = card.getAttribute('aria-expanded') === 'false';
      for (const button of list.querySelectorAll('[data-row]')) {
        button.setAttribute('aria-expanded', String(button === card && expand));
        button.nextElementSibling.hidden = button !== card || !expand;
      }
    };
    if (limit < matches.length) {
      const more = document.createElement('button');
      more.className = 'link';
      more.textContent = 'Show more locations';
      more.onclick = () => {
        limit += 20;
        render();
      };
      list.append(more);
    }
  }
  function clearResults() {
    version++;
    rows = [];
    procedure = null;
    list.replaceChildren();
    list.onclick = null;
    map.replaceChildren();
    draw = null;
    get('Terms').textContent = get('Source').textContent = '';
  }
  let geography;
  async function loadRows() {
    clearResults();
    const token = version;
    const item = catalog.menus.get(plan.value)[Number(care.value)];
    count.textContent = 'Loading prices…';
    try {
      geography ??= catalog.geography().catch(() => null);
      const [data, geo] = await Promise.all([catalog.rows(item), geography]);
      if (current !== generation || token !== version) return;
      procedure = item;
      rows = data;
      const file = item.file;
      const priceOnly = !data.length || quote(selected, item.service, data[0].price / 100) == null;
      get('Terms').textContent =
        (priceOnly
          ? 'Only published prices are shown. Your share could not be calculated. '
          : spending(selected.id, item.service) + 'Select a price to adjust. ') +
        (file.inpatientVerified
          ? 'Hospital price per admission. Clinicians may bill separately. '
          : file.facilityOnly
            ? 'Facility fee only. Professional fees may be separate. '
            : 'Additional fees may apply. ') +
        'Confirm the service, location and network.';
      get('Source').textContent =
        item.source +
        ' · ' +
        file.date +
        ' · ' +
        (file.issuerNetwork ? 'Insurer and network match' : file.plans ? 'Plan ID match' : 'Product match') +
        ' · ' +
        item.code +
        ' ';
      const link = document.createElement('a');
      link.textContent = 'Rate source ↗';
      link.href = file.index || 'https://www.centene.com/price-transparency-files.html';
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      get('Source').append(link);
      if (geo)
        draw = priceMap(
          map,
          geo,
          () => {
            limit = 15;
            render();
          },
          money,
          'clinic',
          file.inpatientVerified,
          fips,
        );
      else map.textContent = 'Map unavailable. Prices are listed here.';
      list.scrollTop = 0;
      reset();
    } catch {
      if (current === generation && token === version)
        count.textContent = 'Could not load local prices. Reopen Clinic prices to retry.';
    }
  }
  function search(keepCode) {
    const words = catalog.normalize(query.value).split(' ');
    selected = available.find((p) => p.id === plan.value);
    get('Year').textContent = year + ' ' + selected.name;
    const choices = catalog.menus.get(plan.value);
    const options = [];
    for (const [index, item] of choices.entries()) {
      if (!words.every((word) => item.terms.includes(word))) continue;
      const label =
        (item.name.includes(item.code) ? item.name : item.name + ' · ' + item.code) +
        (item.file.facilityOnly ? ' · Facility' : '');
      options.push(new Option(label, index, false, item.code === keepCode));
    }
    care.replaceChildren(...options);
    care.disabled = !options.length;
    if (!options.length) {
      clearResults();
      count.textContent =
        'No local prices match that search on this plan. Try another procedure or billing code.';
      return;
    }
    loadRows();
  }
  query.oninput = () => search();
  plan.onchange = () => search(procedure?.code);
  care.onchange = loadRows;
  search(plan.value === preferred ? preferredCode : null);
}
