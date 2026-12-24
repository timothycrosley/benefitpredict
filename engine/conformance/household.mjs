import {cases,plans} from '../contract/tests/assistance-reference.mjs';
import {premiumFor} from '../../site/app/engine.js';
import {readFileSync} from 'node:fs';

// Check the selected Silver quote with the full benchmark market present.
export function* policyCases(){
  const offerings=plans.map((p,i)=>({...p,id:String(i),name:'Example '+i,carrier:'Test'}));
  const counties=new Map([['WA','53033']]);
  for(const [i,c] of cases.entries()){
    if(!counties.has(c.state)){
      const src=new URL('../../site/us/data/'+c.state+'.json',import.meta.url);
      counties.set(c.state,Object.keys(JSON.parse(readFileSync(src)))[0]);
    }
    const input={state:c.state,county:counties.get(c.state),year:2027,revision:'synthetic-v1',
      household:c.h,plans:offerings,plan_id:'0'};
    const result=c.blocked?{
      status:'incomplete',annual_cost_cents:null,assistance:{status:'screening_only',credit_cents:null}
    }:{
      status:'complete',annual_cost_cents:12*c.net[0][0],monthly_premium_cents:c.net[0][0],
      subsidy_cents:premiumFor(plans[0].premiums_cents,c.shoppers)-c.net[0][0],
      assistance:{credit_cents:c.federal,state_credit_cents:c.local,variant:c.variant??null}
    };
    yield {id:'aid-'+c.state+'-'+i,request:{schema_version:1,operation:'estimate',input},expected:{result}};
  }
}

export function* ledgerCases(){
  const plan={id:'A',name:'Synthetic',metal:'Gold',carrier:'Fixture',premiums_cents:Array(51).fill(1000),
    benefits:{deductible:100,oop_max:200,rx_deductible:10,family:{deductible:150,oop:300,rxDeductible:20},
      rules:{pcp:{coins:.2,ded:true},rx1:{copay:5,ded:true}}},details:{}};
  const input={state:'WA',county:'53033',year:2027,revision:'synthetic-v1',plans:[plan],
    care:[{service:'pcp',allowed_cents:20000},{service:'rx1',member:1,allowed_cents:5000}],
    households:[{ages:[40,4],months:2},{ages:[40,4],months:1,prior:[{paid_cents:20000,deductible_cents:10000},{}]}]};
  // $120 and $15 + 2 x $20. Second run starts with exhausted individual room.
  const result=[[{annual_cost_cents:17500,care_cents:13500,status:'complete',breakdown:[
    {owe_cents:12000,payment:{deductible_cents:10000,coinsurance_cents:2000},family_remaining:{room_cents:[18000]}},
    {owe_cents:1500,payment:{copay_cents:500},member_remaining:{deductible_cents:[10000,0]},family_remaining:{room_cents:[16500],deductible_cents:[5000,1000]}}
  ]}],[{annual_cost_cents:3500,care_cents:1500,status:'complete',breakdown:[
    {owe_cents:0,payment:{limited:true}}, {owe_cents:1500,family_remaining:{room_cents:[8500]}}
  ]}]];
  yield {id:'embedded-batch',request:{schema_version:1,operation:'simulate',input},expected:{result}};
  const {households,...market}=input;
  const rank={...market,household:households[0],care:[{service:'pcp'}]};
  yield {id:'unpriced',request:{schema_version:1,operation:'rank_plans',input:rank},
    expected:{result:[{status:'incomplete',care_cents:null,annual_cost_cents:null,issues:[{code:'missing_price'}]}]}};
  yield {id:'mixed-market',request:{schema_version:1,operation:'rank_plans',input:{...rank,county:'11001'}},
    expected:{error:{code:'invalid_input'}}};
}
