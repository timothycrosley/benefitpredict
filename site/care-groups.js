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
