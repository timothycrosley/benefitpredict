import {canBuy, financialHelp, netPremium, fullPremium, designFor, simulate} from "./king/engine.js";

export const insurers = {
  ambetter:"Ambetter", asuris:"Asuris Northwest Health", bridgespan:"BridgeSpan", chpw:"Community Health Plan of Washington",
  kaiser:"Kaiser Permanente Washington", kaiser_nw:"Kaiser Permanente Northwest",
  lifewise:"LifeWise", molina:"Molina", premera:"Premera", providence:"Providence Health Plan", regence:"Regence BlueShield",
  regence_or:"Regence BlueCross BlueShield of Oregon", uhc:"UnitedHealthcare", wellpoint:"Wellpoint"
};

export const services = {
  pcp:"Primary care", specialist:"Specialist", mental:"Mental health", urgent:"Urgent care",
  lab:"Lab test", imaging:"MRI or CT scan", surgery:"Outpatient surgery", facility:"Outpatient facility fee"
};

// Always compute the benchmark from the unfiltered county market. An absent
// benefit record can still supply a valid premium, never a zero-cost visit.
export function compareCounty(filings, benefits, county, household, basket = []) {
  const market = filings.counties[county];
  if (!market?.length || filings.year !== 2027 || benefits.year !== filings.year)
    throw Error("County or year mismatch");
  const help = financialHelp(market, household);
  const count = id => basket.reduce((sum,line)=>sum+(line.item.id===id ? line.qty : 0),0);
  const missingFacility = count("surgery") > count("facility");
  const rows = [];
  for (const plan of market) {
    if (!canBuy(plan, help.ages)) continue;
    const info = benefits.plans[plan.id] || {};
    const state_aid = !plan.offExchange && plan.standard && ["Silver","Gold"].includes(plan.metal) && plan.carrier !== "wellpoint";
    const full = fullPremium(plan, help.ages);
    const monthly = netPremium({...plan,state_aid}, help.ages, help);
    const silver = !plan.offExchange && plan.metal === "Silver" && help.csr;
    const design = info.design && (!silver || ["standard","limits"].includes(info.csr))
      ? designFor(info, benefits.designs, silver) : null;
    // Kaiser NW Gold 0 includes the surgeon in the facility charge.
    const needsFacility = ["23371WA1760003","23371WA1770003"].includes(plan.id) && missingFacility;
    const run = !needsFacility && design && basket.length && basket.every(({item})=>design.rules[item.benefit])
      ? simulate(plan,design,basket,{ages:help.ages}) : null;
    const total = basket.length && !run ? null : Math.round((monthly * 12 + (run?.owe ?? 0)) * 100) / 100;
    rows.push({plan, info, design, monthly, full, total, run, needsFacility,
      stateSavings: state_aid && monthly < Math.max(0,full-help.credit)-0.005, silver});
  }
  return {rows, help};
}
