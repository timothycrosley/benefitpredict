import {pathToFileURL} from "node:url";
// Synthetic inputs run through the production JavaScript calculations.
// Return compact expected values, never generated snapshots in source control.
import { federal2027, applySavings, premiumFor, povertyGuideline } from '../../../site/us/compare.mjs';
import { financialHelp, netPremium, designFor } from '../../../site/wa/king/engine.js';
import levels from '../../../site/us/eligibility-data.mjs';
import { familyGuide } from '../../../site/us/eligibility.mjs';

const plans = [
  ['Silver', 60321, 0.965, true],
  ['Bronze', 34011, 0.8, false],
  ['Silver', 50002, 1, false],
  ['Catastrophic', 36188, 0.95, false],
  ['Gold', 81000, 0.972, true],
  ['Silver', 59540, 1, false],
].map(([metal, base, ehb, state_aid]) => ({
  metal,
  premiums_cents: Array.from({length: 51}, (_, i) => base + i * 107),
  standard: true,
  benefits: { marker: 'base' },
  details: {
    ded: [1000], max: [4000], ehb, state_aid,
    ...(metal === 'Silver' && {
      variants: Object.fromEntries(['04','05','06'].map(id => [id,{ benefits:{marker:id} }])),
      csr: 'standard',
      csr_designs: Object.fromEntries(['73','87','94'].map(id => [id,{marker:id}])),
    }),
  },
}));
const waPlans = plans.map(p => ({...p, ...p.details, premiums:p.premiums_cents.map(v => v / 100), design:'base'}));
const designs = {base:{marker:'base'},silver73:{marker:'73'},silver87:{marker:'87'},silver94:{marker:'94'}};
const cases = [];
function sample(state, h) {
  const {ages, income_cents, size = ages.length} = h;
  const income = income_cents / 100;
  if (state === 'WA') {
    const a = financialHelp(waPlans, {ages, size, income, pregnancies:h.pregnancies, employer:h.employer,
      noFederal:h.no_federal, medicareClear:h.medicare_clear});
    const blocked = a.seniorCheck || a.medicareCheck || a.nobodyLeft || (a.medicaid && !h.no_federal && !h.employer);
    cases.push({state,h, shoppers:a.ages, kids:a.kids, pregnant:a.pregnantCount, blocked:!!blocked,
      federal:Math.round(a.credit*100), local:a.stateAid*100, variant:a.csr,
      net:waPlans.map(plan => [Math.round(100*netPremium(plan,a.ages,a)),designFor(plan,designs,a.csr).marker])});
  } else {
    const rows = plans.map(plan => ({plan:{...plan,...plan.details},premium:premiumFor(plan.premiums_cents,ages)}));
    const a = federal2027(rows,state,size,income,ages) ?? {credit:0,variant:null};
    cases.push({state,h,shoppers:ages,federal:a.credit,local:a.stateCredit ?? 0,variant:a.variant,
      net:rows.map(row => {
        const {premium, plan} = applySavings(row,a,-1);
        return [premium,plan.benefits.marker];
      })});
  }
}
for (const state of Object.keys(levels)) {
  if (['NY','CO','DC','OR'].includes(state)) continue;
  for (const fpl of [100,133,138,150,200,250,300,400]) {
    for (const delta of [-1,0,1]) sample(state,{ages:[37],income_cents:povertyGuideline(state,1)*fpl+delta});
  }
}
for (const age of [17,18,32,33,34,35,36,37,38]) {
  for (const size of [1,2]) sample('MD',{ages:[age],size,income_cents:povertyGuideline('MD',size)*248});
}
for (const h of [
  {ages:[40,40,7],pregnancies:[{age:40}]},
  {ages:[19,40,40],pregnancies:[{age:40,ended:true},{age:40}]},
  {ages:[65,6],medicare_clear:true}, {ages:[65]}, {ages:[4]}, {ages:[27,20,18],employer:true},
  {ages:[24,30,18],no_federal:true}, {ages:[19,19,19,19],size:5}, {ages:[39,6,14,18,20]},
]) {
  for (const fpl of [100,138,140,198,210,215,240,250,317,318,400]) {
    sample('WA',{...h,income_cents:povertyGuideline('WA',h.size ?? h.ages.length)*fpl});
  }
}
const guide = familyGuide('CA',1,20000,0);
const normalized = familyGuide('CA',1,20000/12,0);
export {plans,cases};
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.stdout.write(JSON.stringify({plans,cases,levels,guide,normalized}));
}
