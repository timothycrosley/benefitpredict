import { attachAdditions } from './additions.mjs?v=017034ecdb';
import { progressFor } from '../app/member-progress.js?v=80a4d1029c';
import { staticData } from './static-data.mjs?v=d024747df9';
import { surveyURL } from '../app/benchmarks.js?v=e0047e8257';
import { careRows, exampleGuide, surveyGroup, visitScenarios, careGroups, careSearch, quantityControl, rewardSettings, careSummary } from '../app/care.js?v=2dc920f099';
import { planSummary, planGuides, benefitDisclosure, benefitRows, comparisonRow, comparisonTable, bindComparison } from '../app/secondary.js?v=b512baefb7';
import { offlineControls } from '../app/catalog-offline.js?v=37f136b734';
import { stateOptions, routeInput, countyRoute } from '../app/location.js?v=ca7a05b4ab';
import { rankingOptions, featuredCosts, featuredPlan, comparisonRange, comparisonScales, planControls, estimatePlan, planListing, claimHeader, claimLines, planShare, amountOwed, priorityOptions } from "../app/plan-view.js?v=d539f4e797";
import { billSplitBar, spendingJourney } from '../wa/king/visuals.js?v=6fa2d576a9';
import { marketplaceRelease, countyCatalog, requestScope } from '../app/releases.js?v=886bf3532f';
import { priceSearch } from '../app/price-search.js?v=eb1cec1c25';
import { guessBenefitRow } from '../wa/king/code-lookup.js?v=8be76e9413';
import { catalogHousehold } from '../app/catalog-household.js?v=9a357f5634';
import { savingAllowed } from '../app/privacy.js?v=3e4201b58d';
import { loadMedicaid, showMedicaid } from './medicaid.mjs?v=afff6eb535';
import { householdPanel } from './household.js?v=1d9562e2f5';
import { zipPicker } from './zip-picker.mjs?v=128721a0df';
import { countySearch } from '../counties.js';
import { guideChoices, guideYears } from '../app/tools.js?v=dac12f5a66';
import { travelFile, travelTerms } from './travel.mjs';
import { videoFile, videoVisits, annualComparison } from './video.mjs';
import { program, withRewards } from './rewards.mjs?v=5bcc3aa512';
import approvalMarkets from './approvals/markets.mjs';
import { hsaProjection, checkLine } from './checks.mjs';
import { storageKey, snapshot, decode, restoreFields, shortlist, parseShortlist } from './saved.mjs?v=e3cd7163a0';
import { showStateHelp } from './assistance.js';
import {
  displayDrugTier,
  medicaList,
  tierDirectory,
  attachHistorical,
  historicalNote,
  attachRetail,
  pharmacyPricing,
  pharmacyNote,
  hasSupplement,
  hasReferencePrices,
  localPlans,
  premiumFor,
  sortBy,
  applySavings,
  federal2027,
  estimateCare,
  hasIntroVisits,
  limitNote,
  familyRow,
  familyThresholds,
} from './compare.mjs';

// Catalog, formulary and supplemental benefit panels. The shared application
// supplies the route, person editor, tabs and privacy boundary.
export async function attach(app) {
const $ = (id) => document.getElementById(id);
const state = $('state'),
  county = $('county'),
  zip = $('zip'),
  age = $('age');
app.tabs('results');
$('billReceipt').insertAdjacentHTML('afterbegin', claimHeader());
const estimatePicker = app.estimatePicker($('priceLookup'), {
  id: 'findPrice', results: $('priceChoices'), receipt: $('billReceipt'),
  editors: [$('bill-inputs'), $('track-care-panel')],
});
// Keep the filter inputs mounted through live changes, including quote edits.
const fields = $('filters');
$('planTools').innerHTML = planControls({
  count: 0, sort: 'total', filters: '',
  options: rankingOptions({ monthly: 'premium' }),
  actions: `<button class="btn-outline" id="compareThree" aria-describedby="compareBasis" hidden>Compare top 3</button>
    <span id="compareBasis" hidden>Compare the three lowest annual estimates matching your filters.</span>
    <button class="link" type="button" id="shareLocation">Share</button>`,
});
const priorityPanel = document.createElement('div');
priorityPanel.className = 'controls-foot';
$('filters-drawer').append(fields, priorityPanel);
priorityPanel.onclick = event => {
  const priority = event.target.closest('[data-priority]')?.dataset.priority;
  if (!priority) return;
  $('sort').value = priority;
  $('sort').dispatchEvent(new Event('input'));
  $('sort').focus({ preventScroll: true });
  $('count').scrollIntoView({ block: 'start' });
};
function filtersOpen(open) {
  $('filters-drawer').hidden = !open;
  const toggle = $('toggle-filters');
  toggle.closest('.plan-controls').classList.toggle('is-open', open);
  toggle.setAttribute('aria-expanded', String(open));
  toggle.lastElementChild.textContent = open ? '▴' : '▾';
}
$('toggle-filters').onclick = () => filtersOpen($('filters-drawer').hidden);
$('shareLocation').onclick = () => {
  // Share only the public county, year and optional shortlist.
  const hash = shortlist(state.value, county.value, yearNow, selected);
  $('picksUrl').value = hash ? shareAddress(hash) : location.origin + areaPath(state.value, county.value, archive);
  $('copyStatus').textContent = '';
  $('sharePanel').hidden = false;
  $('picksUrl').select();
};
const summary = $('have-plan-summary');
$('paid').step = '0.01';
estimatePlan(summary, { select: $('billPlan'), balances: $('billYear'), confirm: true });
summary.querySelector('[data-track-care]').onclick = () => $('paid').focus();
summary.querySelector('[data-open-plan]').onclick = () => mode(chosenPlan ? 'plan' : 'results');
summary.querySelector('[data-confirm-plan]').onclick = () => selectPlan($('billPlan').value);
$('shop-different-plan').onclick = () => {
  mode('results');
  $('modes').scrollIntoView({ block: 'start' });
};
$('go-estimate-costs').onclick = () => openBill(chosenPlan);
$('household-offline').onclick = () => {
  app.offline({ panels: [$('offline-area'), $('transfer-household')] });
};
const homeZips = zipPicker($);
const offlineArea = offlineControls($('offline-area'));
const release = marketplaceRelease();
const navigation = requestScope();
let signal = navigation.start();
// The local preview and CI already have the frozen Pages catalog. Price
// requests always use the pinned R2 graph, including during local preview.
const mirror = ['127.0.0.1', 'localhost'].includes(location.hostname);
const unitPrices = priceSearch(release, () => ({
  state: state.value, county: county.value, planId: $('billPlan').value, year: yearNow,
  zip: $('zipField').hidden ? '' : zip.value,
}), (value, source, code, categories) => {
  const target = categories[guessBenefitRow(code)];
  const service = $('service');
  if (target && [...service.options].some(option => option.value === target)) {
    service.value = target;
    service.onchange();
  }
  clearQuote(true);
  $('allowed').value = value.toFixed(2);
  reference = source + ' · confirm benefit category and unit count';
  expectedCode = code;
  bill();
  service.focus();
});
const household = householdPanel($('coverageMembers'), render, () => editor.save(), mode);
let workplaceMember = false;
const editor = catalogHousehold({
  app, household, refresh: render, savedControls, customSize: () => customSize,
  showPlans() { mode('results'); },
  restore(people, data) {
    household.restore(people);
    age.value = people[0].age;
    $('ages').value = people.slice(1).map(p => p.age).join(', ');
    showCoveredAges();
    $('income').value = data.income || '';
    $('aid').checked = !!$('income').value;
    $('size').value = data.size || '';
    customSize = !!$('size').value;
  },
  async examples() {
    if ($('presets').hidden) return [];
    const { choices } = await careChoices();
    return choices.examples.filter(([, lines]) => lines?.length);
  },
  applyCare(people, items) {
    const shopping = people.filter(p => p.coverage === 'market');
    shopping.forEach((person, member) => {
      for (const id of Object.keys(person.care || {})) {
        const example = items.get(id);
        if (!example || basket.some(item => item.member === member && item.example === example.name)) continue;
        basket.push(...example.lines.map(line => ({ ...line, example: example.name, member })));
      }
    });
    if (basket.length) {
      $('scenario').querySelector('[value="-2"]').disabled = false;
      $('scenario').value = '-2';
      render();
    }
  },
});
let householdCosts = null;
let rewardModel = { customRewards: false, caps: {} };
const rewardKey = plan => plan.id.slice(0, 7);
function rewardControls() {
  const programs = new Map();
  for (const plan of plans) {
    const offer = program(plan, state.value, yearNow);
    if (offer) programs.set(rewardKey(plan), { ...offer, issuer: plan.issuer });
  }
  rewardSettings(programs, rewardModel, render);
}
let careChoices;
let priorEnrollees = null;
let initialShopperAge;
const filters = { company: 'issuer', metal: 'metal', type: 'type' };
const states = {};
const medicines = new Map();
const providers = new Map();
const exampleVisit = location.hash.startsWith('#example-');
let shared = parseShortlist(location.hash);
let restoring = false,
  readyToDisplay = false;
let reference = null;
let siteQuote = null, rateCode = null;
let billLabel = '';
let quoteFor = () => null;
let chosenPlan = null;
// A catalog selection lasts for the current comparison only.
let enrolledPlan = null;
// Only a pristine, automatically supplied example follows the first shopper.
// It must never move a personal quote, edited quantity or reopened care item.
let starterLines = null;
let active = 'results',
  priced = [],
  basket = [],
  selected = new Set(),
  onlySelected = false,
  yearNow;
let placesModule,
  rxModule,
  networks = new Map();
// CMS state-marketplaces directory, plan year 2027.
const exchanges = {
  CA: 'https://www.coveredca.com/',
  CO: 'https://connectforhealthco.com/',
  CT: 'https://www.accesshealthct.com/',
  DC: 'https://dchealthlink.com/',
  GA: 'https://georgiaaccess.gov/',
  ID: 'https://www.yourhealthidaho.org/',
  IL: 'https://getcovered.illinois.gov/',
  KY: 'https://kynect.ky.gov/s/?language=en_US',
  ME: 'https://www.coverme.gov/',
  MD: 'https://www.marylandhealthconnection.gov/',
  MA: 'https://www.mahealthconnector.org/',
  MN: 'https://www.mnsure.org/shop-compare/index.jsp',
  NV: 'https://www.nevadahealthlink.com/',
  NJ: 'https://nj.gov/getcoverednj/',
  NM: 'https://www.bewellnm.com/',
  NY: 'https://nystateofhealth.ny.gov/',
  OR: 'https://explorehealthor.gov/',
  PA: 'https://www.pennie.com/',
  RI: 'https://www.healthsourceri.com/',
  VT: 'https://healthconnect.vermont.gov/',
  VA: 'https://www.marketplace.virginia.gov/',
};
function marketplaceLink(code, label = 'your marketplace ↗') {
  const official = element('a', label);
  official.href = exchanges[code] || 'https://www.healthcare.gov/see-plans/';
  official.target = '_blank';
  official.rel = 'noopener noreferrer';
  return official;
}
let archive = false;
const currentSupplement = () => hasSupplement(state.value) && !archive;
const isOregon = () => state.value === 'OR' && !archive;
let networkPanel;
function countyNetwork() {
  const fips = county.value,
    code = state.value;
  if (!fips || !['IL', 'KY'].includes(code)) return;
  const slot = $('designNetwork');
  return (networkPanel ??= import('./standards/ambetter-network/counties.mjs')
    .then(async ({ default: areas }) => {
      if (!areas.has(fips)) return;
      const { mount } = await import('./ambetter-network.mjs');
      if (county.value !== fips) return;
      return mount(slot, fips, code, counties[fips][0]);
    })
    .catch(() => {
      if (county.value === fips) {
        slot.textContent = 'Unable to check the 2027 Ambetter directory. Reopen Find care to retry.';
        networkPanel = null;
      }
    }));
}
let ambetterStandalone = false;
document.addEventListener('open-ambetter', async (event) => {
  const origin = event.target;
  const from2027Only = is2027EstimateFirst(yearNow) && !showHistorical2026;
  if (from2027Only) {
    ambetterStandalone = true;
    $('workspace').classList.add('ambetter-only');
    $('workspace').hidden = false;
  }
  placeTab('All facilities');
  mode('directory');
  const panel = await countyNetwork();
  if (active !== 'directory' || !origin.isConnected) return;
  if (!panel) {
    $('modes').scrollIntoView();
    return;
  }
  panel.open = true;
  panel.querySelector('summary').focus();
  panel.scrollIntoView({ block: 'start' });
  const back = element('button', 'Back to the 2027 comparison', 'secondary');
  back.onclick = () => {
    mode('results');
    if (ambetterStandalone) {
      ambetterStandalone = false;
      $('workspace').classList.remove('ambetter-only');
      if (is2027EstimateFirst(yearNow) && !showHistorical2026) $('workspace').hidden = true;
    }
    origin.focus();
    origin.scrollIntoView({ block: 'center' });
    back.remove();
  };
  panel.parentElement.querySelector('button.networkBack')?.remove();
  back.classList.add('networkBack');
  panel.before(back);
});
let placeKind = 'prices';
function placeTab(kind) {
  placeKind = kind;
  $('directoryBrowse').hidden = kind === 'prices';
  $('clinicBrowser').hidden = kind !== 'prices';
  for (const button of $('placeTypes').children)
    button.setAttribute('aria-pressed',String(button.dataset.kind === kind));
}
// Medical spending applies only to the same plan and medical benefit pool.
function clinicBalances(id, service) {
  if (id !== $('billPlan').value || previousDrugBenefit || service.endsWith(' drugs'))
    return { paid: 0, met: 0, prior: 0, keep: false };
  const paid = Number($('paid').value);
  const met = $('met').value === '' ? paid : Number($('met').value);
  const plan = priced.find(row => row.plan.id === id)?.plan;
  const prior = service === $('service').value ? Number($('priorVisits').value) :
    plan ? progressFor(editor.spendingMember(), yearNow, plan, service).prior : 0;
  const valid = $('paid').validity.valid && $('met').validity.valid && met <= paid &&
    (!prior || $('priorVisits').validity.valid);
  return { paid, met, prior, keep: true, invalid: !valid };
}
function clinicEstimate(id,item,row) {
  if (!item) return openBill(id);
  const balances = clinicBalances(id, item.service);
  clearQuote(balances.keep);
  $('billPlan').value = id;
  $('visits').value = '1';
  $('priorVisits').value = String(balances.prior);
  bill();
  $('service').value = item.service;
  expectedCode = item.code;
  billLabel = item.label;
  reference = item.source+' · '+item.code+' · '+row.name+' · '+row.postal;
  const {name,city,postal,schedule} = row;
  siteQuote = {name,city,postal,code:item.code,schedule};
  $('allowed').value = row.price/100;
  bill();
  mode('estimate');
  $('billReceipt').focus({preventScroll:true});
  $('billReceipt').scrollIntoView({block:'start'});
}
function showClinicPrices() {
  const current=request;
  $('clinicContents').hidden=true;
  $('clinicEstimate').onclick=()=>mode('estimate');
  $('clinicNotice').textContent='Looking up local prices…';
  import('./clinic.js?v=5793c3d286').then(async m=>{
    if(current!==request || active!=='directory' || placeKind!=='prices') return;
    await m.start({
      fips:county.value,zip:zip.value.trim(),year:yearNow,
      plans:priced.map(row=>row.plan),preferred:$('billPlan').value,
      preferredCode:expectedCode,
      spending:(id, service) => {
        const { paid, met, prior, keep } = clinicBalances(id, service);
        const priorNote = prior ? ' · ' + prior + ' prior visits' : '';
        return keep ? 'One service using Estimate care costs · ' + cents.format(paid) + ' paid · ' +
          cents.format(met) + ' toward deductible' + priorNote + '. ' : 'One service, $0 paid on this plan. ';
      },
      quote:(plan,service,allowed)=>{
        if (premiumsOnly(plan) || plan.missingReduction || !plan.benefits[service] ||
          (plan.localId && state.value==='RI' && memberCount>1 && plan.family.max[0][0]==null)) return null;
        const { paid, met, prior, invalid } = clinicBalances(plan.id, service);
        if (invalid) return null;
        return estimateCare(plan,[{service,allowed}],met,paid,memberCount,prior)?.owe;
      },
      choose:clinicEstimate
    });
    if (document.activeElement?.matches('button[data-mode="directory"], #placeTypes [data-kind="prices"]'))
      $('clinicQuery').focus({ preventScroll: true });
  }).catch(()=>{
    if(current===request) $('clinicNotice').textContent='Local price files could not load. Select Clinic prices to try again.';
  });
}
for(const button of $('placeTypes').children) button.onclick=()=>{
  const kind=button.dataset.kind;
  placeTab(kind);
  if(kind==='prices')showClinicPrices();
  else mode('directory',null,false,{kind,query:''});
};
$('kind').addEventListener('change',()=>placeTab($('kind').value));
// A comparison checkbox builds a shortlist. Selecting a plan instead
// opens its overview, with the very same spending and offline controls
// used by the estimator. No private information is added to the URL.
function selectPlan(id) {
  const selected = priced.find(row => row.plan.id === id)?.plan;
  if (!id || !selected) return;
  if ($('billPlan').value !== id) {
    unitPrices.reset();
    clearQuote();
    $('priorVisits').value = '0';
    $('billPlan').value = id;
    bill();
  }
  chosenPlan = id;
  editor.selectPlan(id, yearNow, selected.missingReduction ? 'unknown' : selected.suffix);
  mode('plan');
  $('modes').scrollIntoView({ block: 'start' });
  $('modes').querySelector('[data-mode=plan]').focus({ preventScroll: true });
}

function overview(row) {
  const {plan, premium, total, ded, max, group} = row;
  $('selected-year').textContent = yearNow;
  if (enrolledPlan === plan.id) app.enrollmentNotice(null);
  else {
    const market = marketplaceLink(state.value);
    const message = yearNow === 2027
      ? ['To enroll, check ', market, ' or contact your insurer.']
      : ['For current plans, check ', market, '.'];
    app.enrollmentNotice(message, () => {
      enrolledPlan = plan.id;
      app.enrollmentNotice(null);
    });
  }
  const label = memberCount > 1 ? 'Household' : $('person-name').value.trim() || 'Person 1';
  $('selected-plan-info').replaceChildren(element('strong', label), ' · ' + plan.name);
  $('plan').replaceChildren(...Array.from($('billPlan').options, option => option.cloneNode(true)));
  $('plan').value = plan.id;
  $('plan').onchange = () => {
    selectPlan($('plan').value);
    $('plan').focus({ preventScroll: true });
  };
  $('household-offline').hidden = $('offlineTools').hidden;
  const facts = $('my-benefits');
  const annual = Number($('scenario').value) === -1 ? 'Annual premium' : 'Annual estimate';
  facts.classList.add('plan-overview-card');
  facts.innerHTML = planSummary({
    title: plan.name, year: yearNow,
    description: [plan.issuer, plan.metal, plan.type, planIdLabel(plan)].filter(Boolean).join(' · '),
    stats: [
      [annual, total == null ? 'Unavailable' : amount(total / 100)],
      ['Premium / month', premium == null ? 'Quote needed' : monthly(premium)],
      [group ? 'Family medical deductible' : 'Medical deductible', amount(ded)],
      [group ? 'Family out-of-pocket limit' : 'Medical out-of-pocket limit', amount(max)],
    ],
  });
  if (plan.missingReduction) facts.append(element('p', 'Silver savings details are unverified.', 'note'));
  facts.insertAdjacentHTML('beforeend', planGuides());
  const links = facts.querySelector('.plan-guides-bar');
  links.querySelector('[data-documents]').onclick = () => mode('guide', null, true);
  addPlanLinks(links, plan);
  for (const link of links.querySelectorAll('a')) link.classList.add('chip');
  const benefits = element('dl');
  addBenefitRows(benefits, plan);
  if (benefits.childElementCount) facts.insertAdjacentHTML('beforeend', benefitDisclosure(benefits.outerHTML, true));
  else facts.append(element('p', 'Benefit amounts are unavailable. Confirm costs with the insurer.', 'small'));
  addServiceNotes(facts, plan);
}

function selectionTabs(id) {
  if (workplaceMember) {
    if (id === 'plan') id = 'results';
    if (!$('modes').querySelector('[data-work-insurance]')) {
      app.tabs(id);
      const first = $('modes').querySelector('[data-mode=results] span');
      first.dataset.workInsurance = '';
      first.textContent = 'Insurance';
    }
    return id;
  }
  if ($('modes').querySelector('[data-work-insurance]')) app.tabs(id);
  const current = chosenPlan && priced.find(row => row.plan.id === chosenPlan);
  if (id === 'results' || !current || $('billPlan').value !== chosenPlan) chosenPlan = null;
  if (chosenPlan !== enrolledPlan) enrolledPlan = null;
  if (id === 'plan' && !chosenPlan) id = 'results';
  const title = chosenPlan ? current.plan.name : '';
  const tab = $('modes').querySelector('.plan-selected-tab span');
  if ((tab?.textContent || '') !== title) app.tabs(id, { title });
  summary.querySelector('[data-confirm-plan]').hidden = Boolean(chosenPlan) || !$('billPlan').value;
  summary.querySelector('[data-open-plan]').textContent = chosenPlan ? 'Plan overview & spending →' : 'Shop for plans →';
  const target = id === 'plan' ? $('plan-spending') : $('track-care-panel');
  if ($('spending').parentNode !== target) {
    if (id === 'plan') target.append($('spending'), $('offlineTools'));
    else {
      $('localReferences').before($('spending'));
      target.append($('offlineTools'));
    }
  }
  if (id === 'plan') overview(current);
  return id;
}

function mode(id, directoryPlan, fromBill = false, directorySearch) {
  id = selectionTabs(id);
  active = id;
  app.show(id);
  if (workplaceMember) {
    const visible = id === 'results' || id === 'estimate';
    $('coverageMembers').hidden = !visible;
    if (visible) {
      $(id).hidden = true;
      if (id === 'estimate') household.loadEstimates();
      return;
    }
  }
  if (id === 'estimate') {
    showRates(initialExample);
    initialExample = false;
    billApproval();
  }
  if (id === 'guide') showGuide(fromBill);
  if (id === 'directory') {
    placeTab(directorySearch?.kind || (directoryPlan ? 'Clinician' : placeKind));
    if (placeKind === 'prices') return showClinicPrices();
    countyNetwork();
  }
  if (id === 'directory')
    import('./places.js?v=215ee1ecc6')
      .then((m) => {
        placesModule = m;
        if (active === id && county.value)
          m.start(
            county.value,
            priced,
            (label, ids, clinician) => {
              providers.set(label, clinician);
              networks.set(label, ids);
              resetFilters();
              onlySelected = false;
              mode('results');
              render();
              $('modes').scrollIntoView({ block: 'start' });
            },
            directoryPlan,
            directorySearch,
          );
      })
      .catch(() => {
        $('placesStatus').textContent = 'Network data not available for this state. The directory could not load.';
      });
  if (id === 'medicines' && !priced.length) {
    rxModule?.clear();
    $('drugStatus').textContent = 'Check your household details first.';
  }
  if (id === 'medicines')
    import('./rx.js?v=959a29710c')
      .then(async (m) => {
        rxModule = m;
        if (active !== id || !priced.length) return;
        await m.start(state.value, county.value, yearNow, priced, pinMedicine);
        if (document.activeElement?.matches('button[data-mode="medicines"]') && !$('drug').value)
          $('drug').focus({ preventScroll: true });
      })
      .catch(() => {
        $('drugStatus').textContent = 'Drug lists unavailable. Please reload.';
      });
}
app.navigate(mode);
$('care-rx').onclick = () => {
  mode('medicines');
  $('modes').scrollIntoView({ block: 'start' });
};
$('findPharmacy').onclick = () => {
  mode('directory', null, false, { kind: 'Pharmacy', query: '' });
  $('modes').scrollIntoView({ block: 'start' });
};
$('keepSearch').onsubmit = (event) => {
  event.preventDefault();
  mode('directory', null, false, { kind: $('keepKind').value, query: $('keepQuery').value.trim() });
  $('modes').scrollIntoView({ block: 'start' });
};
const pinMedicine = (name, summary, fill) => {
  medicines.set(name, summary);
  if (fill) {
    const item = { ...fill, service: name, rules: summary };
    const old = basket.findIndex((i) => i.rules && i.service === name);
    if (old >= 0) basket[old] = { ...item, member: basket[old].member };
    else basket.push(item);
    $('scenario').querySelector('[value="-2"]').disabled = false;
    $('scenario').value = '-2';
  }
  mode('results');
  render();
  $('medList').scrollIntoView({ block: 'nearest' });
};
const premiumQuotes = new Map();
let videoData, travelData;
let initialExample = true;
function resetLocation() {
  if ($('stateCoverage')) $('stateCoverage').hidden = true;
  $('county-additions').hidden = true;
  enrolledPlan = null;
  $('offline-area').hidden = true;
  unitPrices.reset();
  $('release-note').hidden = true;
  editor.reset();
  initialExample = true;
  homeZips.clear();
  placeKind = 'prices';
  $('keepSearch').reset();
  closeDirectory();
  $('browseCounties').hidden = true;
  networkPanel = null;
  $('designNetwork').replaceChildren();
  videoData = travelData = null;
  $('travel').replaceChildren();
  $('video').checked = true;
  $('rewards').checked = false;
  $('currentPremiums').open = false;
  $('currentPremiums').hidden = true;
  $('currentPremiums').querySelector('div').replaceChildren();
  $('standardDesigns').open = false;
  $('standardDesigns').hidden = true;
  $('standardDesigns').querySelector('div').replaceChildren();
  showHistorical2026 = false;
  ambetterStandalone = false;
  $('workspace').classList.remove('ambetter-only');
  $('historicalGate').hidden = true;
  benefitQuery.value = '';
  $('prevention').open = $('filing').open = false;
  premiumQuotes.clear();
  resetInputs('hsaTool');
  resetInputs('lineCheck');
  expectedCode = null;
  $('lineCheck').open = $('hsaTool').open = false;
  $('dcSilver').value = '';
  $('dcProposed').checked = false;
  $('dcSilverField').hidden = true;
  $('saveLocal').disabled = true;
  $('sharedStatus').hidden = true;
  $('sharePanel').hidden = true;
  estimatePicker.close();
  $('priorVisits').value = '0';
  $('priceLookup').hidden = true;
  providers.clear();
  networks.clear();
  medicines.clear();
  selected.clear();
  onlySelected = false;
  priced = [];
  basket = [];
  mode('results');
  placesModule?.clear();
  rxModule?.clear();
  if ($('scenario').value === '-2') $('scenario').value = '-1';
  $('scenario').querySelector('[value="-2"]').disabled = true;
  reference = null;
  siteQuote = rateCode = null;
  billLabel = '';
  $('after').checked = false;
  $('metField').open = false;
  for (const id of ['met', 'paid', 'allowed', 'share']) $(id).value = '';
}

let counties = {},
  plans = [],
  area,
  request = 0,
  limit = 12;
const dollars = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
});
const cents = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const amount = (n) => (n == null ? 'Check plan' : dollars.format(n));
const monthly = (n) => (n == null ? 'Unavailable' : cents.format(n / 100));

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function introNote(plan) {
  if (plan?.initialCopays)
    return (
      Object.entries(plan.initialCopays)
        .map(
          ([service, [count, cost]]) =>
            service +
            ' · ' +
            amount(cost) +
            (count === 1 ? ' for the first visit' : ' each for the first ' + count + ' visits') +
            ' per person.',
        )
        .join(' ') + ' Check the plan for shared visit limits.'
    );
  if (plan?.firstPrimaryCopay)
    return 'The first three primary care visits could cost $20 each, including virtual visits. Later visits are subject to the deductible.';
  if (plan?.id === '72545MD0010004')
    return 'The first three primary care and outpatient mental health office visits combined could cost $0 per person. Later visits are subject to the deductible.';
  if (plan?.freeVisits && (plan.id.startsWith('DC27-') || plan.id === '28137MD0370004'))
    return 'The first three qualifying primary care visits could cost $0 per person.';
  if (plan?.freeVisits && (plan.id.startsWith('94506DC') || plan.id.startsWith('90296MD')))
    return plan.freeVisits['Primary care'] === 1
      ? 'One visit per member could cost $0 across primary care, mental health, substance use and children’s eye exams.'
      : 'The first three qualifying visits per member could cost $0 across primary care, mental health and substance use. Other visits may count.';
  if (plan?.earlyCopay)
    return 'The first three primary and urgent care visits combined could cost $30 each per person before the deductible.';
  if (/^(ID27-|38128ID)/.test(plan?.id) && plan.freeVisits)
    return plan.freeVisits['Primary care']
      ? 'The first three primary care visits could cost $0 per person.'
      : 'The first outpatient mental health visit could cost $0 per person.';
  if (plan?.primaryAllowance)
    return plan.primaryAllowance === 1
      ? 'The first primary care visit has a copay before the deductible.'
      : 'The first three primary care visits have a copay before the deductible.';
  if (plan?.id?.startsWith('78124NY') && !plan.nyStandard && plan.beforeDeductibleVisits)
    return 'The first three qualifying primary care and specialist visits combined have a copay before the deductible.';
  if (/^(56184|78124)NY/.test(plan?.id) && plan.freeVisits && !plan.nyStandard)
    return 'The first three primary care visits could cost $0.';
  if (plan?.beforeDeductibleVisits)
    return (
      (plan.beforeDeductibleVisits === 1
        ? 'The first qualifying visit has'
        : 'The first three qualifying visits have') +
      ' a copay before the deductible. Primary care, specialist, mental health and chiropractic visits share this allowance. Other services may count too.' +
      (plan.creditEarlyCopays
        ? ' The Fidelis filing credits these copays toward your deductible. Confirm with the plan.'
        : '')
    );
  if (plan?.nyStandard && plan.freeVisits)
    return 'The first three qualifying primary care and outpatient mental health visits combined could cost $0. Other qualifying visits may count.';
  if (plan?.freeVisits) {
    const count = plan.freeVisits['Primary care'];
    if (plan.links?.['Highmark plan guide'])
      return 'The first three qualifying primary care visits could cost $0 per person.';
    if (plan.id?.startsWith('VT27-'))
      return (
        'Estimated allowance for the first ' +
        count +
        ' qualifying primary care and mental health office visits combined per member at $0' +
        (plan.familyVisitLimit ? ', up to ' + plan.familyVisitLimit + ' visits per family' : '') +
        '. Ask about other visits that share this allowance.'
      );
    return [
      count === 1
        ? 'The first sick visit could cost $0.'
        : count === 2
          ? 'The first two sick visits could cost $0.'
          : '',
      plan.freeVisits['Outpatient mental health']
        ? 'The first two outpatient behavioral health visits could cost $0.'
        : '',
    ]
      .filter(Boolean)
      .join(' ');
  }
  if (!plan?.introVisits) return '';
  return plan.introVisits.length > 1
    ? 'The first three eligible primary care and mental health visits combined cost $5 each. Other qualifying visits can also use this allowance.'
    : 'The first three qualifying primary care visits cost $5 each. Confirm which visits count with the plan.';
}

function metric(label, value) {
  const div = element('div');
  div.append(element('dt', label), element('dd', value));
  return div;
}

function premiumsOnly(p) {
  return (
    !!p &&
    !archive &&
    ((['NJ', 'PA', 'NY', 'ID', 'DC', 'MD'].includes(state.value) && p.ded[0] == null) ||
      (state.value === 'NV' && !Object.keys(p.benefits).length))
  );
}

function estimateAction(plan, featured = false) {
  if (premiumsOnly(plan)) {
    const link = element(
      'a',
      state.value === 'MD'
        ? 'Check benefits at Maryland Health Connection ↗'
        : state.value === 'DC'
          ? 'Check benefits at DC Health Link ↗'
          : state.value === 'ID'
            ? 'Check benefits at Your Health Idaho ↗'
            : state.value === 'NY'
              ? 'Check benefits at NY State of Health ↗'
              : state.value === 'PA'
                ? 'Check benefits at Pennie ↗'
                : state.value === 'NV'
                  ? 'Check benefits at Nevada Health Link ↗'
                  : 'Check benefits at Get Covered New Jersey ↗',
    );
    link.href = exchanges[state.value];
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }
  const manual = ['PA', 'MD'].includes(state.value) && !archive && !Object.keys(plan.benefits).length;
  const btn = element(
    'button',
    featured ? 'Select this plan →' : manual ? 'Enter a copay to estimate costs' : 'Estimate care costs',
    featured ? 'btn secondary estimate-plan' : 'secondary',
  );
  btn.onclick = () => featured ? selectPlan(plan.id) : openBill(plan.id);
  return btn;
}

function premiumEntry(p, premium) {
  const form = element('form');
  form.id = 'quote-' + p.id;
  const example = p.rateExamples?.[initialShopperAge];
  if (memberCount === 1 && example) {
    const [low, high] = example;
    form.append(
      element(
        'p',
        'DC regulator’s rounded monthly example for Kaiser ' +
          p.metal +
          ' at age ' +
          initialShopperAge +
          ' · ' +
          amount(low) +
          (low === high ? '' : '–' + amount(high)) +
          '. Confirm your own rate before comparing.',
        'hint',
      ),
    );
  }
  const label = element('label', 'Monthly household premium before savings ($)');
  const input = element('input');
  Object.assign(input, {
    type: 'number',
    min: '0.01',
    max: '99999.99',
    step: '0.01',
    inputMode: 'decimal',
    required: true,
    placeholder: p.quoteRequired ? 'Quote from Connect for Health Colorado' : 'Quote from DC Health Link',
  });
  if (premium != null) input.value = (premium / 100).toFixed(2);
  label.append(input);
  const submit = element('button', premium == null ? 'Apply quote' : 'Update quote', 'secondary');
  submit.type = 'submit';
  form.append(label, submit);
  function changeQuote(value) {
    if (value == null) premiumQuotes.delete(p.id);
    else premiumQuotes.set(p.id, value);
    render();
    const next = $(form.id);
    if (next) next.querySelector('input').focus();
    else $('leader').scrollIntoView({ block: 'nearest' });
  }
  form.onsubmit = (event) => {
    event.preventDefault();
    changeQuote(Math.round(input.valueAsNumber * 100));
  };
  if (premium != null) {
    const clear = element('button', 'Remove quote', 'secondary');
    clear.type = 'button';
    clear.onclick = () => changeQuote(null);
    form.append(clear);
  }
  return form;
}

const readCents = (id) => ($(id).value === '' ? null : Math.round($(id).valueAsNumber * 100));
function resetInputs(id) {
  for (const field of $(id).querySelectorAll('input')) field.value = '';
}
let projection = null;
function updateHsa(matches, validHousehold) {
  projection = null;
  const output = $('hsaResult');
  const input = {
    deposit: readCents('hsaDeposit') ?? 0,
    employer: readCents('hsaEmployer') ?? 0,
    balance: readCents('hsaBalance') ?? 0,
    rate: readCents('hsaRate'),
  };
  const result = hsaProjection(yearNow, memberCount, input);
  $('hsaLimit').textContent =
    validHousehold && result
      ? yearNow +
        ' ' +
        (memberCount === 1 ? 'self-only' : 'family') +
        ' health savings account (HSA) limit of ' +
        amount(result.limit / 100) +
        ' includes employer deposits.'
      : '';
  if (!validHousehold) {
    output.textContent = 'Check the household details first.';
    return;
  }
  if (!result || $('hsaTool').querySelector('input:invalid')) {
    output.textContent = 'Enter nonnegative amounts with up to two decimal places and a rate from 0 to 100%.';
    return;
  }
  if (!matches.some((row) => row.plan.hsa)) {
    output.textContent = 'No HSA-eligible plans in these results.';
    return;
  }
  if (input.employer > result.limit) {
    output.textContent =
      'Employer contributions exceed the modeled annual limit. Check the amounts before contributing.';
    return;
  }
  if (!input.deposit && !input.employer && !input.balance) {
    output.textContent = 'Enter a contribution or opening balance to see how much care you could pay for.';
    return;
  }
  projection = result;
  output.textContent = [
    result.excess
      ? 'Your contribution is capped at ' +
        cents.format(result.room / 100) +
        ' in this estimate. Check the excess of ' +
        cents.format(result.excess / 100) +
        '.'
      : '',
    result.eligible && result.savings == null
      ? 'Enter a tax rate to estimate federal savings.'
      : result.eligible
        ? cents.format(result.savings / 100) + ' estimated federal income tax savings.'
        : '',
    cents.format(result.available / 100) + ' available for qualifying care on HSA-eligible plans.',
  ]
    .filter(Boolean)
    .join(' ');
}
$('hsaTool').oninput = render;
$('clearHsa').onclick = () => {
  resetInputs('hsaTool');
  render();
};
function hsaNote(plan, care, scenario) {
  if (!projection || !plan.hsa) return '';
  const notes = [];
  if (projection.savings != null && projection.eligible)
    notes.push(cents.format(projection.savings / 100) + ' estimated federal tax savings');
  if (scenario !== -1 && care != null)
    notes.push(
      cents.format(Math.max(0, Math.round(care * 100) - projection.available) / 100) +
        ' left to pay if all care qualifies and you use available HSA funds',
    );
  return notes.length ? 'HSA · ' + notes.join(' · ') : '';
}

let expectedCode = null;
function reviewLine() {
  const output = $('lineResult');
  output.replaceChildren();
  if ($('lineCheck').querySelector('input:invalid')) {
    output.textContent = 'Use amounts from $0 to $100 million with up to two decimal places.';
    return;
  }
  const code = $('lineCode').value.trim();
  if (code && !/^[a-z0-9]{5}$/i.test(code)) {
    output.textContent = 'Use a five-character billing code without modifiers or leave it blank.';
    return;
  }
  const allowed = readCents('lineAllowed');
  const share = readCents('lineShare');
  const combined =
    reference && expectedCode === null && reference.includes('Colonoscopy and upper endoscopy');
  const cost =
    allowed == null || combined || $('visits').valueAsNumber !== 1 ? null : quoteFor(allowed / 100)?.owe;
  const { remaining, notes } = checkLine(
    {
      allowed,
      share,
      code,
      planPaid: readCents('linePlan'),
      deductible: readCents('lineDed'),
      paid: readCents('linePaid') ?? 0,
      balance: readCents('lineBalance'),
    },
    {
      estimate: cost == null ? null : Math.round(cost * 100),
      quoted: combined ? null : readCents('allowed'),
      expectedCode: expectedCode?.replace(/-UC$/, ''),
    },
  );
  if (remaining != null)
    output.append(
      element(
        'p',
        cents.format(remaining / 100) + ' remaining from your EOB share after payments.',
        'applied',
      ),
    );
  if (cost != null)
    output.append(element('p', 'Estimated share at the EOB allowed amount · ' + cents.format(cost)));
  else if (allowed != null)
    output.append(
      element(
        'p',
        combined
          ? 'Choose an individual procedure to compare one EOB line.'
          : $('visits').valueAsNumber === 1
            ? 'The selected benefit could not be priced. You can still check the EOB against the bill.'
            : 'Set the number of services to one to compare the estimate.',
      ),
    );
  if (share == null)
    output.append(element('p', 'Enter your share from the EOB to check the remaining balance.'));
  if (remaining != null && readCents('lineBalance') === remaining)
    output.append(element('p', 'The amount billed matches the remaining share.'));
  if (notes.length) {
    const list = element('ul');
    for (const note of notes) list.append(element('li', note));
    output.append(list);
  }
}
$('lineCheck').oninput = reviewLine;
$('clearLine').onclick = () => {
  resetInputs('lineCheck');
  reviewLine();
};

function addTravel(container, plan) {
  const terms = travelTerms(travelData, plan);
  if (!terms) return;
  const [text, access] = terms;
  const box = element('details');
  box.append(
    element('summary', 'Care away from home' + (access ? ' · ' + access : '')),
    element('p', text),
    element(
      'p',
      'Check the exact location, provider and service with the insurer before scheduling routine care.',
      'small',
    ),
  );
  const source = element(
    'a',
    plan.ibxTravel
      ? 'IBX network chart (PDF)'
      : 'CMS plan filing (ZIP) · ' + plan.id + '-' + (plan.suffix || '01'),
  );
  source.href = plan.ibxTravel || travelData.source;
  if (plan.ibxTravel) {
    const approval = element('a', 'BlueCard preapprovals (PDF)');
    approval.href = plan.ibxTravel.split('#')[0] + '#page=80';
    box.append(approval, ' · ');
  }
  box.append(source);
  container.append(box);
}
function videoDetails(plan, offers, savings, used) {
  const box = element('details');
  box.append(
    element(
      'summary',
      savings
        ? 'Video could save ' + cents.format(savings) + ' this year'
        : '$0 video visits · ' + Object.keys(offers).join(', '),
    ),
  );
  for (const [name, provider] of Object.entries(offers))
    box.append(element('p', name + ' · ' + provider + (used?.includes(name) ? ' · Used in estimate' : '')));
  box.append(
    element(
      'p',
      'Confirm the visit and provider qualify. Regular video appointments, tests and other services can cost more.',
      'small',
    ),
  );
  const benefitSummary =
    plan.virtualCare &&
    (plan.id.slice(5, 7) === 'CO' || ibx(plan) || jefferson(plan)) &&
    !plan.links['Member payment summary'] &&
    plan.links['Summary of benefits'];
  const source = element(
    'a',
    benefitSummary
      ? 'Video benefit source (PDF)'
      : plan.links['UPMC plan guide']
        ? 'UPMC plan guide · pages 24–27 and 35'
        : plan.links['Member payment summary']
          ? 'Select Health member payment summary (PDF)'
          : plan.virtualCare && plan.links['Plan contract']
            ? 'Plan contract (PDF)'
            : plan.virtualCare
              ? 'Highmark Virtual Choice benefits (PDF)'
              : 'CMS benefits file (ZIP) · ' + plan.id + '-' + (plan.suffix || '01'),
  );
  source.href = plan.virtualCare
    ? benefitSummary ||
      plan.links['UPMC plan guide'] ||
      plan.links['Member payment summary'] ||
      plan.links['Plan contract'] ||
      plan.links['Highmark plan guide']
    : videoData.source;
  box.append(source);
  return box;
}
function rewardDetails(offer) {
  const box = element('details');
  const value = offer.estimated ? 'estimated ' : 'up to ';
  box.append(
    element(
      'summary',
      offer.name +
        ' · ' +
        value +
        amount(offer.potential) +
        ' for ' +
        offer.adults +
        (offer.adults === 1 ? ' adult' : ' adults'),
    ),
  );
  box.append(element('p', offer.detail, 'small'));
  for (const [title, url] of [
    ['Program details', offer.source],
    ['Terms', offer.terms],
  ]) {
    if (!url) continue;
    const a = element('a', title + ' ↗');
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    box.append(a);
  }
  return box;
}
function premiumBasis() {
  if (yearNow === 2026) return 'Historical 2026 premium';
  return {
    RI: 'Estimated premium from rounded state examples and federal age factors',
    OR: 'Estimated premium from Oregon’s age-40 examples and state age factors',
    ID: 'Estimated premium from Idaho’s age-40 rates and age factors or insurer schedules',
    NY: 'Filed household rate · County availability provisional',
  }[state.value];
}

function compareChoice(p, style = 'check') {
  const check = element('input');
  check.type = 'checkbox';
  check.dataset.compareId = p.id;
  check.checked = selected.has(p.id);
  check.setAttribute('aria-label', 'Compare ' + p.name);
  const label = element('label', null, style);
  label.append(check, 'Compare');
  check.onchange = () => {
    if (check.checked) selected.add(p.id);
    else selected.delete(p.id);
    for (const box of document.querySelectorAll('[data-compare-id]'))
      if (box.dataset.compareId === p.id) box.checked = check.checked;
    if (!selected.size) onlySelected = false;
    if (onlySelected) render();
    else showSelections();
  };
  return label;
}

function card(
  {
    plan: p,
    range,
    premium,
    care,
    total,
    ded,
    max,
    discount,
    group,
    breakdown,
    careRange,
    needsTier,
    tierIndependent,
    reward,
    videoSavings,
    videoServices,
  },
  scenario, scale, featured = false,
) {
  const article = element('div', null, 'catalog-fields');
  const meta = [
    p.issuer,
    p.metal,
    p.type,
    premiumBasis(),
    p.coloradoOption && 'Colorado Option',
    p.designatedNetwork && 'Designated Network rates',
    dakotaBlue(p) && 'Tier 1 Preferred rates',
    jefferson(p) && p.type === 'HMO' && 'Tier 1 Enhanced rates',
    ibx(p) && p.network === 'Keystone HMO Proactive' && 'Tier 1 Preferred rates',
    (p.rateExamples || p.quoteRequired) &&
      premium != null &&
      (premiumQuotes.has(p.id)
        ? 'Your premium quote'
        : 'Proposed premium estimate · Kaiser’s 2027 rate filing'),
    p.hsa && 'HSA eligible',
  ].filter(Boolean);
  if (discount || p.suffix)
    article.append(
      element(
        'p',
        [
          discount && monthly(discount) + ' monthly savings applied',
          p.suffix && 'Silver ' + { '04': 73, '05': 87, '06': 94 }[p.suffix] + ' savings',
        ]
          .filter(Boolean)
          .join(' · '),
        'applied',
      ),
    );
  const metrics = element('dl', null, 'metrics');
  metrics.append(
    metric(
      careRange && premium != null ? 'Annual range before rewards' : 'Annual estimate',
      careRange && premium != null
        ? careRange.map((cost) => cents.format((premium * 12) / 100 + cost)).join(' – ')
        : total == null
          ? premium == null
            ? 'Quote needed'
            : 'Care costs incomplete'
          : amount(total / 100),
    ),
    metric(
      p.rateExamples && !premiumQuotes.has(p.id) && premium != null
        ? 'Estimated premium / month'
        : premiumQuotes.has(p.id)
          ? 'Your quote / month'
          : 'Premium / month',
      premium == null ? 'Quote needed' : monthly(premium),
    ),
    ...(householdCosts && total!=null && !careRange ? [metric(householdCosts.partial?'Partial household year':'Household year',cents.format(total/100+householdCosts.extra))] : []),
    metric(group ? 'Family medical deductible' : 'Medical deductible', amount(ded)),
    metric(group ? 'Family out-of-pocket limit' : 'Out-of-pocket limit', amount(max)),
  );
  article.prepend(metrics);
  if (p.blueRetail && medicines.size) article.append(element('p', pharmacyNote(p), 'small'));
  for (const [label, listings] of networks) {
    const category = providers.get(label);
    if (category !== false && category !== 'preferred') continue;
    const tier = listings.get(p.id);
    const status = !listings.has(p.id)
      ? category === 'preferred'
        ? 'Preferred status unverified'
        : 'Network data not available for this state at this pharmacy'
      : { p: 'Preferred pharmacy', n: 'Non-preferred pharmacy', '?': 'Conflicting pharmacy tiers' }[tier] ||
        'Pharmacy listed · tier unknown';
    article.append(
      element(
        'p',
        status + ' · ' + label.split(' · ').slice(0, 2).join(' · '),
        tier === 'p' ? 'applied' : 'small',
      ),
    );
  }
  const planInfo = element('div', null, 'planInfo');
  addTravel(planInfo, p);
  const offers = videoVisits(videoData, p);
  if (offers) article.append(videoDetails(p, offers, videoSavings, videoServices));
  if (reward) {
    if (reward.credit)
      article.append(
        element(
          'p',
          monthly(total + reward.credit) +
            ' before rewards − ' +
            monthly(reward.credit) +
            ' estimated rewards',
          'small',
        ),
      );
    article.append(rewardDetails(reward));
  }
  const illustration = hsaNote(p, care, scenario);
  if (illustration) article.append(element('p', illustration, 'small'));
  if (premiumsOnly(p))
    article.append(
      element(
        'p',
        p.missingReduction
          ? 'Premium only. Reduced Silver benefits need confirmation with the insurer.'
          : state.value === 'NV'
            ? 'Visit costs unavailable. Confirm benefits and limits with the insurer.'
            : 'Premium only. Check the plan documents for benefits and limits.',
        'small',
      ),
    );
  if (introNote(p)) article.append(element('p', introNote(p), 'small'));
  if (group) {
    const person = familyThresholds(p, 0);
    const cap = person.max.includes(null) ? null : person.max.reduce((a, b) => a + b, 0);
    article.append(
      element(
        'p',
        'Per member · Medical deductible ' + amount(person.ded[0]) + ' · Out-of-pocket limit ' + amount(cap),
        'small',
      ),
    );
    if (
      (p.localId || p.id.startsWith('38128ID') || p.links?.['UPMC plan guide']) &&
      person.ded[0] === group.ded[0] &&
      group.ded[0] > 0
    )
      article.append(
        element(
          'p',
          'For services subject to the deductible, the family must meet the entire family deductible before the plan pays.',
          'small',
        ),
      );
    if (breakdown) article.append(element('p', 'Estimated care · ' + breakdown, 'small'));
    if (group.ded.length === 2)
      article.append(
        element(
          'p',
          'Drug deductible · ' + amount(person.ded[1]) + ' per member · ' + amount(group.ded[1]) + ' family',
          'small',
        ),
      );
  }
  for (const [name, summary] of medicines) {
    const line = element('p', name + ' · ', 'small');
    const entries = summary.get(p.id);
    if (!entries)
      line.append(
        p.ibxPharmacy
          ? 'Coverage unverified · IBX data includes January 2027 changes only.'
          : 'Coverage unverified',
      );
    else
      for (const [tier, flags, note] of entries) {
        if (tier === 'Not covered') {
          line.append(element('strong', tier, 'flag excluded'));
          if (note) line.append(' · ' + note);
          continue;
        }
        const key = tierDirectory(p, entries);
        const picked = key && basket.find((item) => item.rules && item.service === name)?.ncTiers?.[key];
        line.append(
          (picked
            ? (key === 'RxCore' ? '' : 'Essential ') + key + ' · Tier ' + picked + ' (your selection)'
            : displayDrugTier(tier)) + ' ',
        );
        for (const [i, text] of ['Preapproval required', 'Step therapy', 'Quantity limit'].entries())
          if (flags[i] === '1') line.append(element('span', text, 'flag'));
        if (flags[0] === '?' && note?.includes('Preapproval if step not met')) {
          line.append(element('span', 'Preapproval if step not met', 'flag'));
        } else if (flags[0] === '?' && note?.startsWith('Age-based preapproval · ')) {
          line.append(element('span', 'Age-based preapproval', 'flag'));
        } else if (flags[0] === '?' && note?.includes('Preapproval required for new starts'))
          line.append(element('span', 'Preapproval for new starts', 'flag'));
        else if (flags.includes('?')) line.append('Check restrictions');
        if (note && !picked) line.append(' · ' + note.replace(/^Age-based preapproval · /, ''));
      }
    article.append(line);
  }
  if (scenario === -2 && basket.some((item) => item.localRates)) {
    const lines = careRows(basket).map(row => row.item)
      .filter((i) => i.localRates)
      .map((i) => {
        const match = i.localRates.get(p.id);
        if (i.siteQuote) return i.siteQuote.name + ' · ' + i.siteQuote.code + ' · ' +
          (match ? match.carrier + ' · ' + cents.format(match.amount) + ' per visit'
            : 'Provider price unverified for this plan. Using ' + cents.format(i.allowed) + ' per visit as a benchmark.');
        return (
          (i.label || i.service) +
          (i.nonlocal ? ' · Nonlocal ' : ' · ') +
          (match ? match.carrier + ' ' + cents.format(match.amount) : cents.format(i.allowed) + ' benchmark')
        );
      });
    article.append(element('p', lines.join(' · '), 'hint'));
  }
  if (scenario === -2) {
    const services = new Set(basket.filter((item) => !item.rules).map((item) => item.service));
    const scheduled = new Set([...services].filter(scheduledService));
    if (scheduled.size) {
      const matches = element('div');
      article.append(matches);
      approvalNotes(matches, p, scheduled, true);
    }
    for (const service of services) {
      const info = p.limits?.[service];
      if (info) article.append(element('p', service + ' · ' + limitNote(info), 'small'));
    }
    article.append(
      element(
        'p',
        careRange
          ? 'Your care · ' +
              careRange.map((cost) => cents.format(cost)).join(' to ') +
              '. Confirm the drug tier in Check prescriptions to narrow this range. Excluded from ranking.'
          : needsTier
            ? 'Too many possible tier combinations. Confirm a drug tier in Check prescriptions to compare annual costs.'
            : care == null
              ? 'Check plan rules for your care.'
              : 'Your care · ' +
                amount(care) +
                (tierIndependent ? ' · Same annual cost across possible drug tiers.' : ''),
        'small',
      ),
    );
  }
  if (scenario >= 0)
    article.append(
      element(
        'p',
        care == null ? 'Care example unavailable for this plan.' : 'Example care cost · ' + amount(care),
        'small',
      ),
    );
  if (p.rateExamples || p.quoteRequired) article.append(premiumEntry(p, premiumQuotes.get(p.id)));
  else if (premium == null)
    article.append(
      element(
        'p',
        'No matching premium for this rating area. Verify availability and price with the marketplace.',
        'small',
      ),
    );
  const details = element('details');
  details.append(
    element('summary', 'Benefits and network'),
    element('p', p.network || 'Check network with insurer'),
    element('p', planIdLabel(p) + ' · Specialist referral required? ' + p.referral, 'small'),
  );
  if (p.includes?.length) {
    details.append(
      element('strong', 'Other covered benefits'),
      element('p', p.includes.join(' · '), 'small'),
      element(
        'p',
        'Check the plan document for eligibility, cost sharing, annual limits and exclusions.',
        'hint',
      ),
    );
    const chosen = $('includes').value;
    const highlights = p.includes.filter((name) => name === chosen || (rareBenefits.has(name) && !chosen));
    if (highlights.length)
      article.append(element('p', highlights.slice(0, 3).join(' · ') + ' · Check limits', 'applied'));
  }
  const approval = element('div');
  details.append(approval);
  details.addEventListener('toggle', () => {
    if (details.open) approvalNotes(approval, p);
  });
  addServiceNotes(details, p);
  if (p.rating)
    details.append(
      element(
        'p',
        'CMS quality rating · ' +
          p.rating +
          '/5 for this insurer’s ' +
          p.type +
          ' group in ' +
          state.value +
          '. This rating can cover several plans.',
      ),
    );
  const benefits = element('dl');
  if (!group && p.ded.length === 2) benefits.append(metric('Separate drug deductible', amount(p.ded[1])));
  if (p.max.length === 2) {
    benefits.append(
      metric(
        group ? 'Family medical / drug limits' : 'Medical / drug limits',
        (group ?? p).max.map(amount).join(' / '),
      ),
    );
    if (group)
      benefits.append(
        metric('Per member medical / drug limits', familyThresholds(p, 0).max.map(amount).join(' / ')),
      );
  }
  addBenefitRows(benefits, p);
  details.append(
    benefits,
    element(
      'p',
      p.links
        ? 'First in-network tier. Visit limits and exceptions may apply. Review the plan documents.'
        : 'Confirm visit copays, prescriptions and providers with the insurer.',
      'hint',
    ),
  );
  addPlanLinks(details, p);
  planInfo.append(details);
  if (p.claims) {
    const evidence = element('details');
    evidence.append(element('summary', 'Claims and appeals'));
    for (const [key, label] of [
      ['denied', 'In-network claims denied'],
      ['internal', 'Internal claim appeals overturned'],
      ['external', 'External claim appeals overturned'],
    ]) {
      if (!p.claims[key]) continue;
      const [num, den] = p.claims[key];
      evidence.append(
        element(
          'p',
          label +
            ' · ' +
            ((100 * num) / den).toFixed(1) +
            '% (' +
            num.toLocaleString() +
            ' of ' +
            den.toLocaleString() +
            ')',
        ),
      );
    }
    evidence.append(
      element(
        'p',
        'Historical insurer totals from the 2027 CMS transparency file. Denials include processing errors and may later be paid. These figures cannot predict your claim. Missing counts may be suppressed or unavailable.',
        'hint',
      ),
    );
    if (p.claims.policy) {
      const link = element('a', 'Insurer claims policy ↗');
      link.href = p.claims.policy;
      evidence.append(link);
    }
    planInfo.append(evidence);
  }
  article.append(planInfo);
  const actions = element('div', null, 'actions');

  actions.append(estimateAction(p));
  const find = element('button', 'Find care', 'secondary');
  find.setAttribute('aria-label', 'Find care for ' + p.name);
  find.onclick = () => {
    mode('directory', p);
    $('modes').scrollIntoView({ block: 'start' });
  };
  actions.append(find);
  article.append(actions);
  if (featured) return article;
  const row = element('template');
  row.innerHTML = planListing({
    name: p.name, meta: '', sortMonthly: $('sort').value === 'premium',
    monthly: premium == null ? null : premium / 100, care,
    annualOnly: scenario === -1, annual: total == null ? null : total / 100,
    range: scale.bar(range),
  });
  const listing = row.content.firstElementChild;
  const overview = listing.querySelector('summary > div');
  const highlight = p.includes?.find(name => name === $('includes').value || rareBenefits.has(name));
  const badges = [
    p.rating && 'CMS group rating · ' + p.rating + '/5',
    discount && 'Premium savings · ' + monthly(discount) + '/mo',
    videoSavings && 'Video could save ' + amount(videoSavings),
    p.missingReduction && 'Check Silver savings',
  ];
  for (const badge of badges.filter(Boolean)) overview.append(' ', element('span', badge, 'tag'));
  const benefit = reward?.credit ? reward.name + ' · −' + monthly(reward.credit) + ' estimated' :
    highlight ? highlight + ' · Check limits' : offers ? '$0 video visits · Check eligibility' : '';
  if (benefit) overview.append(element('span', benefit, 'benefit-label'));
  listing.querySelector('.small.muted').textContent = meta.join(' · ');
  listing.querySelector('.body').append(article);
  if (p.rateExamples || p.quoteRequired) listing.querySelector('details').open = true;
  if (!premiumsOnly(p)) {
    const select = element('button', 'Select', 'plan-row-select');
    select.type = 'button';
    select.setAttribute('aria-label', 'Select · ' + p.name);
    select.onclick = () => selectPlan(p.id);
    listing.prepend(select);
  }
  listing.prepend(compareChoice(p).querySelector('input'));
  return listing;
}

function hide(message) {
  $('findPharmacy').hidden = true;
  $('saveLocal').disabled = true;
  ambetterStandalone = false;
  $('workspace').classList.remove('ambetter-only');
  $('workspace').hidden = true;
  $('historicalGate').hidden = true;
  $('status').textContent = message;
  $('cards').replaceChildren();
}

let showHistorical2026 = false;
function is2027EstimateFirst(year = currentSupplement() ? 2027 : states[state.value]?.[1]) {
  return (
    year === 2026 &&
    !archive &&
    !hasSupplement(state.value) &&
    (!$('currentPremiums').hidden || !$('standardDesigns').hidden)
  );
}
function syncHistoricalGate(year) {
  const gated = is2027EstimateFirst(year);
  $('historicalGate').hidden = !gated;
  if (!gated) return false;
  $('toggleHistorical').textContent = showHistorical2026
    ? 'Hide 2026 plans'
    : 'Show 2026 plans (last year, for reference)';
  $('toggleHistorical').setAttribute('aria-expanded', String(showHistorical2026));
  return !showHistorical2026;
}

let rareBenefits = new Set();
let memberCount = 1;
let customSize = false;
function render() {
  if (!plans.length) return;
  homeZips.refresh();
  const postal = $('zipField').hidden ? '' : zip.value.trim();
  updateAddress();
  if (!$('zipField').hidden && !/^\d{5}$/.test(postal))
    return hide('Enter your five-digit ZIP to check local plans and prices.');
  if (typeof area !== 'string' && !area[postal] && !area[postal.slice(0, 3)])
    return hide('This ZIP is outside the published rating areas. Check the county and ZIP.');
  const scenario = +$('scenario').value;
  yearNow = currentSupplement() ? 2027 : states[state.value][1];
  const family = !['NY', 'VT'].includes(state.value);
  $('tierField').hidden = family;
  const dc = state.value === 'DC' && yearNow === 2027;
  $('dcProposedField').hidden = !dc;
  const colorado = state.value === 'CO' && yearNow === 2027;
  $('dcSilverField').hidden = !dc && !colorado;
  if (dc || colorado) {
    $('silverSource').textContent =
      'Silver benefits confirmed by ' + (dc ? 'DC Health Link' : 'Connect for Health Colorado');
    $('silverCarrier').textContent = dc ? 'Kaiser' : 'Select Health';
  }
  const federal = !colorado && yearNow === 2027 && !isOregon() && state.value !== 'NY' && !dc;
  $('household').querySelector('summary').textContent = 'Marketplace savings';
  const vermont = state.value === 'VT' && !archive;
  $('household').hidden = !federal;
  $('coveredField').hidden = false;
  $('adultField').hidden = true;
  age.min = '0';
  $('sizeField').hidden = $('incomeFields').hidden = !federal;
  $('householdDemo').hidden = !family || $('coveredAges').value !== '40' || !!$('income').value || customSize;
  $('profiles').hidden = !family || $('presets').hidden;
  $('householdInputs').classList.toggle('single', !federal);
  $('tierNote').hidden = family;
  if (vermont) $('household').querySelector('summary').textContent = 'Household savings';
  const others =
    $('ages').value.trim()
      ? $('ages')
          .value.split(',')
          .map((x) => (/^\s*\d{1,3}\s*$/.test(x) ? Number(x) : NaN))
      : [];
  const everyone = [age.valueAsNumber, ...others];
  const familySize = customSize && $('size').value ? +$('size').value : everyone.length;
  const screeningIncome = federal ? $('income').value : '';
  const { shoppers, extra, partial, members: individuals, records } = household.draw(
    everyone, state.value, postal, screeningIncome, familySize, familySize, county.value,
  );
  const person = editor.draw(individuals, records, yearNow, federal);
  workplaceMember = person?.coverage === 'workplace';
  const coveragePanel = $('coverageMembers');
  $('workspace').classList.toggle('at-work', workplaceMember);
  if (workplaceMember) {
    if (coveragePanel.parentNode !== $('workspace')) $('toolBar').after(coveragePanel);
    for (const row of coveragePanel.querySelectorAll('[data-person]'))
      row.hidden = row.dataset.person !== String(person.i);
  } else if (coveragePanel.parentNode === $('workspace')) {
    $('member-programs').before(coveragePanel);
    coveragePanel.hidden = false;
  }
  const ages = shoppers.map(p=>p.age);
  initialShopperAge=ages[0];
  const noShoppers = !ages.length;
  const mixed=everyone.length!==ages.length;
  if(mixed && yearNow!==2027) $('coverageMembers').insertAdjacentHTML("beforeend",'<p class="hint">2027 costs cannot be combined with an earlier Marketplace year.</p>');
  householdCosts = mixed && yearNow===2027 ? {extra,partial} : null;
  $('results').classList.toggle('no-enrollees',noShoppers);
  if (starterLines && (restoring || starterLines.length !== basket.length ||
      starterLines.some(({ line, qty }, i) => line !== basket[i] || qty !== line.qty || line.member !== 0))) {
    starterLines = null;
  }
  // Preserve the original person's index when another member switches coverage.
  const enrolled=shoppers.map(p=>p.i);
  if (!starterLines && family && priorEnrollees && everyone.every(a=>Number.isInteger(a)&&a>=0&&a<=120) && !restoring) {
    for (const item of basket) {
      const original=item.householdIndex ?? priorEnrollees[item.member??0];
      if(original==null) continue;
      const next=enrolled.indexOf(original);
      if(next===-1){item.householdIndex=original;item.member=999;}
      else {item.member=next;delete item.householdIndex;}
    }
  }
  if(everyone.every(a=>Number.isInteger(a)&&a>=0&&a<=120)) priorEnrollees=family?enrolled:null;
  const tier = family ? 0 : +$('tier').value;
  const extended = tier === 4 || tier === 7;
  $('dependentsField').hidden = !extended;
  const adults = tier === 1 || tier >= 5 ? 2 : 1;
  const dependents = extended
    ? $('dependents').validity.valid
      ? +$('dependents').value
      : 3
    : [0, 0, 1, 2, 3, 1, 2, 3][tier];
  memberCount = family ? ages.length : noShoppers ? 0 : adults + dependents;
  const householdSize = family ? everyone.length : everyone.length-ages.length+Math.max(ages.length,memberCount);
  const members = family
    ? ages.map((a, i) => 'Person ' + (shoppers[i].i + 1) + ' · age ' + (Number.isInteger(a) ? a : '?'))
    : Array.from({ length: memberCount }, (_, i) =>
        i < adults ? 'Adult ' + (i + 1) : 'Dependent ' + (i - adults + 1),
      );
  const picker = $('careMember');
  const selectedMember = picker.selectedIndex;
  $('careMemberField').hidden = memberCount < 2;
  picker.replaceChildren(...members.map((name, i) => new Option(name, i)));
  picker.selectedIndex = selectedMember >= 0 && selectedMember < memberCount ? selectedMember : 0;
  const invalidAge =
    !age.validity.valid || (!family && memberCount < ages.length) ||
    (extended && !$('dependents').validity.valid) || everyone.some((n) => !Number.isInteger(n) || n > 120);
  if (!customSize && !invalidAge && document.activeElement !== $('size'))
    $('size').value = householdSize;
  const size = $('size').value ? Number($('size').value) : householdSize;
  const california = state.value === 'CA' && !archive;
  $('aidLabel').textContent =
    state.value === 'MD'
      ? 'Estimate federal and Maryland savings'
      : vermont
        ? 'Estimate federal and Vermont savings'
        : california
          ? 'Estimate federal and California savings'
          : state.value === 'RI'
            ? 'Estimate federal and Rhode Island savings'
            : 'Estimate federal savings';
  $('aid').closest('label').hidden = !federal;
  const seniorShopper=ages.some(a=>a>=65);
  const useAid = federal && $('aid').checked && !seniorShopper && !noShoppers;
  $('size').placeholder = invalidAge ? '' : String(householdSize);
  const invalidSize = federal && !invalidAge &&
    (!Number.isInteger(size) || size < householdSize || size > 99 || !$('size').validity.valid);
  const invalidIncome = useAid && (!$('income').value || !$('income').validity.valid);
  const invalidAid = invalidSize || invalidIncome;
  $('babyGuide').hidden = scenario !== 0;
  let local =
    invalidAge || invalidAid || noShoppers ? [] : localPlans(plans, area, postal, ages, scenario, +$('tier').value);
  if (dc || colorado)
    local = local.map((row) => {
      const premium =
        premiumQuotes.get(row.plan.id) ??
        (dc && $('dcProposed').checked ? premiumFor(row.plan.proposedRates, ages) : null);
      const current =
        premium == null
          ? row
          : { ...row, premium, total: row.care == null ? null : premium * 12 + row.care * 100 };
      if (!$('dcSilver').value || row.plan.metal !== 'Silver') return current;
      if (colorado && !row.plan.variants) current.plan = { ...row.plan, unverifiedCSR: true };
      return applySavings(current, { credit: 0, variant: $('dcSilver').value }, scenario);
    });
  const help =
    useAid && !invalidAid && !invalidAge
      ? federal2027(local, state.value, size, Number($('income').value), ages)
      : null;
  const message =
    extended && !$('dependents').validity.valid
      ? 'Enter a whole number of dependents from 3 to 99.'
      : invalidAge
        ? !age.validity.valid
          ? 'Enter a whole age from 0 to 120 first. Separate other ages with commas.'
          : !family && memberCount < ages.length ? 'Choose a plan tier for everyone shopping for Marketplace coverage.'
          : 'Enter whole ages from 0 to 120, separated by commas.'
        : invalidAid
          ? invalidIncome
            ? 'Enter annual income of $0 or more to estimate savings.'
            : 'Household size must be a whole number from ' + householdSize + ' to 99, including everyone in the household.'
          : seniorShopper ? 'Full Marketplace prices shown. Eligibility for premium-free Part A can prevent savings.'
          : !useAid
            ? ''
            : !help
              ? 'No federal savings applied. Check eligibility and coverage options with the marketplace.'
              : 'Estimated federal credit up to ' +
                monthly(help.credit) +
                '/month.' +
                (state.value === 'RI'
                  ? (help.stateCredit
                      ? ' Up to ' + monthly(help.stateCredit) + '/month in Rhode Island assistance (RIMAP).'
                      : '') +
                    (help.percent > 400
                      ? ' Income must be the only reason federal credits are unavailable.'
                      : '') +
                    ' Assumes the full premium qualifies and no other assistance applies.'
                  : '') +
                (california
                  ? (help.stateCredit
                      ? ' Up to ' + monthly(help.stateCredit) + '/month in additional California assistance.'
                      : '') +
                    ' Assumes the entire premium qualifies. Confirm the final amount with Covered California.'
                  : '') +
                (vermont
                  ? (help.stateCredit
                      ? ' Up to ' +
                        monthly(help.stateCredit) +
                        '/month in Vermont Premium Assistance after federal credits.'
                      : '') +
                    ' Assumes the full premium qualifies. Check final amounts and Enhanced Silver eligibility with Vermont Health Connect. Only Silver 87 and 94 reductions are modeled.'
                  : '') +
                (state.value === 'MD'
                  ? (help.stateCredit
                      ? ' Up to ' + monthly(help.stateCredit) + '/month in Maryland Premium Assistance.'
                      : '') +
                    ' Assumes the full premium qualifies. Extra savings for ages 18–37 are estimated only for single-person households. Confirm eligibility with Maryland Health Connection.'
                  : '') +
                (state.value === 'ID'
                  ? ' Assumes the full premium qualifies. Confirm savings and eligibility with Your Health Idaho.'
                  : '') +
                (state.value === 'PA'
                  ? ' Assumes the full premium qualifies. Confirm savings and local availability with Pennie.'
                  : '') +
                (state.value === 'NV'
                  ? ' Assumes the full premium qualifies. Confirm the amount at Nevada Health Link.'
                  : '') +
                (state.value === 'NJ'
                  ? ' Assumes the full premium qualifies. New Jersey Health Plan Savings are separate and may lower your cost further.'
                  : '') +
                (help.variant
                  ? ' Silver plans include estimated cost-sharing reductions where verified.'
                  : '') +
                (help.percent <= 138 ? ' Check Medicaid eligibility before relying on these prices.' : '');
  const error = invalidAge || invalidAid;
  $('householdError').hidden = !error;
  $('householdError').textContent = error ? message : '';
  $('coveredAges').setAttribute('aria-invalid', String(family && invalidAge));
  age.setAttribute('aria-invalid', String(!family && !age.validity.valid));
  $('size').setAttribute('aria-invalid', String(invalidSize));
  $('income').setAttribute('aria-invalid', String(invalidIncome));
  $('savings').hidden = error || !message;
  $('savings').textContent = error ? '' : message;
  if (help) local = local.map((row) => applySavings(row, help, scenario));
  const pharmacies = [...networks]
    .filter(([label]) => [false, 'preferred'].includes(providers.get(label)))
    .map(([, listings]) => listings);
  if (pharmacies.length) local = local.map((row) => pharmacyPricing(row, pharmacies));
  if (restoring && !readyToDisplay) {
    priced = local;
    return;
  }
  if (memberCount > 1) local = local.map(familyRow);
  $('videoOption').hidden = !local.some((row) => videoVisits(videoData, row.plan));
  for (const item of basket) {
    if (item.visitRates) item.localRates = item.visitRates(postal);
  }
  const careItems = careRows(basket);
  const stale = basket.some((item) => item.member >= memberCount);
  $('assignment').textContent =
    scenario === -2 && stale
      ? 'Someone was removed. Choose who needs each unassigned service to restore annual estimates.'
      : '';
  if (scenario === -2) {
    const items = careItems.flatMap(({ item }) =>
      Array(item.qty).fill(item.rules ? { ...item, memberAge: ages[item.member ?? 0] } : item),
    );
    local = local.map((row) => {
      const { result, videoSavings, videoServices, careRange, needsTier, tierIndependent } = annualComparison(
        row.plan,
        items,
        memberCount,
        $('video').checked ? videoVisits(videoData, row.plan) : null,
      );
      const care = result?.owe ?? null;
      const spending = new Map();
      if (result?.parts && memberCount > 1)
        result.parts.forEach((part, i) => {
          const who = items[i].member ?? 0;
          spending.set(who, (spending.get(who) ?? 0) + part.owe);
        });
      return {
        ...row,
        videoSavings,
        videoServices,
        careRange,
        needsTier,
        tierIndependent,
        breakdown: [...spending].map(([i, cost]) => members[i] + ' ' + cents.format(cost)).join(' · '),
        care,
        total: care == null || row.premium == null ? null : row.premium * 12 + Math.round(care * 100),
      };
    });
  }
  $('reward-settings').hidden = !$('rewards').checked;
  $('caps').hidden = !rewardModel.customRewards;
  local = local.map(row => withRewards(row, state.value, yearNow, ages, $('rewards').checked,
    rewardModel.customRewards ? rewardModel.caps[rewardKey(row.plan)] || 0 : Infinity));
  const offers = new Map();
  let eligiblePlans = 0;
  for (const { reward } of local) {
    if (!reward) continue;
    eligiblePlans++;
    offers.set(reward.detail, reward);
  }
  $('rewardOption').hidden = !offers.size;
  $('rewardHint').textContent =
    'Program estimates for ' +
    eligiblePlans +
    ' of ' +
    local.length +
    ' plans. Assumes full participation. Bills stay the same.';
  $('rewardSources').replaceChildren(...Array.from(offers.values(), rewardDetails));
  if (
    shared &&
    shared.state === state.value &&
    shared.county === county.value &&
    shared.year === yearNow &&
    local.length
  ) {
    const choices = new Set(shared.picks);
    selected = new Set(
      local
        .filter((row) => choices.has(row.plan.id) || choices.has(row.plan.previousId))
        .map((row) => row.plan.id),
    );
    onlySelected = selected.size > 0;
    limit = Math.max(12, selected.size);
    $('sharedStatus').hidden = false;
    $('sharedStatus').textContent = selected.size
      ? 'Opened ' +
        selected.size +
        ' of ' +
        choices.size +
        ' shared plans. Prices use the details on this device.'
      : 'None of the shared plans match this location. Showing local plans instead.';
    if (selected.size) showHistorical2026 = true;
    shared = null;
  }
  if (restoring) showHistorical2026 = true;
  priced = local;
  const hideFor2027First = syncHistoricalGate(yearNow) && !workplaceMember;
  if (!hideFor2027First) {
    ambetterStandalone = false;
    $('workspace').classList.remove('ambetter-only');
  }
  $('workspace').hidden = hideFor2027First && !ambetterStandalone;
  $('findPharmacy').hidden = hideFor2027First;
  $('saveLocal').disabled = hideFor2027First || (!local.length && !noShoppers) || restoring || error;
  $('modes').querySelector('button').title = 'Compare ' + yearNow + ' plans';
  $('expectedTitle').textContent = 'Expected care in ' + yearNow;
  $('scenarioChoices').hidden = $('presets').hidden;
  $('custom').hidden = !plans.some((p) => Object.keys(p.benefits).length);

  $('quickStatus').textContent = '';
  $('itemCount').hidden = scenario !== -2;
  $('itemCount').textContent = careItems.length;
  const labels = new Set(basket.map(line => line.example));
  const label = labels.size === 1 && basket[0]?.example || 'Custom care';
  $('care-summary').textContent = scenario >= 0 ? $('scenario').selectedOptions[0].text :
    careSummary(label, scenario === -2 ? careItems.length : 0);
  for (const button of $('quickCare').querySelectorAll('[data-starter]')) {
    const included = scenario === -2 && basket.some(item => item.example === button.dataset.starter);
    button.setAttribute('aria-pressed', String(included));
  }
  $('basket').hidden = scenario !== -2;
  $('basket').replaceChildren();
  for (const [i, { item, sources }] of careItems.entries()) {
    // A manual edit replaces only the corresponding example lines.
    function detach() {
      const index = basket.indexOf(sources[0]);
      basket = basket.filter(line => !sources.includes(line));
      delete item.example;
      basket.splice(index, 0, item);
      return index;
    }
    const line = element('div', null, 'small');
    const remove = element('button', 'Remove', 'secondary');
    remove.onclick = () => {
      basket = basket.filter(line => !sources.includes(line));
      if (!basket.length) {
        $('scenario').value = '-1';
        $('scenario').querySelector('[value="-2"]').disabled = true;
      }
      render();
    };
    const step = element('template');
    step.innerHTML = quantityControl({ id: i, name: item.service, count: item.qty, minimum: 1, maximum: 365 });
    const counter = step.content.firstElementChild;
    for (const button of counter.querySelectorAll('button')) {
      button.onclick = () => {
        const delta = Number(button.dataset.step);
        detach();
        item.qty += delta;
        render();
        $('basket').children[i].querySelector('[data-step="' + delta + '"]')?.focus({ preventScroll: true });
      };
    }
    const description = element('span');
    description.append(
      item.qty +
        (item.rules ? ' fills of ' : ' × ') +
        item.service +
        (item.label ? ' · ' + item.label.split(' · ')[0] : '') +
        (item.nonlocal ? ' · nonlocal sample ' : item.localRates ? ' · fallback ' : ' at ') +
        cents.format(item.allowed) +
        (item.benchmark
          ? ' (CMS estimate' +
            (item.pricingUnit
              ? ' · ' +
                item.units +
                ' ' +
                { ML: 'mL', GM: 'g', tablet: 'tablets', capsule: 'capsules' }[item.pricingUnit] +
                ' per fill'
              : '') +
            ')'
          : '') +
        (item.ncTiers
          ? Object.entries(item.ncTiers)
              .map(([key, tier]) => (key === 'RxCore' ? ' · ' : ' · Essential ') + key + ' tier ' + tier)
              .join('')
          : '') +
        (item.reference ? ' (' + item.reference + ')' : '') +
        ' ',
    );
    line.append(description, counter, remove);
    if (memberCount > 1 || item.member >= memberCount) {
      const pick = element('select');
      pick.setAttribute('aria-label', 'Who needs ' + item.service + '?');
      if (item.member >= memberCount) {
        const prompt = new Option('Choose a person', '');
        prompt.disabled = true;
        pick.add(prompt);
      }
      members.forEach((name, j) => pick.add(new Option(name, j)));
      pick.value = item.member >= memberCount ? '' : String(item.member ?? 0);
      pick.onchange = () => {
        detach();
        delete item.householdIndex;
        item.member = Number(pick.value);
        render();
        $('basket').children[i].querySelector('select')?.focus({ preventScroll: true });
      };
      line.prepend(pick);
      if (item.qty > 1 && memberCount > 1 && !item.rules) {
        const split = element('button', 'Split visits', 'secondary');
        split.onclick = () => {
          const index = detach();
          item.qty--;
          basket.splice(index + 1, 0, { ...item, qty: 1, member: ((item.member ?? 0) + 1) % memberCount });
          render();
          $('basket').children[i + 1].querySelector('select').focus();
        };
        line.append(split);
      }
    }
    if (item.siteQuote) {
      const count = local.filter(row => item.localRates.has(row.plan.id)).length;
      line.append(element('p',
        'Provider prices matched on ' + count + ' of ' + local.length + ' plans. Other plans use the selected price as a benchmark. A price does not confirm network participation.', 'hint'));
    }
    if (!item.rules) {
      const editor = element('details');
      const title = element('summary', 'Use my own price');
      const label = element('label', 'Allowed price per service ($)');
      const input = element('input');
      input.type = 'number';
      input.step = '0.01';
      input.min = '0';
      input.max = '1000000';
      input.inputMode = 'decimal';
      input.required = true;
      input.value = item.allowed;
      label.append(input);
      const apply = element('button', 'Apply price', 'secondary');
      apply.onclick = () => {
        if (!input.reportValidity()) return;
        const index = detach();
        basket[index] = {
          service: item.service,
          qty: item.qty,
          member: item.member,
          allowed: input.valueAsNumber,
          reference: item.label
            ? 'Personal quote · ' + item.label
            : item.reference?.startsWith('Personal quote · ')
              ? item.reference
              : 'Personal quote',
        };
        render();
        $('basket').children[i].querySelector('summary').focus({ preventScroll: true });
      };
      editor.append(
        title,
        element(
          'p',
          'Use the negotiated amount before insurance. This replaces the price for this item on every plan.',
        ),
        label,
        apply,
      );
      line.append(editor);
    }
    if (item.service === 'Outpatient facility fee' && item.reference?.endsWith('-SG')) {
      line.append(
        element(
          'p',
          'Ambetter surgery center sample across states. This excludes anesthesia and pathology. Replace it with a facility quote for your visit, especially for hospital or combined procedures.',
          'hint',
        ),
      );
    }
    if (item.service === 'Outpatient surgery professional fee') {
      line.append(
        element(
          'p',
          basket.some(
            (other) =>
              other.service === 'Outpatient facility fee' && (other.member ?? 0) === (item.member ?? 0),
          )
            ? 'Doctor fees only on this row. Check that the separate facility fee covers this visit. Anesthesia and pathology may cost extra.'
            : 'Doctor fees only. Add any facility fee separately and ask about anesthesia and pathology. For same-day scopes, we assume one professional visit without a multiple-procedure discount.',
          'hint',
        ),
      );
      if (
        !basket.some((i) => i.service === 'Outpatient facility fee' && (i.member ?? 0) === (item.member ?? 0))
      ) {
        const addFacility = element('button', 'Enter a facility fee', 'secondary');
        const target = priced
          .filter(
            (r) =>
              r.plan.benefits['Outpatient facility fee'] &&
              r.plan.benefits['Outpatient facility fee'] !== 'Not covered',
          )
          .sort(sortBy('total'))[0];
        if (target) {
          addFacility.onclick = () => {
            openBill(target.plan.id);
            $('service').value = 'Outpatient facility fee';
            $('service').dispatchEvent(new Event('change'));
            $('visits').value = 1;
            bill();
            $('allowed').focus();
          };
          line.append(addFacility);
        }
      }
    }
    $('basket').append(line);
  }
  if (!error) {
    const ids = new Set(priced.map((row) => row.plan.id));
    selected = new Set([...selected].filter((id) => ids.has(id)));
  }
  if (!selected.size) onlySelected = false;
  showSelections();
  updateBillPlans();
  mode(active);
  $('status').textContent = '';

  $('description').textContent =
    scenario === -2
      ? memberCount > 1
        ? 'Choose who needs each service. We apply each person’s costs in order against their own and the family’s limits, starting at zero. Check assignments if you change the order of ages. Missing limits can prevent an estimate.'
        : 'Illustrative costs for one person, starting at zero. Check the price source for each service or enter a quote.'
      : scenario < 0
        ? '12 months of premiums. Care costs are excluded.'
        : '12 months of premiums plus the plan’s standardized example for one person. Your actual costs may differ.';
  if ($('rewards').checked && offers.size)
    $('description').textContent += ' Estimated rewards reduce the annual total where available.';
  const usesSamples =
    scenario === -2 && basket.some((i) => i.nonlocal || /^(Multi-state|In-state) sample/.test(i.reference));
  if (usesSamples) {
    $('description').textContent +=
      ' Includes nonlocal sample prices. Replace them with your insurer’s allowed amounts for a closer estimate.';
  }
  $('medList').hidden = !medicines.size;
  $('medList').replaceChildren(
    scenario === -2 && basket.some((i) => i.rules)
      ? 'Priced prescriptions assume coverage and approval of any restrictions. When the drug tier is unclear, we compare possible tiers. Only single annual estimates count toward the ranking.'
      : 'Prescription rules only. The current estimate excludes these medicines.',
  );
  for (const name of medicines.keys()) {
    const inCost = scenario === -2 && basket.some((i) => i.rules && i.service === name);
    const row = element('div', name + (inCost ? ' · In annual estimate ' : ' · Rules only '));
    const remove = element('button', 'Remove', 'secondary');
    remove.onclick = () => {
      medicines.delete(name);
      basket = basket.filter((i) => !i.rules || i.service !== name);
      if (!basket.length) {
        if ($('scenario').value === '-2') $('scenario').value = '-1';
        $('scenario').querySelector('[value="-2"]').disabled = true;
      }
      render();
    };
    row.append(remove);
    $('medList').append(row);
  }
  const pharmacyCount = [...providers.values()].filter(category => category === false || category === 'preferred').length;
  app.keptSummary(providers.size - pharmacyCount, pharmacyCount);
  $('store').hidden = !networks.size || onlySelected;
  $('store').replaceChildren(
    'Only plans listing all of these. Other plans may also participate. Confirm with the insurer.',
  );
  for (const label of networks.keys()) {
    const remove = element('button', 'Remove', 'secondary');
    remove.onclick = () => {
      networks.delete(label);
      providers.delete(label);
      render();
    };
    const choice = element('div');
    choice.append(label + (providers.get(label) === 'preferred' ? ' · Preferred only ' : ' '), remove);
    $('store').append(choice);
  }
  if ([...providers.values()].some((type) => type === false || type === 'preferred'))
    $('store').append(
      element(
        'p',
        local.some((row) => row.plan.blueRetail)
          ? 'Blue Cross estimates use preferred rates only when every selected pharmacy is listed as preferred for that plan. Otherwise we assume a standard participating pharmacy.'
          : 'Choosing a pharmacy filters plans. Drug estimates do not include store-specific discounts.',
        'small',
      ),
    );
  const counts = new Map();
  for (const { plan } of local)
    for (const label of plan.includes || []) counts.set(label, (counts.get(label) || 0) + 1);
  rareBenefits = new Set([...counts].filter(([, n]) => n < local.length / 2).map(([name]) => name));
  const previous = $('includes').value;
  if (!invalidAge && !invalidAid) {
    const options = [
      ...new Set(local.map(({ plan }) => travelTerms(travelData, plan)?.[1]).filter(Boolean)),
    ].sort();
    const previousTravel = $('travel').value;
    $('travelField').hidden = !options.length;
    $('travel').replaceChildren(
      new Option('All plans', ''),
      ...options.map((label) => new Option(label, label)),
    );
    if (options.includes(previousTravel)) $('travel').value = previousTravel;
    $('coverageFilter').hidden = !counts.size;
    $('includes').replaceChildren(
      new Option('Any benefit', ''),
      ...[...counts].sort().map(([label, n]) => new Option(label + ' (' + n + ')', label)),
    );
    if (counts.has(previous)) $('includes').value = previous;
  }
  $('drugFilterField').hidden = !medicines.size;
  if (!medicines.size) $('drugFilter').value = '';
  const drugFilter = $('drugFilter').value;
  const matches = local.filter(({ plan: p }) =>
    onlySelected
      ? selected.has(p.id)
      : [...networks.values()].every((ids) => ids.has(p.id)) &&
        (!drugFilter ||
          [...medicines.values()].every((summary) => {
            const rules = summary.get(p.id);
            return (
              rules?.length &&
              rules.every(
                ([tier, flags]) =>
                  tier !== 'Not covered' &&
                  !tier.includes('Requires weight loss benefit') &&
                  (drugFilter === 'listed' || flags[0] === '0'),
              )
            );
          })) &&
        (!$('includes').value || p.includes?.includes($('includes').value)) &&
        (!$('travel').value || travelTerms(travelData, p)?.[1] === $('travel').value) &&
        (!$('hsa').checked || p.hsa) &&
        ($('cat').checked || p.metal !== 'Catastrophic') &&
        Object.entries(filters).every(([id, key]) => !$(id).value || $(id).value === p[key]),
  );
  updateHsa(matches, !invalidAge && !invalidAid);
  const rewards = $('rewards').checked;
  for (const row of matches) {
    row.range = comparisonRange({
      care: row.care,
      premium: row.premium == null ? null : row.premium * 12 / 100,
      expected: row.total == null ? null : row.total / 100, limit: row.max,
      reward: rewards ? (row.reward?.potential || 0) : 0, premiumsOnly: scenario === -1,
    });
    row.best = row.range.careOnly ? null : row.range.best;
    row.worst = row.range.careOnly ? null : row.range.worst;
  }
  const order = $('sort').value;
  $('sort').querySelector('[value=best]').textContent = rewards && offers.size ? 'Lowest net annual cost' : 'Lowest annual premium';
  matches.sort(sortBy(order));
  const activeFilters = [drugFilter, $('travel').value, $('includes').value, $('hsa').checked,
    $('cat').checked, ...Object.keys(filters).map(id => $(id).value)].filter(Boolean).length;
  const badge = $('toggle-filters').querySelector('.filter-badge');
  badge.hidden = !activeFilters;
  badge.textContent = activeFilters;
  $('toggle-filters').classList.toggle('has-active', !!activeFilters);
  $('planJump').hidden = error || noShoppers;
  $('planTools').hidden = error;
  $('count').textContent = error ? 'Check your household details' : matches.length + (matches.length === 1 ? ' plan' : ' plans');
  $('notice').textContent = noShoppers ? "No one is shopping for Marketplace coverage." :
    invalidAge || invalidAid
      ? ''
      : !local.length
        ? 'No listings match this ZIP. Check your county and marketplace.'
        : !matches.length
          ? networks.size
            ? 'Network data not available for this state across the selected listings and filters. Participation is unknown.'
            : 'Try clearing the filters.'
          : matches.some((row) => row.total == null)
            ? 'Only plans with a calculated annual total are ranked. Ranges and plans needing a quote are excluded from the ranking.'
            : '';
  const sorted = matches.filter(row => row.total != null && row[order] != null);
  const ranked = sorted.length;
  const best = sorted[0];
  comparePriorities(matches);
  compareColumns(matches, scenario);
  $('compareBasis').textContent = 'Compare the first priced plans for your selected priority and filters.';
  $('compareThree').disabled = ranked < 2;
  $('compareThree').textContent = 'Compare top ' + Math.min(3, ranked);
  $('compareThree').hidden = selected.size > 0 || ranked < 2;
  $('compareThree').onclick = () => {
    selected = new Set(sorted.slice(0, 3).map(row => row.plan.id));
    onlySelected = true;
    render();
    openComparison();
  };
  const withBenefits = matches.find((row) => Object.keys(row.plan.benefits).length);
  $('custom').disabled = !withBenefits;
  $('custom').onclick = () => openBill(withBenefits?.plan.id);
  $('leader').hidden = best?.total == null || onlySelected;
  $('planJump').querySelector('span').textContent = $('count').textContent +
    ($('leader').hidden ? '' : householdCosts
      ? (householdCosts.partial ? ' · Partial ' : ' · Household ') + amount(best.total / 100+householdCosts.extra) + '/yr'
      : ' · Est. ' + amount(best.total / 100) + '/yr');
  const scale = comparisonScales(matches.map(row => row.range));
  $('plan-scale').innerHTML = scale.legend(rewards && offers.size);
  if ($('leader').hidden) {
    $('leader').before($('rankingInfo'));
    $('leader').replaceChildren();
  } else {
    const link = estimateAction(best.plan, true);
    const ranking = $('rankingInfo');
    const summary = featuredCosts({
      sort: order === 'premium' ? 'monthly' : order, range: best.range, estimated: best.total / 100,
      premium: best.premium * 12 / 100, care: scenario === -1 ? null : best.care, maximum: best.max,
      rewards: rewards && matches.some(row => row.reward?.credit),
    });
    const basis = order !== 'total' ? summary.reason :
      ranked < matches.length ? (ranked === 1 ? 'Only available estimate' : 'Lowest available estimate') :
      summary.reward ? 'Lowest annual estimate after rewards' :
      scenario === -1 ? 'Lowest estimated annual premium' : summary.reason;
    const reason = basis + (ranked < matches.length ? ' · ' + ranked + ' of ' + matches.length + ' plans priced' : '');
    const footnote = (best.plan.rateExamples || best.plan.quoteRequired
          ? premiumQuotes.has(best.plan.id)
            ? 'Your quote · '
            : 'Proposed premium estimate · Kaiser’s 2027 rate filing · '
          : premiumBasis()
            ? premiumBasis() + ' · '
            : '') +
          monthly(best.premium) +
          ' monthly premium' +
          (order === 'worst' ? ' · ' + amount(best.max) + ' covered-care limit' :
            order === 'best' || scenario === -1 ? ' · Care costs excluded' : ' · ' + amount(best.care) + ' for care') +
          (summary.reward
            ? ' · Includes ' + cents.format(summary.reward) + ' in estimated ' + best.reward.name + ' rewards'
            : '') +
          ' · ' +
          yearNow;
    const leader = $('leader');
    leader.classList.add('panel', 'best');
    leader.innerHTML = featuredPlan({
      ...summary, name: best.plan.name, reason: reason + ' · ' + yearNow,
    });
    const top = leader.querySelector('.best-top-bar');
    top.prepend(compareChoice(best.plan, 'best-compare'));
    top.append(ranking);
    leader.querySelector('.best-meta').textContent =
      [best.plan.issuer, best.plan.metal, best.plan.type, best.plan.hsa && 'HSA eligible'].filter(Boolean).join(' · ');
    if (best.plan.rating) leader.querySelector('.best-meta').append(' ',
      element('span', 'CMS group rating · ' + best.plan.rating + '/5', 'best-survey-pill'));
    leader.insertAdjacentHTML('beforeend', scale.bar(best.range));
    const actions = element('div', null, 'best-actions-bar');
    const select = element('div', null, 'select-actions');
    select.append(link);
    actions.append(element('div', footnote, 'overview-foot'), select);
    leader.append(actions);
    const plan = best.plan;
    const facts = element('div', null, 'leaderFacts');
    const travel = travelTerms(travelData, plan)?.[1];
    if (travel) facts.append(element('p', 'Care away from home · ' + travel));
    if (plan.rating) facts.append(element('p', 'CMS quality rating · ' + plan.rating + '/5 for this insurer’s ' + plan.type + ' group in ' + state.value));
    const details = element('details', null, 'plan best-details');
    const breakdown = element('div', null, 'body');
    details.append(element('summary', 'Plan details, itemized care & guides'), breakdown);
    breakdown.append(...facts.childNodes);
    breakdown.append(element('p', 'Annual premiums · ' + amount(best.premium * 12 / 100)));
    if (scenario !== -1) breakdown.append(element('p', 'Estimated care · ' + amount(best.care)));
    if (sorted.length > 1) {
      const next = sorted[1];
      const gap = best.total - next.total;
      const difference = gap === 0 ? 'the same' : monthly(Math.abs(gap)) + (gap < 0 ? ' less' : ' more');
      breakdown.append(element('p', 'Compared with ' + next.plan.name + ', the annual ' +
        (scenario === -1 ? 'premium' : 'estimate') + ' is ' + difference + '.'));
    }
    if (best.reward?.credit) breakdown.append(element('p', 'Estimated rewards · −' + monthly(best.reward.credit)));
    // Keep all per-plan actions, evidence and premium entry on the featured
    // plan without adding another selectable row to the ranked results.
    breakdown.append(card(best, scenario, scale, true));
    if (plan.rateExamples || plan.quoteRequired) details.open = true;
    facts.append(details);
    $('leader').append(facts);
    if (scenario === -2 && basket.some(item => item.siteQuote && !item.localRates.has(best.plan.id)))
      $('leader').append(element('p', 'At least one selected provider price is unverified for this plan. The estimate uses the price you selected as a benchmark.', 'small'));
    if (best.videoSavings)
      $('leader').append(
        element(
          'p',
          'Includes ' +
            cents.format(best.videoSavings) +
            ' in video savings · ' +
            best.videoServices
              .map((name) => name + ' via ' + videoVisits(videoData, best.plan)[name])
              .join(' · '),
          'small',
        ),
      );
    const illustration = hsaNote(best.plan, best.care, scenario);
    if (illustration) $('leader').append(element('p', illustration, 'small'));
    if (scenario === -2 && basket.some((item) => item.service === 'Outpatient surgery professional fee'))
      $('leader').append(
        element(
          'p',
          'Procedure estimates include only the fees you added. Check facility, anesthesia and pathology charges.',
          'small',
        ),
      );
    if (usesSamples)
      $('leader').append(
        element('p', 'Includes nonlocal price samples. Check your plan’s allowed amounts.', 'small'),
      );
  }
  const remaining = $('leader').hidden ? matches : matches.filter(row => row.plan.id !== best.plan.id);
  $('cards').replaceChildren(...remaining.slice(0, limit).map(row => card(row, scenario, scale)));
  $('more').hidden = remaining.length <= limit;
}

function comparePriorities(rows) {
  const options = [];
  if (rows.length > 1) {
    for (const option of $('sort').options) {
      const key = option.value;
      const order = sortBy(key);
      const first = rows.reduce((a, b) => order(a, b) <= 0 ? a : b);
      if (first[key] == null) continue;
      const value = key === 'premium' ? monthly(first[key]) : amount(first[key] / (key === 'total' ? 100 : 1));
      options.push({ key, label: option.text, value, name: first.plan.name });
    }
  }
  priorityPanel.hidden = !options.length;
  priorityPanel.innerHTML = priorityOptions(options, {
    open: $('priorities')?.open,
    note: 'Lowest values among plans with figures for each category.',
  });
}

function compareColumns(rows, scenario) {
  const box = $('sideBySide');
  box.hidden = !onlySelected || rows.length < 2;
  box.replaceChildren();
  if (box.hidden) return;
  const lines = [];
  function line(label, format) {
    lines.push(comparisonRow(label, rows.map(format)));
  }
  line('Annual estimate', r => r.total == null ? 'Incomplete' : amount(r.total / 100));
  line('Monthly premium', r => r.premium == null ? 'Quote needed' : monthly(r.premium));
  if (scenario !== -1) line('Care', r => r.care == null ? 'Incomplete' : cents.format(r.care));
  if (rows.some(r => r.reward?.credit)) line('Estimated rewards', r => monthly(r.reward?.credit || 0));
  line('Medical deductible', r => amount(r.ded));
  line('Out-of-pocket limit', r => amount(r.max));
  line('Network', r => r.plan.network || 'Unknown');
  line('Plan type', r => [r.plan.metal, r.plan.type, r.plan.hsa && 'HSA eligible'].filter(Boolean).join(' · '));
  const benefits = new Set(rows.flatMap(r => Object.keys(r.plan.benefits || {})));
  for (const service of benefits) line(service, ({ plan }) => plan.benefits?.[service] == null
    ? 'Check plan' : [benefitLabel(plan, service, plan.benefits[service]), limitNote(plan.limits?.[service])].filter(Boolean).join(' · '));
  box.innerHTML = comparisonTable({
    year: yearNow, titles: rows.map(row => row.plan.name), rows: lines.join(''),
  });
  bindComparison(box);
  box.append(element('p', 'Open a plan in the results for details, price sources and coverage limits.', 'hint'));
}

function showSelections() {
  const hash = shortlist(state.value, county.value, yearNow, selected);
  $('sharePicks').disabled = !hash;
  $('sharePicks').textContent = selected.size > 100 ? 'Share up to 100 plans' : 'Share plans';
  if (!hash || $("picksUrl").value !== shareAddress(hash)) $('sharePanel').hidden = true;
  $('selection').hidden = !selected.size;
  $('compareThree').hidden = selected.size > 0 || $('compareThree').disabled;
  $('compare').textContent = onlySelected ? 'Back to results' : 'Compare selected (' + selected.size + ')';
}
// Only an explicit comparison opens a dialog. Reopening a saved shortlist
// keeps the inline view, with the same live table and sharing actions.
function openComparison() {
  if (!$('sideBySide').hidden) app.compare(yearNow, {
    controls: [$('sideBySide'), $('selection'), $('sharePanel')],
  });
}
function closeComparison() {
  if ($('sideBySide').closest('dialog[open]')) $('modal').close();
}
$('compare').onclick = () => {
  if (onlySelected) closeComparison();
  onlySelected = !onlySelected;
  limit = onlySelected ? selected.size : 12;
  render();
  if (onlySelected) openComparison();
};
$('clearSelection').onclick = () => {
  closeComparison();
  onlySelected = false;
  selected.clear();
  render();
};

function planIdLabel(p) {
  if (p.localId && state.value === 'DC') return 'CareFirst · ' + p.name;
  if (p.localId && state.value === 'ID') return 'Idaho Department of Insurance · ' + p.name;
  if (p.missingReduction && !p.localId) return 'Plan ID ' + p.id + ' · Silver version unverified';
  if (p.localId && state.value === 'VT') return 'Vermont Health Connect · ' + p.name;
  return p.localId
    ? state.value === 'NJ'
      ? 'New Jersey rate sheet'
      : 'HealthSource RI chart'
    : 'Plan ID ' + p.id + '-' + (p.suffix || '01');
}
function ibx(p) {
  return !!p?.ibxPharmacy;
}
function pharmacyNetworkNote(p) {
  return p.ibxPharmacy === 'Preferred'
    ? 'IBX Preferred Pharmacy network. The guide lists Walgreens as out of network. Check mandatory generic rules and brand substitution costs.'
    : 'IBX Standard Pharmacy network. Confirm the drug tier and any brand substitution charges.';
}
function screeningNote(p) {
  if (!ibx(p)) return '';
  return (
    'For a preventive colonoscopy, the guide lists $0 with a Preventive Plus provider and ' +
    p.benefits['Screening colonoscopy (hospital)'] +
    ' at a hospital. Confirm the provider and site before scheduling.'
  );
}
function jefferson(p) {
  return p?.links?.['Summary of benefits']?.startsWith(
    'https://www.jeffersonhealthplans.com/content/dam/jeffersonhealthplans/documents/sbc/2027/',
  );
}
function dakotaBlue(p) {
  return p?.id.startsWith('37160ND248') && p.network?.startsWith('Tiered Network-');
}
function networkNote(p) {
  if (p?.links?.['UPMC plan guide'])
    return (
      'UPMC ' +
      p.network +
      ' · See page ' +
      p.guidePage +
      ' of the 2027 guide. ' +
      (p.ded[0] === 2900
        ? 'On family coverage, the full family deductible applies before the plan starts paying. '
        : '') +
      (p.metal === 'Catastrophic'
        ? 'Confirm the cost of initial primary care visits with UPMC.'
        : 'Check your Advantage Choice drug category. Choosing a brand when a generic is available can add the price difference.')
    );
  if (p?.medica2026)
    return 'Use office visit prices for in-network clinics. Hospital outpatient visits may cost more. Imaging may need preapproval.';
  if (p?.id.startsWith('91237NY') && p.links?.['Drug list'] && !p.nyStandard)
    return 'Healthfirst Leaf Premier estimates use outpatient facility rates for tests and imaging. Office charges may differ. Check preapproval before scheduling.';
  if (dakotaBlue(p))
    return 'Estimates use DakotaBlue Tier 1 Preferred benefits. A listed price does not confirm the provider’s tier. Ask BCBSND to check the exact office and whether you need a referral for preferred benefits.';

  if (jefferson(p) && p.type === 'HMO')
    return 'Estimates use Tier 1 Enhanced providers. Tier 2 may have a higher deductible and different charges.';

  if (ibx(p) && p.network === 'Keystone HMO Proactive')
    return 'Estimates use Tier 1 Preferred providers. Other tiers can have different deductibles and visit costs. Walgreens Health Clinic uses Tier 3.';

  if (p?.designatedNetwork)
    return 'Estimates use Designated Network providers. Other in-network providers can cost more.';
  return p?.id.startsWith('43314NV') && p.suffix && p.summaryApprovals
    ? 'These estimates use the regular in-network rate. Care through an Indian Health Care Provider or with their referral may cost less.'
    : '';
}
function addServiceNotes(details, p) {
  const note = networkNote(p);
  if (note) details.append(element('p', note, 'hint'));
  if (jefferson(p))
    details.append(
      element(
        'p',
        'Check your summary for daily hospital charges and services where deductible rules are unclear. Jefferson also lists eligible specialist video visits through its designated providers at $0. Specialist estimates use office prices.',
        'small',
      ),
    );
  if (ibx(p))
    details.append(
      element(
        'p',
        pharmacyNetworkNote(p) +
          ' ' +
          screeningNote(p) +
          ' PT and OT share a 30-visit limit. Confirm per-day inpatient charges and admission limits in the guide.',
        'small',
      ),
    );
  if (p.links?.['Highmark plan guide'])
    details.append(
      element(
        'p',
        (p.standardTier
          ? 'Estimates use Enhanced providers. Check your provider’s tier before booking. '
          : '') +
          'Use the Essential Formulary for your prescription tier. Hospital stays combine facility and professional charges. The combined PT and OT limit has behavioral health exceptions.',
        'hint',
      ),
    );
  if (p.hcsc || p.ambetter2026)
    details.append(
      element(
        'p',
        'Standard 2026 plan. Mental health rates assume office visits. Lab and imaging rates assume freestanding sites. ' +
          historicalNote(p),
        'hint',
      ),
    );
  if (p.id.slice(5, 7) === 'MD' && p.name.includes('Value'))
    details.append(
      element(
        'p',
        'These are standard visit costs. A primary diabetes diagnosis may qualify you for $0 primary care, selected tests and supplies. Check with your insurer.',
        'hint',
      ),
    );
  if (p.id.startsWith('DC27-') || (p.id.slice(5, 7) === 'MD' && p.issuer.startsWith('CareFirst')))
    details.append(
      element(
        'p',
        'Office visit rates assume a non-hospital location. The ER rate covers the facility charge. ' +
          (p.type === 'HMO'
            ? 'Use Labcorp for lab work and freestanding sites for diagnostics and X-rays.'
            : ''),
        'hint',
      ),
    );
  if (p.nyStandard)
    details.append(
      element(
        'p',
        'New York standard benefits. Lab and imaging rates assume a freestanding site. Check which visits count, mental health exceptions and whether a referral is needed.',
        'hint',
      ),
    );
  if (p.id.startsWith('VT27-')) {
    details.append(
      element(
        'p',
        'Mental health rates apply to qualifying office visits. Check imaging preapproval, site and facility charges.',
        'hint',
      ),
    );
    if (p.rxSublimit)
      details.append(
        element(
          'p',
          'Annual drug limit within the overall limit · ' +
            amount(p.rxSublimit) +
            ' per person. Confirm family rules and wellness drug exceptions.',
          'hint',
        ),
      );
    details.append(
      element(
        'p',
        'Confirm generic drug tiers and any wellness exceptions. ' +
          (p.name.includes('Preferred')
            ? 'Specialist estimates use the ordinary rate. Some qualifying heart disease and diabetes visits may cost less.'
            : ''),
        'hint',
      ),
    );
  }
  if (p.design) {
    details.append(
      element(
        'p',
        'California standard design. ER facility charge assumes no admission. Drug tiers are for up to 30 days. Confirm service-specific exceptions.',
        'hint',
      ),
    );
    if (p.design === 'Bronze' || p.design === 'Catastrophic')
      details.append(
        element(
          'p',
          'We assume the first three eligible visits combined bypass the deductible. Confirm which visits count and how many remain.',
          'hint',
        ),
      );
  }
  if (p.localId && state.value === 'RI')
    details.append(
      element(
        'p',
        'Primary care uses the regular sick visit rate unless you select a patient-centered medical home. Confirm the network, drug tier and coverage exceptions in the chart.',
        'hint',
      ),
    );
  if (p.issuer === 'AmeriHealth' && currentSupplement())
    details.append(
      element(
        'p',
        'Uses Tier 1 where applicable. Lab estimates assume Labcorp. Check the exact site and network before care.',
        'hint',
      ),
    );
}
function benefitLabel(p, name, value) {
  if (!p?.standardTier?.[name]) return value;
  return 'Enhanced · ' + value + ' / Standard · ' + p.standardTier[name];
}
function addBenefitRows(benefits, p) {
  benefits.classList.add('benefit-table');
  benefits.insertAdjacentHTML('beforeend', benefitRows(Object.entries(p.benefits).map(([name, value]) =>
    [name, [benefitLabel(p, name, value), limitNote(p.limits?.[name])].filter(Boolean).join(' · ')])));
}
function addPlanLinks(details, p) {
  for (const [name, url] of Object.entries(p.links || {})) {
    if (
      !url ||
      (p.missingReduction && /benefits/i.test(name)) ||
      (p.id === '41094NV0030072' && p.suffix && name === 'Plan contract') ||
      (p.suffix &&
        (p.links['Highmark plan guide'] || p.links['UPMC plan guide']) &&
        name === 'Filed benefits')
    )
      continue;
    const link = element('a', name + ' ↗');
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    details.append(link);
  }
}

// Browsing other plans here must leave a partially entered bill intact.
function guideChoice() {
  return priced.find(({ plan }) => plan.id === $('guidePlan').value)?.plan;
}
function showGuide(fromBill = false) {
  const select = $('guidePlan');
  const previous = fromBill ? $('billPlan').value : select.value;
  const id = priced.some(row => row.plan.id === previous) ? previous : $('billPlan').value;
  guideYears([yearNow], yearNow, () => guideChoices($('billPlan').options, id, renderGuide));
}
function renderGuide() {
  const p = guideChoice();
  const box = $('guideBenefits');
  refreshNotes();
  box.replaceChildren();
  $('guidePlan').disabled = $('guideEstimate').disabled = $('guideFind').disabled = !p;
  $('stateConsumer').href =
    'https://www.cms.gov/cciio/resources/consumer-assistance-grants/' + state.value.toLowerCase();
  $('stateConsumer').textContent = 'find consumer assistance in ' + states[state.value][0];
  const identity = p ? [yearNow, p.issuer, p.name].join(' · ') : '[plan and year]';
  $('appealExample').textContent =
    'I’m appealing the denial of [service] on [date] under ' +
    identity +
    '. Your notice says [reason]. Page [number] of my policy says “[exact language].” The attached [evidence] shows [how I meet that requirement]. Please reconsider and send a written decision with the specific policy provision and next review steps.';
  if (!p) {
    box.append(element('p', 'Check your household details to see plan benefits.'));
    return;
  }
  box.append(
    element(
      'p',
      [yearNow, planIdLabel(p), p.type, p.network, p.suffix && 'Reduced Silver benefits']
        .filter(Boolean)
        .join(' · '),
      'small',
    ),
  );
  if (p.missingReduction) {
    box.append(
      element('p', 'Reduced Silver benefits are unavailable. Request the exact version from your insurer.'),
    );
  } else if (Object.keys(p.benefits).length) {
    const rules = element('dl');
    addBenefitRows(rules, p);
    box.insertAdjacentHTML('beforeend', benefitDisclosure(rules.outerHTML));
    const more = box.lastElementChild;
    addServiceNotes(more, p);
    if (p.includes?.length) more.append(element('p', 'Other benefits to check · ' + p.includes.join(' · ')));
    if (introNote(p)) box.append(element('p', introNote(p)));
    box.append(
      element(
        'p',
        'First in-network tier. Check the policy for exceptions and services missing here.',
        'small',
      ),
    );
  } else {
    box.append(element('p', 'Ask the insurer for this plan’s benefit summary and coverage rules.'));
  }
  const video = videoVisits(videoData, p);
  if (video) box.append(videoDetails(p, video));
  const offer = priced.find((row) => row.plan.id === p.id)?.reward;
  if (offer) box.append(rewardDetails(offer));
  addTravel(box, p);
  addPlanLinks(box, p);
}
const benefitQuery = { value: '' };
function refreshNotes(only) {
  const plan = guideChoice();
  const market = state.value + yearNow;
  for (const [section, destination] of [
    ['prevention', 'preventivePlan'],
    ['filing', 'planNotes'],
  ]) {
    if (only && only !== section) continue;
    const target = $(destination);
    target.replaceChildren();
    if (!$(section).open) continue;
    if (plan)
      target.append(
        element(
          'p',
          yearNow + ' · ' + plan.name + (plan.suffix ? ' · Reduced Silver benefits' : ''),
          'small',
        ),
      );
    const preventive = section === 'prevention';
    if (preventive) {
      const cost = !plan?.missingReduction && plan?.benefits['Eligible preventive care'];
      target.append(
        element(
          'strong',
          cost ? 'Eligible preventive care · ' + cost : 'Confirm preventive costs with the plan',
        ),
      );
      if (ibx(plan)) target.append(element('p', screeningNote(plan)));
    }
    const slot = element('div');
    target.append(slot);
    import('./prevention.js')
      .then((module) => {
        if (!slot.isConnected) return;
        return module.renderNotes(slot, plan, market, preventive, benefitQuery);
      })
      .catch(() => {
        slot.textContent = 'The guide could not load. Close and reopen to retry.';
      });
  }
}
for (const id of ['prevention', 'filing']) $(id).ontoggle = () => refreshNotes(id);
$('billPrevention').onclick = () => {
  mode('guide', undefined, true);
  $('prevention').open = true;
  const summary = $('prevention').querySelector('summary');
  summary.focus({ preventScroll: true });
  summary.scrollIntoView({ block: 'start' });
};
$('guideEstimate').onclick = () => openBill($('guidePlan').value);
$('guideFind').onclick = () => {
  mode('directory', guideChoice());
  $('modes').scrollIntoView({ block: 'start' });
};
$('billHelp').onclick = () => {
  mode('guide', undefined, true);
  $('appeals').open = true;
  $('appeals').querySelector('summary').focus({ preventScroll: true });
  $('guide').scrollIntoView({ block: 'start' });
};

function openBill(id) {
  if (!id) return;
  if ($('billPlan').value !== id) {
    clearQuote();
    $('priorVisits').value = '0';
  }
  $('billPlan').value = id;
  bill();
  mode('estimate');
  $('modes').scrollIntoView({ block: 'start' });
  $('billPlan').focus({ preventScroll: true });
}
function updateBillPlans() {
  const prev = $('billPlan').value || editor.savedPlan(yearNow);
  const ordered = priced.slice().sort(sortBy('total'));
  const options = ordered.map(
      ({ plan: p }) =>
        new Option(p.issuer + ' · ' + p.name + (premiumsOnly(p) ? ' (visit costs unavailable)' : ''), p.id),
    );
  $('billPlan').replaceChildren(...options);
  if (prev && !options.some((o) => o.value === prev)) {
    unitPrices.reset();
    clearQuote();
    $('priorVisits').value = '0';
  }
  if (options.some((o) => o.value === prev)) $('billPlan').value = prev;
  else {
    const first = ordered.find(
      ({ plan }) => !premiumsOnly(plan) && ($('cat').checked || plan.metal !== 'Catastrophic'),
    );
    if (first) $('billPlan').value = first.plan.id;
  }
  bill();
}
function clearQuote(keepBalances = false) {
  resetInputs('lineCheck');
  expectedCode = null;
  reference = null;
  siteQuote = rateCode = null;
  billLabel = '';
  $('allowed').value = $('share').value = '';
  if (!keepBalances) {
    spendingScope = null;
    $('met').value = $('paid').value = '';
    $('metField').open = false;
  }
  $('after').checked = false;
}
// Only public benefit fields needed by estimateCare, never household details or typed quotes.
async function offlineSnapshot() {
  const p = priced.find(row => row.plan.id === $('billPlan').value)?.plan;
  if (!p) throw new Error('Missing plan');
  const keys = ['id', 'benefits', 'ded', 'max', 'family', 'limits', 'rxSublimit', 'design',
    'initialCopays', 'earlyCopay', 'firstPrimaryCopay', 'beforeDeductibleVisits', 'primaryAllowance',
    'introVisits', 'freeVisits', 'familyVisitLimit', 'creditEarlyCopays', 'creditOfficeCopays',
    'sharedVisits', 'annualCopayCaps', 'hcsc', 'blueRetail'];
  const plan = Object.fromEntries(keys.map(key => [key, p[key]]));
  const family = memberCount > 1;
  const region = county.value;
  const postal = zip.value.trim();
  const snapshot = {
    region, built: $('builtDate').textContent.replace(/^Data /, '') + ' · Source dates vary', area: counties[region][0] + ', ' + state.value, year: yearNow, id: p.id, plan, family,
    variant: (p.suffix || '01') + (family ? '-family' : ''),
    title: p.issuer + ' · ' + p.name + (p.suffix ? ' · Variant ' + p.suffix : '') +
      (family ? ' · Family plan' : ''),
    note: [networkNote(p), introNote(p), family && 'One member’s spending on a family plan.'].filter(Boolean).join(' ')
  };
  const pricedPlan = premiumsOnly(p) ? {...p, benefits: Object.fromEntries(
    Object.entries(p.benefits || {}).filter(([, rule]) => rule === 'Not covered')
  )} : p;
  if (hasReferences(region, p.issuer)) snapshot.hospitalPrices = await supplementalPrices(region, p.issuer);
  const rates = await import('./rates.js?v=579407e850');
  Object.assign(snapshot, await rates.offlinePrices(region, postal, pricedPlan));
  for (const item of snapshot.services) {
    item.note = [p.benefits[item.service], limitNote(p.limits?.[item.service]), serviceNote(item.service)]
      .filter(Boolean).join(' · ');
  }
  return snapshot;
}

$('offlineTools').addEventListener('click', async event => {
  const button = event.target.closest('button[data-offline]');
  if (!button) return;
  try {
    const tools = await import('/offline/export.js');
    await tools.runExport(button, offlineSnapshot);
  } catch {
    $('offlineStatus').textContent = 'Connect to the internet to prepare the offline calculator.';
  }
});

function showRates(initial = false) {
  const fips = county.value;
  const p = priced.find((row) => row.plan.id === $('billPlan').value)?.plan;
  $('rates').hidden = $('priceLookup').hidden = true;
  import('./rates.js?v=579407e850')
    .then((m) =>
      m.display(
        county.value,
        p,
        $('service').value,
        (amount, code, category, billingCode, label, selectedSite, priceCode) => {
          if (category) {
            if (category !== $('service').value) {
              clearQuote($('service').value.endsWith(' drugs') === category.endsWith(' drugs'));
              $('service').value = category;
            }
            estimatePicker.close();
          }
          if (category && billingCode === null) $('visits').value = '1';
          expectedCode = billingCode;
          billLabel = label;
          if (category) showRates();
          else $('priceChoices').querySelector('[aria-current]')?.removeAttribute('aria-current');
          reference = code;
          siteQuote = selectedSite || null;
          rateCode = priceCode || null;
          $('allowed').value = amount;
          bill();
          $('billReceipt').focus({ preventScroll: true });
          $('billReceipt').scrollIntoView({ block: 'start' });
        },
        (amount) => quoteFor(amount)?.owe,
        expectedCode,
        billLabel,
        initial ? (amount, source, code, label) => {
          if (active !== 'estimate' || county.value !== fips || $('billPlan').value !== p.id ||
              $('allowed').value || $('allowed').disabled || $('findPrice').value || reference ||
              $('service').value !== 'Primary care' || $('allowed') === document.activeElement) return;
          expectedCode = rateCode = code;
          billLabel = label;
          reference = source;
          $('allowed').value = amount;
          bill();
        } : null,
      ),
    )
    .catch(() => {});
}
function serviceNote(service) {
  switch (service.replace(/ \(hospital\)$/, '')) {
    case 'X-rays':
      return 'This uses the diagnostic imaging benefit. Check which benefit applies to ultrasounds, heart or sleep tests, and whether screening rules apply. ';
    case 'Lab tests':
      return 'These are diagnostic rates. Qualifying preventive tests may cost less. ';
    case 'Medical equipment':
      return 'Check rental months, purchase terms, replacement limits and preapproval with your supplier. ';
    case 'Outpatient facility fee':
    case 'Outpatient surgery professional fee':
      return 'Ask for separate facility and professional prices. Enter each fee once. If the quote bundles both, ask for a breakdown first. ';
    case 'Eligible preventive care':
    case 'Well-baby care':
      return 'Confirm eligibility, screening frequency and billing codes. Follow-up tests and treatment may be billed separately. ';
    case 'Inpatient hospital stay':
    case 'Inpatient physician and surgery fees':
    case 'Inpatient mental health':
    case 'Inpatient substance use treatment':
    case 'Delivery and inpatient maternity care':
      return 'Check whether the charge covers the full admission or a single day. Ask which clinician fees are included. ';
    case 'Infusion therapy':
    case 'Chemotherapy':
      return 'Ask whether medication, administration and facility charges are billed separately. ';
    default:
      return '';
  }
}

let previousDrugBenefit = false;
let spendingScope;
function spendingProgress(plan, service) {
  const member = editor.spendingMember();
  if (!member || !plan) return;
  const progress = progressFor(member, yearNow, plan, service);
  const scope = JSON.stringify([yearNow, plan.id, service]);
  if (spendingScope?.person !== member.progressByYear || spendingScope.scope !== scope) {
    spendingScope = { person: member.progressByYear, scope };
    $('paid').value = progress.paid ?? '';
    $('met').value = progress.met ?? '';
    $('metField').open = progress.met != null;
    $('priorVisits').value = String(progress.prior);
  }
  return progress;
}
function bill() {
  quoteFor = () => null;
  const item = priceBill();
  estimatePicker.showEstimate(Boolean(item && !$('addVisit').disabled));
  previousDrugBenefit = $('service').value.endsWith(' drugs');
  if (active === 'estimate') billApproval();
  reviewLine();
  return item;
}
const approvalFiles = new Map();
async function approvalNotes(container, plan, services, matchesOnly = false) {
  // Each request owns a detached slot if the user changes plans or services mid-fetch.
  const slot = element('div');
  container.replaceChildren(slot);
  const key = state.value + yearNow;
  const unknown =
    'Preapproval rules are incomplete. Ask the insurer about the exact procedure and location before scheduled care.';
  if (!matchesOnly) slot.append(element('p', unknown, 'small'));
  if (!plan || plan.missingReduction) return;
  const summary = plan.links?.['Summary of benefits'];
  if (plan.summaryApprovals && summary) {
    const notes = Object.entries(plan.summaryApprovals).map(([service, text]) => [service, service, text]);
    showApprovalNotes(slot, notes, services, matchesOnly, unknown, summary, 'Plan benefit summary');
    return;
  }
  if (!approvalMarkets.includes(key)) return;
  if (!approvalFiles.has(key)) {
    approvalFiles.set(
      key,
      fetch('./approvals/' + key + '.json')
        .then((response) => {
          if (!response.ok) throw new Error(key);
          return response.json();
        })
        .catch(() => {
          approvalFiles.delete(key);
          return null;
        }),
    );
  }
  const file = await approvalFiles.get(key);
  const id = plan.id + '-' + (plan.suffix || '01');
  if (!file) return;
  const rows = (file.plans[id] || []).map((i) => file.notes[i]);
  showApprovalNotes(
    slot,
    rows,
    services,
    matchesOnly,
    unknown,
    file.source,
    'CMS benefits file (ZIP) · ' + id,
  );
}

function showApprovalNotes(slot, rows, services, matchesOnly, unknown, url, label) {
  const notes = rows.filter(([service]) => !services || services.has(service));
  if (!notes.length) return;
  const group = element('details');
  const title = services
    ? 'Check preapproval · ' + [...new Set(notes.map((row) => row[0]))].join(', ')
    : 'Medical preapproval notes (' + notes.length + ')';
  const summary = element('summary');
  summary.append(element('span', title, services ? 'flag' : ''));
  group.append(summary);
  group.open = !!services && !matchesOnly && notes.every((row) => row[2].length < 350);
  group.append(element('p', 'Insurer filing excerpts may include exceptions. ' + unknown, 'small'));
  const grouped = new Map();
  for (const [, name, wording] of notes) {
    if (!grouped.has(wording)) grouped.set(wording, []);
    grouped.get(wording).push(name);
  }
  for (const [wording, names] of grouped) {
    group.append(
      element('strong', names.join(' · ')),
      element(
        'p',
        /\brecommended\b/i.test(wording)
          ? 'The insurer discusses preauthorization in the linked filing. This entry does not establish a requirement.'
          : wording,
        'small',
      ),
    );
  }
  const source = element('a', label);
  source.href = url;
  group.append(source);
  slot.replaceChildren(group);
}
function scheduledService(service) {
  return (
    service && !service.endsWith(' drugs') && !['Emergency room', 'Emergency ambulance'].includes(service)
  );
}
function billApproval() {
  const plan = priced.find((row) => row.plan.id === $('billPlan').value)?.plan;
  const service = $('service').value;
  $('billPrevention').hidden =
    !plan ||
    ![
      'Primary care',
      'Lab tests',
      'Eligible preventive care',
      'Well-baby care',
      'X-rays',
      'Imaging',
      'Outpatient facility fee',
      'Outpatient surgery professional fee',
      'Prenatal and postnatal care',
    ].includes(service);
  const target = $('billApproval');
  const identity = JSON.stringify([
    state.value,
    yearNow,
    plan?.id,
    plan?.suffix,
    plan?.missingReduction,
    service,
  ]);
  if (target.dataset.identity === identity) return;
  target.dataset.identity = identity;
  if (!plan || !scheduledService(service)) {
    $('billApproval').replaceChildren();
    return;
  }
  approvalNotes($('billApproval'), plan, new Set([service]));
}
// Use the same member and service thresholds as estimateCare. Unknown limits stay unknown.
function spendingLimits(plan, service) {
  const person = memberCount > 1 ? familyThresholds(plan, 0) : plan;
  const rx = service.endsWith(' drugs');
  const index = rx ? -1 : 0;
  const cap = person.max.at(index);
  const drugCap = rx && plan.rxSublimit && cap != null ? Math.min(cap, plan.rxSublimit) : cap;
  return { deductible: person.ded.at(index), oopMax: drugCap };
}

function billBalances(target, plan, service, met, paid) {
  const { deductible, oopMax } = spendingLimits(plan, service);
  for (const [label, value, limit] of [
    ['Deductible', met, deductible],
    ['Out-of-pocket limit', paid, oopMax],
  ]) {
    if (limit == null) continue;
    const name = label + (target.id === 'afterBalances' ? ' after this' : '');
    const group = element('div', null, 'small');
    const format = (n) => Number.isInteger(n) ? amount(n) : cents.format(n);
    const labelText = element('p', name + ' ');
    labelText.append(element('b', format(Math.min(value, limit))), ' of ' + format(limit));
    if (limit > 0 && value >= limit) labelText.append(' ✓');
    group.append(labelText);
    target.append(group);
    if (limit > 0) {
      const bar = element('div', null, 'meter');
      const fill = element('i');
      fill.style.width = Math.min(100, (value / limit) * 100) + '%';
      bar.append(fill);
      group.append(bar);
    }
  }
}

function receipt(plan, item, result, met, paid) {
  const total = Math.round(item.allowed * 100) * item.qty / 100;
  const credit = result.parts.reduce((sum, part) => sum + part.deductible, 0);
  const output = $('bill');
  const quantity = item.qty > 1 ? ' (' + cents.format(item.allowed) + ' × ' + item.qty + ')' : '';
  const planPays = Math.max(0, total - result.owe);
  output.innerHTML = claimLines({ lines: [
    ['Allowed price' + quantity, cents.format(total)],
    planShare(planPays, cents.format),
    ['Estimated deductible credit', cents.format(credit), 'sub'],
  ] }) + amountOwed(cents.format(result.owe)) +
    billSplitBar({ allowed: total, owe: result.owe, planPays, usd: n => cents.format(n) });
  billBalances($('afterBalances'), plan, item.service, met + credit, paid + result.owe);
}

// Supplemental price disclosures never feed plan comparisons or patient totals.
const referenceFiles = new Map();
function hasReferences(fips, issuer) {
  return fips.startsWith('50') || (fips.startsWith('36') && issuer === 'CDPHP');
}
async function supplementalPrices(fips, issuer) {
  const office = issuer === 'CDPHP';
  const path = office ? 'prices/references/CDPHP.json' : 'prices/hospitals/VT.json';
  if (!referenceFiles.has(path)) {
    referenceFiles.set(path, staticData(path).then(response => {
      if (!response.ok) throw new Error('Missing reference prices');
      return response.json();
    }).catch(error => {
      referenceFiles.delete(path);
      throw error;
    }));
  }
  return (await referenceFiles.get(path))[office ? fips : issuer];
}

let offlineCheck, offlineIdentity;
function priceBill() {
  $('spending-journey').replaceChildren();
  $('beforeBalances').replaceChildren();
  $('afterBalances').replaceChildren();
  $('billYear').textContent = yearNow || '';
  $('billContext').textContent = [$('billPlan').selectedOptions[0]?.text, yearNow].filter(Boolean).join(', ');
  $('billHeading').textContent = 'Estimated cost';
  const p = priced.find((row) => row.plan.id === $('billPlan').value)?.plan;
  const service = $('service');
  const old = service.value;
  $('videoAlternative').hidden = true;
  $('videoAlternative').textContent = '';
  const premiumOnly = premiumsOnly(p);
  const customChoice = 'Other service · enter a rate';
  const emptyBenefits = !Object.keys(p?.benefits || {}).length;
  const identity = [yearNow, county.value, zip.value.trim(), p?.id, p?.suffix, memberCount > 1].join('/');
  if (identity !== offlineIdentity) {
    $('offlineStatus').replaceChildren();
    $('offlineTools').open = false;
    offlineIdentity = identity;
  }
  const check = offlineCheck = {};
  const panel = $('hospitalPrices');
  const referenceKey = county.value + '/' + p?.issuer;
  if (!p || !hasReferences(county.value, p.issuer) || active !== 'estimate') {
    panel.hidden = true;
    delete panel.dataset.issuer;
  } else if (panel.dataset.issuer !== referenceKey) {
    panel.hidden = true;
    delete panel.dataset.issuer;
    Promise.all([import('./hospital-prices.mjs?v=64fe27b538'), supplementalPrices(county.value, p.issuer)]).then(([ui, data]) => {
      if (offlineCheck !== check) return;
      ui.renderHospitalPrices(panel, data);
      panel.dataset.issuer = referenceKey;
    }).catch(() => {
      if (offlineCheck !== check) return;
      panel.hidden = false;
      const summary = document.createElement('summary');
      summary.textContent = 'Reference prices could not load';
      panel.replaceChildren(summary, 'Reconnect and reload to retry.');
    });
  }
  const priceOnly = premiumOnly || emptyBenefits;
  $('offlineTools').hidden = priceOnly;
  $('offlineTools').querySelector('summary').textContent = priceOnly
    ? 'Save billing group prices offline' : 'Use this plan offline';
  const references = $('localReferences');
  if (references.dataset.plan !== identity) {
    references.replaceChildren();
    references.hidden = true;
    delete references.dataset.plan;
  }
  if (p && active === 'estimate') {
    const fips = county.value, postal = zip.value.trim();
    const panelReady = () => {
      if (priceOnly) $('offlineTools').hidden = references.hidden;
      if (premiumOnly && !references.hidden)
        $('bill').textContent = 'Local prices are available under your plan and in the offline calculator. Benefit details are missing for estimating your share.';
    };
    if (references.dataset.plan === identity) queueMicrotask(() => {
      if (offlineCheck === check) panelReady();
    });
    else import('./rates.js?v=579407e850').then(m => m.referencePrices(fips, postal, p, priceOnly)).then(panel => {
      if (offlineCheck !== check) return;
      references.dataset.plan = identity;
      if (panel) references.replaceChildren(panel);
      references.hidden = !panel;
      panelReady();
    }).catch(() => {
      if (offlineCheck !== check) return;
      references.hidden = false;
      references.textContent = 'Local prices could not load. Reconnect and reload to check this plan.';
    });
  }
  summary.querySelector('[data-track-care]').hidden = premiumOnly;
  $('spending').hidden = $('allowed').disabled = premiumOnly;
  $('changeCare').hidden = $('billPicker').hidden = $('bill-inputs').hidden = $('billPrices').hidden = premiumOnly;
  if (premiumOnly) {
    quoteFor = () => null;
    $('manual').hidden = $('priorField').hidden = $('addVisit').hidden = true;
    service.replaceChildren();
    $('rule').textContent = $('rateUsed').textContent = $('billNote').textContent = '';
    $('bill').textContent = p.missingReduction
      ? 'Reduced Silver benefits are unavailable. Check the plan documents for this version.'
      : state.value === 'NV'
        ? 'Visit costs are unavailable for this plan. Choose a plan with benefit details.'
        : 'Only premiums are available for this plan. Choose a plan with benefit details to estimate care costs.';
    return;
  }
  const choices = emptyBenefits
    ? [
        'Primary care',
        'Specialist',
        'Outpatient mental health',
        'Generic drugs',
        'Lab tests',
        'Imaging',
        'X-rays',
        'Chiropractic care',
        'Rehabilitative PT and OT',
        'Urgent care',
        'Emergency room',
      ]
    : Object.keys(p.benefits).sort();
  const allowCustom = p?.hcsc || p?.ambetter2026 || ibx(p) || jefferson(p);
  if (allowCustom) choices.push(customChoice);
  if (service.length !== choices.length || choices.some((k, i) => service.options[i].value !== k))
    service.replaceChildren(
      ...choices.map(
        (k) => new Option(p?.benefits[k + ' (hospital)'] ? k + ' (freestanding or office)' : k, k),
      ),
    );
  if (p)
    service.value =
      p.benefits[old] || (allowCustom && old === customChoice)
        ? old
        : p.benefits['Primary care']
          ? 'Primary care'
          : service.value;
  $('billHeading').textContent = billLabel || service.selectedOptions[0]?.text || 'Estimated cost';
  const manual = emptyBenefits || service.value === customChoice;
  $('manual').hidden = !manual;
  $('addVisit').hidden = manual;
  $('rateUsed').textContent = reference
    ? 'Using a rate example from ' + reference + '. Edit the allowed price to use a personal quote.'
    : '';
  if (rateCode) $('rateUsed').textContent +=
    ' Annual comparisons use each plan’s local price when at least three billing groups are available. Other plans use the amount shown here.';
  if (siteQuote) $('rateUsed').textContent +=
    ' Adding this visit compares prices for the same provider across plans. Plans without a match use this price as a benchmark.';
  const percent = $('method').value === 'percent';
  $('share').max = percent ? '100' : '1000000';
  const custom =
    $('share').value && $('share').validity.valid
      ? (percent ? $('share').value + '% Coinsurance' : '$' + $('share').value) +
        ($('after').checked ? ' after deductible' : '')
      : null;
  const rule = manual ? custom : p?.benefits[service.value];
  const provider = videoVisits(videoData, p)?.[service.value];
  if (provider) {
    $('videoAlternative').hidden = false;
    $('videoAlternative').textContent =
      'Video option · $0 for eligible visits via ' +
      provider +
      '. This bill estimate uses the office benefit. Confirm eligibility first.';
  }
  const details = limitNote(p?.limits?.[service.value]);
  const introductory = p && hasIntroVisits(p, service.value);
  $('priorField').hidden = !introductory;
  $('rule').textContent = rule
    ? [introductory ? 'Regular first-tier cost' : 'First in-network tier', rule, details]
        .filter(Boolean)
        .join(' · ')
    : '';
  $('billNote').textContent =
    (networkNote(p) ? networkNote(p) + ' ' : '') +
    (jefferson(p) && service.value === 'Specialist'
      ? 'This uses office prices. Jefferson lists eligible specialist video visits through its designated providers at $0. Confirm availability for your specialty. '
      : '') +
    (jefferson(p) && service.value === 'Urgent care'
      ? 'Use a designated urgent care center or facility. '
      : '') +
    (jefferson(p) && service.value.endsWith(' drugs')
      ? 'Confirm the tier for a 1–30 day fill. Some generics may cost less. '
      : '') +
    (ibx(p) &&
    (service.value === 'Eligible preventive care' || service.value.startsWith('Screening colonoscopy'))
      ? screeningNote(p) + ' '
      : '') +
    (ibx(p) && service.value === 'Emergency room'
      ? 'This estimate assumes no admission. Ask whether admission waives your ER copay. '
      : '') +
    (ibx(p) && service.value.endsWith(' drugs') ? pharmacyNetworkNote(p) + ' ' : '') +
    (p?.blueRetail && service.value.endsWith(' drugs') ? pharmacyNote(p) + ' ' : '') +
    (p?.links?.['Member payment summary'] && service.value.endsWith(' drugs')
      ? 'Use the tier for a covered 30-day fill. Confirm specialty rules, drug exceptions and brand substitution charges. '
      : '') +
    (p?.benefits[service.value + ' (hospital)']
      ? 'This estimate assumes a freestanding clinic or office. For hospital outpatient care, choose the hospital option. '
      : '') +
    (p?.localId && state.value === 'RI' && service.value === 'Primary care'
      ? 'Use this for sick visits outside a patient-centered medical home. Select the medical home rate if applicable. '
      : '') +
    (p?.standardTier?.[service.value] && !manual
      ? 'Estimate uses Enhanced providers. Standard providers cost ' + p.standardTier[service.value] + '. '
      : '') +
    (p?.rxSublimit && service.value.endsWith(' drugs')
      ? 'Enter prior drug spending only. If you also paid for medical services, your overall remaining limit may be lower. '
      : '') +
    ((p?.hcsc || p?.ambetter2026) && !manual
      ? (service.value.endsWith(' drugs')
          ? historicalNote(p)
          : 'Use office mental health visits and freestanding lab and imaging prices.') + ' '
      : '') +
    serviceNote(service.value) +
    (introductory
      ? (introNote(p) ||
          (p.design === 'Bronze'
            ? 'The deductible applies after the first three qualifying visits.'
            : 'The first three qualifying visits could cost $0.')) + ' '
      : '') +
    (memberCount > 1
      ? 'This quote assumes one family member has incurred all spending entered. Assign visits to people in My expected care for the annual comparison. '
      : '') +
    'Use a quote from the insurer or clinic. Check special rules for early visits and separately billed services.';
  $('addVisit').disabled = true;
  spendingProgress(p, service.value);
  const allowed = Number($('allowed').value);
  const paid = Number($('paid').value);
  const override = $('met').value !== '';
  const met = override ? Number($('met').value) : paid;
  const drug = service.value.endsWith(' drugs');
  const separateDed = drug && p?.ded.length > 1;
  const separateMax = drug && (p?.max.length > 1 || p?.rxSublimit);
  const independent = separateDed !== !!separateMax;
  app.spendingHint(separateMax);
  $('met').placeholder = independent ? 'Amount credited' : String(paid);
  $('metField').querySelector('summary').textContent = independent
    ? (separateDed ? 'Separate drug deductible' : 'Combined medical and drug deductible')
    : 'My deductible shows a different amount' + (override ? ' · ' + cents.format(met) : '');
  if (independent && paid > 0 && !override) $('metField').open = true;
  $('metHint').textContent = independent
    ? 'The deductible and spending limit cover different services. Enter your insurer’s deductible balance, including $0.'
    : 'Some copays count only toward the out-of-pocket limit. Enter the amount credited to your deductible, including $0. Leave blank to use what you’ve paid.';
  const spendingError = !$('paid').validity.valid || !$('met').validity.valid
    ? 'Enter nonnegative amounts in dollars and cents.'
    : independent && paid > 0 && !override
      ? 'Enter how much of the deductible you’ve met.'
      : !independent && met > paid
        ? 'Deductible met can’t exceed what you’ve paid. Check both amounts.'
        : '';
  $('spendingError').textContent = spendingError;
  $('spendingError').hidden = !spendingError;
  if (spendingError && override) $('metField').open = true;
  if (p && !spendingError) {
    billBalances($('beforeBalances'), p, service.value, met, paid);
    const { deductible, oopMax } = spendingLimits(p, service.value);
    if (deductible != null && oopMax != null) {
      $('spending-journey').innerHTML = spendingJourney({
        label: 'Your ' + yearNow + ' spending journey', deductible, oopMax, paid, deductibleMet: met, usd0: amount,
      });
      $('billYear').textContent = yearNow + ' · Deductible ' + amount(met) + '/' + amount(deductible) +
        ' · OOP ' + amount(paid) + '/' + amount(oopMax);
    }
  }
  const valid = p && rule && !spendingError && $('visits').validity.valid;
  const qty = +$('visits').value;
  const plan = manual ? { ...p, benefits: { [service.value]: rule } } : p;
  quoteFor = (price) =>
    valid
      ? estimateCare(
          plan,
          Array(qty).fill({ service: service.value, allowed: price }),
          met,
          paid,
          memberCount,
          +$('priorVisits').value,
        )
      : null;
  if (p?.localId && state.value === 'RI' && memberCount > 1 && p.family.max[0][0] == null) {
    $('bill').textContent =
      'The chart gives family totals only. Confirm individual limits within the family plan before estimating care.';
    return;
  }
  if (!valid || !$('allowed').value || !$('allowed').validity.valid) {
    $('bill').textContent = !p
      ? 'Check the household inputs.'
      : !rule
        ? 'Enter the cost-sharing rule from your plan to estimate this service.'
        : !valid
          ? 'Check your balances and number of services.'
          : 'Choose a price example or enter your insurer’s allowed price to see your estimate.';
    return;
  }
  const item = { service: service.value, allowed, qty: +$('visits').value, reference, siteQuote: siteQuote || undefined, rateCode: rateCode || undefined };
  const result = quoteFor(allowed);
  if (result) receipt(p, item, result, met, paid);
  else $('bill').textContent = details
    ? 'Check the plan’s limits before estimating this amount.'
    : 'This rule needs individual review. Check the benefit summary.';
  $('addVisit').disabled = !result;
  return item;
}
for (const id of ['met', 'paid', 'visits', 'method', 'share', 'after', 'priorVisits'])
  $(id).oninput = () => {
    bill();
    if (['paid','met','priorVisits'].includes(id) && $('spendingError').hidden && !$('spending').hidden) {
      const plan = priced.find(row => row.plan.id === $('billPlan').value)?.plan;
      const progress = spendingProgress(plan, $('service').value);
      if (progress) {
        const amount = key => $(key).value === '' ? null : Number($(key).value);
        progress.save(amount('paid'), amount('met'), Number($('priorVisits').value));
        editor.save();
      }
    }
    $('groupPrices')?.dispatchEvent(new Event('requote'));
  };
$('allowed').oninput = () => {
  $('priceChoices').querySelector('[aria-current]')?.removeAttribute('aria-current');
  expectedCode = null;
  reference = null;
  siteQuote = rateCode = null;
  billLabel = '';
  bill();
};
for (const id of ['billPlan', 'service'])
  $(id).onchange = () => {
    if (id === 'billPlan') {
      unitPrices.reset();
      selectionTabs(active);
    }
    if (id === 'billPlan' || (state.value === 'RI' && !archive)) $('priorVisits').value = '0';
    clearQuote(id === 'service' && $('service').value.endsWith(' drugs') === previousDrugBenefit);
    bill();
    showRates();
  };
$('changeCare').onclick = () => {
  const field = $('priceLookup').hidden ? $('service') : $('findPrice');
  field.focus({ preventScroll: true });
  field.closest('.panel').scrollIntoView({ block: 'start' });
};
$('addVisit').onclick = async () => {
  const item = bill();
  if (!item || $('addVisit').disabled || $('addVisit').ariaBusy === 'true') return;
  if (item.siteQuote || item.rateCode) {
    const current = request;
    const button = $('addVisit');
    button.ariaBusy = 'true';
    button.disabled = true;
    button.textContent = 'Checking plan prices…';
    try {
      const rates = await import('./rates.js?v=579407e850');
      await rates.visitRates(county.value, plans, [item]);
    } catch {
      if (current === request) bill();
      if (current === request && siteQuote === (item.siteQuote || null) && rateCode === (item.rateCode || null)) $('rateUsed').textContent +=
        ' Provider prices could not load. Try adding the visit again.';
      return;
    } finally {
      button.ariaBusy = 'false';
      button.textContent = 'Add to expected care';
      if (current === request && item.visitRates) bill();
    }
    if (current !== request || active !== 'estimate' || (item.siteQuote || null) !== siteQuote || (item.rateCode || null) !== rateCode || button.disabled) return;
    item.qty = +$('visits').value;
  }
  basket.push(item);
  app.openCare();
  $('scenario').querySelector('[value="-2"]').disabled = false;
  $('scenario').value = '-2';
  mode('results');
  render();
  $('modes').scrollIntoView({ block: 'start' });
};
function resetFilters() {
  for (const [id, key] of Object.entries(filters)) {
    const values = [...new Set(plans.map((p) => p[key]))].sort();
    $(id).closest('label').hidden = values.every((v) => !v);
    $(id).replaceChildren(new Option('All', ''), ...values.filter(Boolean).map((v) => new Option(v, v)));
  }
  $('drugFilter').value = '';
  $('travel').value = $('includes').value = '';
  $('cat').checked = $('hsa').checked = false;
  limit = 12;
}

async function load(file, active = signal) {
  const response = await staticData('data/' + file + '.json', active);
  if (!response.ok) throw new Error(file);
  return response.json();
}

async function marketplaceFile(code, file, countyId, year) {
  const active = signal;
  if (!mirror) {
    try {
      const market = await release.catalog(code, active);
      if (!countyId) return market.counties;
      const { catalog } = countyCatalog(market, code, countyId, year);
      // Supplementary local data attaches to a working copy only.
      return structuredClone(catalog);
    } catch {
      active.throwIfAborted();
      const fallback = await load(file, active);
      active.throwIfAborted();
      $('release-note').hidden = false;
      $('release-note').textContent = 'The December 20 release could not be verified. Showing the site’s earlier catalog for the selected year. Check details with your marketplace.';
      return fallback;
    }
  }
  return load(file, active);
}

function loadCurrentPremiums() {
  const panel = $('currentPremiums');
  const target = panel.querySelector('div');
  if (!panel.open || panel.hidden || target.querySelector('input')) return;
  const fips = county.value;
  const code = state.value;
  const slot = element('div', 'Loading 2027 premiums…');
  target.replaceChildren(slot);
  import('./benchmarks.mjs?v=fae8fc529a')
    .then((m) => m.show(slot, code, fips, exchanges[code]))
    .catch(() => {
      slot.textContent = 'Unable to load 2027 premiums. Close and reopen to retry.';
    });
}
$('currentPremiums').ontoggle = loadCurrentPremiums;

function loadStandardDesigns() {
  const panel = $('standardDesigns');
  const target = panel.querySelector('div');
  if (!panel.open || panel.hidden || target.querySelector('select, ul')) return;
  const fips = county.value;
  const code = state.value;
  const slot = element('div', 'Loading 2027 information…');
  target.replaceChildren(slot);
  const name = counties[fips][0];
  import('./standards.js?v=88c1f2ca89')
    .then((m) => m.show(slot, fips, name, code))
    .catch(() => {
      slot.textContent = 'Unable to load 2027 information. Close and reopen to retry.';
    });
}
$('standardDesigns').ontoggle = loadStandardDesigns;

$('toggleHistorical').onclick = () => {
  showHistorical2026 = !showHistorical2026;
  ambetterStandalone = false;
  $('workspace').classList.remove('ambetter-only');
  const hideFor2027First = syncHistoricalGate(yearNow) && !workplaceMember;
  $('workspace').hidden = hideFor2027First;
  $('findPharmacy').hidden = hideFor2027First;
  $('saveLocal').disabled = hideFor2027First || (!priced.length && !$('results').classList.contains('no-enrollees')) || restoring;
  if (!hideFor2027First) $('workspace').scrollIntoView({ block: 'nearest' });
};

$('privacyLink').onclick = () => {
  const settings = $('saved');
  app.present('Your privacy', [settings], { expand: [settings] });
};
// Adapt priced catalog services to the same example cards as the service
// books. Match the visit type and retain each release's own rate evidence.
function showExamples(choices, survey) {
  const examples = new Map(choices.examples);
  const groups = Object.create(null);
  for (const [name, lines] of examples) (groups[lines[0].service] ??= []).push(name);
  for (const [name, visits] of Object.entries(survey.entries)) {
    const [kind, qty] = Object.entries(visits)[0];
    const code = kind === 'pcp' ? '99213' : '99214';
    const visit = choices.services.find(([, [line]]) => line.reference.endsWith(' · ' + code));
    if (!visit) continue;
    examples.set(name, [{ ...visit[1][0], qty }]);
    (groups[surveyGroup] ??= []).push(name);
  }
  const member = $('careMember');
  const selection = () => new Set(basket.filter(item =>
    +$('scenario').value === -2 && item.member === Number(member.value) && item.example).map(item => item.example));
  exampleGuide({
    modal: app.modal, groups, member, surveySamples: survey.surveySamples, selection,
    hint: 'Shared services use the higher count for the same person and rate. Adjust quantities in Expected care. Nonlocal amounts are examples.',
    individual: () => {
      $('presets').open = true;
      $('careCategory').value = 'single';
      presetInput.value = '';
      presetInput.dispatchEvent(new Event('input'));
      presetInput.focus();
    },
    search: (query, category) => {
      const words = query.toLowerCase().trim().split(/\s+/);
      return Object.entries(groups).flatMap(([group, names]) => {
        if (category && group !== category) return [];
        const found = names.filter(name => {
          const text = [group, name, ...examples.get(name).flatMap(line =>
            [line.label, line.service, line.reference.split(' · ').at(-1)])].join(' ').toLowerCase();
          return words.every(word => text.includes(word));
        });
        return found.length ? [[group, found]] : [];
      });
    },
    details: name => examples.get(name).map(line =>
      line.qty + ' × ' + (line.label || line.service) + (line.nonlocal ? ' · nonlocal' : '')),
    toggle: name => {
      const who = Number(member.value);
      const added = selection().has(name);
      const alternate = survey.alternate.get(name);
      basket = basket.filter(item => item.member !== who ||
        (item.example !== name && (!alternate || item.example !== alternate)));
      if (!added) basket.push(...examples.get(name).map(line => ({ ...line, member: who, example: name })));
      $('scenario').querySelector('[value="-2"]').disabled = !basket.length;
      $('scenario').value = basket.length ? '-2' : '-1';
      render();
    },
  });
}

// Bind the shared shopping search to the existing local benchmark picker.
// Keep the live input when the same choices move into the examples dialog.
const browse = $('scenarioChoices');
const shortcuts = {
  visit: 'Doctor visits', therapy: 'Therapy', blood: 'Blood tests',
  imaging: 'Imaging', examples: 'More examples',
};
browse.innerHTML = careSearch(shortcuts, 'presetQuery', 'Try knee MRI, therapy or 85025');
function browseGroups(groups = []) {
  const buttons = Object.fromEntries(groups.map(([name]) => [name, name]));
  browse.querySelector('.chips').outerHTML = careGroups({
    ...buttons, medicines: 'Prescriptions',
    ...Object.fromEntries(Object.entries(shortcuts).filter(([, name]) => !Object.hasOwn(buttons, name))),
  });
  browse.querySelector('[data-group="medicines"]').removeAttribute('aria-pressed');
}
const presetInput = $('presetQuery');
function markCareGroup(group) {
  browse.dataset.kind = group;
  for (const chip of browse.querySelectorAll('[aria-pressed]'))
    chip.setAttribute('aria-pressed', String(chip.dataset.group === group));
}
presetInput.addEventListener('input', () => {
  if (!$('presets').open) {
    $('careCategory').value = '';
    $('presets').open = true;
  }
  markCareGroup('');
});
$('careCategory').addEventListener('change', () => markCareGroup(''));
browse.onclick = event => {
  const chip = event.target.closest('[data-group]');
  if (!chip) return;
  const group = chip.getAttribute('aria-pressed') === 'true' ? '' : chip.dataset.group;
  if (group === 'medicines') {
    if (browse.closest('dialog[open]')) $('modal').close();
    $('care-rx').click();
    return;
  }
  $('presets').open = true;
  $('careCategory').value = group === 'examples' ? group : '';
  presetInput.value = group !== 'examples' && Object.hasOwn(shortcuts, group) ? group : '';
  markCareGroup(group);
  presetInput.oninput?.();
  presetInput.focus({ preventScroll: true });
  presetInput.select();
  browse.scrollIntoView({ block: 'nearest' });
};
const calculatorTitle = 'What could a year of coverage cost?';
$('howLink').onclick = () => {
  const info = $('methodology');
  info.open = true;
  info.querySelector('summary').focus();
  info.scrollIntoView({block:'start'});
};
function areaPath(code, id, historical = false) {
  return countyRoute(code, id ? counties[id]?.[0] : '', historical);
}
function updateAddress() {
  const url = areaPath(state.value, county.value, archive);
  if (url !== location.pathname + location.search + location.hash || !history.state?.state)
    history.replaceState({state: state.value, county: county.value, archive}, '', url);
}
function shareAddress(hash) {
  return location.origin + location.pathname + hash.replace(/^#[A-Z]{2}\/\d{5}\//, '#');
}
$('resetArea').onclick = () => {
  editor.clear();
  // Clear in-memory estimates, preserving the current county and any saved copy.
  updateAddress();
  location.reload();
};
function landscape(code) {
  const art = $('stateArt');
  const local = Boolean(code && states[code]);
  art.hidden = !local;
  if (local) art.src = './landscapes/' + code + '.svg';
  else art.removeAttribute('src');
  $('resetArea').hidden = !local;
  $('builtDate').hidden = !local;
}

// Statewide totals belong to the directory. DC opens its only area directly.
function showStateCoverage() {
  const note = $('stateCoverage');
  if (!note) return;
  note.hidden = true;
  if (archive || (county.value && county.options.length > 2)) return;
  try {
    const text = JSON.parse($('coverageCounts').textContent)[state.value];
    if (text) {
      note.textContent = text;
      note.hidden = false;
    }
  } catch {
    // An unavailable summary must not prevent loading plans.
  }
}

function directoryHeader(name) {
  const picking = Boolean(name);
  $('introTitle').textContent = picking ? 'Health plans in ' + name : state.value ? 'What could care cost?' : calculatorTitle;
  $('introTitle').closest('.wrap').classList.toggle('picking-area', picking);
  $('introCopy').hidden = county.parentElement.hidden = picking;
  $('locationLabel').hidden = Boolean(state.value);
  app.refreshLocation();
}

function closeDirectory() {
  $('countyPrompt').hidden = true;
  directoryHeader();
  $('browseCounties').textContent = 'Browse counties';
  $('browseCounties').setAttribute('aria-expanded', 'false');
}

// County catalogs load asynchronously. Leave focus alone if someone has
// already moved on to an unrelated control or is reopening saved details.
function focusLocation(field) {
  if (!restoring && [document.body, state, county].includes(document.activeElement))
    field.focus({ preventScroll: true });
}

function showDirectory() {
  const nav = $('countyDirectory');
  const prompt = $('countyPrompt');
  prompt.querySelector('.county-search')?.remove();
  nav.replaceChildren();
  const name = states[state.value][0];
  if (!county.value) {
    directoryHeader(name);
    document.title = 'Health plans in ' + name + ' · BenefitPredict';
  }
  nav.setAttribute('aria-label', 'Counties and equivalent areas in ' + name);
  for (const option of county.options) {
    if (!option.value) continue;
    const link = element('a', option.text);
    link.href = areaPath(state.value, option.value, archive);
    link.dataset.county = option.value;
    if (option.value === county.value) link.setAttribute('aria-current', 'location');
    const arrow = element('span', '→');
    arrow.setAttribute('aria-hidden', 'true');
    link.append(arrow);
    nav.append(link);
  }
  prompt.hidden = false;
  $('browseCounties').textContent = 'Hide county list';
  $('browseCounties').setAttribute('aria-expanded', 'true');
  return countySearch(nav);
}

$('browseCounties').onclick = () => {
  if ($('countyPrompt').hidden) showDirectory().focus();
  else closeDirectory();
};
$('countyDirectory').onclick = (event) => {
  const link = event.target.closest('a[data-county]');
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (link.hasAttribute('aria-current')) closeDirectory();
  else {
    history.pushState({area:true}, '', link.href);
    county.value = link.dataset.county;
    selectCounty();
    window.scrollTo(0, 0);
  }
  county.focus({preventScroll:true});
};
window.addEventListener('popstate', event => {
  if (!event.state?.state) return;
  shared = null;
  state.value = event.state.state;
  const postal = location.hash.slice(1);
  if (event.state.archive === archive && Object.hasOwn(counties, event.state.county)) {
    county.value = event.state.county;
    selectCounty(postal);
  } else selectState(event.state.county, event.state.archive, postal);
});

// A saved comparison is always reopened explicitly. Do not mix a demo
// basket into that household while they decide whether to resume.
function savedHere(id) {
  if (!savingAllowed()) return false;
  try {
    const raw = localStorage.getItem(storageKey);
    return !!raw && decode(raw).county === id;
  } catch { return false; }
}

async function selectCounty(postal = '', guide) {
  const panel = $('medicaidPlans');
  const host = county.value ? $('member-programs') : $('state-programs');
  host.append(panel);
  $('member-programs').hidden = true;
  if (county.value || panel.dataset.county) {
    showMedicaid(panel, guide ?? loadMedicaid(state.value), states[state.value]?.[0], county.value, counties[county.value]?.[0]);
  }
  const current = ++request;
  signal = navigation.start();
  plans = [];
  resetLocation();
  zip.value = '';
  $('zipPicker').hidden = $('zipField').hidden = true;
  $('countyReference')?.remove();
  const id = county.value;
  updateAddress();
  showStateCoverage();
  hide(id ? 'Loading plans…' : '');
  if (!id) {
    focusLocation(showDirectory());
    return;
  }
  if (!archive) attachAdditions($('county-additions'), state.value, id, signal);
  $('browseCounties').hidden = county.options.length <= 2;
  if (!archive && hasReferencePrices(state.value)) {
    $('currentPremiums').hidden = false;
    $('currentPremiums').querySelector('summary').textContent =
      (state.value === 'NY'
        ? '2027 · Estimate savings for one adult in '
        : ['KY', 'VA'].includes(state.value)
          ? '2027 · Check insurers and estimate premiums in '
          : '2027 · Estimate premiums and compare quotes in ') + counties[id][0];
  }
  $('standardDesigns').hidden = !['CT', 'MN', 'ME', 'MA', 'NM', 'IL'].includes(state.value);
  $('standardDesigns').querySelector('summary').textContent =
    state.value === 'IL'
      ? '2027 Illinois · Compare plan benefits, medicines and personal quotes'
      : state.value === 'NM'
        ? '2027 New Mexico · Compare BCBS and Presbyterian plans'
        : state.value === 'MA'
          ? '2027 Massachusetts · Individual plan and ConnectorCare costs'
          : state.value === 'ME'
            ? '2027 Maine · Compare Clear Choice care costs and county premium examples'
            : state.value === 'MN'
              ? '2027 Minnesota · Insurers and Silver premiums in ' + counties[id][0]
              : '2027 Connecticut · Compare standard care costs and county premium examples';
  if (!archive && !hasSupplement(state.value) && states[state.value][1] === 2026) {
    if (!$('standardDesigns').hidden) {
      $('standardDesigns').open = true;
      loadStandardDesigns();
    } else if (!$('currentPremiums').hidden) {
      $('currentPremiums').open = true;
      loadCurrentPremiums();
    }
  }
  const [name, region, file] = counties[id];
  try {
    const catalogKey = currentSupplement() ? state.value + '27/' + id : state.value + '/' + file;
    const catalog = marketplaceFile(state.value, catalogKey,
      id, currentSupplement() ? 2027 : states[state.value][1]);
    const market = state.value;
    const loadRetail = () =>
      staticData('rx/retail/' + market + '2027.json')
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    const [data, travel, video, retail, historical] = await Promise.all([
      catalog,
      travelFile(state.value, currentSupplement() ? 2027 : states[state.value][1]),
      videoFile(state.value, currentSupplement() ? 2027 : states[state.value][1]),
      ['FL', 'OH'].includes(market) && states[market][1] === 2027
        ? catalog.then((data) =>
            data.plans.some((p) => p.id.startsWith(market === 'FL' ? '56503FL' : '80627OH'))
              ? loadRetail()
              : null,
          )
        : ['AL', 'LA', 'MT', 'NC', 'NH', 'OK', 'TX', 'WY'].includes(market) && states[market][1] === 2027
          ? loadRetail()
          : null,
      ['IL', 'NM', 'KY', 'MN'].includes(state.value) &&
      !currentSupplement() &&
      states[state.value][1] === 2026
        ? fetch('./standards/' + state.value + '2026.json')
            .then((r) => (r.ok ? r.json() : null))
            .catch(() => null)
        : null,
    ]);
    if (current !== request) return;
    if (data.year !== (currentSupplement() ? 2027 : states[state.value][1])) throw new Error('Year mismatch');
    travelData = travel;
    $('travelMissing').hidden = !travel?.unavailable;
    videoData = video;
    $('videoMissing').hidden = !video?.unavailable;
    if (data.reference40) {
      const [bronze, silver, benchmark] = data.reference40.map(monthly);
      const reference = element(
        'span',
        name +
          ' · Estimated monthly examples at age 40 before savings from the county pricing report. Lowest Bronze ' +
          bronze +
          ', lowest Silver ' +
          silver +
          ', benchmark Silver ' +
          benchmark +
          '. ',
        'hint',
      );
      reference.id = 'countyReference';
      const source = element('a', 'Colorado Health Insurance (coloradohealthinsurance.com)');
      source.href = 'https://coloradohealthinsurance.com/reports/colorado-health-insurance-prices-2027';
      source.target = '_blank';
      source.rel = 'noopener noreferrer';
      reference.append(source);
      $('year').append(reference);
    }
    area = data.areas || region;
    plans = data.plans;
    yearNow = data.year;
    rewardModel = { customRewards: false, caps: {} };
    rewardControls();
    offlineArea({ state: market, county: id, year: data.year, signal, file: catalogKey, mirror });
    await editor.open(state.value, id, !!shared || restoring || exampleVisit);
    if (current !== request) return;
    for (const plan of plans) {
      const list = medicaList(plan);
      if (list) plan.links['Drug list'] = list;
    }
    if (historical) for (const plan of plans) attachHistorical(plan, historical, data.year);
    if (retail || market === 'OH') for (const plan of plans) attachRetail(plan, retail);
    for (const plan of plans)
      if (['Bronze', 'Expanded Bronze', 'Catastrophic'].includes(plan.metal)) plan.hsa = true;
    for (const option of $('scenario').options) {
      const example = +option.value;
      if (example >= 0) option.disabled = !plans.some((plan) => plan.examples[example] != null);
    }
    if ($('scenario').selectedOptions[0]?.disabled) $('scenario').value = '-1';
    if (currentSupplement()) for (const plan of plans) plan.directoryId = plan.id + '@27';
    // One county lookup for the first example, wizard and service picker.
    let pending;
    careChoices = function () {
      return pending ??= import('./rates.js?v=579407e850')
        .then(async rates => ({ rates, choices: await rates.presets(id, data.plans, data.year) }))
        .catch(error => {
          pending = null;
          throw error;
        });
    };
    $('presets').hidden = !plans.some(p => Object.keys(p.benefits).length);
    $('quickCare').replaceChildren();
    browseGroups();
    $('more-examples').onclick = async () => {
      const status = $('quickStatus');
      const source = fetch(surveyURL(), {
        credentials: 'omit', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(3000),
      }).then(response => response.ok ? response.json() : null).catch(() => null);
      status.textContent = 'Loading care examples…';
      try {
        const [{ choices }, data] = await Promise.all([careChoices(), source]);
        if (current !== request || active !== 'results' || $('modal').open) return;
        status.textContent = '';
        showExamples(choices, visitScenarios(data));
      } catch {
        if (current === request) status.textContent = 'Care examples could not load. Try adding individual services.';
      }
    };
    $('quickCare').hidden = $('presets').hidden;
    $('more-examples').hidden = $('more-examples').nextElementSibling.hidden = $('presets').hidden;
    $('quickStatus').textContent = '';
    const starters = ['Routine care', 'Two primary care visits', 'Weekly therapy', 'Knee injury with MRI',
      'Sleep apnea evaluation with home test', 'New specialist and follow-up', 'Monthly therapy', 'Chest X-ray and office visit'];
    let examples = $('presets').hidden ? [] : starters;
    if (!$('presets').hidden) {
      // Slow optional benchmarks must never strand the entire calculator.
      // If they arrive late they are still available to the picker, without
      // overwriting any selections the person has made in the meantime.
      let timer;
      const options = await Promise.race([
        careChoices().catch(() => null),
        new Promise(resolve => { timer = setTimeout(resolve, 4000, null); }),
      ]);
      clearTimeout(timer);
      if (current !== request) return;
      if (options) {
        browseGroups(options.rates.serviceGroups(options.choices.services.map(([, [item]]) => item)));
        const available = options.choices.examples.map(([name]) => name);
        examples = starters.filter(name => available.includes(name));
        const name = app.initialCare(available);
        if (name && !restoring && !exampleVisit && !shared && !savedHere(id) && !basket.length && $('scenario').value === '-1') {
          const [, lines] = options.choices.examples.find(([label]) => label === name);
          basket = lines.map(line => ({ ...line, example: name, member: 0 }));
          starterLines = basket.map(line => ({ line, qty: line.qty }));
          $('scenario').querySelector('[value="-2"]').disabled = false;
          $('scenario').value = '-2';
        }
      }
    }
    $('zipField').hidden = typeof area === 'string' && !plans.some((p) => p.zips);
    if (!$('zipField').hidden && /^\d{5}$/.test(postal)) zip.value = postal;
    $('zipPicker').hidden = $('zipField').hidden;
    if (!$('zipField').hidden) {
      homeZips.start(id, plans, area);
      if (!zip.value) focusLocation(zip);
    }
    document.title =
      name +
      ', ' +
      state.value +
      ' · ' +
      (is2027EstimateFirst(data.year) ? '2027 estimates & 2026 reference plans' : data.year + ' plans') +
      ' · BenefitPredict';
    resetFilters();
    $('presets').open = false;
    $('presetsList').replaceChildren();
    $('singleList').replaceChildren();
    $('exampleGroup').hidden = $('serviceGroup').hidden = true;
    markCareGroup('');
    $('presetQuery').oninput = $('careCategory').onchange = null;
    $('presetQuery').value = $('careCategory').value = '';
    $('careCategory').options.length = 3;
    $('careMember').selectedIndex = 0;
    $('careQty').value = '1';
    app.careStarters($('quickCare'), examples, async (label, button) => {
      const status = $('quickStatus');
      if (button.getAttribute('aria-pressed') === 'true') {
        basket = basket.filter(item => item.example !== label);
        if (!basket.length) {
          $('scenario').value = '-1';
          $('scenario').querySelector('[value="-2"]').disabled = true;
        }
        status.textContent = '';
        render();
        return;
      }
      status.textContent = 'Loading care prices…';
      button.disabled = true;
      try {
        const { choices } = await careChoices();
        if (current !== request || $('workspace').hidden) return;
        const items = choices.examples.find(([name]) => name === label)?.[1];
        if (!items) {
          status.textContent = 'This example has no complete estimate here. Browse services below to add individual visits.';
          return;
        }
        if (!basket.some(item => item.example === label))
          basket.push(...items.map(item => ({ ...item, example: label, member: 0 })));
        $('scenario').querySelector('[value="-2"]').disabled = false;
        $('scenario').value = '-2';
        render();
        status.textContent = label + ' included. Adjust quantities' +
          (memberCount > 1 ? ' and change the person receiving care' : '') + ' below.' +
          (items.some(item => item.nonlocal) ? ' Includes nonlocal sample prices.' : '');
      } catch {
        if (current === request) status.textContent = 'Prices could not load. Try again.';
      } finally {
        button.disabled = false;
      }
    }, () => {
      basket = [];
      $('scenario').value = '-1';
      $('scenario').querySelector('[value="-2"]').disabled = true;
      render();
    });
    let loaded = false;
    $('presets').ontoggle = async () => {
      if (!$('presets').open || $('presets').hidden || loaded) return;
      loaded = true;
      $('careStatus').textContent = 'Loading care options…';
      try {
        const { rates, choices } = await careChoices();
        if (current !== request) return;
        rates.showChoices(choices, (items) => {
          if ($('presets').closest('dialog[open]')) $('modal').close();
          const start = careRows(basket).length;
          basket.push(...items);
          $('scenario').querySelector('[value="-2"]').disabled = false;
          $('scenario').value = '-2';
          render();
          const added = $('basket').children[start];
          added.tabIndex = -1;
          added.focus({ preventScroll: true });
          added.scrollIntoView({ block: 'nearest' });
        });
      } catch {
        loaded = false;
        if (current === request)
          $('careStatus').textContent = 'Care options could not load. Close and reopen to retry.';
      }
    };
    if (shared && shared.state === state.value && shared.county === id && shared.year === data.year) {
      if (!$('zipField').hidden) {
        $('sharedStatus').hidden = false;
        $('sharedStatus').textContent = 'Enter your ZIP to see which shared plans are available.';
      }
    } else {
      if (shared) {
        $('sharedStatus').hidden = false;
        $('sharedStatus').textContent =
          'This shared plan year is unavailable here. Showing the current local catalog.';
      }
      shared = null;
    }
    render();
  } catch {
    if (current === request) hide('Could not load plans. Try reselecting your county.');
  }
}

async function selectState(wanted, historical = false, postal = '') {
  $('ai-guide').href = state.value ? '/' + state.value.toLowerCase() + '/ai/' : '/ai/';
  archive = hasSupplement(state.value) && historical;
  const current = ++request;
  signal = navigation.start();
  const code = state.value;
  showStateHelp($('stateHelp'), code);
  // A deep link renders the state and then its county. Share one guide
  // request across those renders, even if it fails before the catalog loads.
  $('state-programs').append($('medicaidPlans'));
  const guide = loadMedicaid(code);
  showMedicaid($('medicaidPlans'), guide, states[code]?.[0]);
  if (code === 'WA') return location.assign(countyRoute(code));
  landscape(code);
  plans = [];
  resetLocation();
  document.title = 'Compare US marketplace plans · BenefitPredict';
  county.disabled = true;
  county.replaceChildren(new Option('Choose a county', ''));
  $('zipPicker').hidden = $('zipField').hidden = $('year').hidden = $('areaLink').hidden = true;
  history.replaceState({area:true}, '', areaPath(code));
  hide(code ? 'Loading counties…' : 'Choose your state to get started.');
  if (!code) return focusLocation(state);
  try {
    const data = await marketplaceFile(code, code);
    if (current !== request) return;
    counties = data;
    const [name, baseYear] = states[code];
    const year = currentSupplement() ? 2027 : baseYear;
    $('year').hidden = $('areaLink').hidden = false;
    $('year').className = year === 2026 ? 'archive' : '';
    $('year').replaceChildren(
      element('strong', name + ' · ' + year + (year === 2026 ? ' historical plans' : ' marketplace plans')),
    );
    const built = 'Data Dec 12, 2026';
    $('builtDate').textContent = built;
    $('year').append(element('span', 'Source dates vary', 'hint'));
    if (hasSupplement(code)) {
      if (code === 'CA' && !archive)
        $('year').append('2027 rates use your ZIP and county. Standard plan benefits may have exceptions.');
      if (code === 'MD' && !archive)
        $('year').append(
          'Approved 2027 rates before savings. Kaiser serves parts of Calvert, Charles and Frederick counties. ZIP matches there and CareFirst PPO issuer assignments use the prior county map. Confirm availability with Maryland Health Connection. ',
        );
      if (code === 'CO' && !archive) {
        const directory = element('a', 'Plan directory ↗');
        directory.href = 'https://coloradohealthinsurance.com/plans';
        directory.target = '_blank';
        directory.rel = 'noopener noreferrer';
        $('year').append(
          'Compare standard benefits and care costs. For annual totals, enter a monthly quote before savings from Connect for Health Colorado on each plan. Quotes clear when ages or location change and are never saved or shared. Verify ZIP eligibility and any reduced cost sharing. ',
          directory,
        );
      }
      if (code === 'DC' && !archive)
        $('year').append(
          'Before savings. CareFirst publishes age-specific premiums. Enter a DC Health Link quote on any Kaiser plan. Your quote overrides proposed rates. Quotes clear when you change ages or location and are never saved or shared. ',
        );
      if (code === 'ID' && !archive)
        $('year').append(
          'Idaho publishes monthly nonsmoker premiums at age 40. Other ages use the state age curve unless carrier rates are available. Some plans serve only part of a rating area. Confirm availability and costs with Your Health Idaho. ',
        );
      if (code === 'NY' && !archive)
        $('year').append(
          '2027 household premiums before savings. County matches use continuing plan IDs and carrier filings. Availability may have changed. Child-only plans are excluded. Confirm your plan, dependent ages and financial help with NY State of Health. ',
        );
      if (code === 'VT' && !archive)
        $('year').append(
          '26 plans from both carriers. Premiums use household tiers, regardless of age. Catastrophic plans are missing. Confirm the plan, savings and drug coverage with Vermont Health Connect. ',
        );
      if (code === 'PA' && !archive)
        $('year').append(
          '2027 nonsmoker premiums come from approved Pennsylvania rate filings. Some plans have only general benefit limits. Check your network tier, family deductible and savings at Pennie.',
        );
      if (code === 'NV' && !archive)
        $('year').append(
          '2027 premiums and individual deductibles come from Nevada’s rate review. Visit estimates are limited to plans with verified marketplace benefits. Confirm plan details at Nevada Health Link.',
        );
      if (code === 'NJ' && !archive)
        $('year').append(
          element(
            'span',
            '2027 premiums use state rates and insurer service areas. Horizon and UnitedHealthcare have premiums only. Verify exact plan availability with Get Covered New Jersey.',
          ),
        );
      if (code === 'RI' && !archive)
        $('year').append(
          element(
            'span',
            'Approximate premiums from HealthSource RI’s rounded examples at ages 21, 40 and 60. Estimates use the federal age curve. Confirm availability and any state assistance with HealthSource RI.',
          ),
        );
      if (isOregon())
        $('year').append(
          element(
            'span',
            'Approximate premiums before savings. Oregon publishes age-40 examples. Other ages use the state age curve. Check exact rates, service areas and eligibility with the marketplace.',
          ),
        );
      const toggle = element('button', archive ? 'See 2027 plans' : 'See historical 2026 plans', 'secondary');
      toggle.onclick = () => selectState(county.value, !archive);
      $('year').append(toggle);
    }
    if (year === 2026) {
      $('year').append('These rates apply only to 2026. ');
      if (['IL', 'NM', 'KY', 'MN'].includes(code))
        $('year').append('Selected plans include standard visit and prescription costs. ');
    }
    const official = marketplaceLink(code, 'Check 2027 plans and savings in ' + name + ' ↗');
    const simple = $('year').childNodes.length === 2 && year === 2027;
    $('year').classList.toggle('simpleYear', simple);
    $(simple ? 'market-resources' : 'year-slot').append($('year'));
    $('year').append(official);
    $('areaLink').href =
      'https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/' +
      code.toLowerCase() +
      '-gra';
    for (const [id, [label]] of Object.entries(data).sort((a, b) => a[1][0].localeCompare(b[1][0])))
      county.add(new Option(label, id));
    county.disabled = false;
    county.value = Object.hasOwn(data, wanted)
      ? wanted
      : county.options.length === 2
        ? county.options[1].value
        : '';
    await selectCounty(postal, guide);
  } catch {
    if (current === request) hide('Could not load counties. Try reselecting your state.');
  }
}


state.onchange = () => {
  shared = null;
  selectState();
};
window.addEventListener('hashchange', () => {
  if (parseShortlist(location.hash) || /^#(?:202[67]\/|\d{5}$)/.test(location.hash)) return location.reload();
  // County cards are real links, so Back restores the list and new tabs work.
  const route = /^#([A-Z]{2})(?:\/(\d{5})(?:\/(2026))?)?$/.exec(location.hash);
  if (!route || !Object.hasOwn(states, route[1])) return;
  const [, code, id, year] = route;
  shared = null;
  if (code !== state.value || county.disabled || (year === '2026') !== archive) {
    state.value = code;
    selectState(id, year === '2026');
  } else {
    county.value = Object.hasOwn(counties, id) ? id : '';
    selectCounty();
  }
  if (id) {
    county.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
});
// Retain the first adult and additional ages separately for prescription rules
// and backwards compatibility with saved comparisons.
function showCoveredAges() {
  $('coveredAges').value = [age.value, $('ages').value].filter(Boolean).join(', ');
}
$('coveredAges').oninput = () => {
  const [adult, ...others] = $('coveredAges').value.split(',');
  age.value = /^\s*\d{1,3}\s*$/.test(adult) ? adult.trim() : '';
  $('ages').value = others.join(',').trim();
  premiumQuotes.clear();
  limit = 12;
  render();
};
county.onchange = () => selectCounty();
for (const id of [
  'age',
  'ages',
  'dcSilver',
  'dcProposed',
  'tier',
  'dependents',
  'size',
  'income',
  'aid',
  'zip',
  'scenario',
  'rewards',
  'video',
  'sort',
  'company',
  'metal',
  'type',
  'drugFilter',
  'includes',
  'travel',
  'cat',
  'hsa',
])
  $(id).oninput = () => {
    if (id === 'age' || id === 'ages') {
      showCoveredAges();
      premiumQuotes.clear();
    }
    if (id === 'size') customSize = !!$('size').value;
    if (id === 'income') $('aid').checked = !!$('income').value || $('income').validity.badInput;
    if (id === 'aid' && !$('aid').checked) $('income').value = '';
    if (id === 'zip') { unitPrices.reset(); if (reference) clearQuote(); }
    limit = 12;
    render();
  };
$('more').onclick = () => {
  limit += 12;
  render();
};
$('reset').onclick = () => {
  estimatePicker.close();
  $('priceLookup').hidden = true;
  providers.clear();
  networks.clear();
  onlySelected = false;
  resetFilters();
  render();
};

const householdExamples = [
  ['29', 'Weekly therapy'],
  ['40, 39, 8, 5', 'Routine care'],
  ['52', 'Knee injury with MRI'],
];
app.bindProfiles(householdExamples, ({ index }) =>
  areaPath(state.value, county.value, archive) + '#example-' + index + '-');
try {
  Object.assign(states, await load('states'));
  const { code, id, year: historyYear, legacy, postal, example } = routeInput(document.documentElement.dataset, location);
  if (!legacy && code && id && /^#202[67]\//.test(location.hash))
    shared = parseShortlist('#' + code + '/' + id + '/' + location.hash.slice(1));
  stateOptions(state, states, code);
  await selectState(id, (shared?.year || Number(historyYear)) === 2026, postal);
  const profile = example && householdExamples[example[1]];
  if (profile && !$('workspace').hidden && !$('profiles').hidden) {
    app.openCare();
    household.restore([]);
    $('coveredAges').value = profile[0];
    $('coveredAges').oninput();
    [...$('quickCare').children].find(button => button.dataset.starter === profile[1])?.click();
  }
} catch {
  hide('State directory unavailable. Please reload the page.');
}

$('sharePicks').onclick = () => {
  const hash = shortlist(state.value, county.value, yearNow, selected);
  if (!hash) return;
  $('picksUrl').value = shareAddress(hash);
  $('sharePanel').hidden = false;
  $('copyStatus').textContent = '';
  $('picksUrl').select();
};
$('copyPicks').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('picksUrl').value);
    $('copyStatus').textContent = 'Link copied.';
  } catch {
    $('picksUrl').select();
    $('copyStatus').textContent = 'Copy the selected link.';
  }
};

function reportSave(message) {
  $('saveStatus').textContent = message;
}
function savedControls() {
  try {
    const exists = localStorage.getItem(storageKey) !== null;
    $('openLocal').hidden = $('eraseLocal').hidden = !exists;
    $('saveLocal').textContent = exists ? 'Replace saved comparison' : 'Save on this device';
    $('saved').querySelector('summary').textContent = exists
      ? 'Saved comparison'
      : 'Save or reopen';
  } catch {
    reportSave('Browser storage is unavailable. You can still compare plans.');
  }
}
savedControls();
window.addEventListener('storage', savedControls);
$('eraseLocal').onclick = () => {
  try {
    localStorage.removeItem(storageKey);
    savedControls();
    reportSave('Saved copy deleted. Current entries stay on screen until you reload.');
  } catch {
    reportSave('Could not delete the saved copy. Check your browser storage settings.');
  }
};
$('saveLocal').onclick = () => {
  if ($('workspace').hidden || !savingAllowed()) return;
  try {
    const raw = JSON.stringify(
      snapshot(
        {
          state: state.value,
          county: county.value,
          year: yearNow,
          selected,
          onlySelected,
          customSize,
          rewardModel,
          members: household.save(),
          basket,
          medicines,
          providers,
        },
        $,
      ),
    );
    decode(raw);
    localStorage.setItem(storageKey, raw);
    savedControls();
    reportSave('Comparison saved in this browser. Save again to keep later changes.');
  } catch {
    reportSave('Could not save this comparison. Check your entries and available browser storage.');
  }
};

async function reopen(s) {
  if (
    !Object.hasOwn(states, s.state) ||
    s.state === 'WA' ||
    (states[s.state][1] !== s.year && !(hasSupplement(s.state) && s.year === 2027))
  )
    throw new Error();
  shared = null;
  state.value = s.state;
  customSize = !!s.inputs.size;
  age.value = s.inputs.age;
  await selectState(s.county, s.year === 2026);
  if (s.rewardModel) {
    rewardModel = s.rewardModel;
    rewardControls();
  }
  if (county.value !== s.county || !plans.length) throw new Error();
  $('scenario').querySelector('[value="-2"]').disabled = !s.basket.length;
  restoreFields(s.inputs, $);
  household.restore(s.members);
  priorEnrollees=null;
  showCoveredAges();
  priced = [];
  // Resolve ZIP-specific plans and available filter options before fetching
  // any optional data. Don't show an interim premiums-only ranking.
  render();
  $('workspace').hidden = true;
  if ((!priced.length && !$('results').classList.contains('no-enrollees')) || yearNow !== s.year || (+$('scenario').value === -2 && !s.basket.length))
    throw new Error();
  const [matches, presets] = await Promise.all([
    s.providers.length
      ? import('./places.js?v=215ee1ecc6').then((m) => m.restoreListings(s.county, plans, s.providers))
      : new Map(),
    s.basket.some((i) => i.preset)
      ? import('./rates.js?v=579407e850').then((m) => m.presets(s.county, plans, s.year, true))
      : [],
    s.medicines.length
      ? import('./rx.js?v=959a29710c').then((m) => {
          rxModule = m;
          return m.start(s.state, s.county, s.year, priced, pinMedicine);
        })
      : null,
  ]);
  const options = presets.flatMap(([, items]) => items);
  const rules = new Map(s.medicines.map((name) => [name, rxModule.currentRules(name)]));
  const items = s.basket.map(
    ({
      service,
      qty,
      member,
      allowed,
      reference,
      medicine,
      example,
      preset,
      siteQuote,
      rateCode,
      benchmark,
      units,
      pricingUnit,
      rxCode,
      ncTiers,
    }) => {
      if (preset) {
        const code = reference?.split(' · ').at(-1);
        const current =
          options.find((i) => i.reference === reference && i.service === service) ??
          options.find((i) => i.service === service && i.reference.split(' · ').at(-1) === code);
        if (!current) throw new Error();
        return { ...current, qty, member, example };
      }
      if (benchmark) {
        allowed = rxModule.currentPrice(service, units, pricingUnit, rxCode);
        if (allowed == null) throw new Error();
      }
      return {
        service,
        qty,
        member,
        allowed,
        reference,
        siteQuote,
        rateCode,
        benchmark,
        units,
        pricingUnit,
        rxCode,
        ncTiers,
        rules: medicine ? rules.get(service) : undefined,
      };
    },
  );
  const visits = items.filter(item => item.siteQuote || item.rateCode);
  if (visits.length) {
    const rates = await import('./rates.js?v=579407e850');
    await rates.visitRates(s.county, plans, visits);
  }
  basket = items;
  for (const [name, summary] of rules) medicines.set(name, summary);
  for (const [label, clinician] of s.providers) {
    providers.set(label, clinician);
    networks.set(label, matches.get(label) || new Map());
  }
  const renamed = new Map(plans.filter((p) => p.previousId).map((p) => [p.previousId, p.id]));
  selected = new Set(s.selected.map((id) => renamed.get(id) || id));
  onlySelected = s.onlySelected === true;
  if (onlySelected) limit = Math.max(limit, selected.size);
  readyToDisplay = true;
  render();
  restoreFields(s.inputs, $);
  household.restore(s.members);
  priorEnrollees=null;
  showCoveredAges();
  $('household').open = false;
  render();
  const notes = ['Saved comparison reopened. Review prices and eligibility before choosing a plan.'];
  if (s.providers.some(([label]) => !networks.get(label).size))
    notes.push('A listing could not be matched. Remove it to see other plans.');
  if (selected.size !== s.selected.length) notes.push('Some saved plans are unavailable.');
  if ([...rules.values()].some((map) => ![...map.values()].some(Boolean)))
    notes.push('Some medicines could not be verified.');
  if (items.some((item) => item.reference && !item.localRates))
    notes.push('Individual price quotes retain the amounts you saved.');
  reportSave(notes.join(' '));
}
$('openLocal').onclick = async () => {
  if (restoring) return;
  restoring = true;
  const controls = [$('calculator-hero'), $('modes'), $('extraModes'), $('workspace'), $('year'), $('saved')];
  for (const node of controls) node.inert = true;
  reportSave('Rechecking your saved comparison…');
  try {
    await reopen(decode(localStorage.getItem(storageKey)));
  } catch {
    reportSave(
      'Could not fully reopen this comparison. The copy is unchanged. Try again or start a new comparison.',
    );
    if ($('workspace').hidden && plans.length) {
      plans = [];
      resetLocation();
      hide('Reselect your county to start a fresh comparison.');
    }
  } finally {
    restoring = readyToDisplay = false;
    for (const node of controls) node.inert = false;
    $('saveLocal').disabled = $('workspace').hidden || (!priced.length && !$('results').classList.contains('no-enrollees'));
    $('openLocal').focus({ preventScroll: true });
  }
};

// Resume only after a same-tab homepage click for this exact county.
try {
  const requested = sessionStorage.getItem('benefitpredict.reopen');
  if (requested) {
    sessionStorage.removeItem('benefitpredict.reopen');
    if (requested === location.pathname && localStorage.getItem('benefitpredict.no_remember') !== '1') {
      const saved = decode(localStorage.getItem(storageKey));
      if (saved.state === state.value && saved.county === county.value) $('openLocal').click();
    }
  }
} catch { /* Storage unavailable or comparison removed during navigation. */ }
}
