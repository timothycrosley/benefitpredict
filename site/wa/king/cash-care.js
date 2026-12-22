import {coverage} from './engine.js?v=05c68bf98b';
import {paService} from './apple-plan.js?v=00d2fc8ec6';
import {chpwApproval} from './authorizations.js?v=62027d1a50';

export function cashRule(selected, item, plan, applePlans, pdl) {
  if (!item || item.any_generic) return null;
  if (selected.kind === 'apple') {
    if (item.group === 'rx') {
      const code = pdl?.curated?.[item.id]?.[0];
      return ({c:'covered',p:'required',n:'out'})[code] || null;
    }
    const service = paService(item);
    const status = service && applePlans.priorAuth[service]?.[selected.id]?.status;
    return status === 'required' ? 'required' : status === 'not-required' ? 'no-pa' : null;
  }
  if (item.group !== 'rx') return chpwApproval(plan,selected.year,item) || null;
  const rule = coverage(plan,item);
  if (rule?.out) return 'out';
  return Number.isInteger(rule?.tier) ? (rule.pa ? 'required' : 'covered') : null;
}

export function cashFor(person, selected = person.selectedPlan) {
  if (person.coverage !== 'market' || !selected) return [];
  return (person.cashCare || []).filter(c=>c.kind===selected.kind && c.plan===selected.id &&
    (c.kind==='apple' || c.year===selected.year));
}

export function cleanCashCare(raw) {
  const result = [];
  if (!Array.isArray(raw)) return result;
  const valid = value => typeof value==='string' && value.length && value.length<=160;
  const seen = new Set();
  for (const c of raw) {
    if (!valid(c?.plan) || !valid(c.item)) continue;
    const {kind,plan,item} = c;
    const year = kind==='apple' ? null : c.year;
    if (kind!=='apple' && !(kind==='market' && [2026,2027].includes(year)) && !(kind==='wa' && year===2027)) continue;
    const key = JSON.stringify([kind,plan,year,item]);
    if (seen.has(key)) continue;
    seen.add(key);
    result.push({kind,plan,year,item});
  }
  return result;
}

// A missing listing or an ambiguous rule never establishes a gain.
export function cashChanges(person, before, after, oldPlan, nextPlan, personPlan) {
  const changes = [];
  const saved = new Set(cashFor(person).map(c=>c.item));
  // Planned, explicitly unlisted medicines already assume full payment.
  const planned = Object.keys(person.care || {}).filter(id=>person.care[id]>0);
  for (const id of new Set([...saved,...planned])) {
    const lookup = data => data.services.drugs.find(d=>d.id===id) ||
      data.services.services?.find(s=>s.id===id);
    const prev = lookup(before), next = lookup(after);
    if (!prev || !next || prev.group!==next.group) continue;
    if (next.group!=='rx' && paService(prev)!==paService(next)) continue;
    const old = cashRule(person.selectedPlan,prev,oldPlan,before.applePlans,before.apple);
    const current = cashRule(person.selectedPlan,next,nextPlan,after.applePlans,after.apple);
    if (saved.has(id) && old==='required' && ['covered','no-pa'].includes(current)) {
      changes.push({personPlan,name:next.name,kind:'approval-removed'});
    } else if (old==='out' && ['covered','required'].includes(current)) {
      changes.push({personPlan,name:next.name,kind:'now-covered',saved:saved.has(id),approval:current==='required'});
    }
  }
  return changes;
}
