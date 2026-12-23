import {isFeeSchedule} from './us/examples.mjs?v=294e257d72';

// The homepage and its range builder must resolve the same county file
// and, for Kaiser, the same region within that file.
export function groupFile(source, county) {
  if (source.schedule) return 'networks/groups/' + source.schedule + '/' + county;
  const folder = source.carrier === 'Moda Health' ? 'moda/' : source.region ? 'kaiser/' : '';
  return folder + 'groups/' + county;
}

export function groupRecords(file, source) {
  const records = source.region ? file[source.region] : file;
  if (!records) throw Error('Missing provider group region: ' + source.region);
  return records;
}

export const priceTypes = {
  negotiated: 'Negotiated rates',
  fee: 'Fee schedule',
  facility: 'Facility only',
  derived: 'Derived estimates',
};

export function priceType(source, code) {
  if (source.benchmarkOnly || !source.related?.[code] || /^D\d{4}/.test(code)) return null;
  if (source.derived) return 'derived';
  if (isFeeSchedule(source,code)) return 'fee';
  if (source.facilityOnly) return source.inpatientVerified || source.outpatientVerified ? 'facility' : null;
  return 'negotiated';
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
