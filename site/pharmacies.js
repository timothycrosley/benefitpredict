import { isCascadeSelect } from "./coverage.js";

// Never use a row number as a saved location. New directories can reorder stores.
export const storeKey = s => [s.name, s.street, s.zip].join("|");
export const storeLabel = s => [s.name, s.street, s.city, s.zip].join(", ");
const normalize = text => text.toLowerCase().replace(/wal[- ]mart/g, "walmart").replace(/[^a-z0-9]/g, "");

export function searchStores(rows, query) {
  const words = query.split(/\s+/).map(normalize).filter(Boolean);
  return rows.filter(s => {
    const text = normalize([storeLabel(s), s.alias, s.npi, "pharmacy"].join(" "));
    return words.every(w => text.includes(w));
  });
}

// A missing directory entry is never evidence of exclusion.
export function listed(data, store, plan, year) {
  if (![2026, 2027].includes(year) || !plan.drugs?.endsWith("@" + year)) return false;
  if (isCascadeSelect(plan)) return Boolean(store.page);
  return plan.carrier === "ambetter" && Boolean(data.networks[store.network]?.includes(year + ":" + plan.id));
}

// These are carrier searches without an exact plan-year match.
export function finderMatch(store, carrier) {
  return carrier === "kaiser" ? Boolean(store.kaiser) : Boolean(store.finders?.[carrier]);
}

export function localStores(data, plan, year, extended) {
  return data.rows.filter(s => {
    if (extended) return s.ninety && (!plan || listed(data, s, plan, year) && isCascadeSelect(plan));
    if (!plan) return s.page || s.kaiser || data.networks[s.network]?.some(key => key.startsWith(year + ":"));
    return finderMatch(s, plan.carrier) || listed(data, s, plan, year);
  });
}
