import { designCosts, sampleChoices } from './design-costs.mjs';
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
  const editor = el('div');
  editor.id = 'designCare';
  const add = el('button', '+ Add another service', 'secondary');
  add.id = 'addDesignCare';
  const samplesButton = el('button', 'Show sample prices', 'secondary');
  samplesButton.id = 'designSamples';
  const samplesNote = el('p', null, 'hint');
  samplesNote.setAttribute('role', 'status');
  const results = el('div', null, 'designGrid');
  const summary = el('p', null, 'designSummary');
  summary.setAttribute('role', 'status');
  const rows = [];
  const cards = [];
  let examples,
    members = 1;
  const household = el('div', null, 'designHousehold');
  const people = el('strong');
  people.setAttribute('role', 'status');
  const addPerson = el('button', '+ Add person', 'secondary');
  addPerson.id = 'designAddPerson';
  const removePerson = el('button', 'Remove last person', 'secondary');
  removePerson.id = 'designRemovePerson';
  const assignmentNote = el('p', null, 'hint');
  const limitsNote = el('p', null, 'hint');
  limitsNote.append(
    'Each person has an individual deductible and spending limit. Combined spending can meet the ',
    link('family limits ↗', data.familySource),
    ' for everyone.',
  );
  if (maine)
    limitsNote.append(
      ' We count primary care and behavioral health office copays toward the deductible on Silver, Gold and Platinum. Confirm how your Bronze HSA plan handles the ',
      link('office visit exception ↗', data.officeSource),
      '.',
    );
  household.append(people, addPerson, removePerson, assignmentNote, limitsNote);
  function assignOptions(person) {
    const value = person.value || '0';
    person.replaceChildren(
      ...Array.from({ length: members }, (_, i) => new Option('Person ' + (i + 1), String(i))),
    );
    person.value = value;
    person.parentElement.hidden = members === 1;
  }
  function resize(next) {
    if (next < 1 || rows.some((row) => Number(row.person.value) >= next)) return;
    for (const { quote, quotes } of cards) {
      quotes.set(members, quote.value);
      quote.value = quotes.get(next) ?? '';
    }
    members = next;
    for (const { person } of rows) assignOptions(person);
    update();
  }
  addPerson.onclick = () => resize(members + 1);
  removePerson.onclick = () => resize(members - 1);

  function fillSamples(row) {
    if (!examples) return;
    const choices = sampleChoices(row.service.value, examples.codes, examples.samples);
    row.sample.replaceChildren(
      new Option('Use my own price', ''),
      ...choices.map(({ label, amount }) => new Option(label + ' · ' + money.format(amount), amount)),
    );
    row.sample.parentElement.hidden = !choices.length;
  }

  samplesButton.onclick = async () => {
    samplesButton.disabled = true;
    samplesNote.textContent = 'Loading illustrative prices…';
    try {
      const [index, samples] = await Promise.all(
        ['index', 'benchmarks/' + fips.slice(0, 2)].map(async (path) => {
          const response = await fetch('./prices/' + path + '.json');
          if (!response.ok) throw new Error();
          return response.json();
        }),
      );
      examples = { codes: index.codes, samples };
      rows.forEach(fillSamples);
      samplesButton.hidden = true;
      samplesNote.textContent =
        'Where available, choose a sample from other areas or enter your own price. Samples are illustrative and may differ from local rates.';
    } catch {
      samplesButton.disabled = false;
      samplesNote.textContent = 'Sample prices unavailable. Enter your own prices or try again.';
    }
  };

  function appendService() {
    const group = el('fieldset');
    const legend = el('legend');
    const fields = el('div', null, 'fields');
    const service = field(fields, 'In-network service', el('select'));
    const names = Object.keys(data.plans[0].benefits);
    for (const name of names) service.append(new Option(name, name));
    service.value = names.find((name) => !rows.some((r) => r.service.value === name)) ?? names[0];
    const person = field(fields, 'Who needs care?', el('select'));
    person.className = 'designPerson';
    assignOptions(person);
    person.onchange = update;
    const sample = field(fields, 'Nonlocal sample price', el('select'));
    sample.parentElement.hidden = true;
    const allowed = number(fields, 'Allowed price per service ($)', 1000000, 0.01, false);
    allowed.placeholder = 'Enter a negotiated price';
    const quantity = number(fields, 'Times this year', 365, 1, true);
    quantity.value = 1;
    const remove = el('button', 'Remove', 'secondary');
    const up = el('button', 'Move earlier', 'secondary');
    const row = { group, legend, service, person, sample, allowed, quantity, remove, up };
    rows.push(row);
    group.append(legend, fields, up, remove);
    editor.append(group);
    fillSamples(row);
    service.onchange = () => {
      allowed.value = '';
      quantity.value = 1;
      fillSamples(row);
      update();
    };
    sample.onchange = () => {
      allowed.value = sample.value;
      update();
    };
    allowed.oninput = () => {
      sample.value = '';
      update();
    };
    quantity.oninput = update;
    remove.onclick = () => {
      const index = rows.indexOf(row);
      rows.splice(index, 1);
      group.remove();
      update();
      rows[Math.min(index, rows.length - 1)].service.focus();
    };
    up.onclick = () => {
      const index = rows.indexOf(row);
      if (index < 1) return;
      editor.insertBefore(group, rows[index - 1].group);
      rows.splice(index, 1);
      rows.splice(index - 1, 0, row);
      update();
      service.focus();
    };
    return row;
  }

  for (const plan of data.plans) {
    const card = el('div', null, 'panel');
    const rule = el('div'),
      care = el('strong'),
      annual = el('p');
    card.append(
      link('Standard ' + plan.name + ' ↗', plan.source),
      el(
        'p',
        'Individual deductible ' +
          money.format(plan.ded[0]) +
          (plan.ded.length === 2
            ? ' · Drug deductible ' + money.format(plan.ded[1])
            : maine
              ? ''
              : ' · Shared with drugs') +
          ' · Spending limit ' +
          money.format(plan.max[0]),
        'small',
      ),
      rule,
      care,
    );
    const thresholds = el('p', null, 'small');
    card.insertBefore(thresholds, rule);
    const quote = number(card, 'Your monthly premium after savings ($)', 99999, 0.01, false);
    quote.placeholder = 'Optional quote';
    quote.setAttribute('aria-label', 'Your monthly premium after savings ($) for ' + plan.name);
    card.append(annual);
    results.append(card);
    quote.oninput = update;
    cards.push({ plan, rule, care, annual, quote, thresholds, quotes: new Map() });
  }

  function update() {
    const family = members > 1;
    people.textContent = members === 1 ? '1 person on this plan' : members + ' people on this plan';
    removePerson.hidden = !family;
    removePerson.disabled = rows.some((row) => Number(row.person.value) === members - 1);
    assignmentNote.hidden = !family;
    assignmentNote.textContent =
      'Assign each service to one person. Enter one monthly premium for everyone on the plan. Quotes are kept separately for each household size.' +
      (removePerson.disabled
        ? ' Reassign or remove care for Person ' + members + ' before removing them.'
        : '');
    const lines = rows.map(({ legend, service, person, allowed, quantity, remove, up }, i) => {
      legend.textContent = 'Service ' + (i + 1);
      remove.hidden = rows.length === 1;
      up.hidden = i === 0;
      return {
        service: service.value,
        member: Number(person.value),
        amount: allowed.validity.valid ? allowed.valueAsNumber : NaN,
        count: quantity.validity.valid ? quantity.valueAsNumber : NaN,
      };
    });
    const quoted = [];
    for (const { plan, rule, care, annual, quote, thresholds } of cards) {
      thresholds.hidden = !family;
      thresholds.textContent = family
        ? 'Family deductible ' +
          money.format(plan.family.ded[0][1]) +
          (plan.family.ded[1] ? ' · Family drug deductible ' + money.format(plan.family.ded[1][1]) : '') +
          ' · Family spending limit ' +
          money.format(plan.family.max[0][1])
        : '';
      const label = family
        ? 'Monthly premium for all ' + members + ' people after savings ($)'
        : 'Your monthly premium after savings ($)';
      quote.parentElement.firstChild.textContent = label;
      quote.setAttribute('aria-label', label + ' for ' + plan.name);
      const costs = designCosts(plan, lines, members);
      const seen = new Set();
      rule.replaceChildren(
        ...lines.map(({ service, count, member }, i) => {
          const key = member + '-' + service;
          const free = plan.freeVisits?.[service] && !seen.has(key);
          seen.add(key);
          return el(
            'p',
            (family ? 'Person ' + (member + 1) + ' · ' : '') +
              (Number.isFinite(count) ? count : '—') +
              ' × ' +
              service +
              ' · ' +
              (free ? 'First visit free, then ' : '') +
              plan.benefits[service] +
              (plan.annualCopayCaps?.[service]
                ? ' · Annual copay cap ' + money.format(plan.annualCopayCaps[service])
                : '') +
              (costs && lines.length > 1 ? ' · ' + money.format(costs.breakdown[i]) : ''),
            'small',
          );
        }),
      );
      care.textContent = costs ? 'Care for the year · ' + money.format(costs.owe) : '';
      annual.textContent = '';
      if (costs && quote.validity.valid && quote.value !== '') {
        const total = Math.round(costs.owe * 100) + 12 * Math.round(quote.valueAsNumber * 100);
        annual.textContent = 'With premiums · ' + money.format(total / 100) + '/year';
        quoted.push({ total, annual, name: plan.name });
      }
    }
    if (quoted.length >= 2) {
      const best = Math.min(...quoted.map((x) => x.total));
      const names = quoted.filter((x) => x.total === best).map((x) => x.name);
      summary.textContent =
        'Lowest yearly total among ' +
        quoted.length +
        ' quoted designs · ' +
        names.join(' and ') +
        ' · ' +
        money.format(best / 100);
      for (const { total, annual } of quoted)
        annual.append(
          el(
            'span',
            total === best ? 'Lowest quoted total' : money.format((total - best) / 100) + ' more per year',
          ),
        );
    } else
      summary.textContent = lines.some((l) => !Number.isFinite(l.amount) || !Number.isFinite(l.count))
        ? 'Enter a price and quantity for each service to see yearly costs.'
        : 'Enter monthly premiums for two or more eligible designs to compare yearly totals.';
  }
  add.onclick = () => {
    const row = appendService();
    update();
    row.service.focus();
  };
  appendService();
  update();
  box.replaceChildren(
    el(
      'p',
      maine
        ? 'Compare seven 2027 Clear Choice designs. Availability varies by insurer and ZIP. Check your exact plan, network tier and any shared visit limits. These designs exclude catastrophic plans and reduced Silver variants.'
        : 'Compare 2027 standard designs. Check the exact design on your plan. Silver 73, 87 and 94 require eligibility for reduced cost sharing. Other designs and insurer exceptions can differ.',
    ),
    rates,
    ...(maine ? [silverLimits(data)] : []),
    el('h3', 'Estimate a year of care'),
    household,
    el(
      'p',
      'Add services in the order you expect them. Each row uses the remaining deductible and spending limit after the earlier rows.',
    ),
    ...(!maine
      ? [
          el(
            'p',
            'For prescriptions, check the tier for each design and enter the price for one covered 30-day retail fill. For imaging, we apply annual copay limits after any deductible. MRI and CT share a limit. PET has its own.',
            'hint',
          ),
        ]
      : []),
    editor,
    add,
    samplesButton,
    samplesNote,
    el(
      'p',
      'Assumes a full year with no other spending and the same allowed price across designs. Count only covered visits within plan limits. Facility estimates exclude separate professional charges. These entries stay separate from the historical comparison and aren’t saved.',
      'small',
    ),
    summary,
    results,
    maine
      ? link('Check 2027 plans and get quotes at CoverME.gov ↗', 'https://www.coverme.gov/')
      : link('Check 2027 plans and get quotes at Access Health CT ↗', 'https://www.accesshealthct.com/'),
  );
}
