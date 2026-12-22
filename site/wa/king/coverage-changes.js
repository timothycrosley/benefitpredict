import {cashChanges} from './cash-care.js?v=5faa99f672';
// Read both directories from completed county caches. Never compare current
// selections against saved membership bits or infer coverage from a rate.
import { applePlan } from './apple-plan.js?v=00d2fc8ec6';
import { coverage } from './engine.js?v=05c68bf98b';
import { listed, storeKey } from './pharmacies.js?v=2eb709a13c';
import { personLabel } from './people.js?v=547957fb8b';

import {cachedCodes,compareWatches} from './saved-care.js?v=9dd965b9ed';

export async function snapshot(cache,slug) {
  const requests = await cache.keys();
  const read = async path => {
    const key = requests.find(r => new URL(r.url).pathname.endsWith('/WA/'+path+'.json'));
    if (!key) throw Error('Incomplete county download');
    return (await cache.match(key)).json();
  };
  const result = {};
  for (const name of ['plans','services','meta','doctors','clinics','pharmacies']) {
    result[name] = await read(slug+'/data/'+name);
  }
  result.extra = await read('data/off-exchange');
  result.apple = await read('apple-health/pdl');
  result.applePlans = await read('apple-health/plans');
  let prices;
  result.clinicPrices = () => prices ??= read(slug+'/data/clinic-prices');
  result.codes = cachedCodes(cache,requests);
  return result;
}

function directory(data, selected, county) {
  const {id,year} = selected;
  const plan = data.plans[year]?.plans.find(p=>p.id===id) ||
    data.extra[year]?.plans.find(p=>p.id===id && Object.values(p.areas || {}).some(area=>area.counties.includes(county)));
  if (!plan) return null;
  const index = data.meta.carriers.findIndex(c=>c.id===(plan.net || plan.carrier));
  function direct(bits) {
    return index>=0 && Number.isInteger(bits) && Boolean(bits & (1<<index));
  }
  function provider(k) {
    if (k.pharmacy) {
      const shop = data.pharmacies.rows.find(s=>storeKey(s)===k.pharmacy);
      return {match:!!shop && listed(data.pharmacies,shop,plan,year),name:shop?.name};
    }
    if (k.npi) {
      const doctor = data.doctors.doctors.find(d=>d[0]===k.npi);
      return {match:direct(doctor?.[3]),name:doctor?.[1]};
    }
    const clinic = data.clinics.find(c=>c.n===k.clinic);
    return {match:direct(clinic?.in),name:clinic?.n};
  }
  return {plan,index,provider};
}

export function coverageChanges(before,after,people,county,singleId) {
  const changes = [];
  let checked = 0;
  for (const [i,person] of people.entries()) {
    if (singleId && person.id!==singleId) continue;
    const selected = person.selectedPlan;
    if (!selected || person.coverage !== 'market') continue;
    const apple = selected.kind==='apple';
    const old = !apple && directory(before,selected,county);
    const next = !apple && directory(after,selected,county);
    if (!apple && (!old || !next || old.plan.carrier!==next.plan.carrier)) continue;
    if (apple && (!applePlan(before.applePlans,county,selected.id) || !applePlan(after.applePlans,county,selected.id))) continue;
    const personPlan = personLabel(person,i)+' · '+(apple ? 'Apple Health' : selected.year+' '+next.plan.name);
    changes.push(...cashChanges(person,before,after,old?.plan,next?.plan,personPlan));
    for (const [id,qty] of Object.entries(person.care || {})) {
      if (!(qty>0)) continue;
      const prevItem = before.services.drugs.find(d=>d.id===id);
      const newItem = after.services.drugs.find(d=>d.id===id);
      if (!prevItem || !newItem || prevItem.any_generic || newItem.any_generic) continue;
      if (apple) {
        const prior = before.apple.curated[id]?.[0], current = after.apple.curated[id]?.[0];
        if (!['c','p'].includes(prior) || !['c','p','n'].includes(current)) continue;
        checked++;
        if (current!=='n') continue;
      } else {
        const prior = coverage(old.plan,prevItem), current = coverage(next.plan,newItem);
        if (!Number.isInteger(prior?.tier) || !(Number.isInteger(current?.tier) || current?.out)) continue;
        checked++;
        if (!current.out) continue;
      }
      changes.push({personPlan,kind:'medicine',name:prevItem.name});
    }
    if (apple) continue;
    for (const k of person.keep || []) {
      if (k.pharmacy) {
        if (!after.pharmacies.rows.some(shop=>listed(after.pharmacies,shop,next.plan,selected.year))) continue;
      } else {
        if (old.index<0 || next.index<0 || !(k.npi ? after.doctors.doctors : after.clinics).length) continue;
      }
      const prior = old.provider(k);
      if (!prior.match) continue;
      checked++;
      if (!next.provider(k).match) changes.push({personPlan,kind:k.pharmacy?'pharmacy':'provider',name:prior.name});
    }
  }
  return {changes,checked};
}

export async function reviewDownload(before,after,people,county,singleId) {
  const report = coverageChanges(before,after,people,county,singleId);
  report.prices = [];
  for (const [i,person] of people.entries()) {
    if ((singleId && person.id!==singleId) || !person.savedCare?.length) continue;
    const selected=person.selectedPlan;
    if (person.coverage!=='market' || selected?.kind!=='market') continue;
    const old=directory(before,selected,county), next=directory(after,selected,county);
    if (!old || !next || old.plan.carrier!==next.plan.carrier) continue;
    const personPlan=personLabel(person,i)+' · '+selected.year+' '+next.plan.name;
    await compareWatches(before,after,old.plan,next.plan,person,county,personPlan,report);
  }
  return report;
}
