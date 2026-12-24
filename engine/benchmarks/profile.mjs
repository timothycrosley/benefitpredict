import {readFileSync} from 'node:fs';
import {markets} from '../conformance/catalogs.mjs';
const w=JSON.parse(readFileSync(new URL('workloads.json',import.meta.url)));
const start=performance.now();
const market=[...takeTwo()][1];
function* takeTwo(){const m=markets();yield m.next().value;yield m.next().value}
console.error('Reading and normalizing two local WA catalogs (ms)',performance.now()-start);
const [lo,hi]=w.age_cycle;
console.log(JSON.stringify({schema_version:1,operation:'simulate',input:{...market,
  plans:market.plans.filter(p=>p.id===w.plan_id),care:w.care,
  households:Array.from({length:w.chunk},(_,i)=>({ages:[lo+i%(hi-lo+1),36,i%18]}))}}));
