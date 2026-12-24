// Saved care belongs to one person. Never persist positional clinic or provider IDs.
import {createCodeReader, getProcedureInfo, parseCodeQuery} from './code-lookup.js?v=fcca0a6772';

const cents = amount => Math.round(amount * 100);
const valid = n => Number.isSafeInteger(n) && n > 0;
export const rateMoney = value => (value/100).toLocaleString('en-US',{style:'currency',currency:'USD'});
export const increased = (old, next) => valid(old) && valid(next) && next * 5 > old * 6;
export const changeText = (old,next) => {
  const pct = (next-old)*100/old;
  return (pct>0?'+':'') + pct.toLocaleString('en-US',{maximumFractionDigits:2}) + '%';
};
export const watchKey = w => JSON.stringify([w.year,w.plan,w.network,w.type,w.service,w.provider,w.unit]);
export function cleanWatches(list) {
  if (!Array.isArray(list)) return [];
  return list.filter(w=>w && [2026,2027].includes(w.year) &&
    ['plan','network','service','provider','label','unit'].every(k=>typeof w[k]==='string' && w[k]) &&
    (w.type==='clinic' || (w.type==='code' && parseCodeQuery(w.service)===w.service)) &&
    (valid(w.price) || w.price===null)).map(w=>({
      year:w.year,plan:w.plan,network:w.network,type:w.type,service:w.service,
      provider:w.provider,label:w.label,unit:w.unit,price:w.price,
      previous:valid(w.previous)?w.previous:null
    }));
}

// The curated service determines the billing period and bundle, not the map pin.
const serviceUnit = item => JSON.stringify([item.name,item.per,item.codes,item.quantity,item.units,item.bundle]);
export function clinicWatch(plan,year,item,provider,rate) {
  if (!rate || rate.est || rate.blueCard || !valid(cents(rate.price))) return null;
  return {type:'clinic',plan:plan.id,year,network:plan.net || plan.carrier,service:item.id,
    label:item.name,unit:serviceUnit(item),provider,price:cents(rate.price)};
}
export function codeWatch(plan,year,code,row) {
  if (!row || row.basis!=='negotiated' || !valid(cents(row.minPrice))) return null;
  const info = getProcedureInfo(code);
  const qualifiers = [info?.unit, info?.scope].filter(Boolean).join(', ');
  const label = info
    ? `${info.name}${qualifiers ? ` [${qualifiers}]` : ''} (${code})`
    : 'Billing code ' + code;
  return {type:'code',plan:plan.id,year,network:row.network,service:code,label,
    unit:JSON.stringify([row.city,row.basis,row.role,row.mode]),provider:row.name,price:cents(row.minPrice)};
}

// Restrict billing lookups to the completed local snapshot, even on release changes.
export function cachedCodes(cache,requests) {
  return createCodeReader({fetchImpl:async url=>{
    const path=new URL(url).pathname.split('/WA/')[1];
    const key=requests.find(r=>new URL(r.url).pathname.endsWith('/WA/'+path));
    if (!key) throw Error('Missing local code file');
    return cache.match(key);
  }});
}

export async function watchPrice(data,plan,watch,county) {
  if (watch.type==='code') {
    const result=await data.codes.lookup(county,plan.id,watch.year,watch.service);
    if (!result.found || result.network!==watch.network) return null;
    const matches=result.rows.filter(row=>row.name===watch.provider)
      .map(row=>codeWatch(plan,watch.year,watch.service,row))
      .filter(r=>r && watchKey(r)===watchKey(watch));
    return matches.length===1 ? matches[0].price : null;
  }
  const item=data.services.services.find(s=>s.id===watch.service);
  if (!item || serviceUnit(item)!==watch.unit || (plan.net||plan.carrier)!==watch.network) return null;
  const index=data.meta.carriers.findIndex(c=>c.id===watch.network);
  if (index<0) return null;
  const prices=await data.clinicPrices();
  const matches=(prices[watch.service] || []).filter(row=>data.clinics[row[0]]?.n===watch.provider);
  if (matches.length!==1) return null;
  // A final BlueCard column and estimates from other carriers are never direct rates.
  const row=matches[0];
  const price=cents(row[index+1]);
  return index+1 < row.length-1 && valid(price) ? price : null;
}

export async function compareWatches(before,after,oldPlan,newPlan,person,county,personPlan,report) {
  const selected=person.selectedPlan;
  for (const w of person.savedCare || []) {
    if (w.plan!==selected.id || w.year!==selected.year) continue;
    const prior=await watchPrice(before,oldPlan,w,county);
    const current=await watchPrice(after,newPlan,w,county);
    if (prior) report.checked++;
    const name=w.label+' · '+w.provider;
    if (prior && !current) report.changes.push({personPlan,name,kind:'missing-price'});
    else if (increased(prior,current)) report.changes.push({personPlan,name,kind:'price',prior,current});
    // Stage changes until the new cache is committed. Never use a stale saved
    // price to bridge a missing release or generate a second alert.
    if (current!==w.price || prior!==current) {
      report.prices.push({person:person.id,key:watchKey(w),price:current,previous:prior});
    }
  }
}
