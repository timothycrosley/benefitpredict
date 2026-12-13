import { familyGuide } from './eligibility.mjs';
import { travelFile, travelTerms } from './travel.mjs';
import { videoFile, videoVisits, annualComparison } from './video.mjs';
import { withRewards } from './rewards.mjs';
import approvalMarkets from './approvals/markets.mjs';
import { hsaProjection, checkLine } from './checks.mjs';
import { storageKey, snapshot, decode, restoreFields, shortlist, parseShortlist } from './saved.mjs';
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

const $ = (id) => document.getElementById(id);
const state = $('state'),
  county = $('county'),
  zip = $('zip'),
  age = $('age');
const filters = { company: 'issuer', metal: 'metal', type: 'type' };
const states = {};
const medicines = new Map();
const providers = new Map();
let shared = parseShortlist(location.hash);
let restoring = false,
  readyToDisplay = false;
let reference = null;
let quoteFor = () => null;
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
document.addEventListener('open-ambetter', async (event) => {
  const origin = event.target;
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
    origin.focus();
    origin.scrollIntoView({ block: 'center' });
    back.remove();
  };
  panel.parentElement.querySelector('button.networkBack')?.remove();
  back.classList.add('networkBack');
  panel.before(back);
});
function mode(id, directoryPlan, fromBill = false) {
  active = id;
  for (const btn of $('modes').children) {
    const chosen = btn.dataset.mode === id;
    btn.setAttribute('aria-pressed', String(chosen));
    $(btn.dataset.mode).hidden = !chosen;
  }
  if (id === 'estimate') {
    showRates();
    billApproval();
  }
  if (id === 'guide') showGuide(fromBill);
  if (id === 'directory') countyNetwork();
  if (id === 'directory')
    import('./places.js')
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
    import('./rx.js')
      .then((m) => {
        rxModule = m;
        if (active === id && priced.length) m.start(state.value, county.value, yearNow, priced, pinMedicine);
      })
      .catch(() => {
        $('drugStatus').textContent = 'Drug lists unavailable. Please reload.';
      });
}
for (const btn of $('modes').children) btn.onclick = () => mode(btn.dataset.mode);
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
function resetLocation() {
  $('countyPrompt').hidden = true;
  county.removeAttribute('aria-describedby');
  networkPanel = null;
  $('designNetwork').replaceChildren();
  resetInputs('publicGuide');
  $('pregnant').checked = $('publicGuide').open = false;
  $('publicResult').replaceChildren();
  videoData = travelData = null;
  $('video').checked = false;
  $('rewards').checked = false;
  $('currentPremiums').open = false;
  $('currentPremiums').hidden = true;
  $('currentPremiums').querySelector('div').replaceChildren();
  $('standardDesigns').open = false;
  $('standardDesigns').hidden = true;
  $('standardDesigns').querySelector('div').replaceChildren();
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
  $('findPrice').value = '';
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
  $('after').checked = false;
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
    return 'The first three primary care visits cost $20 each, including virtual visits. Later visits are subject to the deductible.';
  if (plan?.freeVisits && (plan.id.startsWith('DC27-') || plan.id === '28137MD0370004'))
    return 'The first three qualifying primary care visits are free per person.';
  if (plan?.freeVisits && (plan.id.startsWith('94506DC') || plan.id.startsWith('90296MD')))
    return plan.freeVisits['Primary care'] === 1
      ? 'One free visit per member shared across primary care, mental health, substance use and children’s eye exams.'
      : 'The first three qualifying visits per member are free across primary care, mental health and substance use. Other visits may count.';
  if (plan?.earlyCopay)
    return 'The first three primary and urgent care visits combined cost $30 each per person before the deductible.';
  if (/^(ID27-|38128ID)/.test(plan?.id) && plan.freeVisits)
    return plan.freeVisits['Primary care']
      ? 'The first three primary care visits are free per person.'
      : 'The first outpatient mental health visit is free per person.';
  if (plan?.primaryAllowance)
    return plan.primaryAllowance === 1
      ? 'The first primary care visit has a copay before the deductible.'
      : 'The first three primary care visits have a copay before the deductible.';
  if (plan?.id?.startsWith('78124NY') && !plan.nyStandard && plan.beforeDeductibleVisits)
    return 'The first three qualifying primary care and specialist visits combined have a copay before the deductible.';
  if (/^(56184|78124)NY/.test(plan?.id) && plan.freeVisits && !plan.nyStandard)
    return 'The first three primary care visits are free.';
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
    return 'The first three qualifying primary care and outpatient mental health visits combined are free. Other qualifying visits may count.';
  if (plan?.freeVisits) {
    const count = plan.freeVisits['Primary care'];
    if (plan.links?.['Highmark plan guide'])
      return 'The first three qualifying primary care visits are free per person.';
    if (plan.id?.startsWith('VT27-'))
      return (
        'First ' +
        count +
        ' qualifying primary care and mental health office visits combined per member at $0' +
        (plan.familyVisitLimit ? ', up to ' + plan.familyVisitLimit + ' visits per family' : '') +
        '. Ask about other visits that share this allowance.'
      );
    return [
      count === 1
        ? 'The first sick visit is free.'
        : count === 2
          ? 'The first two sick visits are free.'
          : '',
      plan.freeVisits['Outpatient mental health']
        ? 'The first two outpatient behavioral health visits are free.'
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
    manual ? 'Enter a copay to estimate costs' : featured ? 'Estimate care costs →' : 'Estimate care costs',
    'secondary',
  );
  btn.onclick = () => openBill(plan.id);
  return btn;
}

function premiumEntry(p, premium) {
  const form = element('form');
  form.id = 'quote-' + p.id;
  const example = p.rateExamples?.[age.valueAsNumber];
  if (memberCount === 1 && example) {
    const [low, high] = example;
    form.append(
      element(
        'p',
        'DC regulator’s rounded monthly example for Kaiser ' +
          p.metal +
          ' at age ' +
          age.value +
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
      expectedCode,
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
        ? 'Video saves ' + cents.format(savings) + ' this year'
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

function card(
  {
    plan: p,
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
  scenario,
) {
  const article = element('article', null, 'panel');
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
  article.append(element('p', meta.join(' · '), 'meta'), element('h3', p.name));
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
    metric(group ? 'Family medical deductible' : 'Medical deductible', amount(ded)),
    metric(group ? 'Family out-of-pocket limit' : 'Out-of-pocket limit', amount(max)),
  );
  article.append(metrics);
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
  addTravel(article, p);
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
    const lines = basket
      .filter((i) => i.localRates)
      .map((i) => {
        const match = i.localRates.get(p.id);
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
  article.append(details);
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
    article.append(evidence);
  }
  const actions = element('div', null, 'actions');
  const check = element('input');
  check.type = 'checkbox';
  check.checked = selected.has(p.id);
  check.setAttribute('aria-label', 'Compare ' + p.name);
  const label = element('label', null, 'check');
  label.append(check, 'Compare');
  check.onchange = () => {
    if (check.checked) selected.add(p.id);
    else selected.delete(p.id);
    if (!selected.size) onlySelected = false;
    if (onlySelected) render();
    else showSelections();
  };
  actions.append(label);
  actions.append(estimateAction(p));
  const find = element('button', 'Find care', 'secondary');
  find.setAttribute('aria-label', 'Find care for ' + p.name);
  find.onclick = () => {
    mode('directory', p);
    $('modes').scrollIntoView({ block: 'start' });
  };
  actions.append(find);
  article.append(actions);
  return article;
}

function hide(message) {
  $('saveLocal').disabled = true;
  $('workspace').hidden = true;
  $('status').textContent = message;
  $('cards').replaceChildren();
}

let rareBenefits = new Set();
let memberCount = 1;
function updateFamilyGuide() {
  const pregnant = $('pregnant').checked;
  $('babiesField').hidden = !pregnant;
  const result = $('publicResult');
  result.replaceChildren();
  const fields = ['publicIncome', 'publicSize', ...(pregnant ? ['babies'] : [])];
  if (fields.some((id) => !$(id).validity.valid)) {
    result.textContent = 'Check household size, income and the number of babies expected.';
    return;
  }
  const size = Number($('publicSize').value || $('publicSize').placeholder);
  const income = $('publicIncome').value === '' ? null : $('publicIncome').valueAsNumber;
  const babies = pregnant ? Number($('babies').value || 1) : 0;
  const rows = familyGuide(state.value, size, income, babies);
  if (!rows.length) {
    result.textContent = 'Enter a household size to see the guidelines.';
    return;
  }
  const title = document.createElement('strong');
  title.textContent = states[state.value][0] + ' · 2026 monthly guidelines';
  result.append(title);
  for (const row of rows) {
    const p = document.createElement('p');
    p.className = 'small';
    p.textContent = row;
    result.append(p);
  }
}
$('publicGuide').oninput = updateFamilyGuide;
$('checkFamily').onclick = () => {
  $('publicGuide').open = true;
  $('pregnant').focus();
  $('publicGuide').scrollIntoView({ block: 'start' });
};
function render() {
  if (!plans.length) return;
  if (!age.validity.valid) return hide('Enter a whole age from 18 to 120.');
  const postal = $('zipField').hidden ? '' : zip.value.trim();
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
  $('household').querySelector('summary').textContent = federal ? 'Household & savings' : 'Household ages';
  const vermont = state.value === 'VT' && !archive;
  $('household').hidden = !family && !vermont;
  $('ages').closest('label').hidden = $('agesHint').hidden = !family;
  if (vermont) $('household').querySelector('summary').textContent = 'Household savings';
  const others =
    family && $('ages').value.trim()
      ? $('ages')
          .value.split(',')
          .map((x) => (/^\s*\d{1,3}\s*$/.test(x) ? Number(x) : NaN))
      : [];
  const ages = [age.valueAsNumber, ...others];
  const tier = family ? 0 : +$('tier').value;
  const extended = tier === 4 || tier === 7;
  $('dependentsField').hidden = !extended;
  const adults = tier === 1 || tier >= 5 ? 2 : 1;
  const dependents = extended
    ? $('dependents').validity.valid
      ? +$('dependents').value
      : 3
    : [0, 0, 1, 2, 3, 1, 2, 3][tier];
  memberCount = family ? ages.length : adults + dependents;
  const members = family
    ? ages.map((a, i) => 'Person ' + (i + 1) + ' · age ' + (Number.isInteger(a) ? a : '?'))
    : Array.from({ length: memberCount }, (_, i) =>
        i < adults ? 'Adult ' + (i + 1) : 'Dependent ' + (i - adults + 1),
      );
  const picker = $('careMember');
  const selectedMember = picker.selectedIndex;
  $('careMemberField').hidden = memberCount < 2;
  picker.replaceChildren(...members.map((name, i) => new Option(name, i)));
  picker.selectedIndex = selectedMember >= 0 && selectedMember < memberCount ? selectedMember : 0;
  const invalidAge =
    (extended && !$('dependents').validity.valid) || ages.some((n) => !Number.isInteger(n) || n > 120);
  const size = $('size').value ? Number($('size').value) : memberCount;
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
  const useAid = federal && $('aid').checked;
  $('incomeFields').hidden = !useAid;
  const invalidAid =
    useAid &&
    (!Number.isInteger(size) ||
      size < memberCount ||
      size > 99 ||
      !$('income').value ||
      !$('income').validity.valid);
  $('publicSize').placeholder = invalidAge
    ? ''
    : String(useAid && Number.isInteger(size) && size >= memberCount && size <= 99 ? size : memberCount);
  $('babyGuide').hidden = scenario !== 0;
  updateFamilyGuide();
  let local =
    invalidAge || invalidAid ? [] : localPlans(plans, area, postal, ages, scenario, +$('tier').value);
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
        ? 'Check the ages. Use whole numbers from 0 to 120 separated by commas.'
        : invalidAid
          ? 'Enter annual income and a household size at least as large as the number enrolling.'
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
  $('savings').hidden = !message;
  $('savings').textContent = message;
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
  const stale = basket.some((item) => item.member >= memberCount);
  $('assignment').textContent =
    scenario === -2 && stale
      ? 'Someone was removed. Choose who needs each unassigned service to restore annual estimates.'
      : '';
  if (scenario === -2) {
    const items = basket.flatMap((item) =>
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
  local = local.map((row) => withRewards(row, state.value, yearNow, ages, $('rewards').checked));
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
    shared = null;
  }
  priced = local;
  $('saveLocal').disabled = !local.length || restoring;
  $('workspace').hidden = false;
  $('custom').hidden = !plans.some((p) => Object.keys(p.benefits).length);

  $('basket').hidden = scenario !== -2;
  $('basket').replaceChildren();
  for (const [i, item] of basket.entries()) {
    const line = element('div', null, 'small');
    const remove = element('button', 'Remove', 'secondary');
    remove.onclick = () => {
      basket.splice(i, 1);
      if (!basket.length) {
        $('scenario').value = '-1';
        $('scenario').querySelector('[value="-2"]').disabled = true;
      }
      render();
    };
    const minus = element('button', '−', 'secondary');
    const plus = element('button', '+', 'secondary');
    minus.setAttribute('aria-label', 'Decrease ' + item.service);
    plus.setAttribute('aria-label', 'Increase ' + item.service);
    minus.disabled = item.qty <= 1;
    plus.disabled = item.qty >= 365;
    minus.onclick = () => {
      item.qty--;
      render();
    };
    plus.onclick = () => {
      item.qty++;
      render();
    };
    line.append(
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
      element('br'),
      minus,
      plus,
      remove,
    );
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
        item.member = Number(pick.value);
        render();
        $('basket').children[i].querySelector('select')?.focus({ preventScroll: true });
      };
      line.insertBefore(pick, minus);
      if (item.qty > 1 && memberCount > 1 && !item.rules) {
        const split = element('button', 'Split visits', 'secondary');
        split.onclick = () => {
          item.qty--;
          basket.splice(i + 1, 0, { ...item, qty: 1, member: ((item.member ?? 0) + 1) % memberCount });
          render();
          $('basket').children[i + 1].querySelector('select').focus();
        };
        line.append(split);
      }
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
        basket[i] = {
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
  const ids = new Set(priced.map((row) => row.plan.id));
  selected = new Set([...selected].filter((id) => ids.has(id)));
  if (!selected.size) onlySelected = false;
  showSelections();
  updateBillPlans();
  mode(active);
  $('status').textContent = '';

  $('description').textContent =
    scenario === -2
      ? memberCount > 1
        ? 'Choose who needs each service. We apply each person’s costs in order against their own and the family’s limits, starting at zero. Check assignments if you change the order of ages. Missing limits can prevent an estimate.'
        : 'Your quotes are applied in order for one person, starting at zero. Prices may vary between plans.'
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
  matches.sort(sortBy($('sort').value));
  $('filters').querySelector('summary').textContent =
    'Filter plans' +
    (matches.length < local.length &&
    (drugFilter ||
      $('travel').value ||
      $('includes').value ||
      $('hsa').checked ||
      Object.keys(filters).some((id) => $(id).value))
      ? ' · Active'
      : '');
  $('count').textContent = matches.length + (matches.length === 1 ? ' plan' : ' plans');
  $('notice').textContent =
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
  const ranked = matches.filter((row) => row.total != null).length;
  const sorted = matches.slice().sort(sortBy('total'));
  const best = sorted[0];
  const withBenefits = sorted.find((row) => Object.keys(row.plan.benefits).length);
  $('custom').disabled = !withBenefits;
  $('custom').onclick = () => openBill(withBenefits?.plan.id);
  $('leader').hidden = best?.total == null || onlySelected;
  if (best?.total != null) {
    const link = estimateAction(best.plan, true);
    $('leader').replaceChildren(
      element(
        'div',
        ranked < matches.length
          ? (ranked === 1 ? 'Only available estimate' : 'Lowest available estimate') +
              ' · ' +
              ranked +
              ' of ' +
              matches.length +
              ' plans priced'
          : $('rewards').checked && matches.some((row) => row.reward?.credit)
            ? 'Lowest annual estimate after rewards'
            : scenario === -1
              ? 'Lowest estimated annual premium'
              : 'Lowest estimated cost for the care entered',
        'eyebrow',
      ),
      element('h2', best.plan.name),
      element('strong', amount(best.total / 100) + ' / year'),
      element(
        'p',
        (best.plan.rateExamples || best.plan.quoteRequired
          ? premiumQuotes.has(best.plan.id)
            ? 'Your quote · '
            : 'Proposed premium estimate · Kaiser’s 2027 rate filing · '
          : premiumBasis()
            ? premiumBasis() + ' · '
            : '') +
          monthly(best.premium) +
          ' monthly premium' +
          (scenario === -1 ? ' · Care costs excluded' : ' · ' + amount(best.care) + ' for care') +
          (best.reward?.credit
            ? ' · Includes ' + monthly(best.reward.credit) + ' in estimated ' + best.reward.name + ' rewards'
            : '') +
          ' · ' +
          yearNow,
        'small',
      ),
      link,
    );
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
  $('cards').replaceChildren(...matches.slice(0, limit).map((row) => card(row, scenario)));
  $('more').hidden = matches.length <= limit;
}

function showSelections() {
  const hash = shortlist(state.value, county.value, yearNow, selected);
  $('sharePicks').disabled = !hash;
  $('sharePicks').textContent = selected.size > 100 ? 'Share up to 100 plans' : 'Share plans';
  if ($('picksUrl').value !== location.origin + location.pathname + hash) $('sharePanel').hidden = true;
  $('selection').hidden = !selected.size;
  $('compare').textContent = onlySelected ? 'Back to results' : 'Compare selected (' + selected.size + ')';
}
$('compare').onclick = () => {
  onlySelected = !onlySelected;
  limit = onlySelected ? selected.size : 12;
  render();
};
$('clearSelection').onclick = () => {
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
  for (const [name, value] of Object.entries(p.benefits))
    benefits.append(
      metric(name, [benefitLabel(p, name, value), limitNote(p.limits?.[name])].filter(Boolean).join(' · ')),
    );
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
  select.replaceChildren(...Array.from($('billPlan').options, (o) => new Option(o.text, o.value)));
  select.value = previous;
  if (!guideChoice()) select.value = $('billPlan').value;
  renderGuide();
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
    const more = element('details');
    more.append(element('summary', 'Check in-network costs and visit limits'), rules);
    addServiceNotes(more, p);
    if (p.includes?.length) more.append(element('p', 'Other benefits to check · ' + p.includes.join(' · ')));
    box.append(more);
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
$('guidePlan').onchange = renderGuide;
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
  const prev = $('billPlan').value;
  const options = priced
    .slice()
    .sort(sortBy('total'))
    .map(
      ({ plan: p }) =>
        new Option(p.issuer + ' · ' + p.name + (premiumsOnly(p) ? ' (visit costs unavailable)' : ''), p.id),
    );
  $('billPlan').replaceChildren(...options);
  if (prev && !options.some((o) => o.value === prev)) {
    clearQuote();
    $('priorVisits').value = '0';
  }
  if (options.some((o) => o.value === prev)) $('billPlan').value = prev;
  bill();
}
function clearQuote(keepBalances = false) {
  resetInputs('lineCheck');
  expectedCode = null;
  reference = null;
  $('allowed').value = $('share').value = '';
  if (!keepBalances) $('met').value = $('paid').value = '';
  $('after').checked = false;
}
function showRates() {
  const p = priced.find((row) => row.plan.id === $('billPlan').value)?.plan;
  $('rates').hidden = $('priceLookup').hidden = true;
  import('./rates.js')
    .then((m) =>
      m.display(
        county.value,
        p,
        $('service').value,
        (amount, code, category, billingCode) => {
          if (category) {
            if (category !== $('service').value) {
              clearQuote(!$('service').value.endsWith(' drugs'));
              $('service').value = category;
            }
            $('findPrice').value = '';
            showRates();
          }
          if (category && billingCode === null) $('visits').value = '1';
          expectedCode = billingCode;
          reference = code;
          $('allowed').value = amount;
          bill();
          $('bill').scrollIntoView({ block: 'nearest' });
        },
        (amount) => quoteFor(amount)?.owe,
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

function bill() {
  quoteFor = () => null;
  const item = priceBill();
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
function priceBill() {
  const p = priced.find((row) => row.plan.id === $('billPlan').value)?.plan;
  const service = $('service');
  const old = service.value;
  $('videoAlternative').hidden = true;
  $('videoAlternative').textContent = '';
  const premiumOnly = premiumsOnly(p);
  const customChoice = 'Other service · enter a rate';
  const emptyBenefits = !Object.keys(p?.benefits || {}).length;
  $('allowed').disabled = premiumOnly;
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
  const manual = emptyBenefits || service.value === customChoice;
  $('manual').hidden = !manual;
  $('addVisit').hidden = manual;
  $('rateUsed').textContent = reference
    ? 'Using a rate example from ' + reference + '. Change the price above to use a personal quote.'
    : '';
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
            : 'The first three qualifying visits are free.')) + ' '
      : '') +
    (memberCount > 1
      ? 'This quote assumes one family member has incurred all spending entered. Assign visits to people in My expected care for the annual comparison. '
      : '') +
    'Use a quote from the insurer or clinic. Check special rules for early visits and separately billed services.';
  $('addVisit').disabled = true;
  const allowed = Number($('allowed').value),
    met = Number($('met').value),
    paid = Number($('paid').value);
  const valid = p && rule && ['met', 'paid', 'visits'].every((id) => $(id).validity.valid);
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
      : 'Enter the negotiated price to see your estimate.';
    return;
  }
  const item = { service: service.value, allowed, qty: +$('visits').value, reference };
  const result = quoteFor(allowed);
  $('bill').textContent = result
    ? 'You’d owe about ' +
      cents.format(result.owe) +
      ' · ' +
      cents.format(result.parts.reduce((a, b) => a + b.deductible, 0)) +
      ' toward the deductible.'
    : details
      ? 'Check the plan’s limits before estimating this amount.'
      : 'This rule needs individual review. Check the benefit summary.';
  $('addVisit').disabled = !result;
  return item;
}
for (const id of ['met', 'paid', 'visits', 'method', 'share', 'after', 'priorVisits'])
  $(id).oninput = () => {
    bill();
    $('groupPrices')?.dispatchEvent(new Event('requote'));
  };
$('allowed').oninput = () => {
  expectedCode = null;
  reference = null;
  bill();
};
for (const id of ['billPlan', 'service'])
  $(id).onchange = () => {
    if (id === 'billPlan' || (state.value === 'RI' && !archive)) $('priorVisits').value = '0';
    clearQuote();
    bill();
    showRates();
  };
$('addVisit').onclick = () => {
  const item = bill();
  if (!item || $('addVisit').disabled) return;
  basket.push(item);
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

async function load(file) {
  const response = await fetch('./data/' + file + '.json');
  if (!response.ok) throw new Error(file);
  return response.json();
}

$('currentPremiums').ontoggle = () => {
  const panel = $('currentPremiums');
  const target = panel.querySelector('div');
  if (!panel.open || panel.hidden || target.querySelector('input')) return;
  const fips = county.value;
  const code = state.value;
  const slot = element('div', 'Loading 2027 premiums…');
  target.replaceChildren(slot);
  import('./benchmarks.mjs')
    .then((m) => m.show(slot, code, fips, exchanges[code]))
    .catch(() => {
      slot.textContent = 'Unable to load 2027 premiums. Close and reopen to retry.';
    });
};

$('standardDesigns').ontoggle = () => {
  const panel = $('standardDesigns');
  const target = panel.querySelector('div');
  if (!panel.open || panel.hidden || target.querySelector('select, ul')) return;
  const fips = county.value;
  const code = state.value;
  const slot = element('div', 'Loading 2027 information…');
  target.replaceChildren(slot);
  const name = counties[fips][0];
  import('./standards.js')
    .then((m) => m.show(slot, fips, name, code))
    .catch(() => {
      slot.textContent = 'Unable to load 2027 information. Close and reopen to retry.';
    });
};

async function selectCounty() {
  const current = ++request;
  plans = [];
  resetLocation();
  zip.value = '';
  $('zipField').hidden = true;
  $('countyReference')?.remove();
  const id = county.value;
  history.replaceState(null, '', '#' + state.value + (id ? '/' + id : '') + (archive ? '/2026' : ''));
  hide(id ? 'Loading plans…' : '');
  if (!id) {
    $('countyPrompt').hidden = false;
    $('countyHint').textContent =
      'Choose your county to see available plans in ' + states[state.value][0] + '.';
    county.setAttribute('aria-describedby', 'countyHint');
    $('previewDenver').hidden = state.value !== 'CO' || archive || !Object.hasOwn(counties, '08031');
    return;
  }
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
  const [name, region, file] = counties[id];
  try {
    const catalog = load(currentSupplement() ? state.value + '27/' + id : state.value + '/' + file);
    const market = state.value;
    const loadRetail = () =>
      fetch('./rx/retail/' + market + '2027.json')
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
    $('zipField').hidden = typeof area === 'string' && !plans.some((p) => p.zips);
    document.title = name + ', ' + state.value + ' · ' + data.year + ' plans · BenefitPredict';
    resetFilters();
    $('presets').hidden = !plans.some((p) => Object.keys(p.benefits).length);
    $('presets').open = false;
    $('presetsList').replaceChildren();
    $('singleList').replaceChildren();
    $('exampleGroup').hidden = $('serviceGroup').hidden = true;
    $('presetQuery').oninput = $('careCategory').onchange = null;
    $('presetQuery').value = $('careCategory').value = '';
    $('careCategory').options.length = 3;
    $('careMember').selectedIndex = 0;
    $('careQty').value = '1';
    let loaded = false;
    $('presets').ontoggle = async () => {
      if (!$('presets').open || $('presets').hidden || loaded) return;
      loaded = true;
      $('careStatus').textContent = 'Loading care options…';
      try {
        const rates = await import('./rates.js');
        const choices = await rates.presets(id, data.plans, data.year);
        if (current !== request) return;
        rates.showChoices(choices, (items) => {
          const start = basket.length;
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

async function selectState(wanted, historical = false) {
  archive = hasSupplement(state.value) && historical;
  const current = ++request;
  const code = state.value;
  showStateHelp($('stateHelp'), code);
  if (code === 'WA') return location.assign('../wa/');
  plans = [];
  resetLocation();
  document.title = 'Compare US marketplace plans · BenefitPredict';
  county.disabled = true;
  county.replaceChildren(new Option('Choose a county', ''));
  $('zipField').hidden = $('year').hidden = $('areaLink').hidden = true;
  history.replaceState(null, '', '#' + code);
  hide(code ? 'Loading counties…' : 'Choose your state to get started.');
  if (!code) return;
  try {
    const data = await load(code);
    if (current !== request) return;
    counties = data;
    const [name, baseYear] = states[code];
    const year = currentSupplement() ? 2027 : baseYear;
    $('year').hidden = $('areaLink').hidden = false;
    $('year').className = year === 2026 ? 'archive' : '';
    $('year').replaceChildren(
      element('strong', name + ' · ' + year + (year === 2026 ? ' historical plans' : ' marketplace plans')),
    );
    $('year').append(element('span', 'Data built Dec 12, 2026 · Source dates vary', 'hint'));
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
    const official = element('a', 'Check 2027 plans and savings in ' + name + ' ↗');
    official.href = exchanges[code] || 'https://www.healthcare.gov/see-plans/';
    official.target = '_blank';
    official.rel = 'noopener noreferrer';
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
    await selectCounty();
  } catch {
    if (current === request) hide('Could not load counties. Try reselecting your state.');
  }
}

if (matchMedia('(max-width:800px)').matches) $('filters').open = false;
$('previewDenver').onclick = () => {
  county.value = '08031';
  county.dispatchEvent(new Event('change', { bubbles: true }));
  county.focus();
};
state.onchange = () => {
  shared = null;
  selectState();
};
window.addEventListener('hashchange', () => {
  if (parseShortlist(location.hash)) location.reload();
});
county.onchange = selectCounty;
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
    if (id === 'age' || id === 'ages') premiumQuotes.clear();
    if (id === 'zip' && reference) clearQuote();
    limit = 12;
    render();
  };
$('more').onclick = () => {
  limit += 12;
  render();
};
$('reset').onclick = () => {
  $('findPrice').value = '';
  $('priceLookup').hidden = true;
  providers.clear();
  networks.clear();
  onlySelected = false;
  resetFilters();
  render();
};

try {
  Object.assign(states, await load('states'));
  for (const [code, [name, year]] of Object.entries(states).sort((a, b) => a[1][0].localeCompare(b[1][0])))
    state.add(new Option(name + ' · ' + (hasSupplement(code) ? 2027 : year), code));
  const [code, id, historyYear] = location.hash.slice(1).split('/');
  state.value = Object.hasOwn(states, code) ? code : '';
  await selectState(id, historyYear === '2026');
} catch {
  hide('State directory unavailable. Please reload the page.');
}

$('sharePicks').onclick = () => {
  const hash = shortlist(state.value, county.value, yearNow, selected);
  if (!hash) return;
  $('picksUrl').value = location.origin + location.pathname + hash;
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
      ? 'Open or update saved comparison'
      : 'Save or reopen a comparison';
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
  try {
    const raw = JSON.stringify(
      snapshot(
        {
          state: state.value,
          county: county.value,
          year: yearNow,
          selected,
          onlySelected,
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
  age.value = s.inputs.age;
  await selectState(s.county, s.year === 2026);
  if (county.value !== s.county || !plans.length) throw new Error();
  $('scenario').querySelector('[value="-2"]').disabled = !s.basket.length;
  restoreFields(s.inputs, $);
  priced = [];
  // Resolve ZIP-specific plans and available filter options before fetching
  // any optional data. Don't show an interim premiums-only ranking.
  render();
  $('workspace').hidden = true;
  if (!priced.length || yearNow !== s.year || (+$('scenario').value === -2 && !s.basket.length))
    throw new Error();
  const [matches, presets] = await Promise.all([
    s.providers.length
      ? import('./places.js').then((m) => m.restoreListings(s.county, plans, s.providers))
      : new Map(),
    s.basket.some((i) => i.preset)
      ? import('./rates.js').then((m) => m.presets(s.county, plans, s.year, true))
      : [],
    s.medicines.length
      ? import('./rx.js').then((m) => {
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
      preset,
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
        return { ...current, qty, member };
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
        benchmark,
        units,
        pricingUnit,
        rxCode,
        ncTiers,
        rules: medicine ? rules.get(service) : undefined,
      };
    },
  );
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
  $('household').open = !!s.inputs.ages || s.inputs.aid === true;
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
  const controls = [document.querySelector('.intro'), $('workspace'), $('year'), $('saved')];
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
    $('saveLocal').disabled = $('workspace').hidden || !priced.length;
    $('openLocal').focus({ preventScroll: true });
  }
};
