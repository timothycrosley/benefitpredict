import { isCascadeSelect } from "./coverage.js?v=dc51857fbe";

// Never use a row number as a saved location. New directories can reorder stores.
export const storeKey = s => [s.name, s.street, s.zip].join("|");
export const storeLabel = s => [s.name, s.street, s.city, s.zip].join(", ");
const normalize = text => text.toLowerCase().replace(/wal[- ]mart/g, "walmart").replace(/[^a-z0-9]/g, "");

export function searchStores(rows, query) {
  const words = query.split(/\s+/).map(normalize).filter(Boolean);
  if (!words.length) return query.trim() ? [] : rows;
  // Prefer the name people will see on the sign over a match in an alias.
  const direct = [], aliases = [];
  for (const store of rows) {
    const fields = [store.name, store.street, store.city, store.zip, store.npi, "pharmacy"].filter(Boolean).map(normalize);
    const missing = words.filter(word => !fields.some(field => field.includes(word)));
    if (!missing.length) direct.push(store);
    else if (store.alias && missing.every(word => normalize(store.alias).includes(word))) aliases.push(store);
  }
  return [...direct, ...aliases];
}

// A missing directory entry is never evidence of exclusion.
export function listed(data, store, plan, year) {
  if (![2026, 2027].includes(year) || !plan.drugs?.endsWith("@" + year)) return false;
  if (isCascadeSelect(plan)) return Boolean(store.page);
  return plan.carrier === "ambetter" && Boolean(data.networks[store.network]?.includes(year + ":" + plan.id));
}

// Require the same pharmacy ID after a directory refresh, even at an unchanged address.
export function regenceLocation(store) {
  const record = store.finders?.regence;
  return record?.npi && store.npi?.split(", ").includes(record.npi) ? record : null;
}

// These are carrier searches without an exact plan-year match.
export function finderMatch(store, carrier) {
  if (carrier === "regence" && store.finders?.regence?.npi) return Boolean(regenceLocation(store));
  return carrier === "kaiser" ? Boolean(store.kaiser) : Boolean(store.finders?.[carrier]);
}

export function localStores(data, plan, year, extended) {
  return data.rows.filter(s => {
    if (extended) return s.ninety && (!plan || listed(data, s, plan, year) && isCascadeSelect(plan));
    if (!plan) return s.page || s.kaiser || Object.keys(s.finders || {}).length || data.networks[s.network]?.some(key => key.startsWith(year + ":"));
    return finderMatch(s, plan.carrier) || listed(data, s, plan, year);
  });
}
