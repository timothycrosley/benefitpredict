// Only full, single-code county results carry a provider ID and billing role.
// Compare within the largest matching group, never across plan networks.
export function localComparison(rows) {
  const groups = new Map();
  for (const row of rows) {
    if (row.kind !== 'negotiated' || row.schedule || !row.network || !row.role ||
        !row.code || !row.county || row.pid == null || !row.name || row.name === 'Provider' ||
        !Number.isFinite(row.price) || row.price <= 0) continue;
    const key = JSON.stringify([row.county,row.code,row.network,row.role,row.modifier,row.snapshot]);
    if (!groups.has(key)) groups.set(key,new Map());
    const providers = groups.get(key);
    const name = row.name.toLowerCase().replace(/[^a-z0-9]/g,'');
    if (!name) continue;
    // Skip ambiguous names and practices reporting more than one price.
    if (!providers.has(name)) providers.set(name,row);
    else {
      const first = providers.get(name);
      if (first && (first.pid !== row.pid || first.price !== row.price)) providers.set(name,null);
    }
  }
  let largest = [];
  for (const group of groups.values()) {
    const providers = [...group.values()].filter(Boolean);
    if (providers.length > largest.length) largest = providers;
  }
  const count = largest.length;
  if (count < 5) return null;
  largest.sort((a,b) => a.price-b.price || a.name.localeCompare(b.name));
  // Pick actual records near the quartiles, never the extreme endpoints.
  const offset = Math.round((count-1)/4);
  const low = largest[offset], high = largest[count-1-offset];
  if (low.pid === high.pid || high.price < low.price*1.2) return null;
  return { low, high, count };
}
