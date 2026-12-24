import { staticData } from './static-data.mjs?v=d024747df9';
import { medicineMatches, drugRule } from '../app/tools.js?v=dac12f5a66';
import { pharmacyLink } from './pharmacy-finders.mjs';
import { priceCatalog, fillPrice } from './fill-price.mjs?v=1cdfdaae39';
import {
  displayDrugTier,
  ageCopayWaiver,
  drugService,
  pharmacyNote,
  ncDirectory,
  tierDirectory,
  possibleTiers,
  ncList,
  formularyRows,
  historicalNote,
  planDrugRules,
  estimateCare,
  hasSupplement,
  verifiedTierService,
} from './compare.mjs';
// Fetch whole matched lists on demand. A query never changes the requested URLs.
const $ = (id) => document.getElementById(id);
let pin;
let version = 0,
  current,
  local,
  index,
  names,
  limit;
function node(tag, text, cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
async function read(key) {
  const r = await staticData('rx/' + key + '.json');
  if (!r.ok) throw new Error('Unavailable');
  return r.json();
}
export function clear() {
  version++;
  document.querySelectorAll('.rxLinks').forEach((n) => n.remove());
  index = new Map();
  priceIds = new Map();
  names = new Set();
  aliases.clear();
  grouped.clear();
  separate.clear();
  unspecified.clear();
  current = null;
  $('drug').value = '';
  $('drug').disabled = true;
  $('drugStatus').textContent = '';
  $('drugChoices').replaceChildren();
  $('drugPlans').replaceChildren();
}
const normalize = (s) =>
  s
    .toLowerCase()
    .replace(/(\d)([a-z])/g, '$1 $2')
    .replace(/[^a-z0-9.]+/g, ' ')
    .trim();
// The same national file loads for every visitor who opens prescriptions.
// Changing a drug, quantity, or estimate makes no network request.
const aliases = new Map();
const grouped = new Map();
const separate = new Map();

function rulesFor(plan, label) {
  return planDrugRules(plan, index.get(plan.id)?.items.get(label), catalog?.products[priceIds.get(label)]?.[0]);
}

// Resolve lazily for search results, not every product on every local plan.
function needsStrength(family) {
  if (!family) return false;
  if (family.separate) return true;
  if (!separate.has(family)) {
    const labels = family.ids.map(id => catalog.products[id][0]);
    separate.set(family, local.some(({ plan }) => {
      const rules = labels.map(label => JSON.stringify(rulesFor(plan, label)));
      return rules.some(rule => rule !== rules[0]);
    }));
  }
  return separate.get(family);
}

function productFor(name) {
  const product = catalog?.exact[priceIds.get(name)];
  const family = grouped.get(name);
  return family ? [name, family.median, product[2], family.ids.length] : product;
}
const unspecified = new Set();
let catalog,
  priceIds = new Map();
function editor(name, mapped, outputs) {
  const form = node('section', '', 'fillEditor');
  const product = productFor(name);
  const create = (title, value, max, id, step = 1) => {
    const label = node('label', title);
    const input = node('input');
    Object.assign(input, {
      type: 'number',
      min: String(step),
      step: String(step),
      max: String(max),
      required: true,
      id,
      value,
    });
    label.append(input);
    form.append(label);
    return input;
  };
  form.append(node('h3', 'Estimate prescription costs'));
  let units;
  if (product) {
    const source = node('a', 'CMS pharmacy cost survey ↗');
    source.href = 'https://www.medicaid.gov/medicaid/nadac';
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    const note = node(
      'p',
      (product[3]
        ? `Estimate before insurance using the median unit cost across ${product[3]} strengths`
        : 'Approximate price before insurance using the national median cost for this product') +
        ' plus an assumed $10 dispensing fee per fill. Survey dated ' +
        catalog.date +
        '. ',
      'small',
    );
    note.append(source);
    form.append(note);
    const measure = product[2];
    const massOrVolume = ['ML', 'GM'].includes(measure);
    const labels = {
      ML: 'Total milliliters (mL) per fill',
      GM: 'Total grams (g) per fill',
      tablet: 'Tablets per fill',
      capsule: 'Capsules per fill',
    };
    if (massOrVolume) {
      const unit = measure === 'ML' ? 'mL' : 'g';
      const explanation = node(
        'p',
        'Use the total ' +
          unit +
          ' dispensed across all containers in one fill. Don’t enter a dose, strength, device count or number of puffs. If unsure, enter a pharmacy price below instead.',
        'small',
      );
      explanation.id = 'rxUnitHelp';
      form.append(explanation);
    }
    units = create(labels[measure], massOrVolume ? '' : 30, 9999, 'rxUnits', massOrVolume ? 0.001 : 1);
    units.required = false;
    if (massOrVolume) {
      units.inputMode = 'decimal';
      units.setAttribute('aria-describedby', 'rxUnitHelp');
    }
  }
  const price = create('Price per fill before insurance ($)', '', 1000000, 'rxPrice', 0.01);
  const fills = create('Fills this year', 12, 365, 'rxFills');
  const info = node(
    'p',
    'Enter the pharmacy’s full negotiated price if known. Check the amount per fill and your plan’s supply limits. Totals assume one person on individual coverage, this medicine alone, the same price for every fill and any required approvals. Other care can change how soon you meet your deductible or spending limit.',
    'hint',
  );
  const status = node('p', '');
  status.setAttribute('role', 'status');
  const add = node('button', 'Include in expected care');
  const format = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  form.append(info, status, add);
  const ncTiers = {};
  const directories = new Set(
    outputs.map(({ plan }) => tierDirectory(plan, mapped.get(plan.id))).filter(Boolean),
  );
  if (directories.size) {
    form.append(
      node(
        'p',
        directories.has('RxCore')
          ? 'Select Health groups two generic tiers together. Check your exact drug, dose and form in RxCore. Leave the tier blank to compare possible costs across tiers 2 and 3.'
          : 'Blue Cross NC lists this medicine without its tier. Check the exact dose and form in each drug list. Leave a tier blank to see the range of possible costs. Only plans with a single annual estimate count toward the ranking.',
        'small',
      ),
    );
    for (const key of [...directories].sort()) {
      const selectPlan =
        key === 'RxCore' && outputs.find(({ plan }) => tierDirectory(plan, mapped.get(plan.id)) === key).plan;
      const title = selectPlan
        ? 'Select Health RxCore (6 tiers)'
        : key === 'Q'
          ? 'Essential Q (D)'
          : 'Essential QS (F)';
      const link = node('a', 'Check ' + title + ' ↗');
      link.href = selectPlan ? selectPlan.links['Drug list'] : ncList(key);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      const label = node('label', title + ' · confirmed tier');
      const select = node('select', '');
      select.id = 'rxTier' + key;
      select.add(new Option('Unknown', ''));
      for (let i = selectPlan ? 2 : 1; i <= (selectPlan ? 3 : key === 'Q' ? 5 : 4); i++)
        select.add(new Option('Tier ' + i, String(i)));
      select.onchange = () => {
        if (select.value) ncTiers[key] = Number(select.value);
        else delete ncTiers[key];
        update();
      };
      label.append(select);
      const field = node('div', '');
      field.append(label, link);
      form.append(field);
    }
    form.append(status, add);
  }
  const memberAge = $('age').valueAsNumber;
  let benchmark = false;
  function update() {
    let count = 0;
    const valid = price.validity.valid && fills.validity.valid && (!benchmark || units.validity.valid);
    const qty = fills.valueAsNumber;
    let ranges = 0;
    function range(costs) {
      const low = Math.min(...costs);
      const high = Math.max(...costs);
      return format.format(low) + (low === high ? '' : ' to ' + format.format(high));
    }
    for (const { plan, output } of outputs) {
      output.replaceChildren();
      if (!valid) continue;
      const key = tierDirectory(plan, mapped.get(plan.id));
      const uncertain = key && !ncTiers[key];
      const choices = uncertain ? possibleTiers(plan, key).map((i) => ({ [key]: i })) : [ncTiers];
      // Hold the tier fixed across fills, but let each fill change the remaining
      // deductible and out-of-pocket balance. The cheapest tier can change over time.
      const quotes = choices.map((tiers) => {
        const item = { rules: mapped, allowed: price.valueAsNumber, ncTiers: tiers, memberAge };
        return estimateCare(plan, Array(qty).fill(item));
      });
      if (quotes.some((q) => !q)) {
        output.textContent = 'Price unavailable · confirm drug tier and cost sharing.';
        continue;
      }
      output.append(
        (uncertain ? 'Possible first fill · ' : 'First fill · ') + range(quotes.map((q) => q.parts[0].owe)),
      );
      if (!uncertain && key) output.append(' · Tier ' + ncTiers[key] + ' (your selection)');
      if (ageCopayWaiver(plan, mapped.get(plan.id), memberAge))
        output.append(' · $0 copay at age ' + memberAge);
      if (qty > 1)
        output.append(
          document.createElement('br'),
          node('strong', qty + ' fills total · ' + range(quotes.map((q) => q.owe))),
        );
      if (uncertain && quotes.some((q) => q.owe !== quotes[0].owe)) {
        ranges++;
        output.append(
          document.createElement('br'),
          'Confirm your ' +
            (key === 'RxCore' ? key : 'Essential ' + key) +
            ' tier above to narrow the estimate.',
        );
      } else count++;
    }
    status.textContent =
      valid && ranges
        ? count +
          ' plans with a single estimate. ' +
          ranges +
          ' more show a range. You can include both in expected care.'
        : valid
          ? count
            ? 'First-fill estimate available for ' +
              count +
              ' of ' +
              local.length +
              ' plans. Adding this prescription switches to your expected care.'
            : 'No unambiguous price for these plans. You can still show coverage rules on plan cards.'
          : benchmark && units && !units.value
            ? 'Enter the total quantity or a pharmacy price per fill.'
            : 'Enter a valid price and number of fills.';
    add.disabled = !count && !ranges;
  }
  if (units) {
    units.oninput = () => {
      benchmark = true;
      price.value = units.value && units.validity.valid ? fillPrice(product, units.valueAsNumber) : '';
      update();
    };
    units.oninput();
  }
  price.oninput = () => {
    benchmark = false;
    if (units) units.value = '';
    update();
  };
  fills.oninput = update;
  add.onclick = () =>
    pin(name, mapped, {
      qty: fills.valueAsNumber,
      ncTiers: Object.keys(ncTiers).length ? { ...ncTiers } : undefined,
      allowed: price.valueAsNumber,
      benchmark,
      units: benchmark ? units.valueAsNumber : undefined,
      pricingUnit: benchmark ? product[2] : undefined,
      rxCode: benchmark ? priceIds.get(name) : undefined,
    });
  update();
  return form;
}

function commonRules(rules) {
  const first = rules[0];
  if (rules.every(rule => JSON.stringify(rule) === JSON.stringify(first))) return first;
  if (!first || !rules.every(rule => rule?.length === 1 && rule[0][0] === first[0][0])) return;
  // Page references are evidence, not a difference in benefits.
  const notes = rules.map(rule => rule[0][2] || '');
  const text = notes.map(note => note.replace(/(?: · )?PDF page \d+$/, ''));
  if (!text.every(note => note === text[0])) return;
  const pages = [...new Set(notes.flatMap(note => note.match(/PDF page \d+$/) || []))];
  const flags = [0, 1, 2].map(i => {
    const values = rules.map(rule => rule[0][1][i]);
    return values.includes('1') ? '1' : values.includes('?') ? '?' : '0';
  }).join('');
  const warning = rules.some(rule => rule[0][1] !== first[0][1]) ? 'Restrictions may vary by strength' : '';
  return [[first[0][0], flags, [text[0], warning, ...pages].filter(Boolean).join(' · ')]];
}

export function currentRules(name) {
  // A saved raw label from an earlier release may now have a priced RxNorm name.
  const choices = aliases.get(name);
  if (!names.has(name) && choices?.size === 1) name = [...choices][0];
  const mapped = new Map();
  const family = grouped.get(name);
  const labels = family ? family.ids.map(id => catalog.products[id][0]) : [name];
  for (const { plan } of local) {
    mapped.set(plan.id, commonRules(labels.map(label => rulesFor(plan, label))));
  }
  return mapped;
}
export function currentPrice(name, units, pricingUnit, rxCode) {
  const product = productFor(name);
  if (!product || (rxCode && priceIds.get(name) !== rxCode)) return null;
  // Older comparisons supported only whole tablets and capsules.
  if (pricingUnit ? product[2] !== pricingUnit : !['tablet', 'capsule'].includes(product[2])) return null;
  return Number(fillPrice(product, units)) || null;
}
function drugDirectory(plan) {
  return plan.ibxPharmacy
    ? 'https://client.formularynavigator.com/Search.aspx?siteCode=2031521554'
    : plan.links?.['Drug list'];
}
function isPdf(url) {
  return (
    url === 'https://www.medmutual.com/2027Drugs' ||
    /[./]pdf(?:[?]|$)/i.test(url) ||
    url.startsWith('https://assets.healthfirst.org/pdf_')
  );
}
function ruleDetail(note, sources) {
  const detail = node('span', ' · ', 'small');
  const text = note.replace(/^Age-based preapproval · /, '');
  const pdfs = sources?.filter((url) => url.startsWith('https://') && isPdf(url));
  let offset = 0;
  if (pdfs?.length === 1) for (const page of text.matchAll(/PDF page (\d+)\b/g)) {
    const link = node('a', 'Drug list, page ' + page[1] + ' ↗');
    link.href = pdfs[0] + '#page=' + page[1];
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    detail.append(text.slice(offset, page.index), link);
    offset = page.index + page[0].length;
  }
  detail.append(text.slice(offset));
  return detail;
}
function show(name) {
  $('drugChoices').replaceChildren();
  $('drug').value = name;
  const list = $('drugPlans');
  const button = node('button', 'Show this medicine on plan cards');
  const outputs = [];
  const mapped = currentRules(name);
  button.onclick = () => pin(name, mapped);
  list.replaceChildren(node('h3', name), button);
  const family = catalog?.families.get(priceIds.get(name));
  if (needsStrength(family)) {
    const label = node('label', 'Strength for this fill');
    const select = node('select', '');
    select.id = 'rxStrength';
    select.add(new Option('All strengths', family.label));
    for (const id of family.ids) {
      const exact = catalog.products[id][0];
      if (names.has(exact)) select.add(new Option(exact, exact));
    }
    select.value = name;
    select.onchange = () => {
      show(select.value);
      $('rxStrength')?.focus();
    };
    label.append(select);
    list.append(label);
  }
  if (grouped.has(name))
    list.append(node('p', 'Showing shared tiers and possible restrictions across priced strengths. Confirm your strength with the insurer.', 'hint'));
  if (unspecified.has(name))
    list.append(
      node(
        'p',
        'This listing does not confirm a particular strength. Ask the insurer about your dose.',
        'hint',
      ),
    );
  let matches = 0,
    exclusions = 0;
  const rows = local.map(({ plan }) => {
    const data = index.get(plan.id);
    const rules = mapped.get(plan.id);
    const row = drugRule(plan.name, plan.issuer + ' · ' + plan.id);
    if (data?.partial) row.append(node('p', data.partial, 'hint'));
    if (rules) {
      if (rules.every(([tier]) => tier === 'Not covered')) exclusions++;
      else matches++;
      for (const [tier, flags, note] of rules) {
        if (tier === 'Not covered') {
          const line = node('p', '');
          line.append(node('strong', tier, 'flag excluded'));
          if (note) line.append(ruleDetail(note, data.sources));
          row.append(line);
          continue;
        }
        const line = node('p', displayDrugTier(tier) + ' ');
        for (const [i, label] of ['Preapproval required', 'Step therapy', 'Quantity limit'].entries()) {
          if (flags[i] === '1') line.append(node('span', label, 'flag'));
        }
        if (flags[0] === '?' && note?.includes('Preapproval if step not met')) {
          line.append(node('span', 'Preapproval if step not met', 'flag'));
        } else if (flags[0] === '?' && note?.startsWith('Age-based preapproval · ')) {
          line.append(node('span', 'Age-based preapproval', 'flag'));
        } else if (flags[0] === '?' && note?.includes('Preapproval required for new starts'))
          line.append(node('span', 'Preapproval for new starts', 'flag'));
        else if (flags[0] === '?' && note?.includes('Preapproval varies'))
          line.append(node('span', 'Preapproval may apply', 'flag'));
        else if (flags === '??0' || flags === '??1')
          line.append(node('span', 'Preapproval and step therapy unknown', 'flag'));
        else if (flags.includes('?')) line.append(node('span', 'Some rules unknown', 'flag'));
        if (note) {
          line.append(ruleDetail(note, data.sources));
        }
        if (flags === '000' && !note) line.append(node('span', 'No restrictions flagged', 'applied'));
        row.append(line);
        const service =
          plan.hcsc || plan.blueRetail || plan.ambetter2026
            ? drugService(plan, [[tier, flags]])
            : verifiedTierService(plan, tier);
        if (service || (plan.retail && tier === 'TIER-FOUR')) {
          const link = node('a', 'Plan benefit summary ↗');
          link.href =
            plan.links['Member payment summary'] ||
            plan.links['Summary of benefits'] ||
            plan.links['Geisinger plan guide'] ||
            plan.links['UPMC plan guide'];
          const detail = node(
            'p',
            service
              ? 'One-month retail cost sharing · ' +
                  (plan.links['Member payment summary'] && /^Tier /.test(service)
                    ? (tier === 'GENERIC' && plan.benefits['Tier 6 drugs']
                        ? 'Tiers 2 and 3'
                        : service.replace(' drugs', '')) + ' · '
                    : '') +
                  (service === 'Value preventive drugs' ? 'No Charge' : plan.benefits[service]) +
                  (plan.id.startsWith('91237NY')
                    ? '. Check the plan for diabetes benefits, copay waivers and specialty pharmacy requirements. '
                    : plan.id.startsWith('35107NV')
                      ? '. Confirm preventive eligibility and any condition-specific discounts. '
                      : plan.blueRetail
                        ? '. ' + pharmacyNote(plan) + ' '
                        : plan.id.startsWith('89942GA')
                          ? '. Kaiser retail pharmacy. Other network pharmacies may cost more and allow only one fill. Confirm your dose. '
                          : /^(90296MD|94506DC)/.test(plan.id)
                            ? '. Kaiser retail pharmacy. Confirm your dose and any preventive exceptions. Other pharmacies may cost more. '
                            : plan.retail?.laBlue
                              ? '. Check drug-specific exceptions and extra charges for brand substitutions. '
                              : plan.level1Pharmacy
                                ? '. Assumes an Anthem Level 1 pharmacy. Other pharmacies may charge more. Confirm the dose and any specialty pharmacy requirements. '
                                : /^(76680|97879|11555)CO/.test(plan.id)
                                  ? '. Confirm the dose, preventive exceptions and any specialty pharmacy requirements. '
                                  : plan.id.startsWith('21032CO')
                                    ? '. Confirm pharmacy and supply limits. Maintenance refills may require a Kaiser pharmacy. '
                                    : plan.hcsc || plan.ambetter2026
                                      ? '. ' + historicalNote(plan) + ' '
                                      : plan.retail?.valueBased
                                        ? '. Value-based drugs may have a lower copay. '
                                        : '. Selected drugs may cost less. ')
              : 'This tier combines a copay and coinsurance. Confirm the amount with the insurer. ',
            'small',
          );
          if (plan.links?.['UPMC plan guide'])
            detail.append(
              'Confirm your dose and pharmacy. Choosing a brand when a generic is available may add the price difference. See guide page ' +
                plan.guidePage +
                '. ',
            );
          if (plan.ibxPharmacy)
            detail.append(
              'Uses the IBX ' + plan.ibxPharmacy + ' Pharmacy network. Confirm generic substitution rules. ',
            );
          if (plan.medica2026)
            detail.append(
              'Up to 31 days per fill. Check preventive, insulin and oral cancer drug exceptions. ',
            );
          if (service === 'Value preventive drugs') {
            const preventive = node('a', 'CO-OP $0 prescription benefit ↗');
            preventive.href = 'https://mountainhealth.coop/wp-content/uploads/MHC_RealRx-VBID-2027_FINAL.pdf';
            detail.append(preventive, ' · ');
          }
          if (plan.id.startsWith('13219NH'))
            detail.append(
              'Uses 30-day retail prices. Some generics are Tier 2. Check preventive and oral cancer drug exceptions. ',
            );
          if (plan.retail?.coreNH)
            detail.append(
              'Core NH ' +
                plan.retail.coreNH +
                '-tier prices for a 30-day retail fill. Check preventive exceptions and specialty pharmacy requirements. ',
            );
          if (plan.retail?.medmutual)
            detail.append(
              'Uses 30-day retail prices. Check preventive eligibility and specialty pharmacy requirements. ',
            );
          if (plan.retail?.fhcp)
            detail.append(
              'Uses preferred pharmacy prices. Confirm the pharmacy and any specialty requirements. ',
            );
          detail.append(link);
          if (plan.retail?.laBlue) {
            const guide = node('a', 'Louisiana Blue drug tiers ↗');
            guide.href =
              'https://www.lablue.com/pharmacy-' + plan.retail.charges.length + 'tier-formulary2027';
            detail.append(' · ', guide);
          }
          row.append(detail);
        }
      }
      if (rules.length > 1)
        row.append(node('p', 'The file contains multiple entries. Confirm the rules for your prescription.'));
    } else
      row.append(
        node(
          'p',
          grouped.has(name) && family.ids.some(id => data?.items.has(catalog.products[id][0]))
            ? 'Coverage differs or is missing for some strengths. Choose your strength above to check the listing.'
            : data?.partial
            ? 'No match in these changes. Check the full formulary for coverage.'
            : data
              ? 'No exact match. Check other names or formulations.'
              : 'No matched drug file. Confirm with insurer.',
          'muted',
        ),
      );
    if (tierDirectory(plan, rules) === 'RxCore') {
      const guide = node('a', 'Member payment summary ↗');
      guide.href = plan.links['Member payment summary'];
      const amounts = node(
        'p',
        'Tier 2 · ' + plan.benefits['Tier 2 drugs'] + ' · Tier 3 · ' + plan.benefits['Tier 3 drugs'] + ' · ',
        'small',
      );
      amounts.append(guide);
      row.append(amounts);
    }
    if (ncDirectory(plan, rules)) {
      const detail = node('details', '');
      detail.append(node('summary', 'See 30-day retail costs by tier'));
      for (const [i, charge] of plan.retail.charges.entries())
        detail.append(node('p', 'Tier ' + (i + 1) + ' · ' + charge, 'small'));
      if (plan.retail.drugDed)
        detail.append(node('p', 'Separate individual drug deductible · $' + plan.retail.drugDed, 'small'));
      const source = node('a', 'Plan benefit summary ↗');
      source.href = plan.retail.url + '#page=2';
      detail.append(source);
      row.append(detail);
    }
    const finder = pharmacyLink(plan);
    if (finder) {
      const link = node('a', finder[0], 'pharmacyFinder');
      link.href = finder[1];
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      row.append(link);
    }
    const directory = drugDirectory(plan);
    if (directory) {
      const listName = directory.includes('/bcbsnc-comm-formulary5/')
        ? 'Essential Q (D)'
        : directory.includes('/bcbsnc-comm-formulary6/')
          ? 'Essential QS (F)'
          : plan.ibxPharmacy
            ? 'Check the full IBX Value formulary'
            : 'Insurer drug list';
      const a = node('a', listName + ' ↗');
      a.href = directory;
      row.append(a);
    }
    if (rules?.some(([tier]) => tier !== 'Not covered')) {
      const output = node('p', '', 'applied');
      row.append(output);
      outputs.push({ plan, output });
    }
    return { row, found: !!rules };
  });
  list.append(
    node(
      'p',
      matches +
        ' of ' +
        rows.length +
        (unspecified.has(name) ? ' local plans list this drug name.' : ' local plans list this product.') +
        (exclusions
          ? ' ' +
            exclusions +
            (exclusions === 1 ? ' plan explicitly excludes' : ' plans explicitly exclude') +
            ' this entry. Other forms or strengths may differ.'
          : '') +
        ' Preapproval means the insurer must agree before coverage. Confirm with your plan.',
    ),
  );
  if (
    family || outputs.some(
      ({ plan }) => drugService(plan, mapped.get(plan.id)) || tierDirectory(plan, mapped.get(plan.id)),
    )
  ) {
    list.append(editor(name, mapped, outputs));
  } else if (matches) {
    list.append(
      node(
        'p',
        'We can’t estimate a fill from these listings. Confirm the exact drug, dose and retail tier with your insurer. You can still show the coverage rules on plan cards.',
        'hint',
      ),
    );
  }
  const sources = new Set();
  const labels = grouped.has(name) ? family.ids.map(id => catalog.products[id][0]) : [name];
  for (const data of index.values()) {
    if (labels.some(label => data.items.has(label))) for (const src of data.sources) sources.add(src);
  }
  if (sources.size) {
    const evidence = node('details', '');
    evidence.append(node('summary', 'Formulary source files'));
    for (const url of sources) {
      const a = node(
        'a',
        new URL(url).hostname +
          (isPdf(url)
            ? ' · PDF ↗'
            : /[./]json(?:$|[?])/i.test(url)
              ? ' · large JSON file ↗'
              : ' · Drug directory ↗'),
      );
      a.href = url;
      evidence.append(a);
    }
    list.append(evidence);
  }
  for (const { row } of rows.sort((a, b) => Number(b.found) - Number(a.found))) list.append(row);
}
function matchesWords(name, words) {
  const n = normalize(name);
  return words.every((w) => (/^\d/.test(w) ? n.split(' ').includes(w) : n.includes(w)));
}
function search() {
  $('drugPlans').replaceChildren();
  const q = normalize($('drug').value);
  const list = $('drugChoices');
  list.replaceChildren();
  if (q.length < 2) return;
  const words = q.split(' ');
  const aliasMatches = new Set();
  for (const [raw, canonical] of aliases) {
    if (matchesWords(raw, words)) for (const name of canonical) aliasMatches.add(name);
  }
  // For a named dose, show direct matches ahead of combinations that
  // happen to contain that ingredient as a later component.
  const direct = [],
    otherMatches = [];
  for (const name of names) {
    if (!aliasMatches.has(name) && !matchesWords(name, words)) continue;
    (normalize(name).startsWith(q) ? direct : otherMatches).push(name);
  }
  const results = new Set();
  for (const name of direct.sort().concat(otherMatches.sort())) {
    const family = catalog?.families.get(priceIds.get(name));
    if (family) results.add(family.label);
    if (!family || needsStrength(family)) results.add(name);
  }
  const matches = [...results];
  const choice = name => ({ label: name, value: name });
  medicineMatches(list, matches.map(choice), show, limit, next => {
    limit = next;
    search();
  });
  // Keep unstrengthened listings separate. Choosing one must not carry the
  // typed dose into the selected product or its coverage rules.
  const drugWords = words.filter((w) => !/^\d/.test(w) && !['mg', 'mcg', 'ml', 'gm'].includes(w));
  const other =
    unspecified.size && words.some((w) => /^\d/.test(w)) && drugWords.some((w) => w.length >= 3)
      ? [...unspecified].filter((name) => matchesWords(name, drugWords) && !matches.includes(name)).sort()
      : [];
  if (other.length) {
    const group = node('details', '');
    group.append(node('summary', 'Strength unspecified (' + other.length + ')'));
    group.append(
      node(
        'p',
        'These listings don’t confirm the strength you searched for. Check your dose with the insurer.',
        'small',
      ),
    );
    medicineMatches(group, other.map(choice), show);
    list.append(group);
  }
  if (!matches.length && !other.length)
    list.textContent = 'No matching name in these files. Try another name or check the insurer’s drug list.';

}
$('drug').oninput = () => {
  limit = 12;
  search();
};
export async function start(state, county, year, rows, add) {
  pin = add;
  const key =
    county +
    year +
    '/' +
    $('age').value +
    '/' +
    rows.map((r) => r.plan.id + (r.plan.suffix || '01') + (r.plan.preferredStore ? 'p' : '')).join();
  local = rows;
  if (key === current) return;
  clear();
  current = key;
  const token = version;
  $('drugStatus').textContent = 'Checking drug lists for local plans…';
  const folder = hasSupplement(state) && year === 2027 ? '2027/' : '';
  let mapping;
  try {
    [mapping, catalog] = await Promise.all([read(folder + state), catalog || priceCatalog()]);
  } catch {
    if (token === version) current = null;
    throw new Error('Drug file index unavailable');
  }
  if (version !== token) return;
  const hashes = [...new Set(rows.map((r) => mapping[r.plan.id]).filter(Boolean))];
  await Promise.allSettled(
    hashes.map(async (hash) => {
      const data = await read(folder + hash);
      if (token !== version || data.year !== year) return;
      const items = new Map();
      for (const [raw, i, code, legacy] of formularyRows(data)) {
        const name = catalog?.products[code]?.[0] || raw;
        if (!priceIds.has(name)) priceIds.set(name, code);
        else if (priceIds.get(name) !== code) priceIds.set(name, null);
        if (!legacy) names.add(name);
        if (data.rules[i][2]?.includes('Strength unspecified')) unspecified.add(name);
        if (raw !== name) {
          if (!aliases.has(raw)) aliases.set(raw, new Set());
          aliases.get(raw).add(name);
        }
        if (!items.has(name)) items.set(name, []);
        if (!items.get(name).includes(data.rules[i])) items.get(name).push(data.rules[i]);
      }
      for (const { plan } of rows)
        if (mapping[plan.id] === hash)
          index.set(plan.id, { items, sources: data.sources, partial: data.partial });
    }),
  );
  if (token !== version) return;
  for (const name of names) {
    const family = catalog?.families.get(priceIds.get(name));
    if (!family) continue;
    grouped.set(family.label, family);
    // Stable catalog reference for restoring a saved benchmark. Coverage
    // always checks every family member, independent of this reference.
    priceIds.set(family.label, family.ids[0]);
  }
  $('drugStatus').textContent = index.size
    ? year +
      ' drug lists matched for ' +
      index.size +
      ' of ' +
      rows.length +
      ' local plans. Search stays on this device.'
    : 'No matching drug files for these plans. Ask the insurer to check the medication and strength.';
  const partial = [...index.values()].filter((data) => data.partial);
  if (partial.length)
    $('drugStatus').append(
      ' Partial data for ' +
        partial.length +
        ' plans. ' +
        [...new Set(partial.map((d) => d.partial))].join('. ') +
        '. Missing drugs may still be covered.',
    );
  $('drug').disabled = !index.size;
  const links = node('details', '');
  links.append(node('summary', 'Insurer drug directories'));
  const seen = new Set();
  for (const { plan } of rows) {
    const sources = index.get(plan.id)?.sources;
    const url =
      drugDirectory(plan) ||
      (sources?.length === 1 && /^https:.*[.]pdf$/i.test(sources[0]) ? sources[0] : null);
    if (url && !seen.has(url)) {
      const a = node('a', plan.issuer + ' · ' + plan.name + ' ↗');
      a.href = url;
      links.append(a);
      seen.add(url);
    }
  }
  if (seen.size) $('drugStatus').after(links);
  links.className = 'rxLinks';
}
