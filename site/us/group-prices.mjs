// A fee schedule by itself is insufficient evidence for a location.
export function groupRows(records, code, codes, query = '') {
  const rows = [];
  const [benefit, , specialty] = codes[code];
  for (const row of records.related?.[specialty ?? benefit] || []) {
    const [name, city, postal, idx] = records.rows[row];
    if (/\bdo not use\b/i.test(name)) continue;
    const [street = '', phone = ''] = records.contacts?.[row] || [];
    if (query && ![name, city, postal, street].some((v) => v.toLowerCase().includes(query))) continue;
    const price = records.schedules[idx][code];
    if (price > 0) rows.push({ price, name, city, postal, street, phone });
  }
  return rows.sort((a, b) => a.price - b.price);
}

// Keep the cheapest group per ZIP and never invent a position for an unmatched ZIP.
export function zipPrices(rows, points) {
  const areas = new Map();
  for (const { postal, price, city } of rows) {
    const xy = points[postal];
    if (!Array.isArray(xy) || xy.length !== 2 || !xy.every(Number.isFinite)) continue;
    if (!areas.has(postal)) areas.set(postal, { xy, price, city, count: 0 });
    const area = areas.get(postal);
    area.price = Math.min(area.price, price);
    area.count++;
  }
  return areas;
}
