import { staticData } from './static-data.mjs?v=d024747df9';
import { comparisonRange, drawQuoteRanges } from '../app/plan-view.js?v=d539f4e797';
import { withSurgeryCenters } from './examples.mjs';
import { priceCatalog, offerPrice } from './fill-price.mjs?v=1cdfdaae39';
import { premiumFor } from './compare.mjs';
import { designCosts, sampleChoices } from './design-costs.mjs';
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
function designRange(output, plan, quote, costs, family = false, published = null) {
  const quoted = quote.validity.valid && quote.value !== '';
  const usePublished = !quoted && quote.validity.valid && Number.isFinite(published);
  const premium = quoted ? 12 * Math.round(quote.valueAsNumber * 100) / 100 :
    usePublished ? 12 * published / 100 : null;
  const basis = quoted ? 'Your premium quote' : usePublished ? 'Published premium before savings' : '';
  const limits = family ? plan.family?.max?.map(pair => pair?.[1]) : plan.max;
  const limit = limits?.length && limits.every(Number.isFinite) ? limits.reduce((sum, value) => sum + value, 0) : null;
  const expected = premium != null && costs ? premium + costs.owe : null;
  return { output, basis, range: comparisonRange({ premium, limit, care: costs?.owe, expected }) };
}

function quoteRanking() {
  const info = el('details', null, 'ranking-info');
  info.append(
    el('summary', 'ⓘ How quotes are ranked'),
    el(
      'p',
      'The comparison uses quoted premiums and estimated care costs. It leaves out network fit, plan quality and drug coverage as ranking criteria.',
    ),
  );
  return info;
}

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
      'If CoverME.gov confirms cost-sharing reductions, check your Silver version below. Choose the matching level in the calculator for Harvard Pilgrim examples.',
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

function compareMassachusetts(plans) {
  const box = el('details');
  box.id = 'maIndividual';
  box.append(
    el('summary', 'Compare 2027 individual plans without ConnectorCare'),
    el(
      'p',
      'For one person with standard benefits. These are preliminary insurer filings. Confirm the final benefits and ZIP availability on Plan Finder. Some plans and reduced Silver variants are missing.',
    ),
    el(
      'p',
      'Add covered in-network care in date order. Enter the price before insurance pays, using the same price for both plans. Actual negotiated prices can differ. Check drug tiers and visit limits separately.',
    ),
  );
  const rows = new Map();
  const services = el('div');
  const add = el('button', '+ Add service', 'secondary');
  const results = el('div', null, 'designGrid');
  const summary = el('p', null, 'designSummary');
  summary.setAttribute('role', 'status');
  const names = [...new Set(plans.flatMap((plan) => Object.keys(plan.benefits)))];
  function addService() {
    const group = el('fieldset');
    const fields = el('div', null, 'fields');
    const service = field(fields, 'In-network service', el('select'));
    for (const name of names) service.append(new Option(name, name));
    const price = number(fields, 'Allowed price each ($)', 1000000, 0.01, false);
    price.required = true;
    const count = number(fields, 'Times per year', 365, 1, true);
    count.value = '1';
    const remove = el('button', 'Remove service', 'secondary');
    remove.onclick = () => {
      rows.delete(group);
      group.remove();
      update();
    };
    group.append(el('legend', 'Expected care'), fields, remove);
    rows.set(group, { service, price, count, remove });
    services.append(group);
    update();
  }
  const cards = ['First', 'Second'].map((label) => {
    const card = el('div', null, 'panel');
    const choice = field(card, label + ' plan', el('select'));
    choice.append(new Option('Select a plan', ''));
    for (const p of plans) choice.append(new Option(p.issuer + ' · ' + p.name + ' · ' + p.metal, p.id));
    const info = el('div');
    card.append(info);
    const quote = number(card, label + ' monthly premium after savings ($)', 100000, 0.01, false);
    const output = el('strong');
    card.append(output);
    choice.onchange = () => {
      quote.value = '';
      update();
    };
    results.append(card);
    return { choice, quote, info, output };
  });
  function update() {
    const lines = Array.from(rows.values(), ({ service, price, count, remove }) => {
      remove.hidden = rows.size === 1;
      return {
        service: service.value,
        amount: price.validity.valid ? price.valueAsNumber : null,
        count: count.validity.valid ? count.valueAsNumber : null,
      };
    });
    const totals = [], ranges = [];
    for (const { choice, quote, info, output } of cards) {
      const plan = plans.find((p) => p.id === choice.value);
      info.replaceChildren();
      output.textContent = '';
      quote.disabled = !plan;
      if (!plan) continue;
      info.append(
        el(
          'p',
          (plan.ded.length === 1 ? 'Combined' : 'Medical') +
            ' deductible ' +
            money.format(plan.ded[0]) +
            (plan.ded.length > 1 ? ' · Drug deductible ' + money.format(plan.ded[1]) : '') +
            ' · Spending limit ' +
            money.format(plan.max[0]),
        ),
        link('Filing (Excel) ↗', plan.source),
        el('p', plan.sheet + ' · ' + plan.id, 'hint'),
      );
      const costs = designCosts(plan, lines);
      ranges.push(designRange(output, plan, quote, costs));
      lines.forEach(({ service, count }, i) => {
        info.append(
          el(
            'p',
            service +
              ' · ' +
              (plan.benefits[service] || 'Confirm cost with insurer') +
              (costs ? ' × ' + count + ' → ' + money.format(costs.breakdown[i]) : ''),
          ),
        );
      });
      if (!costs) {
        output.textContent = lines.some((line) => !plan.benefits[line.service])
          ? 'No total available for this service.'
          : 'Enter prices and counts for each service.';
        continue;
      }
      output.textContent = 'Estimated care for the year · ' + money.format(costs.owe);
      if (quote.validity.valid && quote.value !== '') {
        const total = Math.round(costs.owe * 100) + 12 * Math.round(quote.valueAsNumber * 100);
        output.textContent += ' · With premiums ' + money.format(total / 100);
        totals.push(total);
      }
    }
    drawQuoteRanges(results, ranges);
    const diff = totals[0] - totals[1];
    summary.textContent =
      totals.length < 2
        ? 'Enter both monthly quotes and care prices to compare annual totals.'
        : cards[0].choice.value === cards[1].choice.value
          ? 'Choose two different plans to compare.'
          : diff === 0
            ? 'The estimated annual totals are equal.'
            : (diff < 0 ? 'First' : 'Second') +
              ' plan could cost ' +
              money.format(Math.abs(diff) / 100) +
              ' less per year for this care.';
  }
  box.append(services, add, quoteRanking(), summary, results);
  add.onclick = addService;
  services.oninput = update;
  results.oninput = (e) => {
    if (e.target.tagName === 'INPUT') update();
  };
  addService();
  return box;
}

function massachusetts(county, area, data) {
  const box = el('div');
  const finder = link(
    'Check your ZIP, network and medicines on Plan Finder ↗',
    'https://ma.checkbookhealth.org/hie/ma/2027/',
  );
  const guide = el('details');
  guide.append(
    el('summary', '2027 Health Connector product directory'),
    el(
      'p',
      'Statewide individual-market product names from the Division of Insurance. Check availability for your ZIP. Some products have eligibility requirements.',
    ),
  );
  const available = new Set();
  for (const [issuer, products] of Object.entries(data.catalog)) {
    if ((issuer === 'Fallon Health' && !area.fallon) || (issuer === 'Tufts Health Direct' && !area.tufts))
      continue;
    available.add(issuer);
    const group = el('details');
    const list = el('ul');
    for (const [name, metal, page] of products) {
      const item = el('li');
      item.append(link(name + ' · ' + metal + ' ↗', data.products + '#page=' + page));
      list.append(item);
    }
    group.append(el('summary', issuer), list);
    guide.append(group);
  }
  box.append(
    el('strong', county + ' · 2027 service areas'),
    el(
      'p',
      (!area.tufts ? 'Tufts Health Direct no longer serves Berkshire County. ' : '') +
        (area.fallon
          ? county === 'Hampden County'
            ? 'Fallon covers Holland only.'
            : 'Fallon covers only part of this county.'
          : 'Fallon is outside this county for 2027.'),
    ),
    finder,
    document.createTextNode(' · '),
    link('Service area changes ↗', 'https://betterhealthconnector.com/updates'),
    guide,
    compareMassachusetts(data.individual.filter((p) => available.has(p.issuer))),
  );
  return box;
}

const files = {};
export async function show(box, fips, county, state, serviceArea) {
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
  const va = state === 'VA';
  const ky = state === 'KY';
  const area = (va || ky) && data ? serviceArea : data?.counties[fips];
  if (!area) {
    box.textContent = 'Unable to load 2027 information. Close and reopen to retry.';
    return;
  }
  if (state === 'MN') return minnesota(box, county, area, data.source);
  const maine = state === 'ME';
  const ma = state === 'MA';
  const nm = state === 'NM';
  const il = state === 'IL';
  let ambetter;
  if (il && area.ambetter) {
    try {
      const response = await fetch('./standards/IL2027-ambetter.json');
      if (!response.ok) throw new Error();
      ambetter = await response.json();
    } catch {
      // Keep the independently sourced Blue Cross comparison available.
    }
  }
  let refreshRetail;
  const php = nm ? data.presbyterian : null;
  const pageIndex = nm ? php.areas[fips] : null;
  const bands = va ? data.bands : nm ? php.bands[pageIndex] : null;
  const localPlans = nm
    ? [...data.plans, ...php.plans.filter((plan) => bands[plan.column])]
    : maine
      ? [...data.plans, ...data.harvard]
      : il
        ? [...data.plans.filter((plan) => plan.network !== 'blf' || area.pos), ...(ambetter?.plans ?? [])]
        : data.plans;
  const ageFields = el('div', null, 'fields');
  const ageNote = el('p', null, 'hint');
  ageNote.setAttribute('role', 'status');
  const variant = el('select');
  const pharmacy = el('select');
  const rates =
    nm || il || va || ky
      ? el('div')
      : ma
        ? massachusetts(county, area, data)
        : maine
          ? maineRates(county, area, data)
          : connecticutRates(county, area, data);
  const security = el('input');
  const virtual = el('input');
  const availability = el('p', null, 'hint');
  if (va) {
    security.type = 'checkbox';
    security.onchange = update;
    const label = el('label', null, 'check');
    label.append(security, ' Include Young Adult catastrophic coverage if eligible');
    virtual.type = 'checkbox';
    virtual.id = 'vaVirtual';
    virtual.onchange = update;
    const virtualLabel = el('label', null, 'check');
    virtualLabel.append(
      virtual,
      ' Use Virtual Connect Plus providers for eligible primary care and mental health visits',
    );
    rates.append(virtualLabel);
    availability.setAttribute('role', 'status');
    rates.append(link('CareFirst premium tables ↗', data.guide), label, availability);
    area.zip?.addEventListener('input', update);
  }
  function coveredNetworks() {
    const zip = area.zip?.value.trim();
    const names = new Set(area.carriers.filter((c) => !c.zips || c.zips.includes(zip)).map((c) => c.name));
    const networks = new Set();
    if (names.has('CareFirst BlueChoice')) networks.add('BlueChoice HMO');
    if (names.has('Group Hospitalization and Medical Services')) networks.add('BluePreferred PPO');
    availability.textContent =
      area.zip && !/^\d{5}$/.test(zip)
        ? 'Enter a five-digit ZIP in the insurer list above to see available CareFirst plans.'
        : networks.size
          ? 'Listed for this area · ' +
            [...networks].join(' and ') +
            '. Confirm your address and plan with the marketplace.'
          : 'Neither CareFirst network lists this ZIP in this county. Check the ZIP above.';
    return networks;
  }
  const networkButton = el('button', 'Find 2027 Ambetter doctors, clinics and pharmacies', 'secondary');
  networkButton.onclick = () =>
    networkButton.dispatchEvent(new CustomEvent('open-ambetter', { bubbles: true }));
  const optional = new Map();
  const issuer = el('select');
  const ilDental = el('input');
  function includeIllinois(plan) {
    if (plan.drugList === 'IL')
      return (
        issuer.value !== 'blue' &&
        plan.dental === ilDental.checked &&
        (!plan.name.includes('Silver') || plan.variant === variant.value)
      );
    if (issuer.value === 'ambetter') return false;
    return (
      !(plan.id.startsWith('s') && plan.variant !== variant.value) &&
      (!optional.has(plan.network) || optional.get(plan.network).checked) &&
      (!plan.firstPrimaryCopay || optional.get('security').checked)
    );
  }
  if (il) {
    rates.append(
      link('BCBSIL network guide ↗', data.network),
      document.createTextNode(' · '),
      link('2027 plan documents ↗', data.familySource),
      el(
        'p',
        county +
          ' · Blue Choice Preferred PPO serves all Illinois counties.' +
          (area.pos ? ' MyBlue Plus also lists this county.' : '') +
          ' Confirm each plan for your ZIP with Get Covered Illinois.',
      ),
    );
    const fields = el('div', null, 'fields');
    if (ambetter) {
      issuer.id = 'ilIssuer';
      issuer.append(
        new Option('Both insurers', 'both'),
        new Option('Blue Cross', 'blue'),
        new Option('Ambetter', 'ambetter'),
      );
      field(fields, 'Insurer', issuer);
      ilDental.type = 'checkbox';
      ilDental.id = 'ilDental';
      const label = el('label', null, 'check');
      label.append(ilDental, ' Use Ambetter versions with vision and adult dental');
      rates.append(
        link('Ambetter service area ↗', ambetter.source),
        label,
        el(
          'p',
          'Confirm the plan ID on your quote. Identical medical designs share a card. Adult dental and vision costs are excluded.',
          'hint',
        ),
      );
      issuer.onchange = () => {
        label.hidden = networkButton.hidden = issuer.value === 'blue';
        pharmacy.parentElement.hidden = issuer.value === 'ambetter';
        for (const box of optional.values()) box.parentElement.hidden = issuer.value === 'ambetter';
        update();
      };
      ilDental.onchange = update;
    } else if (area.ambetter)
      rates.append(el('p', 'Ambetter benefits unavailable. Reload the page to retry.', 'hint'));
    variant.id = 'ilVariant';
    for (const name of ['Base', 'Silver 73', 'Silver 87', 'Silver 94'])
      variant.append(new Option(name, name));
    pharmacy.id = 'ilPharmacy';
    pharmacy.append(new Option('Participating', 'other'), new Option('Preferred', 'preferred'));
    field(fields, 'Silver version on your quote', variant);
    field(fields, 'Blue Cross retail pharmacy', pharmacy);
    variant.onchange = pharmacy.onchange = update;
    rates.append(fields, el('p', 'Other options · Include only if shown on your marketplace quote.', 'hint'));
    for (const [key, text] of [
      ['bav', 'Blue Precision HMO · Chicago, Peoria and Rockford areas'],
      ['bhd', 'BlueCare Direct HMO · parts of the Chicago area'],
      ['security', 'Security · catastrophic coverage if eligible'],
    ]) {
      const input = el('input');
      input.type = 'checkbox';
      input.id = 'il-' + key;
      input.onchange = update;
      optional.set(key, input);
      const label = el('label', null, 'check');
      label.append(input, document.createTextNode(' ' + text));
      rates.append(label);
    }
  }
  const dental = el('input');
  function includeKentucky(plan) {
    return (
      plan.dental === dental.checked && (!plan.name.includes('Silver') || plan.variant === variant.value)
    );
  }
  if (ky) {
    variant.id = 'kyVariant';
    for (const name of ['Base', 'Silver 73', 'Silver 87', 'Silver 94'])
      variant.append(new Option(name, name));
    field(rates, 'Silver version on your quote', variant);
    dental.type = 'checkbox';
    dental.id = 'kyDental';
    const label = el('label', null, 'check');
    label.append(dental, ' Compare versions with vision and adult dental instead');
    variant.onchange = dental.onchange = update;
    rates.append(
      label,
      el(
        'p',
        'Use the version shown on kynect. Each plan name links to its benefit summary. Estimates include medical care and prescriptions only.',
        'hint',
      ),
    );
  }
  if (ky || ambetter) rates.append(networkButton);
  if (il || ky) {
    const lookup = el('details');
    const content = el('div');
    lookup.append(el('summary', 'Check 2027 drug coverage and preapproval'), content);
    rates.append(lookup);
    let loading = false;
    lookup.ontoggle = async () => {
      if (!lookup.open || loading || refreshRetail) return;
      loading = true;
      content.textContent = ky
        ? 'Loading 2027 Kentucky medicines…'
        : 'Loading January 2027 Illinois drug lists…';
      try {
        const [mod, response, catalog] = await Promise.all([
          import('./design-retail.mjs?v=cc49ba916e'),
          fetch('./standards/' + state + '2027-retail.json'),
          priceCatalog(),
        ]);
        if (!response.ok) throw new Error();
        let listings = await response.json();
        if (ambetter) {
          try {
            const other = await fetch('./standards/IL2027-ambetter-retail.json');
            if (!other.ok) throw new Error();
            listings = mod.combineIllinois(listings, await other.json());
          } catch {
            listings.ambetterUnavailable = true;
          }
        }
        content.replaceChildren(
          el(
            'p',
            listings.ambetterUnavailable
              ? 'Ambetter drug listings could not load. Only Blue Cross drug listings and prices are available. Reload the page to retry.'
              : ky
                ? '2027 Ambetter Kentucky drug list. Check your exact dose and pharmacy. Searches stay in your browser.'
                : ambetter
                  ? '2027 Blue Cross and Ambetter drug lists. Only matching product codes link the same medicine across insurers. Missing matches need confirmation. Searches stay in your browser.'
                  : 'January 2027 BCBSIL drug lists. Confirm your exact product, strength and any changes with the insurer. Searches stay in your browser.',
            'hint',
          ),
        );
        refreshRetail = mod.renderRetail(
          state,
          content,
          listings,
          () => localPlans.filter(ky ? includeKentucky : includeIllinois),
          pharmacy,
          { el, field, number, link, catalog, money, addFill },
        );
      } catch {
        content.textContent = 'Unable to load drug lists. Close and reopen to retry.';
      } finally {
        loading = false;
      }
    };
  }
  if (nm) {
    rates.append(
      link('BCBSNM statewide coverage (PDF) ↗', data.network + '#page=2'),
      document.createTextNode(' · '),
      link('BCBS plan documents ↗', data.familySource),
      document.createTextNode(' · '),
      link('Presbyterian rates (PDF) ↗', php.source + '#page=' + (pageIndex + 1)),
      el(
        'p',
        county +
          ' · ' +
          (pageIndex === 2
            ? 'Presbyterian’s rate sheet lists standard networks here.'
            : 'Presbyterian Select plans have a limited service area. Check your ZIP before comparing them.'),
        'hint',
      ),
    );
    variant.id = 'nmVariant';
    for (const name of ['Base', 'Silver 73', 'Turquoise 1', 'Turquoise 2', 'Turquoise 3'])
      variant.append(new Option(name, name));
    pharmacy.id = 'nmPharmacy';
    pharmacy.append(
      new Option('Participating (non-preferred)', 'other'),
      new Option('Preferred', 'preferred'),
    );
    field(rates, 'Benefit version on your BeWell quote', variant);
    field(rates, 'BCBS retail pharmacy network level', pharmacy);
    variant.onchange = pharmacy.onchange = update;
    const retail = el('details');
    const content = el('div');
    retail.append(el('summary', 'Find a BCBS pharmacy or check drug coverage'), content);
    rates.append(retail);
    let loading = false;
    retail.ontoggle = async () => {
      if (!retail.open || loading || refreshRetail) return;
      loading = true;
      content.textContent = 'Loading 2027 BCBS listings…';
      try {
        const [mod, response, catalog] = await Promise.all([
          import('./nm-retail.mjs?v=2a276662dd'),
          fetch('./standards/NM2027-retail.json'),
          priceCatalog(),
        ]);
        if (!response.ok) throw new Error();
        refreshRetail = mod.renderRetail(
          content,
          await response.json(),
          data.plans,
          variant,
          pharmacy,
          update,
          { el, link, field, number, money, catalog, localPlans, addFill },
        );
      } catch {
        content.textContent = 'BCBS listings unavailable. Close and reopen to retry.';
      } finally {
        loading = false;
      }
    };
    rates.append(
      el(
        'p',
        'Only compare versions you qualify for. Check plan availability by ZIP and confirm your pharmacy’s level for each plan. Other versions, including tribal benefits, may have different costs.',
        'hint',
      ),
    );
  }
  const maineOptions = el('div');
  if (maine) {
    variant.id = 'meVariant';
    variant.append(
      new Option('Standard designs', ''),
      new Option('Standard · Harvard Pilgrim', 'standard'),
      ...['73', '87', '94'].map((level) => new Option('Silver ' + level + ' · Harvard Pilgrim', level)),
    );
    field(maineOptions, 'Benefit version on your CoverME.gov quote', variant);
    const notice = el(
      'p',
      'Harvard Pilgrim only. Maine’s Choice Plus prices assume preferred providers for all visits. Standard providers have different deductibles and charges. Confirm the referral and specialist level, and check your drug tier for each 30-day retail fill. Physical therapy shares 60 visits with occupational and speech therapy. Surgery prices cover the facility fee only.',
      'hint',
    );
    notice.hidden = true;
    const drugs = el('details');
    drugs.id = 'meRetail';
    drugs.hidden = true;
    const content = el('div');
    drugs.append(el('summary', 'Find a medicine and check preapproval'), content);
    let loading = false;
    drugs.ontoggle = async () => {
      if (!drugs.open || loading || content.querySelector('input')) return;
      loading = true;
      content.textContent = 'Loading the 2027 drug list…';
      try {
        const [mod, response, catalog] = await Promise.all([
          import('./me-retail.mjs'),
          fetch('./standards/ME2027-retail.json'),
          priceCatalog(),
        ]);
        if (!response.ok) throw new Error();
        mod.renderMaineDrugs(
          content,
          await response.json(),
          (tier, note, choices) => {
            if (!variant.value) return;
            const service = services().find((name) => name.startsWith('Tier ' + tier + ' '));
            if (!service) return;
            const initial = rows[0];
            const row =
              rows.length === 1 &&
              initial.service.value === 'Primary care' &&
              !initial.allowed.value &&
              initial.quantity.value === '1' &&
              initial.person.value === '0'
                ? initial
                : appendService();
            row.service.value = service;
            row.drug = note;
            row.legend.after(note);
            row.allowed.placeholder = 'Price for one 30-day fill';
            fillSamples(row);
            update();
            row.survey = offerPrice(note, row.allowed, choices, catalog, update, { el, field, number, link });
            (row.survey?.focus || row.allowed).focus();
          },
          { el, field, link },
        );
      } catch {
        content.textContent = 'Drug list unavailable. Close and reopen to retry.';
      } finally {
        loading = false;
      }
    };
    maineOptions.append(notice, drugs);
    variant.onchange = () => {
      notice.hidden = drugs.hidden = !variant.value;
      for (const row of rows) {
        const old = row.drug && !variant.value ? '' : row.service.value;
        if (!old) clearDrug(row);
        row.service.replaceChildren(...services().map((name) => new Option(name, name)));
        if (!services().includes(old)) {
          row.service.prepend(new Option('Choose a service for this version', ''));
          row.allowed.value = '';
        }
        row.service.value = services().includes(old) ? old : '';
        fillSamples(row);
      }
      update();
    };
  }
  function services() {
    return Object.keys((maine && variant.value ? data.harvard : data.plans)[0].benefits);
  }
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
    ma
      ? 'Medical and drug spending have separate limits per person and separate shared '
      : 'Each person has an individual deductible and spending limit. Combined spending can meet the ',
    link('family limits ↗', data.familySource),
    ' for everyone.',
  );
  if (nm || il)
    limitsNote.textContent =
      'Each person has an individual deductible and spending limit. Spending also counts toward the family limits shown in each plan summary.';
  if (maine)
    limitsNote.append(
      ' We count primary care and behavioral health office copays toward the deductible on Silver, Gold and Platinum. Confirm how your Bronze HSA plan handles the ',
      link('office visit exception ↗', data.officeSource),
      '.',
    );
  household.append(people, addPerson, removePerson, assignmentNote, limitsNote);
  if (nm || va)
    household.append(
      el(
        'p',
        va
          ? 'Enter ages for CareFirst premiums before savings. Silver rates differ on the marketplace, so use personal quotes for Silver.'
          : 'Optional · Enter ages at enrollment for Presbyterian’s published premiums before savings. Use personal quotes below for comparisons after savings.',
        'hint',
      ),
      ageFields,
      ageNote,
    );
  function publishedAges() {
    while (ageFields.children.length > members) ageFields.lastElementChild.remove();
    while (ageFields.children.length < members) {
      const input = number(ageFields, 'Person ' + (ageFields.children.length + 1) + ' age', 120, 1, false);
      input.oninput = update;
    }
    const ages = [...ageFields.querySelectorAll('input')].map((input) =>
      input.validity.valid ? input.valueAsNumber : NaN,
    );
    const complete = ages.every(Number.isInteger);
    ageNote.textContent = complete
      ? va
        ? 'Check eligibility and final premiums with Virginia’s Insurance Marketplace.'
        : 'Published prices appear on Presbyterian cards. Verify final premiums with BeWell.'
      : ages.some(Number.isInteger)
        ? 'Enter an age for each person to see the household premium.'
        : '';
    return complete ? ages : null;
  }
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
          const response = await staticData('prices/' + path + '.json');
          if (!response.ok) throw new Error();
          return response.json();
        }),
      );
      const expanded = withSurgeryCenters(index);
      examples = { codes: expanded.codes, samples: { ...samples, ...expanded.samples } };
      rows.forEach(fillSamples);
      samplesButton.hidden = true;
      samplesNote.textContent =
        'Where available, choose a sample from other areas or enter your own price. Samples are illustrative and may differ from local rates.';
      if (va || ky || il || maine || state === 'CT')
        samplesNote.textContent +=
          ' Surgery center samples use Ambetter rates across several states. They exclude hospital, doctor, anesthesia and pathology fees.';
    } catch {
      samplesButton.disabled = false;
      samplesNote.textContent = 'Sample prices unavailable. Enter your own prices or try again.';
    }
  };

  function addFill(rx, price) {
    const initial = rows[0];
    const row =
      rows.length === 1 &&
      initial.service.value === 'Primary care' &&
      !initial.allowed.value &&
      initial.quantity.value === '1' &&
      initial.person.value === '0'
        ? initial
        : appendService();
    row.service.append(new Option(rx.name, 'nmRx'));
    row.service.value = 'nmRx';
    row.rx = rx;
    row.drug = rx.note;
    row.legend.after(rx.note);
    row.allowed.value = price;
    row.quantity.parentElement.firstChild.textContent = 'Retail fills this year';
    fillSamples(row);
    update();
    row.quantity.focus();
  }
  function clearDrug(row) {
    if (row.rx) {
      row.rx = null;
      row.quantity.parentElement.firstChild.textContent = 'Times this year';
      row.service.querySelector('option[value="nmRx"]').remove();
    }
    row.drug?.remove();
    row.drug = null;
    row.survey = null;
    row.allowed.placeholder = 'Enter a negotiated price';
  }
  function appendService() {
    const group = el('fieldset');
    const legend = el('legend');
    const fields = el('div', null, 'fields');
    const service = field(fields, 'In-network service', el('select'));
    const names = services();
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
    if (ma) {
      allowed.parentElement.firstChild.textContent = 'Price if lower than copay ($)';
      allowed.placeholder = 'Optional';
      service.value = rows.length ? 'Generic drugs' : 'Primary care';
    }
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
      if (row.drug) clearDrug(row);
      allowed.value =
        ky && ['Virtual 24/7 primary care', 'Eligible preventive care'].includes(service.value) ? '0' : '';
      quantity.value = 1;
      fillSamples(row);
      update();
    };
    sample.onchange = () => {
      allowed.value = sample.value;
      update();
    };
    allowed.oninput = () => {
      row.survey?.manual();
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

  const chooser = el('div');
  const type = field(chooser, 'Your ConnectorCare plan type', el('select'));
  type.id = 'connectorType';
  const example = el('p', null, 'hint');
  chooser.append(example);
  if (ma) {
    type.append(new Option('Select the type on your eligibility notice', ''));
    for (const key of Object.keys(data.examples)) type.append(new Option(key, key));
    type.onchange = () => {
      for (const { quote, quotes } of cards) {
        quotes.clear();
        quote.value = '';
      }
      update();
    };
    samplesButton.hidden = true;
  }
  for (const plan of localPlans) {
    const card = el('div', null, 'panel');
    const rule = el('div'),
      care = el('strong'),
      annual = el('p');
    card.append(
      link(
        (nm && plan.column === undefined
          ? 'BCBS '
          : plan.variant && maine
            ? 'Harvard Pilgrim · '
            : ma || nm || il || va || ky
              ? ''
              : 'Standard ') +
          plan.name +
          (ky ? ' · ' + plan.id + (plan.variant !== 'Base' ? ' · ' + plan.variant : '') : '') +
          (nm || (il && (plan.id.startsWith('s') || (plan.drugList === 'IL' && plan.name.includes('Silver'))))
            ? ' · ' + plan.variant
            : '') +
          ' ↗',
        plan.source,
      ),
      el(
        'p',
        ma
          ? 'No deductible · Medical limit ' +
              money.format(plan.max[0]) +
              ' · Drug limit ' +
              money.format(plan.max[1]) +
              ' per person'
          : 'Individual deductible ' +
              money.format(plan.ded[0]) +
              (plan.ded.length === 2
                ? ' · Drug deductible ' + money.format(plan.ded[1])
                : maine || va
                  ? ''
                  : ' · Shared with drugs') +
              ' · Spending limit ' +
              money.format(plan.max[0]),
        'small',
      ),
      rule,
      care,
    );
    if (il && plan.drugList === 'IL') {
      const documents = el('p', null, 'small');
      documents.append('Plan documents · ');
      for (const [id, url] of [[plan.id, plan.source], ...plan.also])
        documents.append(link(id + ' ↗', url), ' ');
      card.insertBefore(documents, rule);
    }
    if (il && plan.firstPrimaryCopay)
      card.insertBefore(
        el(
          'p',
          'First three primary care visits cost up to $20 each. Virtual visits can count toward this allowance.',
          'hint',
        ),
        rule,
      );
    if (plan.plus) card.insertBefore(el('p', 'Preferred providers only', 'hint'), rule);
    const thresholds = el('p', null, 'small');
    card.insertBefore(thresholds, rule);
    const published = el('p', null, 'small');
    if (plan.column !== undefined) {
      if (plan.id === '57173NM0320003-01')
        card.append(
          el(
            'p',
            'This summary gives conflicting answers about additional deductibles. Confirm drug costs with Presbyterian.',
            'hint',
          ),
        );
      card.append(published);
    }
    const quote = number(card, 'Your monthly premium after savings ($)', 99999, 0.01, false);
    quote.placeholder = 'Optional quote';
    quote.setAttribute('aria-label', 'Your monthly premium after savings ($) for ' + plan.name);
    card.append(annual);
    results.append(card);
    quote.oninput = update;
    cards.push({ plan, rule, care, annual, quote, thresholds, published, quotes: new Map() });
  }

  function update() {
    refreshRetail?.();
    for (const row of rows) row.rx?.refresh();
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
        amount:
          ma && allowed.value === '' && !allowed.validity.badInput
            ? null
            : allowed.validity.valid
              ? allowed.valueAsNumber
              : NaN,
        count: quantity.validity.valid ? quantity.valueAsNumber : NaN,
      };
    });
    if (ma)
      example.textContent = type.value
        ? 'Lowest monthly premium example per person · ' +
          money.format(data.examples[type.value]) +
          '. Enter your actual monthly quote below.'
        : '';
    const quoted = [], ranges = [];
    const ages = nm || va ? publishedAges() : null;
    const networks = va ? coveredNetworks() : null;
    for (const { plan, rule, care, annual, quote, thresholds, published } of cards) {
      if (va) {
        thresholds.parentElement.hidden =
          !networks.has(plan.network) || (plan.catastrophic && !security.checked);
        if (thresholds.parentElement.hidden) continue;
      }
      if (ma) {
        const card = thresholds.parentElement;
        card.hidden = !type.value || !plan.types.includes(type.value);
        if (card.hidden) continue;
      }
      if (il || ky) {
        thresholds.parentElement.hidden = ky ? !includeKentucky(plan) : !includeIllinois(plan);
        if (thresholds.parentElement.hidden) continue;
      }
      if (maine || nm) {
        const hidden = (plan.variant ?? '') !== variant.value;
        thresholds.parentElement.hidden = hidden;
        if (hidden) continue;
      }
      const active =
        virtual.checked && plan.virtualConnect
          ? { ...plan, benefits: { ...plan.benefits, ...plan.virtualConnect } }
          : plan.preferred && pharmacy.value === 'preferred'
            ? { ...plan, benefits: { ...plan.benefits, ...plan.preferred } }
            : plan;
      thresholds.hidden = !family;
      thresholds.textContent = family
        ? ma
          ? 'Family medical limit ' +
            money.format(plan.family.max[0][1]) +
            ' · Family drug limit ' +
            money.format(plan.family.max[1][1])
          : 'Family deductible ' +
            money.format(plan.family.ded[0][1]) +
            (va && plan.family.ded[1]
              ? ' · Drug deductible per person ' + money.format(plan.ded[1])
              : plan.family.ded[1]
                ? ' · Family drug deductible ' + money.format(plan.family.ded[1][1])
                : '') +
            ' · Family spending limit ' +
            money.format(plan.family.max[0][1])
        : '';
      const label = family
        ? 'Monthly premium for all ' + members + ' people after savings ($)'
        : 'Your monthly premium after savings ($)';
      quote.parentElement.firstChild.textContent = label;
      quote.setAttribute('aria-label', label + ' for ' + plan.name);
      const resolved =
        il || nm || ky
          ? lines.map((line, i) => {
              const rx = rows[i].rx;
              if (rx) {
                const info = rx.resolve(plan);
                return { ...line, service: info.service, info, name: rx.name };
              }
              if (il && !active.benefits[line.service]) {
                if (line.service.endsWith('generic drugs')) return { ...line, service: 'Generic drugs' };
                if (line.service.endsWith('specialty drugs')) return { ...line, service: 'Specialty drugs' };
              }
              return line;
            })
          : lines;
      const costs = designCosts(
        active,
        ma
          ? lines.map((line) => ({
              ...line,
              amount:
                line.amount ?? Number(plan.benefits[line.service].replace('$', '').replace('No Charge', '0')),
            }))
          : resolved,
        members,
      );
      const seen = new Set();
      rule.replaceChildren(
        ...resolved.map(({ service, count, member, info, name }, i) => {
          if (info && !service) {
            const pending = el(
              'p',
              name +
                ' · ' +
                (info.reason || 'Confirm the tier in service ' + (i + 1) + ' for a yearly total.'),
              'hint',
            );
            for (const warning of info.warnings) pending.append(el('span', warning, 'flag'));
            return pending;
          }
          if (!service) return el('p', 'Choose a service for row ' + (i + 1), 'hint');
          const key = member + '-' + service;
          const free = plan.freeVisits?.[service] && !seen.has(key);
          seen.add(key);
          const line = el(
            'p',
            (family ? 'Person ' + (member + 1) + ' · ' : '') +
              (Number.isFinite(count) ? count : '—') +
              ' × ' +
              (info ? name + ' · ' + info.tier + (info.manual ? ' (confirmed by you)' : '') : service) +
              ' · ' +
              (plan.catastrophic && plan.freeVisits[service]
                ? 'First three primary and mental health visits combined free, then '
                : free
                  ? 'First visit could cost $0, then '
                  : '') +
              (virtual.checked && plan.virtualConnect?.[service] ? 'Virtual Connect Plus · ' : '') +
              active.benefits[service] +
              (plan.annualCopayCaps?.[service]
                ? ' · Annual copay cap ' + money.format(plan.annualCopayCaps[service])
                : '') +
              (costs && lines.length > 1 ? ' · ' + money.format(costs.breakdown[i]) : ''),
            'small',
          );
          if (info) {
            for (const warning of info.warnings) line.append(el('span', warning, 'flag'));
            if (info.unknown) line.append(' · Check restrictions');
          }
          return line;
        }),
      );
      care.textContent = costs ? 'Estimated care for the year · ' + money.format(costs.owe) : '';
      if (resolved.some((l) => l.info && !l.service))
        care.textContent = il
          ? 'Yearly total unavailable · confirm drug pricing'
          : 'Yearly total unavailable · drug tier unverified';
      if (
        !costs &&
        maine &&
        variant.value &&
        lines.every((line) => line.service && Number.isFinite(line.amount) && Number.isInteger(line.count))
      )
        care.textContent = 'Check quantities and the 60-visit physical therapy limit before comparing.';
      const monthly = plan.column !== undefined && ages ? premiumFor(bands[plan.column], ages) : null;
      if (plan.column !== undefined) {
        published.textContent =
          monthly == null
            ? ''
            : 'Before savings · ' +
              money.format(monthly / 100) +
              '/mo premium' +
              (costs
                ? ' · ' +
                  money.format((12 * monthly + Math.round(costs.owe * 100)) / 100) +
                  '/year including care'
                : '');
      }
      annual.textContent = '';
      ranges.push(designRange(annual, plan, quote, costs, family, monthly));
      if (costs && quote.validity.valid && quote.value !== '') {
        const total = Math.round(costs.owe * 100) + 12 * Math.round(quote.valueAsNumber * 100);
        annual.textContent = 'With premiums · ' + money.format(total / 100) + '/year';
        quoted.push({ total, annual, name: plan.name });
      }
    }
    drawQuoteRanges(results, ranges);
    if (ma) {
      summary.textContent = !type.value
        ? 'Select your ConnectorCare type above to see costs.'
        : quoted.length
          ? ''
          : 'Enter your monthly quote to include premiums.';
      return;
    }
    let unresolved = '';
    if (rows.some((row) => row.rx)) {
      const missing = localPlans.filter(
        (plan) =>
          (ky ? includeKentucky(plan) : il ? includeIllinois(plan) : plan.variant === variant.value) &&
          rows.some((row) => row.rx && !row.rx.resolve(plan).service),
      );
      if (missing.length)
        unresolved =
          missing.length +
          (missing.length === 1 ? ' plan needs' : ' plans need') +
          (il
            ? ' drug price confirmation. Check the plan cards below.'
            : ' drug tier confirmation. Check missing tiers under the medicine in yearly care.');
      if (missing.length && quoted.length < 2) {
        summary.textContent = unresolved + ' Only complete estimates with quotes can be ranked.';
        return;
      }
    }
    if (va && !networks.size) {
      summary.textContent = availability.textContent;
      return;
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
        money.format(best / 100) +
        (unresolved ? ' · ' + unresolved : '');
      for (const { total, annual } of quoted)
        annual.append(
          el(
            'span',
            total === best ? 'Lowest quoted total' : money.format((total - best) / 100) + ' more per year',
          ),
        );
    } else
      summary.textContent = lines.some((l) => !l.service)
        ? 'Choose a service for each row to compare this version.'
        : lines.some((l) => !Number.isFinite(l.amount) || !Number.isFinite(l.count))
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
      ky
        ? 'Estimate 2027 in-network Ambetter care and compare your monthly quotes after savings. Confirm which designs kynect offers at your address. Anthem is outside this calculator. The main comparison uses 2026 plans.'
        : va
          ? 'Compare in-network CareFirst benefits for 2027. Enter monthly quotes after savings to rank plans. Standard Silver costs exclude income-based reductions. The main comparison uses 2026 plans.'
          : ambetter
            ? 'Compare 2027 Blue Cross and Ambetter care costs. Enter monthly quotes after savings to compare annual totals. The main comparison still uses 2026 plans.'
            : il
              ? 'Estimate 2027 care on Blue Cross and Blue Shield of Illinois plans. Enter your monthly quotes after savings to compare annual totals. The main comparison still uses 2026 plans.'
              : nm
                ? 'Compare 2027 BCBS New Mexico and Presbyterian plans, including selected reduced-cost versions. The main comparison still shows 2026 plans. Each plan name links to its 2027 benefit summary.'
                : ma
                  ? 'The main plan cards use 2026 data. Compare 2027 individual filings below or use the ConnectorCare estimator if eligible.'
                  : maine
                    ? 'Compare seven Clear Choice designs or select Harvard Pilgrim for plan-specific costs, including reduced Silver levels. Use the version confirmed by CoverME.gov. Availability varies by ZIP. The main comparison uses 2026 plans.'
                    : 'Compare 2027 standard designs. Check the exact design on your plan. Silver 73, 87 and 94 require eligibility for reduced cost sharing. Other designs and insurer exceptions can differ.',
    ),
    rates,
    ...(maine ? [silverLimits(data), maineOptions] : []),
    el('h3', ma ? 'Estimate a year with ConnectorCare' : 'Estimate a year of care'),
    ...(ma ? [chooser, link('2027 copays and premium examples (PDF) ↗', data.familySource)] : []),
    household,
    el(
      'p',
      ma
        ? 'Use the same plan type for everyone here. Enter covered visits or retail fills. We use the listed copay unless you enter a lower price. Some chronic condition medicines may be free. Check your formulary.'
        : 'Add services in the order you expect them. Each row uses the remaining deductible and spending limit after the earlier rows.',
    ),
    ...(nm
      ? [
          el(
            'p',
            'Use freestanding lab and imaging prices. Check preapproval before tests or scans. Virtual primary care excludes specialists. For a covered 30-day fill, confirm the drug tier on each plan. Clear Cost uses one generic tier. Other Presbyterian plans use one specialty tier. Insulin, preventive and behavioral health drugs can have lower costs.',
            'hint',
          ),
        ]
      : []),
    ...(ambetter
      ? [
          el(
            'p',
            'For Ambetter, search by medicine to distinguish tier 1b generics from tier 3 non-preferred drugs. Both specialty options use tier 4. Office labs and freestanding surgery prices apply. Check eligibility for free Virtual 24/7 primary care with the designated provider.',
            'hint',
          ),
        ]
      : []),
    ...(il
      ? [
          el(
            'p',
            'Use in-network prices. Enter facility and physician charges separately for surgery and hospital stays. For 30-day fills, check the drug tier on each plan. Four-tier plans combine the two generic tiers and the two specialty tiers. Specialty pharmacy requirements, insulin caps and other exceptions can change your costs.',
            'hint',
          ),
        ]
      : []),
    ...(va
      ? [
          el(
            'p',
            'Use office and freestanding prices. HMO lab estimates assume Labcorp. Enter surgery center and physician charges separately. Check preapproval, especially for Gold 0 surgery. Use covered retail drug tiers. Virtual Connect Plus requires selected providers such as CloseKnit. It leaves specialist costs unchanged. Enter your expected allowed price for visits subject to the deductible. Young Adult estimates assume three free visits shared between primary care and mental health per person.',
            'hint',
          ),
        ]
      : []),
    ...(ky
      ? [
          el(
            'p',
            'Use office lab prices unless you choose another location. Add surgery center and physician charges separately. Virtual 24/7 primary care requires Ambetter’s designated provider. Check preapproval and visit limits. Drug pricing uses standard 30-day retail tiers. Some asthma and COPD medicines may cost less.',
            'hint',
          ),
        ]
      : []),
    ...(!ky && !va && !maine && !ma && !nm && !il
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
      ma
        ? 'Assumes a full year with no other spending. Check visit limits and any extra facility charges. Entries stay separate from historical results and are not saved.'
        : 'Assumes a full year with no other spending and the same allowed price across designs. Count only covered visits within plan limits. Facility estimates exclude separate professional charges. These entries stay separate from the historical comparison and aren’t saved.',
      'small',
    ),
    quoteRanking(),
    summary,
    results,
    ky
      ? link('Check 2027 plans and quotes on kynect ↗', 'https://kynect.ky.gov/')
      : va
        ? link(
            'Confirm 2027 plans and quotes on Virginia’s Insurance Marketplace ↗',
            'https://www.marketplace.virginia.gov/',
          )
        : il
          ? link('Check plans and quotes at Get Covered Illinois ↗', 'https://getcovered.illinois.gov/')
          : nm
            ? link('Check eligibility and get 2027 quotes on BeWell ↗', 'https://bewellnm.com/')
            : ma
              ? link(
                  'Check ConnectorCare eligibility and benefits ↗',
                  'https://betterhealthconnector.com/wp-content/uploads/ConnectorCare-Overview-2027-ENG.pdf',
                )
              : maine
                ? link('Check 2027 plans and get quotes at CoverME.gov ↗', 'https://www.coverme.gov/')
                : link(
                    'Check 2027 plans and get quotes at Access Health CT ↗',
                    'https://www.accesshealthct.com/',
                  ),
  );
}
