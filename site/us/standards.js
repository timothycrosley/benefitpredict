import { estimateCare } from './compare.mjs';
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function link(label, url) {
  const a = el('a', label);
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}
function field(parent, title, node) {
  const label = el('label', title);
  label.append(node);
  parent.append(label);
  return node;
}
function number(parent, title, max, step, required) {
  const n = el('input');
  Object.assign(n, {
    type: 'number',
    min: required ? 1 : 0,
    max,
    step,
    required,
    inputMode: step === 1 ? 'numeric' : 'decimal',
  });
  return field(parent, title, n);
}

function minnesota(box, county, area, source) {
  const list = el('ul');
  for (const issuer of area.issuers) list.append(el('li', issuer));
  box.replaceChildren(
    el('strong', '2027 individual market insurers in ' + county),
    list,
    el('strong', 'Second-lowest-cost Silver plan on MNsure'),
    el('p', 'Age 40 · ' + money.format(area.adult / 100) + ' per month'),
    el('p', 'Age 40 with one child under 18 · ' + money.format(area.family / 100) + ' per month'),
    el(
      'p',
      'These examples are before savings. The state table doesn’t identify the benchmark plan. Check your ZIP and household on MNsure for a personal quote. The plan cards below use 2026 rates.',
      'hint',
    ),
    link('Compare 2027 plans on MNsure ↗', 'https://www.mnsure.org/shop-compare/index.jsp'),
    document.createTextNode(' · '),
    link('State rate table ↗', source),
  );
}

function connecticutRates(county, area, data) {
  const rates = el('details');
  rates.append(el('summary', 'Monthly premium examples for ' + county));
  rates.append(
    el(
      'p',
      'For one 45-year-old before savings, across all marketplace plans in each tier. These rounded ranges do not identify individual plans.',
    ),
  );
  for (const [metal, [lo, hi]] of Object.entries(area.ranges))
    rates.append(el('p', metal + ' · $' + lo.toLocaleString('en-US') + '–$' + hi.toLocaleString('en-US')));
  rates.append(
    el(
      'p',
      'At age 21, the benchmark Silver premium is ' +
        money.format(area.silver21) +
        ' per month before savings.',
    ),
    link('Access Health CT rate analysis · pages 38 and 52 (PDF)', data.source + '#page=38'),
  );
  return rates;
}

function maineRates(county, area, data) {
  const rates = el('details');
  const [bronze, silver, gold] = area.prices.map((cents) => money.format(cents / 100));
  rates.append(
    el('summary', 'Monthly premium examples for ' + county),
    el(
      'p',
      'One 40-year-old nonsmoker before savings in a sample ZIP. Your ZIP and age can change the price.',
    ),
    el('p', 'Lowest Bronze · ' + bronze + ' (' + area.carrier + ')'),
    el('p', 'Benchmark Silver · ' + silver),
    el('p', 'Lowest Gold · ' + gold),
    link('Maine United Health · CoverME.gov examples from Nov 8, 2026 ↗', data.source),
  );
  return rates;
}

function silverLimits(data) {
  const details = el('details');
  details.append(
    el('summary', 'Reduced Silver deductibles and spending limits'),
    el(
      'p',
      'If CoverME.gov confirms cost-sharing reductions, check your Silver version below. The calculator uses standard benefits only.',
    ),
  );
  for (const [i, [level, ded, limit, percent]] of data.silver.entries())
    details.append(
      el(
        'p',
        'Silver ' +
          level +
          ' · ' +
          (i % 2 ? '$6,000' : '$4,500') +
          ' design · ' +
          money.format(ded) +
          ' deductible · ' +
          money.format(limit) +
          ' limit · ' +
          percent +
          '% coinsurance',
      ),
    );
  details.append(link('Maine Bureau of Insurance · Silver designs (PDF) ↗', data.chart + '#page=2'));
  return details;
}

const files = {};
export async function show(box, fips, county, state) {
  files[state] ??= fetch('./standards/' + state + '2027.json')
    .then((r) => {
      if (!r.ok) throw new Error();
      return r.json();
    })
    .catch(() => {
      delete files[state];
      return null;
    });
  const data = await files[state];
  const area = data?.counties[fips];
  if (!area) {
    box.textContent = 'Unable to load 2027 information. Close and reopen to retry.';
    return;
  }
  if (state === 'MN') return minnesota(box, county, area, data.source);
  const maine = state === 'ME';
  const rates = maine ? maineRates(county, area, data) : connecticutRates(county, area, data);
  const fields = el('div', null, 'fields');
  const service = field(fields, 'In-network service', el('select'));
  for (const name of Object.keys(data.plans[0].benefits)) service.append(new Option(name, name));
  const allowed = number(fields, 'Allowed price per service ($)', 1000000, 0.01, false);
  allowed.placeholder = 'Enter a negotiated price';
  const quantity = number(fields, 'Times this year', 365, 1, true);
  quantity.value = 1;
  const results = el('div', null, 'designGrid');
  const updates = [];
  for (const plan of data.plans) {
    const card = el('div', null, 'panel');
    const rule = el('p'),
      care = el('strong'),
      annual = el('p');
    card.append(
      link('Standard ' + plan.name + ' ↗', plan.source),
      el(
        'p',
        'Medical deductible ' + money.format(plan.ded[0]) + ' · Spending limit ' + money.format(plan.max[0]),
        'small',
      ),
      rule,
      care,
    );
    const quote = number(card, 'Your monthly premium after savings ($)', 99999, 0.01, false);
    quote.placeholder = 'Optional quote';
    card.append(annual);
    results.append(card);
    const update = () => {
      rule.textContent =
        (plan.freeVisits?.[service.value] ? 'First visit free, then ' : '') + plan.benefits[service.value];
      const valid = allowed.validity.valid && allowed.value !== '' && quantity.validity.valid;
      const items = valid
        ? Array.from({ length: quantity.valueAsNumber }, () => ({
            service: service.value,
            allowed: allowed.valueAsNumber,
          }))
        : [];
      const owe = valid ? estimateCare(plan, items)?.owe : null;
      care.textContent = owe == null ? '' : 'Care for the year · ' + money.format(owe);
      annual.textContent =
        owe != null && quote.value !== '' && quote.validity.valid
          ? 'With premiums · ' + money.format(owe + 12 * quote.valueAsNumber) + '/year'
          : '';
    };
    quote.oninput = update;
    updates.push(update);
  }
  service.onchange = () => {
    allowed.value = '';
    quantity.value = 1;
    update();
  };
  function update() {
    updates.forEach((fn) => fn());
  }
  allowed.oninput = quantity.oninput = update;
  update();
  box.replaceChildren(
    el(
      'p',
      maine
        ? 'Compare seven 2027 Clear Choice designs for one person. Availability varies by insurer and ZIP. Check your exact plan, network tier and any shared visit limits. These designs exclude catastrophic plans and reduced Silver variants.'
        : 'Compare 2027 standard designs for one person. Check the exact design on your plan. Silver 73, 87 and 94 require eligibility for reduced cost sharing. Other designs and insurer exceptions can differ.',
    ),
    rates,
    ...(maine ? [silverLimits(data)] : []),
    el('h3', 'Estimate one type of care'),
    fields,
    el(
      'p',
      'Assumes a full year with no other spending and the same allowed price across designs. Count only covered visits within plan limits. Facility estimates exclude separate professional charges. These entries stay separate from the historical comparison and aren’t saved.',
      'small',
    ),
    results,
    maine
      ? link('Check 2027 plans and get quotes at CoverME.gov ↗', 'https://www.coverme.gov/')
      : link('Check 2027 plans and get quotes at Access Health CT ↗', 'https://www.accesshealthct.com/'),
  );
}
