import { progressFor } from './app/member-progress.js?v=80a4d1029c';
import * as engine from './wa/king/engine.js?v=82503d48a6';
import { familyStanding } from './wa/king/family.js?v=050f6d3559';
import { cleanProgress, personProgressForYear } from './wa/king/people.js?v=3ec325017c';
import { getProcedureInfo, guessBenefitRow } from './wa/king/code-lookup.js?v=cd3201b405';
import { estimateCare } from './us/compare.mjs';

// Use the calculator's billing categories. Its catch-all specialist default
// requires manual confirmation, especially for drugs and miscellaneous codes.
const categories = {
  specialist:'Specialist', urgent:'Urgent care', allergy:'Allergy testing',
  preventive:'Eligible preventive care', maternity:'Delivery and inpatient maternity care',
  facility:'Outpatient facility fee', pcp:'Primary care', lab:'Lab tests', imaging:'Imaging', xray:'X-rays',
  mental:'Outpatient mental health', er:'Emergency room', dme:'Medical equipment',
  pt:'Rehabilitative PT and OT', chiro:'Chiropractic care', acupuncture:'Acupuncture',
  surgery:'Outpatient surgery professional fee', inpatient:'Inpatient hospital stay',
};

export function benefitKey(code) {
  const mapped = getProcedureInfo(code)?.row;
  if (mapped) return mapped;
  const guess = guessBenefitRow(code);
  return guess === 'specialist' ? '' : guess;
}

export function memberTerms(person, selected, people, wa, tiers) {
  if (wa) {
    const year = selected.year || 2027;
    const others = people.filter(p => p && p !== person && (!p.coverage || p.coverage === 'market') &&
      p.selectedPlan?.kind === 'market' && p.selectedPlan.id === selected.id &&
      (p.selectedPlan.year || 2027) === year);
    const balances = [person,...others].map(p => cleanProgress(personProgressForYear(p,year)));
    return { csr:selected.csr, balances, age:person.age, tiers };
  }
  return {
    variant: selected.variant, progressByYear: person.progressByYear, year: selected.year,
    members: people.filter(p => p && (p.choice ? p.choice === 'market' : !(p.age >= 65))).length,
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
  const choices = design ? {
    ...categories, xray:'Imaging and diagnostic tests', imaging:'Advanced imaging',
    virtual:'Virtual visit', allergy:'Allergy care', maternity:'Maternity care',
    rx1:'Generic drug', rx2:'Preferred brand drug', rx3:'Non-preferred drug', rx4:'Specialty drug',
  } : categories;
  const options = Object.entries(choices).filter(([key,label]) => design ?
    key === 'preventive' || design.rules[key] : book?.benefits?.[label]);
  if (!design && book?.benefits) {
    const labels = new Set(Object.values(choices));
    for (const label of Object.keys(book.benefits)) {
      if (!labels.has(label)) options.push([label,label]);
    }
  }
  function estimate(code, price, override) {
    if (!code || !Number.isFinite(price) || price < 0) return null;
    const key = override || benefitKey(code);
    const service = choices[key] || (book?.benefits?.[key] && key);
    if (!service) return null;
    if (design && (key === 'preventive' || design.rules[key])) {
      const year = engine.newYear(design, progress);
      const [result] = engine.visit(design, year, {benefit:key, preventive:key === 'preventive'}, price);
      if (result.why === 'visitLimit') return {service, owe:price, limit:true};
      return { service, owe:result.owe, deductible:result.deductible };
    }
    if (!book?.benefits || !book.ded || !book.max || book.missingReduction) return null;
    if (book.limits?.[service]?.excluded || book.benefits[service] === 'Not covered')
      return { service, owe:price, excluded:true };
    if (!book.benefits[service]) return null;
    const balance = progressFor(terms, terms.year, book, service);
    const paid = balance.paid ?? 0;
    if (balance.independent && paid && balance.met == null) return null;
    const met = balance.met ?? paid;
    const result = estimateCare(book,[{service,allowed:price}],met,paid,members,balance.prior);
    return result && { service, paid, met, owe:result.owe, deductible:result.parts[0].deductible };
  }
  // A calculator item may represent a bundle or a fill. Its total must
  // stay separate from the explorer's individual billing-unit distribution.
  function visit(item, facility) {
    if (!design) return null;
    const network = plan.net || plan.carrier;
    const price = engine.priceFor(item,network);
    if (!Number.isFinite(price)) return null;
    const tier = terms.tiers?.[plan.year + ':' + plan.id + ':' + item.id];
    const source = item.group === 'rx' && [1,2,3,4].includes(tier) ?
      {...item, tierSet:true, benefit:'rx' + tier} : item;
    const used = engine.asListed(plan,source,false,{age:terms.age});
    const office = used.visitRow && used.visitPrice ? engine.priceFor({price:used.visitPrice},network) : 0;
    const fee = used.facility ? facility?.[used.facility]?.typical : 0;
    if (!Number.isFinite(fee) || office == null) return null;
    const claims = engine.visit(design,engine.newYear(design,progress),used,price,fee,0,office);
    return {allowed:engine.sum(claims,'allowed'), owe:engine.sum(claims,'owe'),
      deductible:engine.sum(claims,'deductible'), claims, found:used.found};
  }
  return {estimate, options, visit, paid:progress.paid || 0, met:design ? engine.newYear(design,progress).deductible : 0,
    family:balances.length > 1};
}
