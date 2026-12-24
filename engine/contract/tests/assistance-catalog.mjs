// Exercise actual released rating areas and CSR schedules. Only the financial
// subset crosses the process boundary, no names, service codes or descriptions.
import { readFileSync } from 'node:fs';
import { localPlans, federal2027, hasSupplement, applySavings } from '../../../site/us/compare.mjs';
import { financialHelp, netPremium, designFor } from '../../../site/wa/king/engine.js';

const load = path => JSON.parse(readFileSync(new URL('../../../'+path, import.meta.url)));
const markets = [];
const ages = [34];
const income = 30000;
for (const [state,county,zip] of [
  ['MD','24001'],['VT','50001'],['RI','44001'],['CA','06059','90620'],
  ['TX','48201'],['AK','02020','99501'],['HI','15003'],['NJ','34029'],['GA','13147'],['FL','12011'],
]) {
  const [,defaultArea,key] = load('site/us/data/'+state+'.json')[county];
  const catalog = load('site/us/data/'+state+(hasSupplement(state)?'27/'+county:'/'+key)+'.json');
  if (catalog.year !== 2027) throw Error('Unexpected plan year '+state);
  const area = catalog.areas || defaultArea;
  const code = typeof area === 'string' ? area : area[zip] ?? area[zip.slice(0,3)];
  const rows = localPlans(catalog.plans,area,zip || '',ages,-1);
  const a = federal2027(rows,state,ages.length,income,ages);
  if (!a) throw Error('No savings '+state);
  const schedules = ({ded,max}) => ({ded,max});
  const plans = rows.map(row => {
    const {metal,ehb,variants,unverifiedCSR,rates} = row.plan;
    const changes = Object.fromEntries(Object.entries(variants||{}).map(([id,v])=>[id,schedules(v)]));
    const {premium,plan} = applySavings(row,a,-1);
    return {metal,premiums_cents:rates[code],details:{ehb,variants:changes,unverifiedCSR,...schedules(row.plan)},
      expected:{premium,missing:!!plan.missingReduction,...schedules(plan)}};
  });
  markets.push({state,ages,income,plans,credit:a.credit,state_credit:a.stateCredit||0,variant:a.variant});
}
if (process.env.BENEFITPREDICT_TEST_WA_CATALOG === '1') {
  const {plans:wa,designs} = load('build/wa-site-r2/WA/king/data/plans.json')['2027'];
  const a = financialHelp(wa,{ages,income});
  const schedules = ({deductible,oop_max})=>({deductible,oop_max});
  const plans = wa.map(plan=>{
    const {metal,premiums,standard,offExchange,state_aid,csr,design}=plan;
    const csr_designs = {};
    for (const level of ['73','87','94']) {
      const reduced=designs[csr==='standard'?'silver'+level:design+'-'+level];
      if(reduced) csr_designs[level]=schedules(reduced);
    }
    return {metal,standard,premiums_cents:premiums?.map(n=>n==null?null:Math.round(100*n)),
      benefits:schedules(designs[design]),details:{offExchange,state_aid,csr,csr_designs},
      expected:{premium:Math.round(netPremium(plan,ages,a)*100),missing:csr==='unknown',
        ...schedules(designFor(plan,designs,a.csr))}};
  });
  markets.push({state:'WA',ages,income,plans,credit:Math.round(a.credit*100),state_credit:a.stateAid*100,variant:a.csr});
}
process.stdout.write(JSON.stringify(markets));
