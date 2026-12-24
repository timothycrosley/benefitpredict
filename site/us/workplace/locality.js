import {base} from "./data.js?v=ad0e3d7c73";

const cache = new Map();

async function loadState(encoded) {
  const bytes = Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const stream = new Response(bytes).body.pipeThrough(new DecompressionStream("gzip"));
  const [names,indices,counts] = await new Response(stream).json();
  return {names,indices,counts,totals:counts.map(row=>row.reduce((sum,n)=>sum+n,0))};
}

// Counts are distinct directory locations with negotiated rates for any code.
// Keep every network searchable if the optional directory is unavailable.
export async function networkArea(state,county) {
  if (!state) return null;
  try {
    const {areas,release,washington} = await import("./network-areas.js?v=8b43928429");
    if (!base.endsWith(release) || !Object.hasOwn(areas,state)) return null;
    if (!cache.has(state)) cache.set(state,loadState(areas[state]));
    const {names,indices,counts,totals} = await cache.get(state);
    const fips = state==="WA" && washington[county] || county;
    const column = Object.keys(names).sort().indexOf(fips);
    return (payer,index) => {
      const group = indices[payer]?.[index];
      const local = counts[group]?.[column] || 0;
      const statewide = totals[group] || 0;
      const n = local || statewide;
      const label = n ? (local ? names[fips] : state+" statewide")+" · "+
        n.toLocaleString("en-US")+" billing location"+(n===1?"":"s") :
        "No negotiated rates found in "+state;
      return {local,statewide,label};
    };
  } catch {
    cache.delete(state);
    return null;
  }
}

// Within a geographic tier, keep exact name matches first. Volume here
// measures breadth, independent of code, number of filings or price level.
export function rankNetworks(a,b) {
  return Number(!!b.area?.local)-Number(!!a.area?.local) ||
    Number(!!b.area?.statewide)-Number(!!a.area?.statewide) ||
    Number(!!b.exact)-Number(!!a.exact) ||
    (b.area?.local||0)-(a.area?.local||0) ||
    (b.area?.statewide||0)-(a.area?.statewide||0);
}
