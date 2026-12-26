import { comparisonRange, drawQuoteRanges } from '../app/plan-view.js?v=d539f4e797';
import { premiumFor, benchmarkSavings2027, povertyGuideline } from './compare.mjs';

const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const money = (cents) => currency.format(cents / 100);

export function householdRates(curve, county, ages, zip = '') {
  const rates = county.rates[county.zips ? county.zips[zip] : 0];
  if (!rates || !ages.length || ages.some((age) => !Number.isInteger(age) || age < 0 || age > 64))
    return null;
  if (county.singleAdult)
    return ages.length === 1 && ages[0] >= 21 ? rates.map((annual) => annual / 12) : null;
  const base = county.baseAge === 21 ? curve[7] : curve[26];
  const monthly = rates.map((annual) =>
    premiumFor(
      curve.map((factor) => Math.round((annual * factor) / (12 * base))),
      ages,
    ),
  );
  // Minnesota publishes this household directly, including its child premium.
  if (county.family && ages.length === 2 && ages.includes(40) && Math.min(...ages) < 18)
    monthly[1] = county.family;
  return monthly;
}

function cents(value) {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
  const amount = Math.round(Number(value) * 100);
  return Number.isSafeInteger(amount * 13) ? amount : null;
}

export function quote(monthly, care, maximum) {
  const premium = cents(monthly),
    expected = cents(care),
    limit = cents(maximum);
  if (premium === null || expected === null || (maximum !== '' && (limit === null || expected > limit)))
    return null;
  return {
    annual: premium * 12,
    total: premium * 12 + expected,
    high: limit === null ? null : premium * 12 + limit,
  };
}

function link(label, url) {
  const anchor = document.createElement('a');
  anchor.textContent = label + ' ↗';
  anchor.href = url;
  anchor.target = '_blank';
  anchor.rel = 'noopener noreferrer';
  return anchor;
}

function quotes(slot) {
  const rows = [];
  function update() {
    const values = rows.map((row) =>
      quote(
        ...Array.from(row.querySelectorAll('input'), (field) =>
          field.validity.badInput ? 'invalid' : field.value,
        ),
      ),
    );
    const ranges = [];
    const totals = values.filter(Boolean).map((value) => value.total);
    const lowest = Math.min(...totals);
    values.forEach((value, i) => {
      const output = rows[i].querySelector('output');
      output.textContent = '';
      if (!value) {
        const fields = [...rows[i].querySelectorAll('input')];
        const [monthly, care, limit] = fields.map(field => cents(field.value));
        if (fields.every(field => field.validity.valid && (!field.value || cents(field.value) != null)) &&
            (monthly != null || care != null || limit != null) && (limit == null || care == null || care <= limit)) {
          ranges.push({ output, range: comparisonRange({
            premium: monthly == null ? null : monthly * 12 / 100,
            care: care == null ? null : care / 100,
            limit: limit == null ? null : limit / 100,
          }) });
        }
        if (fields.some((input) => input.value || input.validity.badInput))
          output.textContent =
            'Enter both costs in dollars. If you include a limit, it must cover the expected care amount.';
        return;
      }
      ranges.push({ output, range: comparisonRange({
        premium: value.annual / 100, expected: value.total / 100,
        limit: value.high == null ? null : (value.high - value.annual) / 100,
      }) });
      output.textContent =
        money(value.total) +
        ' estimated yearly total · ' +
        money(value.annual) +
        ' in premiums' +
        (value.high === null
          ? ''
          : ' · ' + money(value.high) + ' including premiums if you reach the limit') +
        (totals.length < 2
          ? ''
          : value.total === lowest
            ? ' · Lowest total'
            : ' · ' + money(value.total - lowest) + ' more per year');
    });
    drawQuoteRanges(slot, ranges);
  }
  for (const letter of ['A', 'B', 'C']) {
    const row = document.createElement('fieldset');
    row.innerHTML =
      '<legend>Quote ' +
      letter +
      '</legend><div class="fields">' +
      [
        'Monthly premium after savings ($)',
        'Expected yearly care ($)',
        'Yearly out-of-pocket limit ($, optional)',
      ]
        .map(
          (label) =>
            '<label>' +
            label +
            '<input type="number" inputmode="decimal" min="0" step="0.01" autocomplete="off"></label>',
        )
        .join('') +
      '</div><output></output>';
    row.oninput = update;
    rows.push(row);
    slot.append(row);
  }
}

// A current-year service area does not identify a particular plan, network
// provider or premium. Keep these listings separate from historical cards.
function carrierGuide(box, county, source, code) {
  const va = code === 'VA';
  box.append(
    Object.assign(document.createElement('h3'), {
      textContent: va
        ? 'Insurers planning to offer coverage here in 2027'
        : '2027 insurers and networks in this county',
    }),
  );
  const note = document.createElement('p');
  note.className = 'hint';
  note.append(
    link(va ? 'Virginia carrier filing · September 14, 2026' : 'Kentucky exchange service maps', source),
    '. Confirm your address and plan on the marketplace. The premium examples below are separate from this list.',
  );
  box.append(note);
  const hasPartial = county.carriers.some((c) => c.zips);
  let input;
  if (hasPartial) {
    const label = document.createElement('label');
    label.textContent = 'Check a ZIP in this county';
    input = document.createElement('input');
    input.id = 'carrierZip';
    input.inputMode = 'numeric';
    input.maxLength = 5;
    input.autocomplete = 'off';
    input.placeholder = 'Optional · five digits';
    label.append(input);
    box.append(label);
  }
  const list = document.createElement('ul');
  list.setAttribute('aria-live', 'polite');
  box.append(list);
  function refresh() {
    const zip = input?.value.trim();
    list.replaceChildren();
    for (const carrier of county.carriers) {
      const li = document.createElement('li');
      li.textContent = carrier.name;
      if (carrier.network) li.append(' · ' + carrier.network);
      if (carrier.phone) {
        const phone = document.createElement('a');
        phone.href = 'tel:+1' + carrier.phone.replaceAll('-', '');
        phone.textContent = carrier.phone;
        li.append(' · ', phone);
      }
      if (carrier.zips) {
        const status = document.createElement('strong');
        status.textContent = !zip
          ? 'Selected ZIPs only'
          : !/^\d{5}$/.test(zip)
            ? 'Enter five digits'
            : carrier.zips.includes(zip)
              ? 'ZIP listed'
              : 'ZIP absent from filing';
        li.append(' · ', status);
      } else if (hasPartial) li.append(' · Countywide filing');
      list.append(li);
    }
  }
  if (input) input.oninput = refresh;
  refresh();
}

export async function show(slot, code, fips, exchange) {
  const response = await fetch('./premiums/' + code + '2027.json');
  if (!response.ok) throw Error('Missing rates');
  const data = await response.json();
  const county = data.counties[fips];
  const examples = code === 'VA' ? (await import('./va-benchmarks.mjs')).virginiaExamples : null;
  slot.innerHTML = `
    <p>These 2027 estimates are for nonsmokers. ${['CO', 'DC', 'OR', 'NY'].includes(code) ? 'These figures are separate from the plan cards below.' : 'The plan cards below use 2026 prices and benefits.'} This calculator stays on this device and clears when you change counties or reload.</p>
    ${county.carriers ? '<section id="carrierGuide"></section>' : ''}
    <div class="fields">
      <label>${county.singleAdult ? 'One adult, age 21–64' : 'Ages to cover, separated by commas'}<input id="referenceAges" value="40" autocomplete="off"></label>
      ${county.zips ? '<label>2027 ZIP code<input id="referenceZip" inputmode="numeric" maxlength="5" autocomplete="off"></label>' : ''}
    </div>
    <p ${examples ? 'hidden' : ''}><label><input type="checkbox" id="referenceAid"> Estimate a federal tax credit for everyone listed</label></p>
    <div id="referenceIncome" hidden>
      <div class="fields">
        <label>Tax household size<input id="taxMembers" type="number" min="1" placeholder="Same as ages above" autocomplete="off"></label>
        <label>2027 household income ($)<input id="taxIncome" type="number" min="0" autocomplete="off"></label>
      </div>
      <p class="hint">Assumes everyone listed qualifies and the full Silver benchmark counts toward the credit. Medicaid, CHIP, Medicare or job coverage can change eligibility. State savings are excluded.</p>
    </div>
    <div id="referenceResults" role="status"></div>
    <p class="hint" id="referenceNotes"></p>
    <p id="quoteLink"></p>
    <details><summary>Compare your own 2027 quotes</summary>
      <p>Use the same household for each quote. Enter your share of covered in-network care for the year, including copays and deductibles. Enter 0 for no expected spending. Premiums should already include all savings.</p>
      <details class="ranking-info"><summary>ⓘ How quotes are ranked</summary>
        <p>Totals use your monthly quotes and entered care costs. Network fit, plan quality and drug coverage are excluded.</p>
      </details>
      <div id="quoteRows"></div>
    </details>`;
  const get = (id) => slot.querySelector('#' + id);
  const issuer =
    code === 'KY' && county.carriers.some((c) => c.name.startsWith('Ambetter'))
      ? 'Ambetter'
      : code === 'VA' && county.carriers.some((c) => c.name === 'CareFirst BlueChoice')
        ? 'CareFirst'
        : null;
  if (issuer) {
    const panel = document.createElement('details');
    panel.id = code.toLowerCase() + 'Designs';
    panel.innerHTML = '<summary>Compare ' + issuer + ' 2027 plans and yearly care costs</summary><div></div>';
    get('carrierGuide').after(panel);
    const content = panel.querySelector('div');
    panel.ontoggle = async () => {
      if (!panel.open || content.querySelector('select')) return;
      content.textContent = 'Loading ' + issuer + ' plans…';
      try {
        const mod = await import('./standards.js?v=88c1f2ca89');
        await mod.show(content, fips, null, code, { carriers: county.carriers, zip: get('carrierZip') });
      } catch {
        content.textContent = 'Unable to load ' + issuer + ' plans. Close and reopen to retry.';
      }
    };
  }
  if (county.carriers) carrierGuide(get('carrierGuide'), county, data.carrierSource, code);
  get('quoteLink').append(link('Get personal quotes and check savings on the marketplace', exchange));
  quotes(get('quoteRows'));
  const notes = get('referenceNotes');
  if (county.singleAdult)
    notes.append(
      'New York uses household tiers. This example covers one adult only. The Silver benchmark comes from KFF, so it can differ from the second Silver price in the plan list. ',
    );
  else
    notes.append(
      'Age ' + (county.baseAge ?? 40) + ' prices adjusted using ',
      link(
        'CMS age factors',
        'https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/state-rating',
      ),
      '. ',
    );
  if (code === 'CO')
    notes.append(
      link(
        'Colorado county examples',
        'https://coloradohealthinsurance.com/reports/colorado-health-insurance-prices-2027',
      ),
      '. ',
    );
  else if (code === 'OR')
    notes.append(
      link(
        'Oregon comparison workbook',
        'https://dfr.oregon.gov/healthrates/Documents/2027-plan-comparison-table.xlsx',
      ),
      '. ',
    );
  else if (!['ME', 'IL'].includes(code))
    notes.append(
      link('KFF Marketplace Calculator', 'https://www.kff.org/interactive/subsidy-calculator/'),
      code === 'MN' ? ' for Bronze' : ' for Bronze and Silver',
      ' (',
      link('terms', 'https://www.kff.org/about-us/terms-of-use/'),
      '). ',
    );
  if (data.source)
    notes.append(
      link(
        {
          IL: 'Illinois Department of Insurance · pages 14, 16, 18 and 20 (PDF)',
          MN: 'Minnesota Silver examples',
          ME: 'Maine sample ZIP prices',
          CT: 'Connecticut Silver cross-check',
        }[code],
        code === 'IL' ? data.source + '#page=14' : data.source,
      ),
      '. ',
    );
  if (code === 'IL') {
    notes.append(
      'The state lists these insurers for a 21-year-old nonsmoker. Availability and prices may vary within a rating area. Confirm the exact plan and premium on Get Covered Illinois. ',
    );
    if (county.issuers.length === 3)
      notes.append(
        'The state lists a lowest Silver price above the second-lowest price here. We omit the conflicting lowest price and use the benchmark on page 18 for tax credit estimates. ',
      );
  }
  if (code === 'ME') notes.append('Prices in your ZIP may differ. ');
  if (code === 'MN')
    notes.append('For age 40 with one child under 18 we use the published Silver family example. ');
  if (examples) notes.append(examples.note);
  else notes.append(link('Federal contribution table', 'https://www.irs.gov/irb/2026-31_irb'));
  function update() {
    const result = get('referenceResults');
    const aid = !examples && get('referenceAid').checked;
    get('referenceIncome').hidden = !aid;
    const ages = get('referenceAges')
      .value.split(',')
      .map((value) => (/^\d{1,2}$/.test(value.trim()) ? Number(value) : NaN));
    const zip = get('referenceZip')?.value;
    if (county.zips && !Object.hasOwn(county.zips, zip)) {
      result.textContent =
        zip?.length === 5
          ? 'No price for that ZIP in this county. Check your county or get a marketplace quote.'
          : 'Enter a five-digit ZIP. Prices vary within this county.';
      return;
    }
    const monthly = householdRates(data.curve, county, ages, zip);
    if (!monthly) {
      result.textContent = county.singleAdult
        ? 'Enter one age from 21 to 64. For family quotes, check NY State of Health.'
        : 'Enter ages from 0 to 64, separated by commas. For older members check the marketplace.';
      return;
    }
    const size =
      get('taxMembers').valueAsNumber ||
      (get('taxMembers').value === '' && !get('taxMembers').validity.badInput ? ages.length : 0);
    const income = get('taxIncome').valueAsNumber;
    let credit = null,
      message = '';
    if (aid) {
      if (!Number.isInteger(size) || size < ages.length || !Number.isFinite(income) || income < 0)
        message =
          'Enter household income and count everyone on the tax return, including those listed above.';
      else if (county.singleAdult && income <= povertyGuideline(code, size) * 2)
        message =
          'Check Medicaid or Essential Plan eligibility with NY State of Health first. No credit estimated here.';
      else if (income <= povertyGuideline(code, size) * 1.38)
        message = 'Check Medicaid eligibility first. No credit estimated here.';
      else {
        credit = benchmarkSavings2027(monthly[1], code, size, income, ages)?.credit ?? null;
        message =
          credit === null
            ? 'Outside the federal estimate range. Check your state marketplace.'
            : 'Estimated federal credit up to ' + money(credit) + ' per month.';
      }
    }
    result.textContent = examples?.heading ?? 'Estimated monthly premiums before savings · county benchmarks';
    const grid = document.createElement('div');
    grid.className = 'fields';
    const order = monthly.length === 4 ? [0, 3, 1, 2] : monthly.map((_, i) => i);
    order.forEach((i) => {
      const amount = monthly[i];
      const cell = document.createElement('div');
      const price = document.createElement('strong');
      price.textContent = money(amount);
      cell.append(
        examples?.labels[i] ?? ['Lowest Bronze', 'Benchmark Silver (second lowest)', 'Lowest Gold', 'Lowest Silver'][i],
        price,
      );
      if (county.issuers) {
        const issuer = document.createElement('div');
        issuer.textContent = county.issuers[i] + ' · age 21 example';
        cell.append(issuer);
      }
      if (credit !== null) cell.append(money(Math.max(0, amount - credit)) + ' after estimated credit');
      grid.append(cell);
    });
    result.append(grid, message);
  }
  slot.addEventListener('input', (event) => {
    if (!event.target.closest('#quoteRows, #carrierGuide')) update();
  });
  update();
}
