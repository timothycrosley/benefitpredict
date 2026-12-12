// Each pair identifies the Washington policy booklet and PDF page for this plan year.
const regence = {
  "2026:87718WA2170004": ["WMW30903", 89],
  "2026:87718WA2170013": ["WMW30921", 90],
  "2026:87718WA2170014": ["WMW30927", 91],
  "2026:87718WA2170015": ["WMW30933", 90],
  "2026:87718WA2170026": ["WMW30900", 91],
  "2026:87718WA2170027": ["WMW30924", 90],
  "2027:87718WA2170004": ["WMW30942", 89],
  "2027:87718WA2170013": ["WMW30958", 89],
  "2027:87718WA2170014": ["WMW30964", 90],
  "2027:87718WA2170015": ["WMW30970", 89],
  "2027:87718WA2170027": ["WMW30961", 89],
  "2027:87718WA2170028": ["WMW30973", 89],
};

const programs = {
  ambetter: {
    name: "My Health Pays", estimate: 500, minAge: 18,
    detail: "Ambetter says members who qualify for and complete all activities can earn $500 or more. We use $500 for checkups, screenings and online challenges combined. We count adults only because activities vary by age. Funds expire when coverage ends.",
    source: "https://www.ambetterhealth.com/en/wa/programs-savings/my-health-pays/",
  },
  uhc: {
    name: "Health Perks", maximum: 275, minAge: 18,
    detail: "Members 18 and older can earn prepaid card rewards for account setup (including AutoPay, paperless communications and texts), a health assessment, videos, a flu shot and a primary care visit. Check deadlines and enrollment requirements.",
    source: "https://www.uhc.com/news-articles/benefits-and-coverage/earn-reward-with-aca-marketplace-plan",
  },
  molina: {
    name: "Molina Healthy Rewards", maximum: 100, minAge: 18,
    detail: "Members 18 and older can earn a gift card by completing a health assessment and an annual wellness visit.",
    source: "https://myhealthinhand.molinahealthcare.com/marketplace/wa/en-us/Members/Members-Resources/Molina-Healthy-Rewards.aspx",
  },
  chpw: {
    name: "MemberFirst", maximum: 125, minAge: 21, topic: "screening",
    detail: "CHPW offers $50 for cervical screening from age 21. From age 40 it also offers $50 for breast screening and $25 for colorectal screening. Each qualifying screening can earn one gift card per year. Only count screenings recommended for you.",
    source: "https://individualandfamily.chpw.org/member-center/memberfirst-rewards/",
    amount: age => age >= 40 ? 125 : 50,
  },
};

export function rewardProgram(plan, year) {
  if (![2026, 2027].includes(year) || !plan.drugs?.endsWith("@" + year)) return null;
  const policy = regence[year + ":" + plan.id];
  if (plan.carrier === "regence" && policy) {
    return {
      name: "Regence Empower", maximum: 100, minAge: 13,
      detail: (year === 2027 ? "The booklet calls this the Well-Being Program. " : "") +
        "The policyholder and enrolled spouse or partner can earn up to $100 each in gift cards for wellness activities. Other dependents age 13 or older can earn up to $25 each. We assume the two oldest adults are the policyholder and partner.",
      source: `https://apis.regence.com/v1/publicdocuments/sales/individual/productId/${policy[0]}/docType/OM/pdf?brand=blu#page=${policy[1]}`,
      amount: (age, index) => age >= 18 && index < 2 ? 100 : 25,
    };
  }
  if (plan.carrier === "chpw" && !plan.name.startsWith("Cascade Select ")) return null;
  return programs[plan.carrier] ?? null;
}

// Use a published amount first, then the fallback for programs with no clear amount.
export const rewardLimit = program => program.maximum ?? program.estimate ?? 100;

export function annualReward(program, ages) {
  if (!program) return 0;
  return ages.filter(age => age >= program.minAge).sort((a, b) => b - a)
    .reduce((sum, age, i) => sum + (program.amount?.(age, i) ?? rewardLimit(program)), 0);
}
