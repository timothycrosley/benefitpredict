export const priceTypes = {
  negotiated: 'Negotiated rates',
  fee: 'Fee schedule',
  facility: 'Facility only',
  daily: 'Per diem',
  derived: 'Derived estimates',
};

// Match the release basis and billing role used in scripts/care_ranges.py.
export function priceType(basis, role) {
  if (basis === 'fee schedule') return 'fee';
  if (basis === 'derived') return 'derived';
  if (basis === 'negotiated') return role === 'facility' ? 'facility' : 'negotiated';
  return null;
}

// Automatic mode chooses one kind independently for each geography or plan.
export function selectRanges(tables, filter) {
  const result = {};
  for (const kind of filter ? [filter] : Object.keys(priceTypes)) {
    for (const [region, record] of Object.entries(tables[kind] || {})) {
      result[region] ??= {...record, kind};
    }
  }
  return result;
}

// Compare full distributions, never the sampled rows in the provider list.
export function unusualRate(price, result, national) {
  if (result.mixed || !['negotiated','facility'].includes(result.kind)) return '';
  for (const group of [result,national]) {
    if (group?.kind !== result.kind || !(group.count >= 20 && group.median > 0)) continue;
    const ratio = price / group.median;
    if (ratio > 5 || ratio < .2) {
      const factor = Number((ratio > 5 ? ratio : 1/ratio).toPrecision(3));
      return 'Unusually ' + (ratio > 5 ? 'high' : 'low') + ' · ' +
        (ratio > 5 ? factor + '×' : '1/' + factor + ' of') +
        (group === result ? ' the median for this search' : ' the national median');
    }
  }
  return '';
}
