// A code slice is [delta-coded office lists, shifted hex disclosure masks,
// flat groups of (list, mask, format, cents)] ordered by cents then format.
export function decode([groups, masks, rates], sources) {
  const bit = id => 1n << BigInt(id - 1);
  const selected = sources.reduce((m, [id]) => m | bit(id), 0n);
  const links = masks.map(value => {
    const [shift, hex] = value.split(".");
    return (BigInt("0x" + hex) << BigInt(shift)) & selected;
  });
  const records = [], formats = new Set(), ids = new Map();
  let active = 0n;
  for (let i = 0; i < rates.length;) {
    const format = rates[i+2], cents = rates[i+3];
    const bundles = new Map(), offices = new Map();
    do {
      const group = rates[i], mask = links[rates[i+1]];
      if (mask) bundles.set(group, (bundles.get(group) || 0n) | mask);
      i += 4;
    } while (rates[i+2] === format && rates[i+3] === cents);
    for (const [group, mask] of bundles) {
      let pid = 0;
      for (const delta of groups[group]) {
        pid += delta;
        offices.set(pid, (offices.get(pid) || 0n) | mask);
      }
    }
    for (const [pid, mask] of offices) {
      if (!ids.has(mask)) {
        active |= mask;
        ids.set(mask, ids.size);
      }
      formats.add(format);
      records.push([pid, [ids.get(mask)], format, cents]);
    }
  }
  records.sort((a,b) => a[3]-b[3] || a[0]-b[0] || a[2]-b[2]);
  return {sources:sources.filter(([id]) => active & bit(id)), links:[...ids.keys()], formats, records};
}
