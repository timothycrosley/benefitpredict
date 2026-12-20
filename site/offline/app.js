import {renderHospitalPrices} from '../us/hospital-prices.mjs';
import * as WA from '../wa/king/engine.js';
import {estimateCare, hasIntroVisits, familyThresholds} from '../us/compare.mjs';
import {prepare, savePlan} from './storage.js';

const $ = id => document.getElementById(id);
const money = new Intl.NumberFormat('en-US', {style:'currency', currency:'USD'});
const usd = n => money.format(n);
const value = id => Number($(id)?.value || 0);
const date = iso => new Date(iso).toLocaleDateString('en-US', {dateStyle:'medium'});
let data, current, cache;
function extra(id, text, max, cents = false) {
  const label = document.createElement('label');
  const input = document.createElement('input');
  label.htmlFor = input.id = id;
  label.textContent = text;
  input.type = 'number';
  input.inputMode = cents ? 'decimal' : 'numeric';
  input.min = 0;
  input.max = max;
  input.step = cents ? '.01' : '1';
  input.placeholder = '0';
  $('extra').append(label, input);
}
function displayPlan(snapshot) {
  $('extra').replaceChildren();
  current = null;
  data = snapshot;
  renderHospitalPrices($('hospitalPrices'), data?.hospitalPrices);
  $('grid').hidden = !data;
  $('remove').hidden = $('plans').disabled = !data;
  if (!data) {
    $('identity').textContent = $('counties').hidden ? 'No plan saved yet' : 'Your household downloads are ready';
    $('manage').open = $('counties').hidden;
    return;
  }
  $('identity').textContent = data.title + ' · ' + data.area + ' · ' + data.year +
    ' · Saved ' + date(data.saved) + (data.built ? ' · Data built ' + data.built : '');
  $('query').value = $('paid').value = $('met').value = '';
  $('different').open = false;
  choose(data.services[0]);
}
function search() {
  const words = $('query').value.trim().toLowerCase().split(/\s+/);
  const list = $('matches');
  list.replaceChildren();
  for (const item of data.services) {
    const terms = [item.name, item.terms, item.service].join(' ').toLowerCase();
    if (!words.every(word => terms.includes(word))) continue;
    const button = document.createElement('button');
    button.textContent = item.name + (item.priceOnly ? ' · Price only' : '') + (item.price == null ? ' · Enter a quote' : ' · ' + usd(item.price));
    button.setAttribute('aria-pressed', String(item === current));
    button.onclick = () => {
      choose(item);
      $('receipt').focus({preventScroll:true});
      $('receipt').scrollIntoView({block:'nearest'});
    };
    list.append(button);
  }
  if (!list.children.length) list.textContent = 'No match in this snapshot. Try a shorter name or code.';
}
function choose(item) {
  if (!data.design && current && current.service.endsWith(' drugs') !== item.service.endsWith(' drugs'))
    $('met').value = $('paid').value = '';
  current = item;
  $('service').textContent = item.name;
  $('qty').value = 1;
  const progress = new Map(Array.from($('extra').querySelectorAll('input'), input => [input.id, input.value]));
  $('extra').replaceChildren();
  $('paidNote').textContent = 'One person’s covered care including copays. Exclude premiums.';
  $('spendingFields').hidden = !!item.priceOnly;
  if (data.design) {
    const d = data.design;
    if (d.rx_deductible) extra('rx', 'Drug deductible met, included in spending ($)', d.rx_deductible, true);
    (d.first || []).forEach((offer,i) => {
      if (offer.rows.includes(item.used.benefit))
        extra('first'+i, 'Discounted visits used (up to ' + offer.count + ')', offer.count);
    });
    const limit = d.visits?.[item.used.benefit];
    if (limit) extra('previous', 'Visits already used this year', limit);
  } else {
    if (hasIntroVisits(data.plan, item.service)) extra('previous', 'Qualifying visits already used', 365);
    if (item.service.endsWith(' drugs') && (data.plan.max.length > 1 || data.plan.rxSublimit))
      $('paidNote').textContent = 'Covered prescription spending only. A separate overall limit may also apply.';
  }
  if (data.design) {
    for (const input of $('extra').querySelectorAll('input')) {
      if (input.id !== 'previous' && progress.has(input.id)) input.value = progress.get(input.id);
    }
  }
  $('groupSearch').value = '';
  $('groupLabel').textContent = item.sites?.some(row => data.contacts?.[row[0]])
    ? 'Filter by name, address, city or ZIP' : 'Filter by name, city or ZIP';
  siteLimit = 150;
  $('site').value = '';
  filterSites();
  $('siteField').hidden = !item.sites?.length;
  $('note').textContent = [item.note, data.note].filter(Boolean).join(' ');
  selectSite();
  search();
}
function siteName(row) {
  return data.groups?.[row[0]] ?? row[0];
}
let siteLimit = 150;
function filterSites() {
  const query = $('groupSearch').value.trim().toLowerCase().split(/\s+/);
  const options = [new Option('Typical price', '')];
  const previous = $('site').value;
  let matches = 0;
  for (const [i, row] of (current.sites || []).entries()) {
    const name = siteName(row);
    const street = data.contacts?.[row[0]]?.[0] || '';
    const searchable = (name + ' ' + street).toLowerCase();
    if (!query.every(word => searchable.includes(word))) continue;
    matches++;
    if (matches <= siteLimit || previous === String(i))
      options.push(new Option(usd(row[1]) + ' · ' + name, i));
  }
  $('moreSites').hidden = matches <= options.length - 1;
  $('site').replaceChildren(...options);
  $('siteCount').textContent = (current.individualNpi ? 'Provider prices' : data.groups ? 'Billing group prices' : 'Clinic prices') + ' (' + (options.length - 1) + ' of ' + matches + ')';
  if (options.some(option => option.value === previous)) $('site').value = previous;
}
$('moreSites').onclick = () => { siteLimit += 150; filterSites(); };
$('groupSearch').oninput = () => {
  siteLimit = 150;
  const previous = $('site').value;
  filterSites();
  if (previous !== $('site').value) selectSite();
};
function selectSite() {
  const row = current.sites?.[$('site').value];
  $('price').value = row ? row[1] : current.price ?? '';
  $('source').textContent = row ? current.groupSource
    ? siteName(row) + ' · ' + current.groupSource + '. A listed price does not verify that this location offers the service or participates in your network.'
    : row[2] : current.source;
  const office = row && data.contacts?.[row[0]];
  if (office && typeof office[0] === 'string' && /^[2-9]\d{2}[2-9]\d{6}$/.test(office[1])) {
    const call = document.createElement('a');
    call.textContent = String(office[1]).replace(/(\d{3})(\d{3})(\d{4})/, '($1) $2-$3');
    call.href = 'tel:+1' + office[1];
    call.setAttribute('aria-label', 'Call ' + siteName(row) + ' at ' + call.textContent);
    $('source').append(document.createElement('br'), 'Organization registry address · ' + office[0] + ' · ', call);
  }
  $('price').placeholder = 'Enter an insurer quote';
  calculate();
}
function calculate() {
  const paid = value('paid'), price = value('price'), qty = value('qty');
  const met = $('met').value === '' ? null : value('met');
  $('met').placeholder = String(Math.max(0, paid - value('rx')));
  $('result').hidden = true;
  const fail = text => $('warning').textContent = text;
  if (current.priceOnly) return fail('Allowed prices only. This plan’s benefit rule is missing, so coverage and your share are unknown.');
  if (document.querySelector('#grid input:invalid')) return fail('Check the amounts and number of visits.');
  if ($('price').value === '') return fail('Enter an allowed price from your insurer.');
  let allowed = price * qty, owe, credit, progress;
  try {
    if (data.design) {
      const d = data.design, it = current.used;
      if ((met || 0) + value('rx') > paid + 1e-6) return fail('Deductibles met exceed what you’ve paid.');
      const year = WA.newYear(d, {paid, met, rxDeductible:value('rx'),
        firstVisits:(d.first || []).map((_,i) => value('first'+i)), visits:{[it.benefit]:value('previous')}});
      const site = current.sites?.[$('site').value];
      const hospital = site?.[3] || 0;
      const office = site?.[4] || current.office || 0;
      const claims = [];
      for (let n=0;n<qty;n++) claims.push(...WA.visit(d, year, it, price, current.fee, hospital, office));
      allowed = WA.sum(claims, 'allowed');
      owe = WA.sum(claims, 'owe');
      credit = WA.sum(claims, 'deductible');
      progress = 'Out-of-pocket spending after care · ' + usd(year.oop) + ' of ' + usd(d.oop_max);
    } else {
      const plan = data.plan, service = current.service;
      const rx = service.endsWith(' drugs');
      const independent = rx && ((plan.ded.length > 1) !== Boolean(plan.max.length > 1 || plan.rxSublimit));
      if (independent && paid && met === null) {
        $('different').open = true;
        return fail('Separate limits apply. Enter the deductible met for this service.');
      }
      if (!independent && met > paid) return fail('Deductible met exceeds what you’ve paid.');
      const result = estimateCare(plan, Array(qty).fill({service, allowed:price}), met ?? paid,
        paid, data.family ? 2 : 1, value('previous'));
      if (!result) return fail('This rule or visit limit needs individual review.');
      owe = result.owe;
      credit = result.parts.reduce((sum, part) => sum + part.deductible, 0);
      const limits = data.family ? familyThresholds(plan, 0) : plan;
      const cap = Math.min(limits.max.at(rx ? -1 : 0), rx && plan.rxSublimit || Infinity);
      progress = 'Out-of-pocket spending after care · ' + usd(Math.min(cap, paid + owe)) + ' of ' + usd(cap);
    }
    if (![allowed, owe, credit].every(Number.isFinite)) throw new Error();
  } catch {
    return fail('This service could not be estimated. Check your plan documents.');
  }
  fail('');
  $('lines').replaceChildren();
  for (const [name, amount] of [['Allowed total', allowed], ['Estimated plan payment', allowed - owe],
    ['Toward deductible', credit]]) {
    const line = document.createElement('div'), number = document.createElement('b');
    number.textContent = usd(Math.max(0, amount));
    line.append(name, number);
    $('lines').append(line);
  }
  $('owe').textContent = usd(owe);
  $('progress').textContent = progress;
  $('result').hidden = false;
}
$('site').onchange = selectSite;
$('query').oninput = search;
$('change').onclick = () => { $('query').focus(); $('query').select(); };
$('grid').oninput = e => {
  if (e.target.type !== 'number') return;
  if (e.target.id === 'price') {
    $('site').value = '';
    $('source').textContent = 'Your price per service. Separately modeled facility fees may still apply.';
  }
  calculate();
};

async function openSaved() {
  if (!$('plans').value) return displayPlan(null);
  const response = await cache.match($('plans').value);
  displayPlan(response ? await response.json() : null);
}
async function listPlans(key) {
  const select = $('plans');
  select.replaceChildren();
  for (const request of (await cache.keys()).reverse()) {
    const plan = await (await cache.match(request)).json();
    select.add(new Option([plan.title, plan.area, plan.year].join(' · '), request.url));
    if (plan.key === key) select.value = request.url;
  }
  await openSaved();
}
async function listCounties() {
  const root = $('counties');
  const links = root.querySelector('nav');
  links.replaceChildren();
  if (await caches.has('bp-wa-downloads')) {
    const index = await caches.open('bp-wa-downloads');
    for (const request of await index.keys()) {
      const url = new URL(request.url);
      const slug = /^\/wa\/([a-z]+(?:-[a-z]+)*)\/$/.exec(url.pathname)?.[1];
      if (url.origin !== location.origin || !slug) continue;
      const entry = await (await index.match(request))?.json();
      if (!entry || !await caches.has(entry.cache)) continue;
      const link = document.createElement('a');
      link.href = url.pathname + '#household';
      const county = slug.split('-').map(word => word[0].toUpperCase() + word.slice(1)).join(' ');
      link.textContent = county + ' County, WA · Saved ' + date(entry.saved) + ' →';
      links.append(link);
    }
  }
  root.hidden = !links.childElementCount;
}

const embedded = $('snapshot').textContent;
if (embedded) {
  $('message').textContent = 'Offline file · Estimates use the saved data below.';
  displayPlan(JSON.parse(embedded));
} else {
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    $('installButton').hidden = false;
    $('installButton').onclick = () => { event.prompt(); $('installButton').hidden = true; };
  });
  try {
    cache = await prepare();
    await listCounties();
    window.addEventListener('pageshow', event => { if (event.persisted) listCounties(); });
    $('library').hidden = false;
    await listPlans(decodeURIComponent(location.hash.slice(1)));
    $('message').textContent = 'Ready offline on this device. Keep your downloaded file as a backup.';
    $('plans').onchange = openSaved;
    window.addEventListener('hashchange', () => listPlans(decodeURIComponent(location.hash.slice(1))));
    $('remove').onclick = async () => {
      if (!confirm('Remove this plan from this device?')) return;
      await cache.delete($('plans').value);
      await listPlans();
    };
    $('importFile').onchange = async e => {
      const file = e.target.files[0];
      if (!file) return;
      try {
        // Extract JSON only. Never parse the imported markup as a document or run its scripts.
        const raw = (await file.text()).match(/<script type="application\/json" id="snapshot">([^<]+)<\/script>/);
        const plan = JSON.parse(raw[1]);
        if (plan.version !== 1 || !plan.services?.length || !plan.key) throw new Error();
        displayPlan(plan);
        await savePlan(cache, plan);
        await listPlans(plan.key);
        $('message').textContent = 'Plan imported. Ready offline.';
      } catch {
        await listPlans();
        $('message').textContent = 'Could not import this file. Choose a BenefitPredict offline HTML export.';
      }
    };
  } catch {
    $('message').textContent = 'Offline storage could not open. Reconnect or use the downloaded HTML file.';
  }
}
