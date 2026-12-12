// Saved names and membership bits are untrusted and may predate a data refresh.
// Preserve missing selections so the user can see which matches need attention.
export function currentDoctors(keep, directory) {
  const people = new Map(directory?.doctors?.map(d => [d[0], d]));
  return keep.map(k => {
    if (k.pharmacy || !k.npi) return k;
    const d = people.get(k.npi);
    return d ? { npi: d[0], name: d[1], in: d[3] }
      : { npi: k.npi, name: typeof k.name === "string" && k.name || k.npi, in: 0, unverified: true };
  });
}
