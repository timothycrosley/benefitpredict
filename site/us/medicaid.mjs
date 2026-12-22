import { guideURL } from '../app/guides.js?v=a59285f344';

export function regionFor(doc, county) {
  return county && doc.regions?.find(region => region.counties.includes(county));
}

export function plansFor(doc, county, town) {
  if (doc.towns) {
    if (!town) return doc.plans.map(plan => ({
      ...plan,
      details: { 'Service areas': plan.serviceAreas?.join(', ') || 'All towns and cities', ...plan.details },
    }));
    if (!Object.hasOwn(doc.towns, town)) return [];
    const area = doc.towns[town];
    return doc.plans.filter(p => !p.serviceAreas || p.serviceAreas.includes(area));
  }
  const region = regionFor(doc, county);
  if (doc.regions && !county) {
    // Derive the statewide comparison from the same roster used for county filtering.
    return doc.plans.map(plan => {
      const areas = doc.regions.filter(r => r.plans.includes(plan.name));
      return { ...plan, details: { 'Service areas': areas.map(r => r.name).join(', '), ...plan.details } };
    });
  }
  if (doc.regions && county) {
    if (!region) return [];
    return doc.plans.filter(plan => region.plans.includes(plan.name)).map(plan => {
      const phone = region.phones?.[plan.name];
      return phone ? { ...plan, phone } : plan;
    });
  }
  const available = (doc.plans || []).filter(plan =>
    !county || ((!plan.counties || plan.counties.includes(county)) && !plan.except?.includes(county))
  );
  if (!county) return available;
  return available.map(plan => {
    if (!plan.countyDetails) return plan;
    const details = { ...plan.details };
    for (const row of plan.countyDetails) {
      if (row.counties.includes(county)) details[row.topic] = row.text;
    }
    return { ...plan, details };
  });
}

const searchTerms = {
  'Advanced imaging': 'scan mri pet ct mra',
  'Diagnostic imaging': 'scan radiology mri pet ct',
  'Diagnostic CT, MRI or PET': 'scan advanced imaging',
  'MRI, MRA or PET': 'scan advanced imaging',
  'MRI, MRA, CT, CTA and PET': 'scan advanced imaging',
  'Hospital admission after emergency care': 'inpatient emergency room er stabilization',
  'Partial hospitalization and intensive outpatient treatment': 'mental health behavioral php iop',
  'Video EEG': 'seizure monitoring',
  'Referral to an in-network specialist': 'doctor visit',
  'Family planning': 'birth control contraception',
  'Mental health and substance use treatment': 'behavioral counseling addiction rehab',
  'Post-stabilization care': 'emergency stabilization',
  'Pregnancy services': 'maternity prenatal',
  'Maternity care': 'pregnancy prenatal',
  'Emergency care': 'er emergency room',
  'Medical equipment': 'durable dme supplies cpap wheelchairs',
  'Medical equipment and supplies': 'durable dme cpap wheelchairs',
  'Medical benefit drugs': 'medications specialty physician administered',
  'In-network office visit': 'doctor primary care pcp',
  'Prescriptions': 'drugs medications pharmacy',
  'Planned hospital admission': 'inpatient hospitalization stay',
  'Therapy': 'physical occupational speech pt ot',
  'Physical, occupational and speech therapy': 'pt ot',
  'Weight-loss surgery': 'bariatric',
  'Hip and knee replacement': 'joint surgery',
  'Spine surgery': 'spinal back',
  'Organ transplant': 'transplantation',
  'Enteral nutrition': 'tube feeding formula pump',
  'Insulin pumps': 'diabetes diabetic cgm',
  'Continuous glucose monitors': 'cgm diabetes diabetic',
  'Wound care': 'vac dressings',
  'Chemotherapy': 'oncology cancer injectable',
  'Psychiatric or substance use residential care': 'behavioral mental health addiction rehab',
  'Outpatient counseling and therapy': 'behavioral mental health',
  'ABA therapy for autism': 'applied behavior analysis',
  'Emergency dental care': 'dentist',
  'Dental care': 'dentist',
  'Home health care': 'nursing visit',
  'Skilled nursing facility': 'snf nursing home',
  'Non-emergency medical transportation': 'ride transport nemt',
};

export function serviceMatches(service, query) {
  const words = (service + ' ' + (searchTerms[service] || '')).toLowerCase().split(/[^a-z0-9]+/);
  if (/^non-emergency/i.test(service) && /^emerg/i.test(query.trim())) return false;
  return query.toLowerCase().split(/[^a-z0-9]+/).every(term =>
    words.some(word => word.startsWith(term))
  );
}

export function authorizationFor(entry) {
  const rules = new Map();
  for (const source of [entry.authorization, ...(entry.additionalAuthorization || [])]) {
    if (!source) continue;
    for (const service of Object.keys(source.services)) rules.set(service, source);
  }
  return rules;
}

// Keep the exact scope of each source visible when plans use different labels.
const relatedServices = new Map([
  ['Imaging and scans', ['Advanced imaging', 'Diagnostic imaging', 'MRI, MRA or PET',
    'Diagnostic CT, MRI or PET', 'MRI, MRA, CT, CTA and PET']],
  ['Equipment and supplies', ['Medical equipment', 'Medical equipment and supplies']],
  ['Rehabilitation therapies', ['Therapy', 'Physical therapy', 'Physical, occupational and speech therapy']],
]);

export function comparisonRows(rules) {
  const services = new Set(rules.flatMap(plan => [...plan.keys()]));
  const rows = new Map();
  for (const [title, labels] of relatedServices) {
    const available = labels.filter(label => services.has(label));
    if (available.length < 2) continue;
    rows.set(title, available);
    for (const label of available) services.delete(label);
  }
  for (const label of services) rows.set(label, [label]);
  return [...rows].map(([title, labels]) => ({
    title, labels,
    count: rules.filter(plan => labels.some(label => plan.has(label))).length,
  })).sort((a, b) => b.count - a.count);
}

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function link(title, url) {
  const anchor = node('a', title + ' ↗');
  anchor.href = url;
  anchor.target = '_blank';
  anchor.rel = 'noopener noreferrer';
  return anchor;
}

function appendRule(value, auth, service, reviewed) {
  if (auth.current) {
    value.append(node('strong', auth.title + ' · Historical guidance only. '),
      auth.services[service], ' ', link(auth.current.title, auth.current.url));
  } else {
    value.append(auth.services[service], ' ', link(auth.title + ' · ' + (auth.checked || reviewed), auth.url));
  }
}

// A slow, missing or unreadable public program guide affects only this
// disclosure. Never render a previous market's results after a switch.
const currentGuide = new WeakMap();

export async function showMedicaid(panel, state, name, county, countyName) {
  const request = {};
  currentGuide.set(panel, request);
  panel.dataset.county = county || '';
  panel.replaceChildren();
  const url = guideURL(state);
  panel.hidden = !url;
  panel.removeAttribute('aria-busy');
  if (!url) return;
  panel.setAttribute('aria-busy', 'true');
  panel.append(node('summary', 'Loading Medicaid and CHIP in ' + name + '…'));
  try {
    const { default: doc } = await import(url);
    if (currentGuide.get(panel) !== request) return;
    render(panel, doc, name, county, countyName);
  } catch {
    if (currentGuide.get(panel) !== request) return;
    panel.replaceChildren(node('summary', 'Medicaid and CHIP in ' + name),
      node('p', 'The local guide is unavailable. Contact your state Medicaid or CHIP program to check eligibility and plan options.'));
  }
  panel.removeAttribute('aria-busy');
}

function render(panel, doc, name, county, countyName, town = '') {
  panel.replaceChildren();
  const plans = plansFor(doc, county, town);
  const region = regionFor(doc, county);
  const filtered = county && (region || doc.plans?.some(p => p.counties || p.except));
  const location = filtered ? countyName : name;
  panel.append(node('summary', 'Medicaid plans and benefits in ' + location));
  if (doc.scope) panel.append(node('p', doc.scope));
  if (doc.towns) {
    const label = node('label', 'Medicaid town or city');
    const select = node('select', '');
    select.add(new Option('All service areas', ''));
    for (const place of Object.keys(doc.towns)) select.add(new Option(place, place));
    select.value = town;
    select.onchange = () => {
      render(panel, doc, name, county, countyName, select.value);
      panel.querySelector('select').focus({ preventScroll: true });
    };
    label.append(select);
    panel.append(label);
    if (town) panel.append(node('p', town + ' · ' + doc.towns[town] + ' service area'));
  }
  if (region) {
    panel.append(node('strong', region.name));
    if (region.note) panel.append(node('p', region.note));
    if (region.chart) panel.append(link(region.chart.title, region.chart.url));
  }
  panel.append(link(doc.title, doc.url));
  if (doc.guide) panel.append(link(doc.guide.title, doc.guide.url));
  if (doc.providerDirectory && doc.providerDirectory.url !== doc.url) {
    panel.append(link(doc.providerDirectory.title, doc.providerDirectory.url));
  }
  if (doc.changes) panel.append(link(doc.changes.title, doc.changes.url));
  panel.append(node('p', 'Source checked ' + doc.reviewed +
    '. Check the document date and confirm eligibility, local availability and providers before choosing. ' +
    'Medicaid is separate from the marketplace prices below.'));
  if (!plans.length) {
    if (!region?.note) panel.append(node('p', 'See the linked guide for program information. We haven’t reviewed individual plan differences here yet.'));
    const rules = authorizationFor(doc);
    if (rules.size) {
      serviceSearch(panel, [...rules.keys()].map(title => ({ title, labels: [title] })), ({ title: service }) => {
        const auth = rules.get(service);
        const box = node('details', '');
        const value = node('p', '');
        appendRule(value, auth, service, doc.reviewed);
        box.append(node('summary', service), value);
        return box;
      });
    }
    return;
  }
  if (!filtered && !doc.statewide && !doc.towns) {
    panel.append(node('p', doc.regions || doc.plans.some(p => p.counties || p.except)
      ? 'Choose your county to see local options.'
      : 'This state list is not filtered by county.'));
  }
  const source = region?.chart || doc.comparison || doc;
  const results = node('div', '');
  if (plans.length > 2) {
    const picker = node('details', '');
    const summary = node('summary', 'Choose plans to compare');
    picker.append(summary, node('p', 'Leave all unchecked to see every plan in this list.'));
    const selected = new Set();
    const update = () => {
      summary.textContent = 'Choose plans to compare' + (selected.size ? ' (' + selected.size + ' selected)' : '');
      compare(results, doc, selected.size ? plans.filter(plan => selected.has(plan)) : plans, source);
    };
    for (const plan of plans) {
      const label = node('label', plan.name);
      const input = node('input', '');
      input.type = 'checkbox';
      input.onchange = () => {
        if (input.checked) selected.add(plan);
        else selected.delete(plan);
        update();
      };
      label.prepend(input);
      picker.append(label);
    }
    const clear = node('button', 'Clear selection');
    clear.type = 'button';
    clear.onclick = () => {
      selected.clear();
      picker.querySelectorAll('input').forEach(input => { input.checked = false; });
      update();
    };
    picker.append(clear);
    panel.append(picker);
  }
  panel.append(results);
  compare(results, doc, plans, source);
}

export function extraBenefitsFor(plans) {
  const rows = new Map();
  for (const plan of plans) {
    for (const source of plan.extraBenefits || []) {
      for (const [topic, text] of Object.entries(source.topics)) {
        if (!rows.has(topic)) rows.set(topic, new Map());
        rows.get(topic).set(plan.name, { text, source });
      }
    }
  }
  return [...rows].sort((a, b) => b[1].size - a[1].size);
}

function compare(panel, doc, plans, source) {
  panel.replaceChildren();
  const topics = [...new Set(plans.flatMap(p => Object.keys(p.details || {})))];
  const extras = extraBenefitsFor(plans);
  function section(title, render, open = false) {
    const box = node('details', '');
    box.open = open;
    box.append(node('summary', title));
    const list = node('dl', '');
    for (const plan of plans) {
      const term = node('dt', '');
      term.append(node('strong', plan.name));
      const value = node('dd', '');
      render(value, plan);
      const pair = node('div', '');
      pair.append(term, value);
      list.append(pair);
    }
    box.append(list);
    return box;
  }
  panel.append(section('Plans and documents (' + plans.length + ')', (value, plan) => {
    if (plan.phone) {
      const call = node('a', plan.phone);
      call.href = 'tel:+1' + plan.phone.replaceAll('-', '');
      value.append(call, ' ');
    }
    for (const source of [plan.materials, plan.providerDirectory, plan.phoneSource]) {
      if (!source) continue;
      const book = link(source.title, source.url);
      book.setAttribute('aria-label', plan.name + ' · ' + source.title + ' (opens in a new tab)');
      value.append(book, node('small', 'Checked ' + source.checked));
    }
  }, !topics.length && !extras.length));
  for (const topic of topics) {
    const box = section(topic, (value, plan) => value.append(plan.details[topic]));
    box.append(link(source.title + ' · ' + doc.reviewed, source.url));
    panel.append(box);
  }
  if (extras.length) {
    panel.append(node('h3', 'Extra benefits and member programs'));
    panel.append(node('p', 'Check eligibility, limits and enrollment steps with each plan. Only selected benefits are shown.'));
    for (const [topic, entries] of extras) {
      const box = section(topic, (value, plan) => {
        const item = entries.get(plan.name);
        if (!item) {
          value.append('Benefit not verified. ', link(plan.materials.title, plan.materials.url));
          return;
        }
        const { text, source } = item;
        value.append(text, ' ', link(source.title + ' · ' + source.checked, source.url));
        if (source.also) value.append(' ', link(source.also.title, source.also.url));
      });
      if (plans.length > 1) {
        box.querySelector('summary').append(node('small', ' · ' + entries.size + ' of ' + plans.length + ' reviewed'));
      }
      panel.append(box);
    }
  }
  const rules = new Map(plans.map(plan => [plan, authorizationFor(plan)]));
  const rows = comparisonRows([...rules.values()]);
  if (rows.length) {
    serviceSearch(panel, rows, ({ title, labels, count }) => {
      const box = section(title, (value, plan) => {
        const sources = rules.get(plan);
        const reviewed = labels.filter(label => sources.has(label));
        if (!reviewed.length) {
          value.append('Rule not verified. Ask the plan. ', link(plan.materials.title, plan.materials.url));
        }
        for (const service of reviewed) {
          const auth = sources.get(service);
          if (labels.length > 1) value.append(node('strong', service + ' · '));
          appendRule(value, auth, service, doc.reviewed);
        }
      });
      if (plans.length > 1) {
        const suffix = labels.length > 1 ? ' with related guidance' : ' reviewed';
        box.querySelector('summary').append(node('small', ' · ' + count + ' of ' + plans.length + suffix));
      }
      return box;
    });
  } else {
    panel.append(node('p', 'Prior authorization rules haven’t been reviewed for these plans. Ask the plan before arranging care.'));
  }
  panel.append(node('p', 'Only selected details are shown. A missing entry doesn’t rule out coverage or mean approval is unnecessary.'));
}

function serviceSearch(panel, services, render) {
  panel.append(node('h3', 'Prior authorization and referrals'));
  panel.append(node('p', 'A referral is a request from a provider. Prior authorization is approval from the plan. Even if you don’t need a referral, the plan may still require approval. Confirm coverage for the exact service.'));
  const label = node('label', 'Find a service');
  const search = node('input', '');
  search.type = 'search';
  label.append(search);
  panel.append(label);
  const rows = services.map(render);
  panel.append(...rows);
  const message = node('p', 'No matching service reviewed. Check with the plan.');
  message.setAttribute('role', 'status');
  const more = node('button', '');
  more.type = 'button';
  panel.append(more, message);
  let expanded = false;
  function filterServices() {
    const query = search.value.trim().toLowerCase();
    rows.forEach((row, i) => {
      const { title, labels } = services[i];
      row.hidden = query
        ? ![title, ...labels].some(label => serviceMatches(label, query))
        : !expanded && i >= 6;
    });
    more.hidden = Boolean(query) || rows.length <= 6;
    more.textContent = expanded ? 'Show fewer services' : 'Show all ' + rows.length + ' services';
    more.setAttribute('aria-expanded', String(expanded));
    message.hidden = rows.some(row => !row.hidden);
  }
  more.onclick = () => {
    expanded = !expanded;
    filterServices();
  };
  search.oninput = filterServices;
  filterServices();
}
