import { loadDrugs, pillRange, showVolume } from './care-drugs.js?v=4cedd31459';
import { householdBackup } from './household-backup.js?v=0aa8fc8dae';
import { appendNames, providerLabel } from './us/workplace/providers.js?v=9ac71c2867';
import { directory, supplement, combinedTables, networkChoices, officeRows, localSummary } from './care-pool.js?v=423b6a55f5';
import { localComparison } from './care-comparison.js?v=d23ea7a0d8';
import { benefitKey, planShare } from './care-share.js?v=b58a8d1537';
import { priceTypes, selectRanges, unusualRate } from './care-groups.js?v=ea0366f311';
import { planPicker, matchingAreas } from './care-plans.js?v=000919659e';
import { careVocabulary } from './care-vocabulary.js?v=408b18d917';
import { priceView } from './care-map.js?v=09b7a05630';
import { catalog, county, households, label, ranges, unpack } from './care-rates.js?v=155d343d73';

const $ = id => document.getElementById(id);
const money = value => value.toLocaleString('en-US', {style:'currency', currency:'USD',
  minimumFractionDigits: value % 1 ? 2 : 0});
const normalize = s => s.toLowerCase().replace(/[^a-z0-9]/g, '');
function choice(parent, name, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = name;
  button.onclick = action;
  parent.append(button);
}

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

const quickNames = new Map([...$('popular').children].map(button => [button.value,button.textContent]));
const placeName = row => [row.city, row.state].filter(Boolean).join(', ');
const locationText = row => [placeName(row), row.postal].filter(Boolean).join(' ');
const networkName = row => /^[a-f0-9]{20}$/.test(row.network) ? '' : row.network === 'uhc' ? 'UnitedHealthcare' : row.network;
const office = (row, query) => row.payer ? providerLabel(row.name,query) : {title:row.name};
const rowKey = row => JSON.stringify([row.kind, row.code, row.name, locationText(row), row.network, row.price, row.detail]);

// Reserve a fixed position for each surviving price. A filter can remove
// examples and introduce new ones in the same update.
function quoteField(title, inspect) {
  const field = $('quotes');
  const cards = new Map();
  function add(row, slot, delay) {
    const node = document.createElement('button');
    node.type = 'button';
    node.append(element('b',money(row.price)), element('span',quickNames.get(row.code) || title(row.code).split(' · ')[0]),
      element('small',placeName(row)), element('em',office(row).title + ' · ' + row.code));
    node.title = title(row.code) + ' · ' + placeName(row);
    node.dataset.kind = row.kind;
    node.append(element('strong', priceTypes[row.kind]));
    node.setAttribute('aria-haspopup','dialog');
    const side = slot % 2 ? 'right' : 'left';
    node.classList.toggle('right', side === 'right');
    node.classList.toggle('last-line', slot >= 10);
    node.style.setProperty('--tilt', slot%2 ? '18deg' : '-18deg');
    node.style[side] = 'calc(1vw + ' + (slot*7 % 5) + ' * var(--offset))';
    node.style.top = (1.3 + Math.floor(slot/2) * 16 + slot%2 * 1.5) + '%';
    node.style.setProperty('--dx', slot%2 ? '30vw' : '-30vw');
    node.style.setProperty('--dy', (slot*41%80-40)+'vh');
    node.style.setProperty('--delay', slot*73%210+'ms');
    node.style.setProperty('--wait', delay + 'ms');
    const card = {node, slot, row};
    node.onclick = () => inspect(card.row);
    cards.set(rowKey(row), card);
    field.append(node);
  }

  function update(rows, limit) {
    const candidates = new Map();
    for (const row of rows) candidates.set(rowKey(row), row);
    const slots = new Set([0,1,6,7,10,11,4,5,8,9,2,3]);
    const animate = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    let exits = 0;
    for (const [key, card] of cards) {
      if (candidates.has(key)) {
        card.row = candidates.get(key);
        candidates.delete(key);
        slots.delete(card.slot);
        continue;
      }
      cards.delete(key);
      const {node} = card;
      if (!animate) {
        node.remove();
        continue;
      }
      exits++;
      node.inert = true;
      node.classList.add('out');
      node.onanimationend = () => node.remove();
      setTimeout(() => node.remove(), 900);
    }
    const pool = [...candidates.values()];
    const count = Math.min(pool.length, limit - cards.size);
    const free = slots.values();
    for (let i = 0; i < count; i++) {
      const start = Math.floor(i * pool.length / count);
      const end = Math.floor((i+1) * pool.length / count);
      const row = pool[start + Math.floor(Math.random() * (end-start))];
      add(row, free.next().value, exits ? 350 : 0);
    }
    field.inert = false;
  }

  // Published ranges for different scopes have independent provider samples.
  // Keep known matches in the explorable list without changing range statistics.
  function includeMatches(result) {
    if (!result.includes || result.rows.length >= result.count) return result.rows;
    const keys = new Set(result.rows.map(rowKey));
    const rows = result.rows.slice();
    for (const {row} of cards.values()) {
      if (rows.length >= result.count) break;
      if (row.kind === result.kind && row.county && result.includes(row) && !keys.has(rowKey(row)) &&
          row.price >= result.min && row.price <= result.max) rows.push(row);
    }
    return rows.sort((a,b) => a.price-b.price);
  }
  return {update, includeMatches};
}

// Move nearby quotes gently, keeping their click targets within reach.
function motion() {
  const field = $('quotes');
  const reduce = matchMedia('(prefers-reduced-motion: reduce), (max-width: 1099px)');
  let frame;
  function move(event) {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const buttons = [...field.querySelectorAll('button:not(.out)')];
      const boxes = buttons.map(button => button.getBoundingClientRect());
      buttons.forEach((button,i) => {
        const rect = boxes[i];
        const dx = event.clientX - rect.left - rect.width/2;
        const dy = event.clientY - rect.top - rect.height/2;
        const factor = event.type === 'pointerleave' || reduce.matches ? 0 :
          .17 * Math.max(0, 1 - Math.hypot(dx,dy)/240);
        button.style.translate = dx * factor + 'px ' + dy * factor + 'px';
      });
    });
  }
  $('care').addEventListener('pointermove', move);
  $('care').addEventListener('pointerleave', move);
}

function explore(vocab, select, areas, locate) {
  const title = code => vocab.info(code).title;
  const chart = $('plot'), scale = chart.querySelector('.scale');
  const filter = $('provider-filter'), order = $('order'), dialog = $('rate-detail');
  // Network status is a local scenario for this member and billing location.
  // Absence from a price file never establishes out-of-network status.
  let member, share, benefit;
  const warning = price => unusualRate(price,data,data.national);
  const outside = new Set();
  const place = row => JSON.stringify([row.state,row.name,row.city,row.network]);
  const outsidePlan = row => !row.schedule && outside.has(place(row));
  function quote(row) {
    if (!share || warning(row.price)) return null;
    if (outsidePlan(row)) return {owe:row.price, outside:true};
    if (row.kind === 'derived') return null;
    return share.estimate(row.code,row.price,benefit || (row.kind === 'facility' ? 'facility' : ''));
  }
  function priceLabel(row) {
    const result = quote(row);
    return money(row.price) + (result ? ' · You pay ' + money(result.owe) : '');
  }
  function memberDetail(row) {
    const box = $('member-quote');
    box.hidden = !share || !!warning(row.price);
    if (!share) return;
    const result = quote(row);
    $('member-amount').textContent = result ? 'You pay ≈ ' + money(result.owe) : 'Your share is unavailable';
    const change = $('change-benefit');
    change.hidden = $('benefit-field').hidden;
    change.onclick = () => {
      dialog.close();
      $('care-benefit').focus();
    };
    $('member-rule').textContent = !result ? (change.hidden ? 'Check your plan’s benefit for this billing unit.' :
      'Choose how your plan bills this service to estimate your share.') :
      result.limit ? result.service + ' · Saved visits have reached the plan limit.' :
      result.outside ? 'Full listed price for this out-of-network scenario. The provider may charge a different amount.' :
      result.excluded ? result.service + ' · Your plan lists this service as excluded.' :
      result.service + ' · Assumes in-network care. ' + money(result.deductible) + ' toward your deductible and ' +
        money(Math.max(0,result.owe-result.deductible)) + ' in other cost sharing.';
    const check = $('outside');
    check.parentElement.hidden = !!row.schedule;
    check.checked = outsidePlan(row);
    check.onchange = () => {
      if (check.checked) outside.add(place(row));
      else outside.delete(place(row));
      memberDetail(row);
      list();
      if (selected) mark(selected);
    };
  }
  let drugDetails;
  let data, fraction, low, high, target, selected, cursor, limit;
  const map = priceView(areas, money, row => {
    selected = row;
    limit = 5;
    if (row) setCursor(row);
    mark(row);
    list();
  }, mark, locate, title);
  const prompt = 'Pick a price to find similar rates.';
  function mark(row) {
    $('marker').hidden = !row;
    if (row) $('marker').style.left = fraction(row.price)*100+'%';
    $('hint').textContent = row ? [priceLabel(row),data.mixed && title(row.code),office(row,filter.value).title,placeName(row)].filter(Boolean).join(' · ') : prompt;
  }
  function showComparison(rows) {
    const box = $('local-comparison');
    const pair = localComparison(rows.filter(row=>!row.payer || !row.name.includes(";")));
    box.hidden = !pair;
    box.replaceChildren();
    if (!pair) return;
    const {low,high,count} = pair;
    const difference = Math.round((high.price-low.price)*100)/100;
    const network = networkName(low);
    const service = quickNames.get(low.code) || vocab.info(low.code).name;
    box.append(element('strong', service + ' · ' + money(difference) + ' apart'),
      element('p', [low.code, network || 'Same network', low.role, low.modifier,
        (high.price/low.price).toFixed(1) + '× the lower rate'].filter(Boolean).join(' · ')));
    for (const row of [low,high]) {
      const button = element('button','');
      button.type = 'button';
      button.append(element('span',[row.name,row.city].filter(Boolean).join(' · ')),element('b',money(row.price)));
      button.onclick = () => inspect(row);
      box.append(button);
    }
    box.append(element('small','Two examples near the 25th and 75th percentiles among ' + count +
      ' practices in this county. Rates are before insurance. Your share may differ.'));
  }
  function inspect(row) {
    const info = vocab.info(row.code);
    $('rate-service').textContent = priceTypes[row.kind] + ' · ' + info.title;
    $('rate-summary').textContent = info.summary;
    $('rate-unit').textContent = info.unit;
    $('rate-caution').textContent = info.caution || '';
    const sources = $('rate-references');
    sources.replaceChildren();
    for (const url of info.sources) {
      if (!/^https:\/\/www\.(cms|fda)\.gov\//.test(url)) continue;
      const link = element('a',url.includes('fda.gov') ? 'FDA treatment information' : 'CMS billing reference');
      link.href = url.endsWith('.zip') ? 'https://www.cms.gov/medicare/payment/part-b-drugs/asp-pricing-files' : url;
      if (url.endsWith('.zip')) link.textContent = 'CMS drug crosswalk · October 2026';
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      sources.append(link);
    }
    if (!sources.children.length) sources.textContent = info.category ? 'BenefitPredict service group' : 'BenefitPredict service guide';
    const provider = office(row,filter.value);
    $('rate-heading').textContent = provider.title;
    $('rate-location').textContent = locationText(row);
    $('rate-price').textContent = money(row.price);
    memberDetail(row);
    const origin = row.payer ? '' : 'Marketplace';
    $('rate-source').textContent = [origin, networkName(row), row.detail].filter(Boolean).join(' · ');
    const alert = warning(row.price);
    if (alert) $('rate-source').append(element('p',alert+'. Confirm the amount with the insurer before using it to estimate costs.'));
    appendNames($('rate-source'),provider);
    if (row.files) {
      const files = row.files.filter(([id]) => row.fileMask & (1n << BigInt(id-1)));
      const details = document.createElement('details');
      details.append(element('summary',files.length.toLocaleString('en-US')+
        (files.length===1 ? ' linked disclosure' : ' linked disclosures')));
      for (const [,file,,date,issuer] of files.slice(0,10))
        details.append(element('span',[issuer,date,file].filter(Boolean).join(' · ')));
      if (files.length>10) details.append(element('small','Showing the first 10 disclosures.'));
      $('rate-source').append(details);
    }
    const same = !data.mixed || !vocab.supports(row.code);
    $('compare-rate').textContent = same ? 'Compare similar prices' : 'Explore this procedure';
    $('compare-rate').onclick = () => {
      dialog.close();
      if (!same) {
        select(row.code);
        $('result').scrollIntoView({block:'start'});
        return;
      }
      focusRate(row);
      scale.focus({preventScroll:true});
      $('result').scrollIntoView({block:'start'});
    };
    dialog.showModal();
  }
  $('dismiss').onclick = () => dialog.close();
  dialog.onclick = e => {
    const r = dialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
  };

  function list(updateMap = false) {
    const q = normalize(filter.value);
    const filtered = data.rows.filter(row => !q ||
      normalize([row.name,placeName(row),row.network,row.postal,row.payer || "Marketplace",row.detail,vocab.info(row.code).terms].join(' ')).includes(q));
    // Collapse identical visible entries only in the list, never the distribution.
    if (updateMap) map.update(filtered);
    const unique = new Map(map.filter(filtered).map(row => [rowKey(row),row]));
    if (selected && unique.has(rowKey(selected))) unique.set(rowKey(selected),selected);
    const matches = [...unique.values()];
    if (order.value === 'high') matches.reverse();
    if (order.value === 'near') matches.sort((a,b) =>
      Number(b === selected) - Number(a === selected) ||
      Math.abs(a.price-target) - Math.abs(b.price-target));
    const providers = $('providers');
    providers.replaceChildren();
    if (!matches.length) providers.textContent = 'No matches. Try a different city or provider.';
    for (const row of matches.slice(0,limit)) {
      const button = document.createElement('button');
      const provider = office(row,filter.value);
      const label = element('span',provider.title);
      label.append(element('small',[data.mixed && title(row.code),locationText(row),priceTypes[row.kind],networkName(row),!row.payer && "Marketplace",row.detail].filter(Boolean).join(' · ')));
      const alert = warning(row.price);
      if (alert) label.append(element('small',alert));
      const amount = element('span','');
      amount.append(element('b',money(row.price)));
      const result = quote(row);
      if (result) {
        amount.className = 'with-share';
        amount.append(element('small','You pay ≈ ' + money(result.owe)));
        if (result.outside) label.append(element('small','Out of network · full price'));
        if (result.excluded) label.append(element('small','Excluded benefit · full price'));
      }
      button.append(label,amount);
      button.classList.toggle('picked',row === selected);
      button.setAttribute('aria-haspopup','dialog');
      button.onpointerenter = button.onfocus = () => { mark(row); map.hover(row); };
      button.onpointerleave = button.onblur = () => { mark(selected); map.hover(); };
      button.onclick = () => inspect(row);
      providers.append(button);
    }
    $('more-rates').hidden = matches.length <= limit;
  }
  filter.oninput = () => { limit = 5; selected = null; mark(null); list(true); };
  $('more-rates').onclick = () => {
    const first = limit;
    limit += 10;
    list();
    $('providers').children[first]?.focus({preventScroll:true});
  };
  function setCursor(row) {
    cursor = data.rows.indexOf(row);
    scale.setAttribute('aria-valuenow',cursor);
    scale.setAttribute('aria-valuetext',priceLabel(row) + ' · ' + office(row,filter.value).title);
  }
  function focusRate(row, sort = 'near') {
    selected = row;
    target = row.price;
    order.value = sort;
    order.options[2].textContent = 'Near ' + money(target);
    if (filter.value) {
      filter.value = '';
      map.update(data.rows);
    }
    map.unselect();
    limit = 5;
    setCursor(row);
    mark(row);
    list();
  }
  order.onchange = () => {
    selected = null;
    target = data.median;
    order.options[2].textContent = 'Closest to ' + $('middle').textContent.toLowerCase();
    limit = 5;
    setCursor(data.rows[Math.floor(data.rows.length/2)]);
    mark(null);
    list();
  };
  function nearest(value) {
    return data.rows.reduce((best,row) =>
      Math.abs(row.price-value) < Math.abs(best.price-value) ? row : best);
  }
  function atPointer(e) {
    const rect = scale.getBoundingClientRect();
    const ratio = (e.clientX-rect.left)/rect.width;
    return nearest(low * (high/low)**ratio);
  }
  scale.onpointermove = e => mark(atPointer(e));
  scale.onpointerleave = () => mark(selected);
  scale.onclick = e => focusRate(atPointer(e));
  scale.onkeydown = e => {
    const last = data.rows.length-1;
    const next = {Home:0, End:last, ArrowLeft:cursor-1, ArrowDown:cursor-1,
      ArrowRight:cursor+1, ArrowUp:cursor+1}[e.key];
    if (next === undefined) return;
    e.preventDefault();
    focusRate(data.rows[Math.max(0, Math.min(last,next))]);
  };
  chart.querySelectorAll('button').forEach((button,i) => {
    button.onclick = () => {
      if (drugDetails) {
        $('scope-note').textContent = drugDetails[i];
        return;
      }
      focusRate([data.rows[0], nearest(data.median), data.rows.at(-1)][i], ['low','near','high'][i]);
    };
  });
  const quotes = quoteField(title, inspect);
  motion();
  return {
    regions:regions => map.update([],regions),
    clear(area, region) {
      drugDetails = null;
      scale.inert = false;
      map.start(area, region);
      $('local-comparison').hidden = true;
      $('scope-note').textContent = '';
      $('benefit-field').hidden = true;
      $('share-note').hidden = true;
      $('share-note').textContent = '';
      $('member-quote').hidden = true;
      $('member-amount').textContent = $('member-rule').textContent = '';
      $('outside').onchange = null;
      $('network-help').hidden = true;
      chart.querySelectorAll('.share').forEach(node => node.remove());
      $('hint').hidden = true;
      $('options').hidden = true;
      if (dialog.open) dialog.close();
      $('quotes').inert = true;
    },
    empty:() => quotes.update([], 0),
    pills(prescription) {
      const range = pillRange(prescription);
      const {min, max, rows, quantity} = range;
      const summary = rows.length === 1 ? 'One strength priced. All three amounts are the same.' :
        'Range across ' + rows.length + ' strengths. The estimate uses the median unit cost.';
      drugDetails = ['Min · ' + rows[0].name, summary, 'Max · ' + rows.at(-1).name];
      $('caption').textContent = prescription.product[0] + ' · ' + quantity + ' · Before insurance';
      $('middle').textContent = 'Estimate';
      $('scope-note').textContent = summary;
      $('marker').hidden = true;
      // The distribution shows strengths, so the provider slider does not apply.
      scale.inert = true;
      plot(range, price => min === max ? 0.5 : (price - min) / (max - min));
    },
    show(result, base, local, code, regions, depth, requested, selectedPlan, override) {
      const mixed = !code;
      benefit = mixed ? '' : override || (result.kind === 'facility' ? 'facility' : benefitKey(code));
      if (member !== requested) outside.clear();
      member = requested;
      share = selectedPlan && requested.terms ? planShare(selectedPlan, requested.terms) : null;
      data = {...result, rows:quotes.includeMatches(result), mixed};
      $('provider-label').textContent = data.rows.some(row => row.schedule) ? 'Published prices' :
        data.count > data.rows.length ? 'Billing examples' : 'Provider prices';
      $('middle').textContent = mixed || requested.id ? 'Median' : 'Estimate';
      $('scope-note').textContent = mixed ? 'Across procedures, drugs and billing units. Choose a service for a cost estimate.' : '';
      low = Math.min(data.min, base?.min ?? data.min, local.min);
      high = Math.max(data.max, base?.max ?? data.max, local.max);
      fraction = value => high === low ? .5 : Math.max(0,Math.min(1,Math.log(value/low)/Math.log(high/low)));
      scale.setAttribute('aria-valuemin',0);
      scale.setAttribute('aria-valuemax',data.rows.length-1);
      plot(data,fraction);
      if (share) {
        const note = $('share-note');
        note.hidden = false;
        $('network-help').hidden = !data.rows.some(row => !row.schedule);
        if (!mixed && data.kind !== 'derived' && share.options.length) {
          $('benefit-field').hidden = false;
          const select = $('care-benefit');
          select.replaceChildren(new Option('Choose benefit…',''),
            ...share.options.map(([key,label]) => new Option(label,key)));
          select.value = share.options.some(([key]) => key === benefit) ? benefit : '';
        }
        const median = !mixed && data.kind !== 'derived' && share.estimate(code,data.median,benefit);
        if (median) {
          const rates = [data.min,data.median,data.max];
          chart.querySelectorAll('button').forEach((button,i) => {
            if (warning(rates[i])) return;
            const estimate = share.estimate(code,rates[i],benefit);
            const line = element('span','You pay ≈ ' + money(estimate.owe));
            line.className = 'share';
            button.append(line);
          });
          const paid = median.paid ?? share.paid;
          const progress = (paid || median.met || share.family) ? money(paid) + ' paid · ' + money(median.met ?? share.met) + ' deductible met' :
            'Assumes $0 spent this year';
          note.textContent = median.limit ? median.service + ' · Visit limit reached. Full price shown.' :
            median.excluded ? median.service + ' · Plan excludes this benefit. Full price shown.' :
            median.service + ' · In-network estimate · ' + progress +
              (share.family ? ' · Includes family balances.' : '.');
        } else {
          note.textContent = mixed ? 'Choose one service to estimate your share with this plan.' :
            data.kind !== 'derived' && share.options.length ? 'Choose how your plan bills this service to estimate your share.' :
            'No share estimate is available for these prices.';
        }
      }
      if (!mixed && requested.area) showComparison(result.rows);
      $('options').hidden = false;
      filter.value = '';
      $('hint').hidden = false;
      map.update(data.rows,regions,data.count > data.rows.length);
      order.value = 'low';
      order.onchange();
      $('quotes').setAttribute('aria-label',mixed ? 'Sample prices for different procedures' : 'Matching provider prices');
      quotes.update(data.rows, 12 - depth * 2);
    },
  };
}

function plot(data, fraction) {
  const {min, median, max} = data;
  const chart = $('plot');
  chart.hidden = false;
  chart.style.visibility = '';
  chart.querySelectorAll('b').forEach((node,i) => node.textContent = money([min,median,max][i]));
  for (const [key,val] of Object.entries({min,median,max})) chart.style.setProperty('--'+key, fraction(val)*100+'%');
  const bins = Array(80).fill(0);
  if (data.bins) {
    for (const [bucket,n] of Object.entries(data.bins))
      bins[Math.round(fraction(10**((+bucket+.5)/8)/100)*79)] += n;
  } else {
    for (const row of data.rows) bins[Math.round(fraction(row.price)*79)]++;
  }
  const peak = Math.max(...bins);
  $('distribution').replaceChildren(...bins.map(n => {
    const bar = document.createElement('i');
    bar.style.height = Math.sqrt(n/peak)*100+'%';
    return bar;
  }));
}

export async function start({loadAreas, customized}) {
  const input = $('procedure'), plan = $('plan'), person = $('person');
  // Load independently so an unavailable pharmacy catalog cannot block care search.
  const drugCatalog = loadDrugs().catch(() => null);
  const [index, areas, labels, pool] = await Promise.all([
    catalog(), loadAreas().catch(() => []), ranges('LABELS').catch(() => null), directory().catch(() => null),
  ]);
  if (!areas.length) {
    $('where').textContent = 'Locations unavailable';
    $('where').disabled = true;
  }
  const historical = new Set(Array.from(document.querySelectorAll('#markets [data-historical-prices]'),
    row => row.dataset.code));
  const coverage = $('coverage-scope'), networks = $('network-scope');
  const codes = new Set(Object.keys(labels?.codes || index.codes));
  const merged = labels && {...labels, codes:{...labels.codes}};
  if (merged && pool) for (const code of pool.codes) merged.codes[code] ??= -1;
  const vocab = careVocabulary(index.codes,merged);
  networkChoices(pool,'',null,'');
  coverage.onchange = () => {
    networks.value = '';
    resetPlan();
  };
  networks.onchange = resetPlan;
  function resetPlan() {
    const {area, state, zip} = profile || custom;
    useCustom({area,state,zip},market);
  }
  const title = code => vocab.info(code).title;
  let code = '', profiles, profile, area, market, revision = 0;
  const view = explore(vocab,select,areas,query => {
    useCustom(query);
    // Keep the map under the pointer between clicks, even when the chart is above the viewport.
    if (query.area && $('result').getBoundingClientRect().top < 0)
      document.querySelector('.refine').scrollIntoView({block:'start'});
  });
  let custom = {}, care, item, override;
  let searchDrugs;
  drugCatalog.then(search => {
    searchDrugs = search;
    if (!$('matches').hidden && document.activeElement === input) suggest();
  });
  $('care-benefit').onchange = () => {
    override = $('care-benefit').value;
    item = null;
    update();
  };
  function showVisit(selected) {
    const result = planShare(selected,profile.terms).visit(item,care.facility);
    const panel = $('plan-visit');
    panel.hidden = false;
    panel.replaceChildren(element('strong',item.name + ' · Plan calculator'));
    if (!result) {
      panel.append(element('p','No estimate is available for this service.'));
      return;
    }
    panel.append(element('p','Estimated price ' + money(result.allowed) + ' per ' + (item.per || 'service')),
      element('b','You pay ≈ ' + money(result.owe)));
    const notes = ['Typical in-network estimate', money(result.deductible) + ' toward your deductible'];
    if (result.claims.length > 1) notes.push(result.claims.length + ' billing components');
    if (result.claims.some(c => c.why === 'visitLimit')) notes.push('Visit limit reached');
    if (result.found?.out) notes.push('Outside the plan’s drug list');
    if (result.found?.tier) notes.push('Drug tier ' + result.found.tier);
    if (result.found?.pa) notes.push('Prior approval required');
    if (result.found?.st) notes.push('Step therapy');
    if (result.found?.ql) notes.push('Quantity limit');
    if (result.found && result.found.tier == null && !result.found.out) notes.push('Confirm drug coverage and tier');
    panel.append(element('p',notes.join(' · ')));
    if (item.note) panel.append(element('p',item.note));
  }
  const kind = $('price-type');
  for (const [value,label] of Object.entries(priceTypes)) kind.add(new Option(label,value));
  kind.onchange = update;
  function close() {
    $('matches').hidden = $('locations').hidden = true;
    $('where').setAttribute('aria-expanded', 'false');
  }
  function empty(message) {
    view.empty();
    $('plot').hidden = true;
    $('sample').textContent = message;
    if (area) {
      $('county-link').href = './' + area[0] + '/';
      $('county-link').hidden = false;
    }
  }
  function unavailable(message) {
    empty(message);
    choice($('sample'),'Retry',() => {
      if (area) market = county(area,(profile || custom).zip);
      update();
    });
  }
  const clearFilters = $('clear-filters');
  clearFilters.onclick = () => {
    coverage.value = networks.value = kind.value = '';
    useCustom({});
    coverage.focus({preventScroll:true});
  };
  const clears = [];
  function addClear(field, label, active = () => field.value, reset = () => {
    field.value = '';
    field.dispatchEvent(new Event('change'));
  }) {
    const group = document.createElement('span');
    group.className = 'filter-field';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'clear-filter';
    button.textContent = '×';
    button.title = 'Clear ' + label;
    button.setAttribute('aria-label', button.title);
    button.onclick = () => {
      reset();
      field.focus({preventScroll:true});
    };
    field.before(group);
    group.append(field, button);
    clears.push(() => { button.hidden = !active(); });
  }
  addClear(person, 'household selection');
  addClear(coverage, 'coverage');
  addClear(networks, 'network');
  addClear(kind, 'price type');
  addClear($('map-state'), 'state');
  addClear($('map-county'), 'county');
  addClear($('where'), 'ZIP', () => (profile || custom).zip, () => useCustom({}));
  addClear(plan, 'plan', () => (profile || custom).id || (profile || custom).unavailable, resetPlan);

  async function update() {
    const current = ++revision;
    const filter = kind.value;
    const service = code ? title(code) : item?.name || 'All services';
    $('plan-visit').hidden = true;
    $('plan-visit').replaceChildren();
    $('care').classList.toggle('visit-only', Boolean(item && !code));
    const missing = 'No matching prices. Try another price type, service, location or plan.';
    delete $('care').dataset.kind;
    const requested = profile || custom;
    const network = networks.value;
    const marketKey = network.startsWith('market:') && network.slice(7);
    const source = requested.id || marketKey ? 'market' : network ? 'work' : coverage.value;
    plan.hidden = source==='work';
    const region = requested.state;
    const state = area ? area[0].slice(0,2).toUpperCase() : region;
    const yearNote = requested.year === 2026 && requested.id ? 'Historical 2026 plan' :
      source==='market' && historical.has(state) ? 'Historical prices only · No local prices linked to 2027 plans in ' + state : '';
    let selected;
    const usingHousehold = Boolean(profile?.terms);
    $('compare-household').hidden = usingHousehold;
    $('household-link').hidden = !usingHousehold;
    if (usingHousehold) $('household-link').href = './' + area[0] + '/';
    const depth = Number(!!code) + (area ? 2 : region ? 1 : 0) + Number(!!requested.id);
    view.clear(area, region);
    for (const sync of clears) sync();
    clearFilters.hidden = document.querySelectorAll('.refine .clear-filter:not([hidden])').length < 2;
    $('county-link').hidden = true;
    $('caption').textContent = service + ' · ' + (priceTypes[filter] || 'Automatic price type');
    $('context').textContent = yearNote;
    $('sample').textContent = 'Checking prices…';
    $('plot').style.visibility = 'hidden';
    if (item?.prescription) {
      $('caption').textContent = $('context').textContent = '';
      const {product, date} = item.prescription;
      if (['tablet','capsule'].includes(product[2])) {
        empty('No negotiated pharmacy rates available for this fill. Estimate from the national CMS pharmacy cost survey (' + date + ') plus an assumed $10 fee.');
        view.pills(item.prescription);
      } else {
        empty('No negotiated pharmacy rates available for this fill. This estimate excludes plan benefits and local discounts.');
        showVolume($('plan-visit'), item.prescription);
      }
      const book = await market?.catch(() => null);
      if (revision === current) networkChoices(pool,coverage.value,book,network,state,area?.[3]);
      return;
    }
    try {
      if (!pool && source==='work') return empty('Workplace prices unavailable. Reload to retry.');
      const readMarket = source!=='work' && (!code || codes.has(code) || !labels);
      const readWork = source!=='market' && pool && (!code || pool.codes.includes(code));
      const [marketTables, workTables, book] = await Promise.all([
        readMarket && !(item && !code) ? ranges(code || 'all').catch(() => null) : {},
        readWork && (!network || code) ? supplement('rates/'+(code || 'all')).catch(error => {
          if (!network) throw error;
          return {};
        }) : {},
        source==='work' ? (coverage.value ? null : market?.catch(() => null)) : market,
      ]);
      if (revision !== current) return;
      networkChoices(pool,coverage.value,book,network,state,area?.[3]);
      if (requested.workplace && !network)
        return empty('Saved network unavailable. Choose another network or coverage filter.');
      if (network && !marketKey && (!state || !code))
        return empty((state ? 'Choose a service' : code ? 'Choose a state' : 'Choose a state and service') +
          ' to see prices for ' + networks.title + '.');
      const tables = marketTables && combinedTables(marketTables,workTables,source);
      const regions = tables && selectRanges(tables,filter);
      if (revision !== current) return;
      if (!regions && !area) return unavailable('Price ranges unavailable. Choose a county for local prices or try again.');
      const matchesCode = row => (!code || row.code === code) &&
        (source==='work' ? !!row.payer : source==='market' ? !row.payer : true);
      let base = unpack(regions?.US, matchesCode);
      let local = base, data = base;
      let scope = area ? label(area) : 'United States';
      if (region && !network) {
        scope = $('map-state').selectedOptions[0].text;
        data = local = unpack(regions[region], row => row.state === region && matchesCode(row));
        if (!data) {
          view.regions(regions);
          return empty(missing);
        }
      }
      if (network && !marketKey) {
        const offices = await officeRows(pool,state,area?.[3],code,network,filter);
        if (revision !== current) return;
        base = local = data = localSummary(null,offices,filter);
        scope = (area ? label(area) : state) + ' · ' + networks.title;
      } else if (area) {
        selected = book?.plans.find(p => p.id === requested.id && p.year === requested.year);
        if (selected) {
          plan.textContent = (selected.issuer || 'Change plan') + ' ▾';
          plan.title = [selected.year,selected.issuer,selected.name,selected.id].join(' · ');
          plan.setAttribute('aria-label','Change plan · ' + plan.title);
          if (!profile) $('context').textContent = plan.title;
        }
        if (profile) $('context').textContent = selected ?
          (profile.shortlist ? 'Using comparison · ' : 'Using saved plan · ') + selected.issuer + ' ' + selected.name + ' (' + selected.year + ')' :
          'Using saved household location · ' + label(area);
        if (yearNote && (selected || profile)) $('context').textContent += ' · ' + yearNote;
        if (requested.unavailable || (requested.id && !selected))
          return empty('Saved plan unavailable here. Choose a custom search to explore other plans.');
        if (item && selected && profile?.terms) {
          showVisit(selected);
          if (!code) {
            view.empty();
            $('plot').hidden = true;
            $('caption').textContent = '';
            $('sample').textContent = 'Plan estimate only · ' + label(area);
            return;
          }
        }
        const networkPlan = marketKey && book?.plans.find(p => p.rateNetwork===marketKey);
        if (marketKey && !networkPlan) return empty(missing);
        if (networkPlan) scope += ' · ' + networks.title;
        if (!code && !selected && !networkPlan && source!=='market') {
          const [countyData,additional] = await Promise.all([
            readMarket ? ranges(area[3]+'/all') : {},
            readWork && pool.counties.includes(area[3]) ? supplement('county/'+area[3]) : {}
          ]);
          if (revision !== current) return;
          const sets = Object.fromEntries(Object.entries(countyData.all || {}).map(([k,v]) => [k,{local:v}]));
          const table = combinedTables(sets,additional,source);
          data = local = unpack(selectRanges(table,filter).local,row => row.county===area[3] && matchesCode(row));
        } else {
          const [read, offices] = await Promise.all([
            readMarket ? book.read(code,filter) : () => null,
            readWork ? officeRows(pool,state,area[3],code,'',filter) : []
          ]);
          if (revision !== current) return;
          if (selected?.evidence && selected.evidence !== 'exact')
            $('context').textContent += ' · Inferred match (' + selected.evidence + ')';
          local = read();
          if (networkPlan) data = local = read(networkPlan);
          else if (selected) data = read(selected);
          else data = local = readWork ? localSummary(local,offices,filter) : local;
        }
      }
      if (!data) {
        if (!area && regions && !network) view.regions(regions);
        return empty(missing);
      }
      // A local fallback can differ from the national default. Keep the
      // chart's reference scale and the displayed prices on the same basis.
      if (base?.kind !== data.kind) base = unpack(tables?.[data.kind]?.US);
      if (local?.kind !== data.kind) local = data;
      $('caption').textContent = service + ' · ' + priceTypes[data.kind];
      $('care').dataset.kind = data.kind;
      const nationwide = tables?.[data.kind]?.US;
      if (code && nationwide)
        data.national = {kind:data.kind,count:nationwide.count,median:nationwide.mid/100};
      view.show(data, base, local, code, regions, depth, requested, selected, override);
      if (code) {
        const info = vocab.info(code);
        $('scope-note').textContent = [info.unit && 'Billing unit · ' + info.unit, info.summary].filter(Boolean).join(' — ');
      }
      const guidance = {
        daily:'Daily charge. The total depends on the number of days billed.',
        fee:'Published fee schedule. A provider’s negotiated rate may differ.',
        facility:'Negotiated facility charge only. Clinicians may bill separately.',
        derived:'Calculated estimates from reporting data. Actual rates may differ.',
      };
      if (data.rows.some(row => row.schedule || row.payer))
        $('scope-note').textContent += ' Network prices don’t confirm service availability at a particular office.';
      if (code && [data.min,data.max].some(price=>unusualRate(price,data,data.national)))
        $('scope-note').textContent += ' This range includes unusual reported amounts. Confirm flagged prices with the insurer.';
      if (guidance[data.kind]) $('scope-note').textContent = [guidance[data.kind], $('scope-note').textContent].filter(Boolean).join(' ');
      const unit = data.kind === 'derived' ? 'estimate' : 'rate';
      $('sample').textContent = data.count.toLocaleString('en-US') + ' ' + unit +
        (data.count === 1 ? '' : 's') + ' · ' + scope +
        (!pool && !source ? ' · Marketplace only (workplace prices unavailable)' : '') +
        (profile?.terms ? ' · Published prices' :
          requested.id ? ' · Plan prices before deductibles, copays or coinsurance' : ' · Before insurance');
    } catch {
      if (revision !== current) return;
      unavailable('Prices could not load.');
    }
  }
  function select(next, service = null) {
    close();
    item = service;
    override = item?.benefit;
    code = next;
    input.value = item?.name || (code ? quickNames.get(code) || title(code).split(' · ')[0] : '');
    if ($('matches').contains(document.activeElement)) input.focus({preventScroll:true});
    for (const b of $('popular').children) b.setAttribute('aria-pressed', !item && b.value === code);
    update();
  }
  function suggest() {
    close();
    if (!normalize(input.value)) return;
    const box = $('matches');
    box.replaceChildren();
    const entries = vocab.search(input.value);
    const services = care?.search(input.value).slice(0,5) || [];
    const drugs = searchDrugs?.(input.value.replace(/ · All strengths$/, '')) || [];
    const addCode = entry => choice(box, entry.providerDrug ?
      [entry.title,entry.unit,'Provider rates'].filter(Boolean).join(' · ') : entry.title, () => select(entry.code));
    // Provider-billed products open the normal chart and provider list.
    // Keep retail forms separate, even when the ingredient name matches.
    const query = normalize(input.value);
    if (entries.length && normalize(entries[0].code) === query) addCode(entries.shift());
    else if (entries[0]?.providerDrug && normalize(entries[0].name).startsWith(query)) {
      while (entries[0]?.providerDrug && normalize(entries[0].name).startsWith(query)) addCode(entries.shift());
    } else if (entries.length && ![...services,...drugs].some(s => normalize(s.name).startsWith(query))) {
      addCode(entries.shift());
    }
    for (const service of services) {
      const single = service.codes?.length === 1 ? service.codes[0] : '';
      choice(box, service.name + ' · Plan estimate', () => select(vocab.supports(single) ? single : '',service));
    }
    for (const drug of drugs) choice(box, drug.name + ' · Pharmacy estimate', () => select('',drug));
    entries.forEach(addCode);
    if (!box.children.length) box.textContent = searchDrugs === undefined ? 'Checking drug prices…' :
      searchDrugs === null ? 'No care match. Drug prices unavailable. Reload to retry.' :
      'No match. Try a drug name, billing code or one of the examples.';
    box.hidden = false;
  }
  $('clear-procedure').onclick = () => {
    select('');
    input.focus({preventScroll:true});
  };
  input.oninput = () => {
    if (!input.value && (code || item)) select('');
    else suggest();
  };
  input.onclick = () => { input.select(); suggest(); };
  input.onkeydown = e => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      suggest();
      $('matches').querySelector('button')?.focus();
    }
  };
  $('lookup').onsubmit = async e => {
    e.preventDefault();
    if (searchDrugs === undefined && /[a-z]{3}/i.test(input.value) && !$('matches').querySelector('button')) {
      const query = input.value;
      await drugCatalog;
      if (input.value !== query || $('matches').hidden) return;
    }
    suggest();
    if (normalize(input.value)) $('matches').querySelector('button')?.click();
    else select('');
  };
  for (const b of $('popular').children) b.onclick = () => select(b.value);
  function locate(existing) {
    close();
    const query = profile || custom;
    if (item && !item.prescription) {
      item = null;
      input.value = code ? title(code).split(' · ')[0] : '';
      for (const b of $('popular').children) b.setAttribute('aria-pressed',b.value === code);
    }
    care = override = null;
    if (query.workplace) {
      const {payer,name} = query.workplace;
      const network = pool?.networks[payer]?.indexOf?.(name);
      coverage.value = 'work';
      networks.value = network>=0 ? payer+':'+network : '';
    } else if (query.id || query.unavailable) {
      coverage.value = 'market';
      networks.value = '';
    } else if (networks.value.startsWith('market:') && area !== query.area) networks.value = '';
    area = query.area;
    const setup = $('local-setup');
    setup.hidden = !area && !query.state;
    if (!setup.hidden) {
      const path = area ? area[0] : query.state.toLowerCase();
      setup.href = './' + path + '/';
      setup.textContent = 'Compare plans in ' + (area ? label(area) : query.state) + ' →';
    }
    $('where').textContent = query.zip || (area || query.state ? 'ZIP' : 'ZIP or county');
    $('where').setAttribute('aria-label', query.zip ? 'Change ZIP ' + query.zip : 'Search ZIP or county');
    plan.textContent = query.id || query.unavailable ? 'Change plan ▾' : '＋ Add plan';
    plan.removeAttribute('title');
    plan.removeAttribute('aria-label');
    market = existing || (area && county(area,query.zip));
    // A workplace-only search remains usable if the local plan book is offline.
    if (market) market.catch(() => {});
    if (profile?.terms && area?.[0].startsWith('wa/')) {
      market.then(book => book.care()).then(catalog => {
        if (profile !== query) return;
        care = catalog;
        if (!$('matches').hidden && document.activeElement === input) suggest();
      }).catch(() => {});
    }
    update();
  }
  function useCustom(query, existing) {
    profile = null;
    person.value = '';
    custom = query;
    locate(existing);
  }
  function locations() {
    const list = $('counties');
    list.replaceChildren();
    const q = $('area').value.trim();
    choice(list, 'All locations', () => useCustom({}));
    if (!q) return;
    const numeric = /^\d/.test(q);
    const found = matchingAreas(areas,q).slice(0,10);
    for (const a of found) choice(list,label(a),() => useCustom({area:a,zip:numeric?q:undefined}));
    if (!found.length) list.append('Enter a five-digit ZIP or county name.');
  }
  $('where').onclick = () => {
    const open = $('locations').hidden;
    close();
    if (!open) return;
    $('locations').hidden = false;
    $('where').setAttribute('aria-expanded','true');
    $('area').value = '';
    locations();
    $('area').focus();
  };
  $('area').oninput = locations;
  $('area').onkeydown = e => {
    if (e.key === 'Enter' && $('counties').children.length === 2) $('counties').lastElementChild.click();
  };
  const openPlans = planPicker(areas,(area,zip) => county(area,zip),useCustom);
  plan.onclick = () => {
    close();
    openPlans({...(profile || custom), market, code, kind:kind.value, service:(code ? title(code) : 'All services') + ' · ' + kind.selectedOptions[0].text});
  };
  person.onchange = () => {
    profile = profiles[person.value];
    coverage.value = networks.value = '';
    locate();
  };
  const menu = $('household-menu');
  const backups = householdBackup(areas, restore);
  function editMember(event, member) {
    if (!member.update(false)) {
      event.preventDefault();
      restore();
    }
  }
  $('household-link').onclick = event => editMember(event, profile);
  function householdMenu() {
    const members = profiles.filter(p => !p.shortlist);
    menu.hidden = !members.length;
    backups(members);
    const counties = [...new Set(members.map(member => member.area))];
    $('phone-setup').replaceChildren(...counties.map(area => {
      const action = area[0].startsWith('wa/') ? 'Get on your phone' : 'Transfer or install app';
      const link = element('a', counties.length === 1 ? action : action + ' · ' + label(area));
      link.href = './' + area[0] + '/#phone-setup';
      return link;
    }));
    $('setup-link').hidden = !!members.length;
    const list = $('household-members');
    list.replaceChildren();
    for (const member of members) {
      const row = element('div');
      const edit = element('a', member.name);
      edit.href = './' + member.area[0] + '/';
      edit.onclick = event => editMember(event, member);
      const remove = element('button','×');
      remove.type = 'button';
      remove.setAttribute('aria-label','Remove ' + member.name);
      remove.onclick = () => {
        const warning = member.last ? 'This is the last member. This will delete this county’s saved household and plan from this browser.' :
          'This will delete their saved details and spending progress from this browser.';
        if (!confirm('Remove ' + member.name + '?\n\n' + warning + ' Other counties will stay unchanged.')) return;
        if (member.update(true)) window.dispatchEvent(new Event('household-change'));
        restore();
        if (menu.hidden) {
          menu.open = false;
          $('setup-link').focus();
        } else menu.querySelector('summary').focus();
      };
      row.append(edit, remove);
      list.append(row);
    }
  }
  document.addEventListener('click', event => {
    if (!event.composedPath().includes(menu) || event.target.closest('a')) menu.open = false;
  });
  menu.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  });
  function restore() {
    profiles = households(areas,customized);
    householdMenu();
    person.hidden = !profiles.length;
    person.replaceChildren(new Option('Custom search',''), ...profiles.map((p,i) => new Option(p.name,i)));
    const first = profiles.findIndex(p => !p.shortlist);
    person.value = first < 0 ? '' : String(first);
    profile = profiles[first];
    locate();
  }
  document.addEventListener('click', e => { if (!e.target.closest('#lookup,.place')) close(); });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (!$('locations').hidden) $('where').focus();
    if (!$('matches').hidden) input.focus();
    close();
  });
  window.addEventListener('storage', e => {
    if (!e.key || e.key.startsWith('benefitpredict.')) restore();
  });
  window.addEventListener('pageshow', e => { if (e.persisted) restore(); });
  for (const b of $('popular').children) b.setAttribute('aria-pressed', !item && b.value === code);
  restore();
  if (input.value && document.activeElement === input) suggest();
  if (!location.hash && document.activeElement === document.body) {
    input.focus({preventScroll:true});
  }
}
