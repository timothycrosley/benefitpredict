export const priceTypes = {
  negotiated: 'Negotiated rates',
  fee: 'Fee schedule',
  facility: 'Facility only',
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
