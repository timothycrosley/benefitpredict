import {policyCases,ledgerCases} from "./household.mjs";
import {readFileSync} from 'node:fs';
import {costShare, premiumFor, annualTotal} from '../../site/app/engine.js';
export const seed = 20261224;
export function* vectors(suite) {
  if (['all','golden'].includes(suite)) {
    for (const line of readFileSync(new URL('golden.jsonl',import.meta.url),'utf8').trim().split('\n')) yield JSON.parse(line);
  }
  if (['all','household'].includes(suite)) { yield* policyCases(); yield* ledgerCases(); }
  if (!['all','synthetic'].includes(suite)) return;
  let state = seed;
  const n = max => Math.floor(((state = (Math.imul(state,1664525)+1013904223)>>>0)/2**32)*max);
  const cents = v => Math.round(v*100);
  const make = (id, operation, input, expected) => ({id, request:{schema_version:1,operation,input}, expected});
  for (let i=0;i<80000;i++) {
    const max = [101, 10001, 500001, 100000000][i%4];
    const allowed=n(max), remaining=n(max), room=n(max), deductible=!!n(2);
    const terms = n(2) ? {copay_cents:n(50001),days:1+n(12)} : {coinsurance:[0,.05,.1,.15,.2,.25,.3,.33,.5,1,n(10001)/10000][n(11)]};
    const s=costShare({allowed:allowed/100,remaining:remaining/100,room:room/100,deductible,days:terms.days,
      copay:terms.copay_cents==null?null:terms.copay_cents/100,coins:terms.coinsurance});
    const owe=cents(s.owe), ded=cents(s.deductible);
    yield make('share-'+i,'cost_share',{allowed_cents:allowed,remaining_cents:remaining,room_cents:room,deductible,...terms},
      {result:{deductible_cents:ded,owe_cents:owe,plan_pays_cents:allowed-owe,
        copay_cents:terms.copay_cents==null?0:owe-ded,coinsurance_cents:terms.copay_cents==null?owe-ded:0,limited:s.limited}});
  }
  for (let i=0;i<15000;i++) {
    const length=[1,8,47,51,51][i%5],tier=length===8?n(8):0;
    const ages=Array.from({length:length===1||length===47?1:1+n(10)},()=>n(121));
    const band=Array.from({length},()=>n(20)?n(300000):null);
    const value=premiumFor(band,ages,tier);
    yield make('premium-'+i,'premium_for',{ages,premiums_cents:band,tier},
      value==null?{error:{code:'missing_price'}}:{result:{monthly_cents:value}});
  }
  for (let i=0;i<5000;i++){
    const monthly_cents=n(1000000), care_cents=n(10000000), months=1+n(12);
    yield make('total-'+i,'annual_total',{monthly_cents,care_cents,months},{result:{total_cents:annualTotal(monthly_cents,care_cents/100,months)}});
  }
}
