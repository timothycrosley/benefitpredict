import { localPlans, sortBy } from './compare.mjs';

const $ = id => document.getElementById(id);
const state = $('state'), county = $('county'), zip = $('zip'), age = $('age');
const filters = { company:'issuer', metal:'metal', type:'type' };
const states = {};
let counties = {}, plans = [], area, request = 0, limit = 12;
const dollars = new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:0});
const cents = new Intl.NumberFormat('en-US', {style:'currency',currency:'USD'});
const amount = n => n == null ? 'Check plan' : dollars.format(n);
const monthly = n => n == null ? 'Unavailable' : cents.format(n/100);

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function metric(label,value) {
  const div = element('div');
  div.append(element('dt',label),element('dd',value));
  return div;
}

function card({plan:p,premium,care,total,ded,max},scenario) {
  const article = element('article',null,'panel');
  const meta = [p.issuer,p.metal,p.type,p.hsa && 'HSA eligible'].filter(Boolean);
  article.append(element('p',meta.join(' · '),'meta'),element('h3',p.name));
  const metrics = element('dl',null,'metrics');
  metrics.append(metric('Annual estimate',total == null ? 'Unavailable' : amount(total/100)),
    metric('Premium / month',monthly(premium)),metric('Medical deductible',amount(ded)),
    metric('Out-of-pocket limit',amount(max)));
  article.append(metrics);
  if (scenario >= 0) article.append(element('p',care == null ? 'Care example unavailable for this plan.' : 'Example care cost · '+amount(care),'small'));
  if (premium == null) article.append(element('p','No matching premium for this rating area. Verify availability and price with the marketplace.','small'));
  const details = element('details');
  details.append(element('summary','Benefits and network'),
    element('p',p.network || 'Check network with insurer'),element('p','Plan ID '+p.id+'-01 · Specialist referral required? '+p.referral,'small'));
  if (p.rating) details.append(element('p','CMS quality rating · '+p.rating+'/5 for this insurer’s '+p.type+' group in '+state.value+'. This rating can cover several plans.'));
  const benefits = element('dl');
  if (p.ded.length === 2) benefits.append(metric('Separate drug deductible',amount(p.ded[1])));
  if (p.max.length === 2) benefits.append(metric('Medical / drug limits',p.max.map(amount).join(' / ')));
  for (const [name,value] of Object.entries(p.benefits)) benefits.append(metric(name,value));
  details.append(benefits,element('p',p.links ? 'First in-network tier. Visit limits and exceptions may apply. Review the plan documents.' : 'Confirm visit copays, prescriptions and providers with the insurer.','hint'));
  for (const [name,url] of Object.entries(p.links || {})) {
    const link = element('a',name+' ↗');
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    details.append(link);
  }
  article.append(details);
  return article;
}

function hide(message) {
  $('results').hidden = true;
  $('status').textContent = message;
  $('cards').replaceChildren();
}

function render() {
  if (!plans.length) return;
  if (!age.validity.valid) return hide('Enter a whole age from 18 to 120.');
  const postal = $('zipField').hidden ? '' : zip.value.trim();
  if (!$('zipField').hidden && !/^\d{5}$/.test(postal))
    return hide('Enter your five-digit ZIP to check local plans and prices.');
  if (typeof area !== 'string' && !area[postal.slice(0,3)])
    return hide('This ZIP prefix is outside the published rating areas. Check the county and ZIP.');
  const scenario = +$('scenario').value;
  const local = localPlans(plans,area,postal,age.valueAsNumber,scenario);
  $('status').textContent = '';
  $('results').hidden = false;
  $('description').textContent = scenario < 0 ? '12 months of premiums. Care costs are excluded.'
    : '12 months of premiums plus the plan’s standardized example. Your actual costs may differ.';
  const matches = local.filter(({plan:p}) =>
    (!$('hsa').checked || p.hsa) && ($('cat').checked || p.metal !== 'Catastrophic') &&
    Object.entries(filters).every(([id,key]) => !$(id).value || $(id).value === p[key]));
  matches.sort(sortBy($('sort').value));
  $('filters').querySelector('summary').textContent = 'Filter plans' + (matches.length < local.length && ($('hsa').checked || Object.keys(filters).some(id=>$(id).value)) ? ' · Active' : '');
  $('count').textContent = matches.length + (matches.length===1?' plan':' plans');
  $('notice').textContent = !local.length ? 'No listings match this ZIP. Check your county and marketplace.'
    : !matches.length ? 'Try clearing the filters.'
    : matches.some(row => row.total == null) ? 'Some prices or examples are unavailable. Missing values are excluded from the annual estimate ranking.' : '';
  $('cards').replaceChildren(...matches.slice(0,limit).map(row => card(row,scenario)));
  $('more').hidden = matches.length <= limit;
}

function resetFilters() {
  for (const [id,key] of Object.entries(filters)) {
    const values = [...new Set(plans.map(p => p[key]))].sort();
    $(id).replaceChildren(new Option('All',''), ...values.map(v => new Option(v,v)));
  }
  $('cat').checked = $('hsa').checked = false;
  limit = 12;
}

async function load(file) {
  const response = await fetch('./data/'+file+'.json');
  if (!response.ok) throw new Error(file);
  return response.json();
}

async function selectCounty() {
  const current = ++request;
  plans = [];
  zip.value = '';
  $('zipField').hidden = true;
  const id = county.value;
  history.replaceState(null,'','#'+state.value+(id?'/'+id:''));
  hide(id ? 'Loading plans…' : 'Choose a county to see its plans.');
  if (!id) return;
  const [name,region,file] = counties[id];
  try {
    const data = await load(state.value+'/'+file);
    if (current !== request) return;
    if (data.year !== states[state.value][1]) throw new Error('Year mismatch');
    area = region;
    plans = data.plans;
    $('zipField').hidden = typeof area === 'string' && !plans.some(p => p.zips);
    document.title = name+', '+state.value+' · '+data.year+' plans · BenefitPredict';
    resetFilters();
    render();
  } catch {
    if (current === request) hide('Could not load plans. Try reselecting your county.');
  }
}

async function selectState(wanted) {
  const current = ++request;
  const code = state.value;
  if (code === 'WA') return location.assign('../wa/');
  plans = [];
  document.title = 'Compare US marketplace plans · BenefitPredict';
  county.disabled = true;
  county.replaceChildren(new Option('Choose a county',''));
  $('zipField').hidden = $('year').hidden = $('areaLink').hidden = true;
  history.replaceState(null,'','#'+code);
  hide(code ? 'Loading counties…' : 'Choose your state to get started.');
  if (!code) return;
  try {
    const data = await load(code);
    if (current !== request) return;
    counties = data;
    const [name,year] = states[code];
    $('year').hidden = $('areaLink').hidden = false;
    $('year').className = year===2026 ? 'archive' : '';
    $('year').replaceChildren(element('strong',name+' · '+year+(year===2026?' historical plans':' marketplace plans')));
    if (year===2026) {
      const link = element('a','Check 2027 plans on your marketplace ↗');
      link.href = 'https://www.healthcare.gov/marketplace-in-your-state/';
      $('year').append(' — These rates apply only to 2026. ',link);
    }
    $('areaLink').href='https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/'+code.toLowerCase()+'-gra';
    for (const [id,[label]] of Object.entries(data).sort((a,b)=>a[1][0].localeCompare(b[1][0])))
      county.add(new Option(label,id));
    county.disabled = false;
    county.value = Object.hasOwn(data,wanted) ? wanted : county.options.length===2 ? county.options[1].value : '';
    await selectCounty();
  } catch {
    if (current === request) hide('Could not load counties. Try reselecting your state.');
  }
}

if (matchMedia('(max-width:800px)').matches) $('filters').open = false;
state.onchange = () => selectState();
county.onchange = selectCounty;
for (const id of ['age','zip','scenario','sort','company','metal','type','cat','hsa'])
  $(id).oninput = () => { limit=12; render(); };
$('more').onclick = () => { limit+=12; render(); };
$('reset').onclick = () => { resetFilters(); render(); };

try {
  Object.assign(states,await load('states'));
  for (const [code,[name,year]] of Object.entries(states).sort((a,b)=>a[1][0].localeCompare(b[1][0])))
    state.add(new Option(name+' · '+year,code));
  const [code,id] = location.hash.slice(1).split('/');
  state.value = Object.hasOwn(states,code) ? code : '';
  await selectState(id);
} catch {
  hide('State directory unavailable. Please reload the page.');
}
