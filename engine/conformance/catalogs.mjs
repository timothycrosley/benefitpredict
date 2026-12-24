// Read only approved public website fixtures. No ingestion or network calls.
import {existsSync, readFileSync, readdirSync} from 'node:fs';
import {fromNational,fromWashington,localPlans} from '../js/markets.mjs';
import {premiumFor} from '../../site/app/engine.js';
import {estimateCare} from '../../site/us/compare.mjs';
import {claim,newYear,fullPremium} from '../../site/wa/king/engine.js';
const read = path => JSON.parse(readFileSync(path,'utf8'));
const root='site/us/data';
export function* markets(){
  const wa=fromWashington({county:'53033',book:read('build/wa-site-r2/WA/king/data/plans.json'),revision:'fixture:wa-king'});
  for(const year of [2026,2027])yield localPlans(wa,{county:'53033',year});
  for(const file of readdirSync(root).filter(f=>/^[A-Z]{2}\.json$/.test(f)).sort()){
    const state=file.slice(0,2);
    const counties=read(root+'/'+file);
    for(const extra of [false,true]){
      const keyFor=c=>extra?state+'27/'+c:state+'/'+counties[c][2];
      const county=Object.keys(counties).find(c=>existsSync(root+'/'+keyFor(c)+'.json'));
      if(!county){if(extra) continue;throw Error('No book for '+state)}
      const key=keyFor(county),catalog=read(root+'/'+key+'.json');
      const year=catalog.year;
      const area=catalog.areas??counties[county][1];
      const zip=catalog.plans.find(p=>p.zips?.length)?.zips[0]??(typeof area==='string'?undefined:Object.keys(area)[0].padEnd(5,'0'));
      const book={state,counties,base_year:extra?2026:year,catalogs:{[key]:catalog}};
      yield {...localPlans(fromNational({book,revision:'fixture:'+key}),{county,year,zip}),...(zip?{zip}:{})};
    }
  }
}

const cents=v=>Math.round(v*100);
export function* realCases(){
  for(const market of markets()){
    const {plans,zip,...context}=market;
    const wa=market.state==='WA';
    let compared=0,missing=0,unknown=0;
    const bands=new Set();
    for(const plan of plans){
      const {id,benefits,details,premiums_cents:band}=plan;
      const age=28;
      const household={ages:[age],zip_code:zip};
      const premium=wa&&band?cents(fullPremium({premiums:band.map(n=>n/100)},[age])):premiumFor(band,[age]);
      if(premium==null)missing++;else bands.add(band.length);
      const care=[{service:'pcp',count:4,allowed_cents:15000},{service:'specialist',count:2,allowed_cents:25000}];
      const items=care.flatMap(({count,service,allowed_cents})=>Array.from({length:count},()=>({service:service==='pcp'?'Primary care':'Specialist',allowed:allowed_cents/100})));
      let parts;
      if(wa){
        const year=newYear(benefits);
        parts=items.map(item=>claim(benefits,year,item.service==='Primary care'?'pcp':'specialist',item.allowed));
      }else if(details.ded&&details.max&&benefits){
        parts=estimateCare({...details,benefits},items)?.parts;
      }
      const result={id,gross_monthly_cents:premium,monthly_premium_cents:premium,policy_version:market.year+'.1',assistance:{status:'not_requested'}};
      if(parts){
        const care_cents=parts.reduce((sum,p)=>sum+cents(p.owe),0);
        Object.assign(result,{care_cents,annual_cost_cents:premium==null?null:premium*12+care_cents,
          status:premium==null?'incomplete':'complete',
          breakdown:parts.map(p=>({owe_cents:cents(p.owe),payment:{deductible_credit_cents:cents(p.deductible)}}))});
        compared++;
      }else{
        Object.assign(result,{annual_cost_cents:null,status:'incomplete'});unknown++;
      }
      yield {id:[market.state,market.year,id].join('/'),request:{schema_version:1,operation:'estimate',input:{...context,plans:[plan],plan_id:id,household,care}},expected:{result}};
    }
    console.error(JSON.stringify({market:market.state,year:market.year,county:market.county,plans:plans.length,compared,missing,unknown,bands:[...bands]}));
  }
}
