import * as engine from './wa/king/engine.js?v=82503d48a6';
import { familyStanding } from './wa/king/family.js?v=050f6d3559';
import { cleanProgress, personProgressForYear } from './wa/king/people.js?v=3ec325017c';
import { guessBenefitRow } from './wa/king/code-lookup.js?v=cd3201b405';
import { estimateCare } from './us/compare.mjs';

// Use the calculator's billing categories. Its catch-all specialist default
// requires manual confirmation, especially for drugs and miscellaneous codes.
const categories = {
  pcp:'Primary care', lab:'Lab tests', imaging:'Imaging', xray:'X-rays',
  mental:'Outpatient mental health', er:'Emergency room', dme:'Medical equipment',
  pt:'Rehabilitative PT and OT', chiro:'Chiropractic care', acupuncture:'Acupuncture',
  surgery:'Outpatient surgery professional fee', inpatient:'Inpatient hospital stay',
};

export function memberTerms(person, selected, people, wa) {
  if (wa) {
    const year = selected.year || 2027;
    const others = people.filter(p => p && p !== person && (!p.coverage || p.coverage === 'market') &&
      p.selectedPlan?.kind === 'market' && p.selectedPlan.id === selected.id &&
      (p.selectedPlan.year || 2027) === year);
    const balances = [person,...others].map(p => cleanProgress(personProgressForYear(p,year)));
    return { csr:selected.csr, balances };
  }
  return {
    variant: selected.variant,
    members: people.filter(p => p && (!p.choice || p.choice === 'market')).length,
  };
}

// Each price is an alternative for the same billing unit. Pricing a second
// provider must never consume the first provider's deductible or visit credit.
export function planShare(plan, terms = {}) {
  const { balances = [{}], members = 1, variant, csr } = terms;
  const progress = balances[0];
  const base = plan.designs && engine.designFor(plan, plan.designs, csr);
  const design = base && familyStanding(base, balances, 0, engine).effectiveDesign;
  const benefits = variant ? plan.variants?.[variant] : plan;
  const book = variant && benefits ? {...plan, ...benefits} : benefits;
  function estimate(code, price) {
    if (!code || !Number.isFinite(price) || price < 0) return null;
    const key = guessBenefitRow(code);
    const service = categories[key];
    if (!service) return null;
    if (design?.rules?.[key]) {
      const year = engine.newYear(design, progress);
      const result = engine.claim(design, year, key, price);
      return { service, owe:result.owe, deductible:result.deductible };
    }
    if (!book?.benefits || !book.ded || !book.max || book.missingReduction) return null;
    if (book.limits?.[service]?.excluded || book.benefits[service] === 'Not covered')
      return { service, owe:price, excluded:true };
    if (!book.benefits[service]) return null;
    const result = estimateCare(book,[{service,allowed:price}],0,0,members);
    return result && { service, owe:result.owe, deductible:result.parts[0].deductible };
  }
  return {estimate, paid:progress.paid || 0, met:design ? engine.newYear(design,progress).deductible : 0,
    family:balances.length > 1};
}
