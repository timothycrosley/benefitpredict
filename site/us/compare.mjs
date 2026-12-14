import tierDocuments from './rx/tiers.mjs';

// These markets retain a separate historical catalog.
export const hasSupplement = (code) =>
  ['OR', 'CA', 'CO', 'GA', 'RI', 'NJ', 'NV', 'PA', 'VT', 'NY', 'ID', 'DC', 'MD'].includes(code);

export const hasReferencePrices = (code) =>
  ['CO', 'CT', 'DC', 'IL', 'KY', 'MA', 'ME', 'MN', 'NM', 'NY', 'OR', 'VA'].includes(code);

// Premium amounts are cents. Benefit amounts and care examples are dollars.
export function premiumFor(band, ages, tier = 0) {
  if (!band) return null;
  if (band.length === 8) return band[tier] ?? null;
  if (band.length === 1) return ages.length === 1 ? band[0] : null;
  if (band.length === 47) return ages.length === 1 ? (band[Math.min(64, ages[0]) - 18] ?? null) : null;
  const rated = [...ages].sort((a, b) => b - a);
  let children = 0;
  return rated.reduce((sum, age) => {
    if (age < 21 && ++children > 3) return sum;
    const rate = band[Math.min(64, Math.max(14, age)) - 14];
    return sum == null || rate == null ? null : sum + rate;
  }, 0);
}

export function price(plan, area, age, scenario, tier = 0) {
  const premium = premiumFor(plan.rates[area], Array.isArray(age) ? age : [age], tier);
  const care = scenario === -1 ? 0 : plan.examples[scenario];
  const total = premium == null || care == null ? null : premium * 12 + care * 100;
  const max = plan.max.includes(null) ? null : plan.max.reduce((a, b) => a + b, 0);
  return { plan, premium, care, total, ded: plan.ded[0], max };
}

export function localPlans(plans, area, zip, age, scenario, tier = 0) {
  const code = typeof area === 'string' ? area : (area[zip] ?? area[zip.slice(0, 3)]);
  if (!code || (zip && !/^\d{5}$/.test(zip))) return [];
  return plans.filter((p) => !p.zips || p.zips.includes(zip)).map((p) => price(p, code, age, scenario, tier));
}

export function sortBy(key) {
  return (a, b) =>
    (a[key] ?? Infinity) - (b[key] ?? Infinity) ||
    (a.premium ?? Infinity) - (b.premium ?? Infinity) ||
    a.plan.id.localeCompare(b.plan.id);
}

export function povertyGuideline(state, size) {
  const [base, extra] = state === 'AK' ? [19950, 7100] : state === 'HI' ? [18360, 6530] : [15960, 5680];
  return base + (size - 1) * extra;
}

export function federal2027(rows, state, size, income, ages = []) {
  // Use all local Silver plans before applying any display filters.
  const silver = rows
    .filter((row) => row.plan.metal === 'Silver' && row.premium != null)
    .map((row) => Math.round(row.premium * row.plan.ehb))
    .sort((a, b) => a - b);
  if (silver.length < 2) return null;
  return benchmarkSavings2027(silver[1], state, size, income, ages);
}

export function benchmarkSavings2027(benchmark, state, size, income, ages = []) {
  const percent = (income * 100) / povertyGuideline(state, size);
  if (percent < 100 || (percent > 400 && state !== 'RI')) return null;
  const brackets = [
    [0, 133, 2.15, 2.15],
    [133, 150, 3.23, 4.3],
    [150, 200, 4.3, 6.78],
    [200, 250, 6.78, 8.66],
    [250, 300, 8.66, 10.22],
    [300, 401, 10.22, 10.22],
  ];
  // HealthSource RI 2027 RIMAP parameters, page 3. Above 400% FPL,
  // income must be the only reason federal credits are unavailable.
  if (percent > 400) {
    const stateCredit = Math.max(0, Math.round(benchmark - (income * 18) / 12));
    return { credit: 0, variant: null, percent, stateCredit };
  }
  const [lo, hi, start, end] = brackets.find(([, top]) => percent < top);
  const contribution = (income * (start + ((percent - lo) / (hi - lo)) * (end - start))) / 12;
  const credit = Math.max(0, Math.round(benchmark - contribution));
  const variant = percent <= 150 ? '06' : percent <= 200 ? '05' : percent <= 250 ? '04' : null;
  if (state === 'MD') {
    // MHBE 2027 final subsidy parameters, pp. 21 and 25. Interpolate
    // between published benchmark contributions (percentage points).
    const bands = [
      [100, 150, 0, 0],
      [150, 200, 0, 2],
      [200, 250, 2, 6.33],
      [250, 300, 6.33, 8.11],
      [300, 400, 8.11, 9.36],
    ];
    const [lower, upper, min, max] = bands.find(([, top]) => percent <= top);
    const share = min + ((max - min) * (percent - lower)) / (upper - lower);
    const young =
      size === 1 && ages.length === 1 && ages[0] >= 18 && ages[0] < 38
        ? Math.min(2.5, (38 - ages[0]) * 0.5)
        : 0;
    const stateCredit = Math.max(
      0,
      Math.round(benchmark - (income * Math.max(0, share - young)) / 12) - credit,
    );
    return { credit, variant, percent, stateCredit };
  }
  if (state === 'VT') {
    // Vermont Health Connect's 2027 applicable percentages. Only the
    // published Silver 87 and 94 charts are applied to the standard rates.
    return {
      credit,
      percent,
      variant: percent <= 200 ? variant : null,
      stateCredit: percent <= 300 ? Math.round((income * 1.5) / 12) : 0,
    };
  }
  if (state === 'RI' && percent < 200) {
    const share = (Math.max(0, percent - 150) * 2) / 50;
    const stateCredit = Math.max(0, Math.round(benchmark - (income * share) / 12) - credit);
    return { credit, variant, percent, stateCredit };
  }
  if (state === 'CA' && percent <= 200) {
    const share = percent <= 150 ? 0 : 2.8 + ((percent - 150) * (5.28 - 2.8)) / 50;
    const stateCredit = Math.max(0, Math.round(benchmark - (income * share) / 12) - credit);
    return { credit, variant, percent, stateCredit };
  }
  return { credit, variant, percent };
}

export function applySavings(row, aid, scenario) {
  const base = row.plan;
  const change = base.variants?.[aid.variant];
  const plan =
    base.unverifiedCSR && aid.variant
      ? {
          ...base,
          missingReduction: true,
          examples: [null, null, null],
          hsa: false,
          benefits: {},
          limits: {},
          family: null,
          ded: [null],
          max: [null],
        }
      : change
        ? {
            ...base,
            ...change,
            suffix: aid.variant,
            links: {
              ...base.links,
              [base.links?.['UPMC plan guide']
                ? 'UPMC plan guide'
                : base.links?.['Highmark plan guide']
                  ? 'Highmark plan guide'
                  : base.design
                    ? 'Standard benefits'
                    : 'Summary of benefits']: change.summary,
              ...(change.payment ? { 'Member payment summary': change.payment } : {}),
              ...(change.sbc ? { 'Summary of benefits': change.sbc } : {}),
            },
          }
        : base;
  const care = scenario === -1 ? 0 : plan.examples[scenario];
  const discount =
    row.premium == null || plan.metal === 'Catastrophic' || (!aid.credit && !aid.stateCredit)
      ? 0
      : Math.min(aid.credit + (aid.stateCredit || 0), Math.round(row.premium * plan.ehb));
  const premium = row.premium == null ? null : row.premium - discount;
  return {
    plan,
    premium,
    discount,
    care,
    ded: plan.ded[0],
    max: plan.max.includes(null) ? null : plan.max.reduce((a, b) => a + b, 0),
    total: premium == null || care == null ? null : premium * 12 + care * 100,
  };
}

// The copay and coinsurance fields can both be populated. Drop a zero
// component only when both fields agree on whether the deductible applies.
function simpleCost(rule) {
  const components = rule.split(' + ');
  if (components.length === 2) {
    const after = (part) => / after deductible$/i.test(part);
    if (after(components[0]) !== after(components[1])) return rule;
    const free = components.findIndex((part) => /^No Charge(?: after deductible)?$/i.test(part));
    if (free !== -1) rule = components[1 - free];
  }
  return rule.replace(/^\$\d{1,3}(?:,\d{3})+(?=\.| |$)/, (amount) => amount.replaceAll(',', ''));
}

export function estimateVisit(rule, allowed, remaining, room) {
  if (!rule || [allowed, remaining, room].some((n) => !Number.isFinite(n) || n < 0)) return null;
  rule = simpleCost(rule);
  const totalCap = /^(\d+% after deductible) with \$(\d+) total cap$/.exec(rule);
  if (totalCap) {
    const cap = Number(totalCap[2]);
    return estimateVisit(totalCap[1], allowed, remaining, Math.min(cap, room));
  }
  const capped = /^(\d+)% up to \$(\d+)( after deductible)?$/.exec(rule);
  if (capped) {
    const quote = estimateVisit(capped[1] + '%' + (capped[3] || ''), allowed, remaining, room);
    if (quote) quote.owe = Math.min(quote.owe, quote.deductible + Number(capped[2]));
    return quote;
  }
  const match = /^(No Charge|\$(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)%(?: Coinsurance)?)( after deductible)?$/i.exec(
    rule.replace(/ Copay after deductible$/i, ' after deductible'),
  );
  if (!match || Number(match[3]) > 100) return null;
  const deductible = match[4] ? Math.min(allowed, remaining, room) : 0;
  const rest = allowed - deductible;
  const cost = match[2] ? Math.min(rest, Number(match[2])) : (rest * Number(match[3] || 0)) / 100;
  return { deductible, owe: Math.round(Math.min(room, deductible + cost) * 100) / 100 };
}

// Keep standard and reduced Silver schedules separate. A variant must
// never inherit the standard plan’s prescription terms.
export function attachHistorical(plan, schedules, year) {
  if (
    year !== 2026 ||
    schedules?.year !== year ||
    plan.suffix ||
    plan.missingReduction ||
    Object.keys(plan.benefits).length
  )
    return;
  const mn = schedules.medica?.[plan.id];
  const key = schedules.plans?.[plan.id];
  const ambetter = schedules.ambetter?.[plan.id];
  const design = mn || ambetter || schedules.designs?.[key];
  if (
    !design ||
    plan.ded.length !== 1 ||
    plan.max.length !== 1 ||
    plan.ded[0] !== design.ded ||
    plan.max[0] !== design.max
  )
    return;
  plan.benefits = { ...design.benefits };
  plan.links = { ...plan.links, 'Summary of benefits': design.url };
  if (mn) {
    plan.medica2026 = true;
    plan.links['Drug list'] =
      'https://www.medica.com/-/media/Documents/Pharmacy/Individual/2026/2026-IFB-Formulary-MN.pdf';
    return;
  }
  if (ambetter) {
    plan.ambetter2026 = true;
    return;
  }
  plan.hcsc = true;
  if (key === 'cpsh30bce') plan.firstPrimaryCopay = 20;
}

export function historicalNote(plan) {
  if (plan.ambetter2026)
    return 'Standard in-network retail fills. Check the drug list for exceptions, including lower costs for selected medicines. For labs, use office pricing. Hospital labs can cost more.';
  return (
    'Standard 30-day retail estimates use the non-preferred in-network pharmacy price when rates differ. Preferred pharmacies may cost less. Check insulin limits, brand substitutions and drug-specific exceptions.' +
    (plan.id.startsWith('75605NM') ? ' Some preventive and behavioral health medicines may be free.' : '')
  );
}

const blueIssuers = { '33602TX': 'TX', '87571OK': 'OK', '30751MT': 'MT' };

function blueBenefits(target, preferred) {
  const charges = target.blueRetail;
  const names =
    charges.length === 4
      ? ['Generic drugs', 'Preferred brand drugs', 'Non-preferred brand drugs', 'Specialty drugs']
      : [
          'Preferred generic drugs',
          'Non-preferred generic drugs',
          'Preferred brand drugs',
          'Non-preferred brand drugs',
          'Preferred specialty drugs',
          'Non-preferred specialty drugs',
        ];
  const benefits = { ...target.benefits };
  if (charges.length === 6) {
    delete benefits['Generic drugs'];
    delete benefits['Specialty drugs'];
  }
  names.forEach((name, i) => {
    const rule = charges[i][Number(preferred)];
    benefits[name] = target.ded.at(-1) === 0 ? rule.replace(/ after deductible$/, '') : rule;
  });
  return benefits;
}

export function pharmacyPricing(row, pharmacies) {
  const { plan } = row;
  if (
    !plan.blueRetail ||
    plan.missingReduction ||
    !pharmacies.length ||
    !pharmacies.every((listings) => listings.get(plan.id) === 'p')
  )
    return row;
  return { ...row, plan: { ...plan, preferredStore: true, benefits: blueBenefits(plan, true) } };
}

export function pharmacyNote(plan) {
  if (!plan.blueRetail) return '';
  const tier = plan.preferredStore
    ? plan.id.startsWith('30751MT')
      ? 'Value'
      : 'Preferred'
    : 'Standard participating';
  return (
    tier +
    ' pharmacy rates for 30-day fills. Confirm specialty pharmacy requirements and brand substitution charges.'
  );
}

const ohioList = 'https://www.medmutual.com/2027Drugs';
const ohioTiers = [
  'Tier 1B · Generic',
  'Tier 2 · Preferred brand',
  'Tier 3 · Non-preferred brand',
  'Tier 4 · Specialty',
  'Tier 1A · Standard Plus preventive generic',
];

function coreNH(plan, record, suffix) {
  return (
    plan.id.startsWith('59025NH') &&
    record?.suffix === suffix &&
    [4, 5].includes(record.coreNH) &&
    record.charges?.length === record.coreNH &&
    plan.links?.['Drug list'] === 'https://www.harvardpilgrim.org/2027CoreNH' + record.coreNH + 'T'
  );
}

export function attachRetail(plan, schedules) {
  for (const [suffix, target] of Object.entries({ '01': plan, ...plan.variants })) {
    const record = schedules?.[plan.id + '-' + suffix];
    const url = suffix === '01' ? plan.links?.['Summary of benefits'] : target.summary;
    if (schedules?.hcsc) {
      const state = blueIssuers[plan.id.slice(0, 7)];
      const charges = schedules.hcsc[url];
      target.blueRetail = null;
      if (
        !state ||
        !charges ||
        ![4, 6].includes(charges.length) ||
        !plan.links?.['Drug list']?.endsWith('/2027_' + state + '_' + charges.length + 'T_HIM.pdf')
      )
        continue;
      target.blueRetail = charges;
      target.benefits = blueBenefits(target, false);
      continue;
    }
    target.retail = null;
    if (plan.id.startsWith('80627OH') && plan.links?.['Drug list'] === ohioList) {
      // The filing can show the preventive-only copay for all generics.
      delete target.benefits['Generic drugs'];
      delete target.benefits['Standard Plus preventive generic drugs'];
      if (
        !record?.medmutual ||
        record.url !== url ||
        suffix !== record.suffix ||
        record.charges?.length !== ohioTiers.length
      )
        continue;
      target.retail = record;
      ohioTiers.forEach((tier, i) => {
        if (record.charges[i]) target.benefits[tier.split(' · ')[1] + ' drugs'] = record.charges[i];
      });
      continue;
    }
    if (!record || record.url !== url) continue;
    if (record.coreNH) {
      if (!coreNH(plan, record, suffix)) continue;
      // Filed generic prices omit the higher-cost generic tier.
      for (const label of ['Generic', 'Preferred brand', 'Non-preferred brand', 'Specialty'])
        delete target.benefits[label + ' drugs'];
    }
    if (record.fhcp) {
      const list = plan.links?.['Drug list'];
      if (
        !plan.id.startsWith('56503FL') ||
        ![record.filed, record.fhcp].includes(list) ||
        !url.endsWith('/2027/' + plan.id + '-' + suffix + '.pdf')
      )
        continue;
      if (suffix === '01') plan.links['Drug list'] = record.fhcp;
    }
    if (record.nc) {
      if (
        suffix !== record.suffix ||
        !plan.id.startsWith('11512NC') ||
        plan.links?.['Drug list'] !== ncList(record.nc)
      )
        continue;
      if (record.drugDed !== null) {
        if (target.ded.length !== 2 || (target.ded[1] != null && target.ded[1] !== record.drugDed)) continue;
        // Page 1 gives the individual amount only. Keep family amounts from the filing.
        target.ded[1] = record.drugDed;
      }
    }
    target.retail = record;
    record.charges.forEach((rule, i) => {
      if (rule) target.benefits['Tier ' + (i + 1) + ' drugs'] = rule;
    });
  }
}

// Louisiana Blue's combined labels have different meanings in each guide.
// The three-tier feed has no tier number. Only match exact formulations
// reviewed against the pinned 2027 guide, including generic vs brand.
function louisianaTier(count, label, product) {
  if (!product || /isentress/i.test(product)) return null;
  if (count === 2) return ['GENERIC-SPECIALTY', 'BRAND-SPECIALTY'].indexOf(label) + 1;
  if (count === 4)
    return (
      [
        'GENERIC-PREFERRED-BRAND',
        'PREFERRED-BRAND',
        'NON-PREFERRED-GENERIC-NON-PREFERRED-BRAND',
        'SPECIALTY',
      ].indexOf(label) + 1
    );
  if (count !== 3 || label !== 'GENERIC-BRAND') return null;
  if (/^apixaban (2\.5|5) MG Oral Tablet \[Eliquis\]$/i.test(product)) return 2;
  return [
    /^pantoprazole (20|40) MG Delayed Release Oral Tablet$/i,
    /^omeprazole (10|20|40) MG Delayed Release Oral Capsule$/i,
    /^levothyroxine sodium 0\.\d+ MG Oral Tablet$/i,
    /^famotidine (20|40) MG Oral Tablet$/i,
    /^fluoxetine (10|20) MG Oral Tablet$/i,
    /^gabapentin (100|300|400) MG Oral Capsule$/i,
    /^gabapentin (600|800) MG Oral Tablet$/i,
    /^gabapentin 50 MG\/ML Oral Solution$/i,
    /^lisdexamfetamine dimesylate (10|20|30|40|50|60|70) MG (Oral Capsule|Chewable Tablet)$/i,
  ].some((form) => form.test(product))
    ? 1
    : null;
}

export function displayDrugTier(tier) {
  return tier === 'GENERIC-BRAND-SPECIALTY' ? 'Listed · tier unspecified' : tier;
}

export function planDrugRules(plan, rules, productName) {
  if (rules && plan.id?.startsWith('11512NC')) {
    return rules.map(([tier, flags]) => [
      tier,
      flags,
      verifiedTierService(plan, tier)
        ? 'All five tiers have the same retail cost sharing'
        : 'The insurer lists this drug without a specific tier. Check the plan’s drug list for your tier.',
    ]);
  }
  if (rules && plan.id?.startsWith('89942GA')) {
    return rules.map((entry) => {
      const [tier, flags, note] = entry;
      if (kaiserTiers.ga.indexOf(tier) < 2 || !verifiedTierService(plan, tier)) return entry;
      return [
        tier,
        flags,
        [note, 'Requires approval through the exception process'].filter(Boolean).join(' · '),
      ];
    });
  }
  if (rules && plan.retail?.laBlue) {
    return rules.map(([label, flags]) => {
      const tier = louisianaTier(plan.retail.charges.length, label, productName);
      return tier
        ? ['Tier ' + tier, flags]
        : [label, flags, 'Check the drug list for your exact tier and any exceptions'];
    });
  }
  if (rules && careSourceNV(plan) && rules.some(([tier]) => tier === 'GENERIC-BRAND')) {
    return rules.map(([tier, flags, ...rest]) =>
      tier === 'GENERIC-BRAND'
        ? [
            tier,
            flags,
            'Check eligibility for the plan’s condition-specific drug benefit. No automatic price.',
          ]
        : [tier, flags, ...rest],
    );
  }
  // Only a matched RxNorm insulin formulation. Exclude supplies and
  // combinations with a second non-insulin active ingredient.
  if (
    rules &&
    (plan.hcsc || plan.blueRetail || careSourceNV(plan)) &&
    productName &&
    /\binsulin\b/i.test(productName) &&
    /\bUNT\/ML\b/i.test(productName) &&
    productName.split(' / ').every((part) => /\binsulin\b/i.test(part))
  ) {
    const cap = plan.blueRetail
      ? plan.id.startsWith('87571OK')
        ? 30
        : 25
      : plan.id.startsWith('75605NM')
        ? 25
        : 35;
    return rules.map(([tier, flags]) => [
      tier,
      flags,
      careSourceNV(plan)
        ? 'Covered insulin · $35 combined limit per 30 days. Estimates apply the limit separately to each fill, so multiple prescriptions may cost less.'
        : 'Covered insulin · up to $' + cap + ' for a 30-day supply at a participating pharmacy',
      cap,
    ]);
  }
  if (!rules || !plan.id.startsWith('11269WY')) return rules;
  return rules.map((entry) => {
    const [tier, flags] = entry;
    if (tier !== 'TIER-FOUR') return entry;
    if (plan.retail?.tier4Approval)
      return [tier, '1' + flags.slice(1), 'Required by the plan’s Tier 4 benefit summary'];
    return [tier, flags[0] === '1' ? flags : '?' + flags.slice(1), 'Verify Tier 4 preapproval with the plan'];
  });
}

const kaiserTiers = {
  ga: [
    'Tier 2 (preferred generic)',
    'Tier 3 (preferred brand)',
    'Tier 4 (non-preferred)',
    'Tier 5 (specialty)',
  ],
  mas: [
    'Tier 1 (preferred generic)',
    'Tier 2 (preferred brand or higher-cost generic)',
    'Tier 3 (non-preferred)',
    'Tier 4 (specialty)',
  ],
};
const kaiserRegions = { '89942GA': 'ga', '90296MD': 'mas/md', '94506DC': 'mas/dc' };

// Reviewed 2027 Blue Cross NC Bronze 8700 summaries. Each lists the
// same terms for all five tiers. Never assign an individual drug a tier.
const ncBronze = {
  '0060059': 'Advantage_Bronze_8700',
  '0430010': 'Care_Bronze_8700',
  '0430088': 'Care_Bronze_8700',
  '0430089': 'Care_Bronze_8700',
  '0430090': 'Care_Bronze_8700',
  '0430091': 'Care_Bronze_8700',
  '0100079': 'Value_Bronze_8700',
  '0100080': 'Value_Bronze_8700',
  '0390046': 'Home_Bronze_8700_with_UNC_Health_Alliance',
  '0390047': 'Home_Bronze_8700_with_UNC_Health_Alliance',
  '0390048': 'Home_Bronze_8700_with_UNC_Health_Alliance',
  '0410061': 'Local_Bronze_8700_with_Atrium_Health',
  '0410064': 'Local_Bronze_8700_with_Atrium_Health',
};

// Match the current variant and summary before using a published schedule.
// The same HIOS ID can have different benefits in an older catalog.
const mountainRx = /^(38128ID|32225MT|42261UT)/;
function mountainService(plan, tier) {
  const state = plan.id.slice(5, 7);
  const summary = plan.links?.['Summary of benefits'];
  const utah = state === 'UT';
  const prefix = utah
    ? 'https://doc.uhealthplan.utah.edu/individual/2027/sbc/'
    : 'https://mountainhealth.coop/wp-content/uploads/plans/2027/' +
      (state === 'MT' ? 'Montana' : 'Idaho') +
      '/Individual/';
  if (!summary?.startsWith(prefix) || (plan.suffix && plan.variants?.[plan.suffix]?.summary !== summary))
    return null;
  if (!utah && tier === 'Value preventive · $0') return 'Value preventive drugs';
  const labels = utah
    ? ['PREFERRED-GENERICS', 'PREFERRED-BRANDS', 'NON-PREFERRED-BRANDS', 'SPECIALTY']
    : ['PREFERRED-GENERIC', 'PREFERRED-BRAND', 'NON-PREFERRED-BRAND', 'SPECIALTY'];
  const service = ['Generic drugs', 'Preferred brand drugs', 'Non-preferred brand drugs', 'Specialty drugs'][
    labels.indexOf(tier)
  ];
  return service && plan.benefits?.[service] ? service : null;
}

const selectHealth = /^(26002ID|84445NV|55584CO)/;

function selectTier(plan, tier, confirmed) {
  const n = plan.benefits?.['Tier 6 drugs'] ? 6 : 5;
  const state = plan.id.slice(5, 7).toLowerCase();
  const list =
    'https://selecthealth.rxeob.com/mdb_sh/public/router?account=rxc_t' + n + '_' + state + '_ds_27';
  const payment = plan.links?.['Member payment summary'];
  if (
    plan.missingReduction ||
    plan.links?.['Drug list'] !== list ||
    !/^https:\/\/selecthealth[.]org\/files\/mps\/I[A-Z0-9]+_20270101_GGGGGGGG_GGGG_GGGG[.]pdf$/.test(
      payment,
    ) ||
    (plan.suffix && plan.variants?.[plan.suffix]?.payment !== payment)
  )
    return null;
  const index = [
    'ZERO-COST-SHARE-PREVENTIVE',
    'GENERIC',
    'PREFERRED-BRAND',
    'NON-PREFERRED-BRAND',
    'SPECIALTY',
  ].indexOf(tier);
  if (index < 0) return null;
  let number = index === 0 ? 1 : n - 4 + index;
  if (index === 1 && n === 6 && plan.benefits['Tier 2 drugs'] !== plan.benefits['Tier 3 drugs']) {
    if (![2, 3].includes(confirmed)) return null;
    number = confirmed;
  }
  const label = 'Tier ' + number + ' drugs';
  return plan.benefits?.[label] ? label : null;
}

function careSourceNV(plan) {
  const match = /^35107NV00([12])(\d{4})$/.exec(plan.id);
  if (!match || plan.missingReduction) return false;
  const product = {
    '0001': 'standardnevada-bronze',
    '0004': 'lowpremiumnevada-silver',
    '0009': 'elitediabetes-diabnevada-silver',
    '0010': 'elitehealthyheart-hhnevada-silver',
    '0013': 'lowpremiumnevada-gold',
    '0015': 'elitediabetes-diabnevada-gold',
    '0016': 'elitehealthyheart-hhnevada-gold',
    '0017': 'lowpremiumnevada-bronze',
  }[match[2]];
  if (!product) return false;
  const suffix = plan.suffix || '01';
  const variant = { '01': '-onex', '04': '1', '05': '2', '06': '3' }[suffix];
  if (!variant || (suffix !== '01' && !product.endsWith('silver'))) return false;
  const file =
    'https://www.caresource.com/documents/marketplace-2027-nv-' +
    product +
    variant +
    (match[1] === '2' ? '-vf' : '-basic') +
    '-sum.pdf';
  return plan.links?.['Summary of benefits'] === file;
}

const medica = /^(53461MO|73751ND|20305NE|57845WI|38345WI(?:001|008|024))/;

// CMS lists redirect URLs. Link the same state and year's reviewed document directly.
export function medicaList(plan) {
  if (!medica.test(plan.id)) return;
  if (plan.id.startsWith('38345WI')) {
    const prevea = plan.id.startsWith('38345WI024');
    const brand = prevea ? 'Prevea360' : 'DeanCare';
    const pdf = prevea
      ? 'https://www.prevea360.com/mediafiles/prevea360.com/formulary/2027-prime-4-tier-formulary.pdf'
      : 'https://www.deancare.com/mediafiles/deancare.com/medialibrary/formulary/dean-2027-prime-4-tier-formulary.pdf';
    return [pdf, 'https://www.' + brand + '.com/WIDrugList-2027'].includes(plan.links?.['Drug list'])
      ? pdf
      : undefined;
  }
  const state = plan.id.slice(5, 7);
  const document =
    'https://www.medica.com/-/media/Documents/Pharmacy/Individual/2027/2027-IFB-Formulary-' + state + '.pdf';
  if ([document, 'https://www.Medica.com/' + state + 'DrugList-2027'].includes(plan.links?.['Drug list']))
    return document;
}

const ibx = /^(31609|33871)PA/;
const upmc = /^(16481|52899)PA/;
const wellmark = /^(25896IA|50305SD)/;
const careFirstExchange = /^(DC27-CF|(?:28137|45532|94084)MD)/;

const mvpIndividual = /^(56184NY|VT27-)/;

export function verifiedTierService(plan, tier) {
  if (mvpIndividual.test(plan.id)) {
    const service = tier + ' drugs';
    const vt = plan.id.startsWith('VT27-');
    if (plan.issuer !== 'MVP Health Care' || plan.missingReduction || !plan.benefits?.[service]) return null;
    if (vt) return tier === 'Tier 1' && plan.name.startsWith('MVP VT ') ? service : null;
    return plan.nyStandard && !plan.suffix && /^Tier [1-3]$/.test(tier) ? service : null;
  }
  if (ibx.test(plan.id)) {
    const summary = plan.links?.['Summary of benefits'];
    if (
      !plan.ibxPharmacy ||
      plan.missingReduction ||
      !summary?.startsWith(
        'https://www.ibx.com/pdfs/find-a-plan/individuals/2027-plan-overview-brochure.pdf#page=',
      ) ||
      (plan.suffix && plan.variants?.[plan.suffix]?.summary !== summary)
    )
      return null;
    const service = new Map([
      ['Low-cost generic', 'Preferred generic drugs'],
      ['Generic', 'Generic drugs'],
      ['Preferred brand', 'Preferred brand drugs'],
      ['Non-preferred', 'Non-preferred drugs'],
      ['Specialty', 'Specialty drugs'],
    ]).get(tier);
    return service && plan.benefits?.[service] ? service : null;
  }
  if (upmc.test(plan.id)) {
    const guide = plan.links?.['UPMC plan guide'];
    if (
      guide !== 'https://flipbooks.upmc.com/2027-inf-sales-guide' ||
      plan.links?.['Drug list'] !==
        'https://upmc.widen.net/content/24yzvmw3xw/original/January-2027-Advantage-Choice-Formulary-Book_WEB.pdf?u=qajn9w' ||
      plan.missingReduction ||
      (plan.suffix && plan.variants?.[plan.suffix]?.summary !== guide) ||
      ![
        'Select generic (SG)',
        'Preferred generic (PG)',
        'Preferred brand or generic (PBG)',
        'Nonpreferred (NP)',
        'Specialty (SP)',
      ].includes(tier)
    )
      return null;
    const service = tier + ' drugs';
    return plan.benefits?.[service] ? service : null;
  }
  if (wellmark.test(plan.id)) {
    const summary = plan.links?.['Summary of benefits'];
    const prefix = 'https://public-cdn.wellmark.com/pdfs/sbc/2027/' + plan.id.slice(5, 7) + '/';
    if (
      plan.missingReduction ||
      !summary?.startsWith(prefix) ||
      (plan.suffix && plan.variants?.[plan.suffix]?.summary !== summary) ||
      plan.links?.['Drug list'] !==
        'https://wellmark.adaptiverx.com/webSearch/index?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B686523E15BA50A3675'
    )
      return null;
    const service = new Map([
      ['Tier 1', 'Generic drugs'],
      ['Tier 2', 'Preferred brand drugs'],
      ['Tier 3', 'Non-preferred brand drugs'],
    ]).get(tier);
    return service && plan.benefits?.[service] ? service : null;
  }
  if (careFirstExchange.test(plan.id)) {
    const chart = plan.links?.['Plan comparison'];
    const prefix = 'https://individual.carefirst.com/carefirst-resources/pdf/benefits-comparison-chart-';
    const dc = plan.id.startsWith('DC27-CF');
    const verified = dc
      ? [1, 2].some((page) => chart === prefix + 'dc-2027-cds1218.pdf#page=' + page)
      : chart === prefix + 'md-2027-cds1217.pdf';
    if (!verified || plan.missingReduction || plan.issuer !== 'CareFirst BlueCross BlueShield') return null;
    if (
      plan.suffix &&
      (dc ||
        !plan.variants?.[plan.suffix]?.summary ||
        plan.links['Summary of benefits'] !== plan.variants[plan.suffix].summary)
    )
      return null;
    const service = new Map([
      ['Tier 1 · Generic', 'Generic drugs'],
      ['Tier 2 · Preferred brand', 'Preferred brand drugs'],
    ]).get(tier);
    return service && plan.benefits?.[service] ? service : null;
  }
  if (plan.id?.startsWith('61589ID')) {
    const summary =
      'https://tools.bcidaho.com/bci_v2/reports/reportwriterSBC.aspx?EffDate=1%2F1%2F2027&ID=' +
      plan.id +
      '-' +
      (plan.suffix || '00_01') +
      '&name=';
    const service = tier + ' drugs';
    return !plan.missingReduction &&
      plan.links?.['Summary of benefits']?.startsWith(summary) &&
      /^(Preferred|Non-preferred) (generic|brand)$/.test(tier) &&
      plan.benefits?.[service]
      ? service
      : null;
  }
  if (medica.test(plan.id) || plan.medica2026) {
    // Specialty and preventive entries can have condition-specific pricing.
    const service = new Map([
      ['Tier 2 · Preferred generic', 'Generic drugs'],
      ['Tier 3 · Preferred brand or non-preferred generic', 'Preferred brand drugs'],
      ['Tier 4 · Non-preferred brand or generic', 'Non-preferred brand drugs'],
    ]).get(tier);
    if (plan.medica2026)
      return service &&
        !plan.suffix &&
        !plan.missingReduction &&
        plan.id.startsWith('31616MN') &&
        plan.links?.['Summary of benefits']?.startsWith(
          'https://www.bolgerapps.com/medica_sb7/usum/output_cache/',
        ) &&
        plan.benefits?.[service]
        ? service
        : null;
    const summary =
      'https://portal.medica.com/visitor/sbcsearch/docdisplay?plancode=2027-' +
      plan.id +
      '-' +
      (plan.suffix || '01') +
      '&uid=FFM.pdf';
    return service &&
      !plan.missingReduction &&
      medicaList(plan) &&
      plan.links?.['Summary of benefits'] === summary &&
      plan.benefits?.[service]
      ? service
      : null;
  }
  if (plan.id?.startsWith('78124NY')) {
    const service = tier + ' drugs';
    return /^Tier [1-3]$/.test(tier) &&
      !plan.suffix &&
      !plan.missingReduction &&
      plan.links?.['Drug list'] ===
        'https://fm.formularynavigator.com/FBO/251/Excellus_2027_Individual_and_Family_Qualified_Health_Plans_and_Small_Business_Health_PlansFormulary_Guide_2981_v27.pdf' &&
      plan.links?.['Excellus plan comparison'] ===
        'https://www.excellusbcbs.com/plans/individual/compare/offerings' &&
      plan.benefits?.[service]
      ? service
      : null;
  }
  if (plan.id?.startsWith('91237NY')) {
    const service =
      tier === 'Tier 0' ? 'Preventive drugs' : /^Tier [1-3]$/.test(tier) ? tier + ' drugs' : null;
    return service &&
      !plan.suffix &&
      !plan.missingReduction &&
      plan.links?.['Drug list'] ===
        'https://assets.healthfirst.org/pdf_n2AvlC3MqWw5/2027-leaf-leaf-premier-ep-hmo-nysoh-formulary-english' &&
      /^https:\/\/assets\.healthfirst\.org\/pdf_\w+\/2027-.*-leaf-.*summary-of-benefits-english$/.test(
        plan.links?.['Summary of benefits'],
      ) &&
      plan.benefits?.[service]
      ? service
      : null;
  }
  if (careSourceNV(plan)) {
    const label = new Map([
      ['GENERIC', 'Preferred generic drugs'],
      ['PREFERRED BRAND', 'Preferred brand drugs'],
      ['NON-PREFERRED BRAND & NON-PREFERRED GENERIC', 'Non-preferred generic and brand drugs'],
      ['PREFERRED SPECIALTY DRUGS', 'Preferred specialty drugs'],
      ['NON-PREFERRED SPECIALTY DRUGS', 'Non-preferred specialty drugs'],
      ['ZERO COST SHARE PREVENTIVE DRUGS', 'Preventive drugs'],
    ]).get(tier);
    return label && plan.benefits?.[label] ? label : null;
  }
  if (selectHealth.test(plan.id)) return selectTier(plan, tier);
  if (plan.id?.startsWith('11512NC')) {
    const document = ncBronze[plan.id.slice(7)];
    if (!document || tier !== 'GENERIC-BRAND-SPECIALTY' || plan.missingReduction || plan.suffix) return null;
    const expected =
      'https://buyonline.bcbsnc.com/assets/bol/public/pdf/sbc/Blue_' +
      document +
      '_HSA_Eligible_Plus_2027.pdf';
    if (
      plan.links?.['Summary of benefits'] !== expected ||
      plan.ded?.length !== 1 ||
      plan.ded[0] !== 8700 ||
      plan.max?.[0] !== 8700
    )
      return null;
    const labels = ['Generic drugs', 'Preferred brand drugs', 'Non-preferred brand drugs', 'Specialty drugs'];
    return labels.every(
      (label) => plan.benefits[label] === '0.00% Coinsurance after deductible' && !plan.limits?.[label],
    )
      ? labels[0]
      : null;
  }
  if (/^(76680|11555|97879)CO/.test(plan.id)) {
    const expected = plan.id.startsWith('97879CO')
      ? 'https://www.uhc.com/ifp/sbc.' + plan.id + '-01.en.2027.pdf'
      : 'https://coloradohealthinsurance.com/plan-docs/2027/sbc/' + plan.id + '.pdf';
    const label = tier + ' drugs';
    return !plan.missingReduction &&
      !plan.suffix &&
      plan.links?.['Summary of benefits'] === expected &&
      /^Tier [1-5]$/.test(tier) &&
      plan.benefits?.[label]
      ? label
      : null;
  }
  if (/^(54235NY|72375MD)/.test(plan.id)) {
    const expected = 'https://www.uhc.com/ifp/sbc.' + plan.id + '-' + (plan.suffix || '01') + '.en.2027.pdf';
    const valid = plan.id.startsWith('54235NY') ? /^Tier [1-3]$/ : /^Tier [1-5]$/;
    const label = tier + ' drugs';
    return !plan.missingReduction &&
      plan.links?.['Summary of benefits'] === expected &&
      valid.test(tier) &&
      plan.benefits?.[label]
      ? label
      : null;
  }
  const region = kaiserRegions[plan.id?.slice(0, 7)];
  if (region) {
    const file = region + '/individual-family/2027/' + plan.id + '-' + (plan.suffix || '01') + '-en-2027.pdf';
    if (
      plan.missingReduction ||
      !plan.links?.['Summary of benefits']?.endsWith('/summary-of-benefits/' + file)
    )
      return null;
    const index = (region === 'ga' ? kaiserTiers.ga : kaiserTiers.mas).indexOf(tier);
    const service = [
      'Generic drugs',
      'Preferred brand drugs',
      'Non-preferred brand drugs',
      'Specialty drugs',
    ][index];
    return service && plan.benefits[service] ? service : null;
  }
  if (/^(19702|93909)PA/.test(plan.id)) {
    const version = { '01': 'on-exchange', '04': '73', '05': '87', '06': '94' }[plan.suffix || '01'];
    const url = plan.links?.['Summary of benefits'];
    if (
      plan.missingReduction ||
      !version ||
      !url?.startsWith(
        'https://www.jeffersonhealthplans.com/content/dam/jeffersonhealthplans/documents/sbc/2027/jefferson-health-plans-',
      ) ||
      !url.endsWith('-' + version + '-pa.pdf')
    )
      return null;
    // Some summaries omit the preferred generic price. Tier 4 includes
    // generics that cannot use the non-preferred brand charge.
    const service = new Map([
      ['Tier 1 · Preferred generic', 'Tier 1 generic drugs'],
      [
        'Tier 2 · Generic',
        plan.benefits?.['Tier 2 generic drugs'] ? 'Tier 2 generic drugs' : 'Generic drugs',
      ],
      ['Tier 3 · Preferred brand', 'Preferred brand drugs'],
      ['Tier 4 · Non-preferred brand', 'Non-preferred brand drugs'],
      ['Tier 5 · Specialty', 'Specialty drugs'],
    ]).get(tier);
    return service && plan.benefits?.[service] ? service : null;
  }
  if (/^(22444|75729)PA/.test(plan.id)) {
    const service = tier + ' drugs';
    if (
      plan.missingReduction ||
      plan.suffix ||
      !/^Tier [1-6]$/.test(tier) ||
      plan.links?.['Drug list'] !==
        'https://www.geisinger.org/health-plan/find/covered-drug-pharmacy/marketplace' ||
      !plan.links?.['Geisinger plan guide']?.includes('/2027/')
    )
      return null;
    return plan.benefits[service] ? service : null;
  }
  if (/^(45142NV|15983PA)/.test(plan.id)) {
    const expected = 'https://api.centene.com/SBC/2027/' + plan.id + '-' + (plan.suffix || '01') + '.pdf';
    if (plan.missingReduction || plan.links?.['Summary of benefits'] !== expected) return null;
    const service = new Map([
      ['PREFERREDGENERIC', 'Preferred generic drugs'],
      ['GENERIC', 'Generic drugs'],
      ['PREFERREDBRAND', 'Preferred brand drugs'],
      ['NON-PREFERREDGENERIC-NON-PREFERREDBRAND', 'Non-preferred generic and brand drugs'],
      ['SPECIALTYDRUGS', 'Specialty drugs'],
    ]).get(tier);
    return service && plan.benefits[service] ? service : null;
  }
  if (
    plan.id?.startsWith('21032CO') &&
    plan.links?.['Summary of benefits']?.endsWith('/2027/' + plan.id + '-01-en-2027.pdf') &&
    !plan.missingReduction &&
    !plan.suffix
  ) {
    const service = new Map([
      ['Generic (preferred generic)', 'Generic drugs'],
      ['Brand (preferred brand)', 'Preferred brand drugs'],
      ['Specialty', 'Specialty drugs'],
    ]).get(tier);
    return service && plan.benefits[service] ? service : null;
  }
  if (plan.missingReduction) return null;
  if (mountainRx.test(plan.id)) return mountainService(plan, tier);
  if (plan.id?.startsWith('13219NH')) {
    const summary = plan.links?.['Summary of benefits'];
    const suffix = { '01': '01', '04': 'Core3', '05': 'Core2', '06': 'Core1' }[plan.suffix || '01'];
    if (
      !suffix ||
      plan.links?.['Drug list'] !== 'https://www.wellsense.org/members/nh/clarity-plans/prescriptions' ||
      !summary?.startsWith('https://www.wellsense.org/hubfs/Plans/NH_Clarity/2027/2027_SBC_Clarity_NH_') ||
      !summary.endsWith('_' + suffix + '.pdf') ||
      (plan.suffix && plan.variants?.[plan.suffix]?.summary !== summary)
    )
      return null;
    const service = [
      'Generic drugs',
      'Preferred brand drugs',
      'Non-preferred brand drugs',
      'Specialty drugs',
    ][['Tier 1', 'Tier 2', 'Tier 3', 'Tier 4'].indexOf(tier)];
    return service && plan.benefits?.[service] ? service : null;
  }
  if (plan.retail && plan.retail.url === plan.links?.['Summary of benefits']) {
    if (plan.retail.coreNH) {
      const n = /^Tier ([1-5])$/.exec(tier)?.[1];
      const service = tier + ' drugs';
      return n &&
        coreNH(plan, plan.retail, plan.suffix || '01') &&
        plan.retail.charges[n - 1] &&
        plan.benefits[service] === plan.retail.charges[n - 1]
        ? service
        : null;
    }
    if (plan.retail.medmutual) {
      const index = ohioTiers.indexOf(tier);
      const service = tier.split(' · ')[1] + ' drugs';
      return index >= 0 &&
        !!plan.retail.charges[index] &&
        plan.id.startsWith('80627OH') &&
        plan.links['Drug list'] === ohioList &&
        plan.retail.suffix === (plan.suffix || '01') &&
        plan.benefits[service] === plan.retail.charges[index]
        ? service
        : null;
    }
    if (plan.retail.fhcp) {
      const n = /^Tier ([2-7])$/.exec(tier)?.[1];
      const service = tier + ' drugs';
      return n &&
        plan.id.startsWith('56503FL') &&
        plan.links['Drug list'] === plan.retail.fhcp &&
        plan.retail.url.endsWith('/2027/' + plan.id + '-' + (plan.suffix || '01') + '.pdf') &&
        plan.retail.charges[n - 1] &&
        plan.benefits[service] === plan.retail.charges[n - 1]
        ? service
        : null;
    }
    if (plan.retail.laBlue) {
      const number = /^Tier ([1-4])$/.exec(tier)?.[1];
      return number && plan.retail.charges[number - 1] ? tier + ' drugs' : null;
    }
    const n = ['TIER-ONE', 'TIER-TWO', 'TIER-THREE', 'TIER-FOUR', 'TIER-FIVE', 'TIER-SIX'].indexOf(tier);
    return plan.retail.charges[n] ? 'Tier ' + (n + 1) + ' drugs' : null;
  }
  const slot = ['01', '04', '05', '06'].indexOf(plan.suffix || '01');
  const documentId = tierDocuments[plan.id]?.[slot];
  if (!documentId || !plan.links?.['Summary of benefits']?.endsWith('/' + documentId + '.pdf')) return null;
  const index = ['TIER-ONE', 'TIER-TWO', 'TIER-THREE', 'TIER-FOUR'].indexOf(tier);
  const label = ['Generic drugs', 'Preferred brand drugs', 'Non-preferred brand drugs', 'Specialty drugs'][
    index
  ];
  return label && plan.benefits[label] ? label : null;
}

// Split only strengths explicitly matched by the importer. Keep the original
// combined label for restoring older selections without giving it a price.
export function* formularyRows(data) {
  if (!data.strengths) {
    yield* data.rows;
    return;
  }
  for (const [i, row] of data.rows.entries()) {
    const doses = data.strengths[i];
    if (!doses) yield row;
    else {
      if (doses.length > 1) yield [...row, true];
      for (const [label, code] of doses) yield [label, row[1], code];
    }
  }
}

export function ncList(key) {
  return (
    'https://welcome.benefitrx.com/bcbsnc-comm-formulary' +
    (key === 'Q' ? '5' : '6') +
    '/prescription-drug-list'
  );
}

// A user-confirmed tier applies to a single directory and product. Never carry it
// to a different formulary or a schedule without its own verified summary.
export function ncDirectory(plan, entries) {
  const key = plan.retail?.nc;
  if (
    !key ||
    !plan.id.startsWith('11512NC') ||
    (plan.suffix || '01') !== plan.retail.suffix ||
    plan.missingReduction ||
    plan.links?.['Summary of benefits'] !== plan.retail.url ||
    plan.links?.['Drug list'] !== ncList(key) ||
    entries?.length !== 1 ||
    entries[0][0] !== 'GENERIC-BRAND-SPECIALTY' ||
    verifiedTierService(plan, entries[0][0])
  )
    return null;
  return key;
}

export function tierDirectory(plan, entries) {
  if (
    selectHealth.test(plan.id) &&
    entries?.length === 1 &&
    entries[0][0] === 'GENERIC' &&
    !selectTier(plan, 'GENERIC') &&
    selectTier(plan, 'GENERIC', 2) &&
    selectTier(plan, 'GENERIC', 3)
  )
    return 'RxCore';
  return ncDirectory(plan, entries);
}

export function possibleTiers(plan, key) {
  return key === 'RxCore' ? [2, 3] : plan.retail.charges.map((_, i) => i + 1);
}

export function drugService(plan, entries, ncTiers) {
  if (!entries || entries.length !== 1) return null;
  if (selectHealth.test(plan.id)) return selectTier(plan, entries[0][0], ncTiers?.RxCore);
  if (ncTiers && plan.retail?.nc) {
    const key = ncDirectory(plan, entries);
    if (key) {
      const tier = ncTiers[key];
      const label = 'Tier ' + tier + ' drugs';
      return Number.isInteger(tier) &&
        tier > 0 &&
        tier <= plan.retail.charges.length &&
        plan.benefits[label] === plan.retail.charges[tier - 1]
        ? label
        : null;
    }
  }
  // California publishes the numbered tiers directly in its benefit designs.
  const tier = entries[0][0];
  if (
    mvpIndividual.test(plan.id) ||
    ibx.test(plan.id) ||
    upmc.test(plan.id) ||
    wellmark.test(plan.id) ||
    careFirstExchange.test(plan.id) ||
    plan.id?.startsWith('61589ID') ||
    plan.id?.startsWith('56503FL') ||
    mountainRx.test(plan.id) ||
    plan.id?.startsWith('13219NH') ||
    plan.id?.startsWith('59025NH') ||
    plan.id?.startsWith('80627OH') ||
    plan.medica2026 ||
    medica.test(plan.id) ||
    kaiserRegions[plan.id?.slice(0, 7)] ||
    plan.retail?.laBlue ||
    (plan.id?.startsWith('35107NV') && !!plan.benefits?.['Teladoc Health']) ||
    /^((21032|76680|11555|97879)CO|45142NV|15983PA|19702PA|93909PA|22444PA|75729PA|11512NC|91237NY|78124NY|54235NY|72375MD)/.test(
      plan.id,
    ) ||
    tier.startsWith('TIER-')
  )
    return verifiedTierService(plan, tier);
  if (
    /^Tier [1-4]$/.test(tier) &&
    /^(40513|70285|67138|27603)CA/.test(plan.id) &&
    plan.benefits[tier + ' drugs']
  )
    return tier + ' drugs';
  const key = entries[0][0]
    .toUpperCase()
    .replace(/[^A-Z]/g, '')
    .replace(/DRUGS?$/, '');
  const services = new Map([
    ['GENERIC', 'Generic drugs'],
    ['GENERICS', 'Generic drugs'],
    ['PREFERREDGENERIC', 'Preferred generic drugs'],
    ['NONPREFERREDGENERIC', 'Non-preferred generic drugs'],
    ['PREFERREDBRAND', 'Preferred brand drugs'],
    ['NONPREFERREDBRAND', 'Non-preferred brand drugs'],
    ['SPECIALTY', 'Specialty drugs'],
  ]);
  if (plan.ambetter2026) services.set('NONPREFERREDGENERICNONPREFERREDBRAND', 'Non-preferred brand drugs');
  if (plan.hcsc || plan.blueRetail) {
    services.set('PREFERREDSPECIALTY', 'Preferred specialty drugs');
    services.set('NONPREFERREDSPECIALTY', 'Non-preferred specialty drugs');
  }
  const label = services.get(key);
  if (label && plan.benefits[label]) return label;
  if (!plan.blueRetail && key === 'PREFERREDGENERIC' && plan.benefits['Generic drugs'])
    return 'Generic drugs';
  return null;
}

// A pair in the family filing is [per member, whole family]. Never infer
// either threshold from self-only coverage, even for the same plan ID.
export function familyThresholds(plan, index) {
  return {
    ded: plan.ded.map((_, i) => plan.family?.ded[i]?.[index] ?? null),
    max: plan.max.map((_, i) => plan.family?.max[i]?.[index] ?? null),
  };
}

export function familyRow(row) {
  const group = familyThresholds(row.plan, 1);
  return {
    ...row,
    group,
    ded: group.ded[0],
    max: group.max.includes(null) ? null : group.max.reduce((a, b) => a + b, 0),
  };
}

export function limitNote(info) {
  if (!info) return '';
  const notes = [];
  if (info.quantity)
    notes.push(
      'Limit of ' +
        info.quantity +
        ' ' +
        info.unit.replace('(s)', info.quantity === 1 ? '' : 's').toLowerCase(),
    );
  if (info.note) notes.push(info.note);
  if (info.pool) notes.push('Shared across settings for ' + info.pool);
  if (info.unspecified) notes.push('Check quantity limits');
  if (info.excluded) notes.push('Excluded from the in-network out-of-pocket limit');
  return notes.join(' · ');
}

export function hasIntroVisits(plan, service) {
  if (plan.initialCopays) return !!plan.initialCopays[service];
  if (plan.earlyCopay) return service === 'Primary care' || service === 'Urgent care';
  if (plan.primaryAllowance || plan.firstPrimaryCopay) return service === 'Primary care';
  if (plan.beforeDeductibleVisits)
    return ['Primary care', 'Outpatient mental health', 'Specialist', 'Chiropractic care'].includes(service);
  if (plan.freeVisits) return !!plan.freeVisits[service];
  if (plan.introVisits) return plan.introVisits.includes(service);
  const common = ['Primary care', 'Urgent care', 'Outpatient mental health'].includes(service);
  return (
    (plan.design === 'Bronze' && (common || service === 'Specialist')) ||
    (plan.design === 'Catastrophic' && common)
  );
}

// Some Pennsylvania formularies give explicit age windows for some preventive
// medications. Do not infer indications or other eligibility from age.
export function ageCopayWaiver(plan, entries, age) {
  if (
    !/^(22444|75729|19702|93909)PA/.test(plan.id) ||
    !Number.isInteger(age) ||
    entries?.length !== 1 ||
    !verifiedTierService(plan, entries[0][0])
  )
    return false;
  const range = /^(19702|93909)PA/.test(plan.id)
    ? /\$0 copay for members age (40|45) through 75 · PDF page/.exec(entries[0][2] || '')
    : /\(\$0 copay for members age (40|45)-\s*75 years\)/i.exec(entries[0][2] || '');
  return !!range && age >= Number(range[1]) && age <= 75;
}

export function estimateCare(plan, items, met = 0, paid = 0, members = 1, priorVisits = 0) {
  const group = members > 1 ? familyThresholds(plan, 1) : null;
  const people = new Map();
  const parts = [];
  // A nested drug limit also counts toward the overall medical limit.
  let visitsLeft = (plan.familyVisitLimit ?? Infinity) - priorVisits;
  let familyRx = plan.rxSublimit ? plan.rxSublimit * 2 : Infinity;
  for (const item of items) {
    const member = item.member ?? 0;
    if (!Number.isInteger(member) || member < 0 || member >= members) return null;
    if (!people.has(member))
      people.set(member, {
        ...(group ? familyThresholds(plan, 0) : { ded: plan.ded.slice(), max: plan.max.slice() }),
        early: priorVisits,
        rxRoom: plan.rxSublimit || Infinity,
        visits: new Map(),
      });
    const person = people.get(member);
    const { ded, max: limit } = person;
    const service = item.rules ? drugService(plan, item.rules.get(plan.id), item.ncTiers) : item.service;
    if (!service) return null;
    const info = plan.limits?.[service];
    if (info?.excluded) return null;
    if (info?.quantity && ['Visit(s) per Year', 'Visit(s) per Benefit Period'].includes(info.unit)) {
      const counter = info.pool || service;
      const visits = (person.visits.get(counter) || 0) + 1;
      if (visits > info.quantity) return null;
      person.visits.set(counter, visits);
    }
    const rx = service.endsWith(' drugs');
    const d = rx ? ded.length - 1 : 0,
      m = rx ? limit.length - 1 : 0;
    if (limit[m] == null || (group && group.max[m] == null)) return null;
    const missingDed = ded[d] == null || (group && group.ded[d] == null);
    if (!parts.length) {
      if (!missingDed) ded[d] = Math.max(0, ded[d] - met);
      limit[m] = Math.max(0, limit[m] - paid);
      if (rx && plan.rxSublimit) {
        person.rxRoom = Math.max(0, person.rxRoom - paid);
        familyRx = Math.max(0, familyRx - paid);
      }
      if (group) {
        if (!missingDed) group.ded[d] = Math.max(0, group.ded[d] - met);
        group.max[m] = Math.max(0, group.max[m] - paid);
      }
    }
    let rule = item.rules && service === 'Value preventive drugs' ? 'No Charge' : plan.benefits[service];
    if (item.rules && ageCopayWaiver(plan, item.rules.get(plan.id), item.memberAge)) rule = 'No Charge';
    let creditCopay = false;
    if (plan.initialCopays?.[service]) {
      const [count, copay] = plan.initialCopays[service];
      const used = person.visits.get(service) ?? priorVisits;
      person.visits.set(service, used + 1);
      if (used < count) rule = '$' + copay;
    } else if (plan.freeVisits?.[service]) {
      creditCopay = plan.creditOfficeCopays;
      const pool = plan.sharedVisits || service.startsWith('Primary care') ? 'primary' : 'mental';
      const count = person[pool] ?? priorVisits;
      person[pool] = count + 1;
      if (count < plan.freeVisits[service] && visitsLeft > 0) {
        rule = 'No Charge';
        visitsLeft--;
      }
    } else if (hasIntroVisits(plan, service)) {
      if (plan.firstPrimaryCopay) {
        if (person.early++ < 3) rule = '$' + plan.firstPrimaryCopay;
      } else if (plan.earlyCopay) {
        if (person.early++ < 3) rule = '$' + plan.earlyCopay;
      } else if (plan.beforeDeductibleVisits || plan.primaryAllowance) {
        if (person.early++ < (plan.beforeDeductibleVisits || plan.primaryAllowance)) {
          rule = rule.replace(/ after deductible$/, '');
          creditCopay = plan.creditEarlyCopays;
        }
      } else {
        const firstThree = person.early++ < 3;
        if (plan.introVisits && firstThree) rule = '$5';
        else if (plan.design === 'Bronze' && !firstThree) rule += ' after deductible';
        else if (plan.design === 'Catastrophic' && firstThree) rule = 'No Charge';
      }
    }
    // A flat copay can still be priced when the filing omits the Rx deductible.
    // Keep the missing value intact for later fills that require the deductible.
    if (missingDed && /after deductible/i.test(rule)) return null;
    const allowed = item.localRates?.get(plan.id)?.amount ?? item.allowed;
    const cap =
      (plan.hcsc || plan.blueRetail || careSourceNV(plan)) && item.rules
        ? item.rules.get(plan.id)?.[0]?.[3]
        : null;
    const visit = estimateVisit(
      rule,
      allowed,
      missingDed ? 0 : Math.min(ded[d], group?.ded[d] ?? Infinity),
      Math.min(
        limit[m],
        cap ?? Infinity,
        group?.max[m] ?? Infinity,
        rx ? Math.min(person.rxRoom, familyRx) : Infinity,
      ),
    );
    if (!visit) return null;
    // Connecticut lists separate annual copay ceilings for MRI/CT and PET.
    // Deductible spending still counts toward the overall spending limit.
    if (plan.annualCopayCaps?.[service] != null) {
      person.copayRoom ??= { ...plan.annualCopayCaps };
      const copay = Math.min(person.copayRoom[service], Math.max(0, visit.owe - visit.deductible));
      person.copayRoom[service] -= copay;
      visit.owe = visit.deductible + copay;
    }
    if (creditCopay) visit.deductible = Math.min(visit.owe, ded[d], group?.ded[d] ?? Infinity);
    if (!missingDed) ded[d] -= visit.deductible;
    limit[m] -= visit.owe;
    if (rx && plan.rxSublimit) {
      person.rxRoom -= visit.owe;
      familyRx -= visit.owe;
    }
    if (group) {
      if (!missingDed) group.ded[d] -= visit.deductible;
      group.max[m] -= visit.owe;
    }
    parts.push(visit);
  }
  return { parts, owe: Math.round(parts.reduce((sum, v) => sum + v.owe, 0) * 100) / 100 };
}
