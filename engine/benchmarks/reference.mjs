import {createInterface} from 'node:readline';
import {once} from 'node:events';
import {costShare} from '../../site/app/engine.js';
import {fullPremium,newYear,claim,canBuy} from '../../site/wa/king/engine.js';
function compare({plans,care}, {ages}){
  const rows=[];
  for(const plan of plans){
    if(!canBuy(plan,ages))continue;
    const premium=fullPremium({premiums:plan.premiums_cents.map(n=>n/100)},ages);
    const ledger=newYear(plan.benefits);
    const breakdown=care.map(e=>claim(plan.benefits,ledger,e.service,e.allowed_cents/100));
    const care_cents=Math.round(breakdown.reduce((sum,v)=>sum+v.owe,0)*100);
    rows.push({id:plan.id,monthly_premium_cents:Math.round(premium*100),care_cents,
      annual_cost_cents:Math.round(premium*100)*12+care_cents,breakdown});
  }
  return rows.sort((a,b)=>a.annual_cost_cents-b.annual_cost_cents||a.monthly_premium_cents-b.monthly_premium_cents||(a.id<b.id?-1:1));
}
function run({operation,input}){
  if(operation==='cost_share'){
    const s=costShare({allowed:input.allowed_cents/100,remaining:input.remaining_cents/100,room:input.room_cents/100,
      deductible:input.deductible,coins:input.coinsurance});
    return {owe_cents:Math.round(s.owe*100)};
  }
  return operation==='simulate'?input.households.map(h=>compare(input,h)):compare(input,input.household);
}
for await(const line of createInterface({input:process.stdin})){
  if(!process.stdout.write(JSON.stringify({result:run(JSON.parse(line))})+'\n'))await once(process.stdout,'drain');
}
