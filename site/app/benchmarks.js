// Only public area summaries needed to reproduce editable examples.
// Provider groups, maps and plan-level release shards remain on demand.
export function exampleSources(index, county) {
  if (!/^\d{5}$/.test(county)) throw Error('Expected a county code');
  const files = new Map([['benchmarks/' + county.slice(0, 2), sample => [{ sample }]]]);
  if (index.counties.includes(county))
    files.set(county, d => [{ ...d, carrier: 'Ambetter' }]);
  if (index.sanford?.includes(county))
    files.set('sanford/' + county, d => [
      { ...d, carrier: 'Sanford county benchmark', benchmarkOnly: true, related: d.prices },
    ]);
  if (index.kaiser?.includes(county))
    files.set('kaiser/' + county, list => list.map(d => ({ ...d, carrier: 'Kaiser Permanente' })));
  if (index.networks?.includes(county)) files.set('networks/' + county, list => list);
  if (index.moda?.includes(county))
    files.set('moda/' + county, d => [{ ...d, carrier: 'Moda Health' }]);
  return files;
}
