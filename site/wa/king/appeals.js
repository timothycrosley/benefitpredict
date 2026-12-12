import { regencePage } from "./regence.js?v=c4bdce58c7";

// Member routes for Washington individual coverage. Provider disputes use different forms.
const routes = {
  kaiser_nw: {
    label: "Kaiser Northwest member support",
    url: "https://healthy.kaiserpermanente.org/oregon-washington/support",
    instructions: "Use the instructions in the denial notice or contact Northwest Member Services for the correct appeal form and deadline.",
  },
  regence_or: {
    label: "Regence member sign-in",
    url: "https://www.regence.com/",
    instructions: "Follow the appeal instructions on your denial notice. Ask Member Services about your specific Clark County plan.",
  },
  ambetter: {
    label: "Ambetter member forms",
    url: "https://www.ambetterhealth.com/en/wa/resources/handbooks-forms/",
    instructions: "Under Appeal Form, choose the standard form or the pharmacy form for a prescription denial.",
  },
  bridgespan: {
    label: "BridgeSpan member sign-in",
    url: "https://www.bridgespanhealth.com/member/contact-us/",
    instructions: "Sign in and select Appeals. If the claim is missing, call the number on your ID card for submission instructions.",
  },
  chpw: {
    label: "CHPW grievances and appeals",
    url: "https://individualandfamily.chpw.org/member-center/member-rights/grievances-appeals/",
    instructions: "Use the Individual & Family appeal instructions for a coverage decision. Use a grievance for a service complaint.",
  },
  kaiser: {
    label: "Kaiser Washington appeal form (PDF)",
    url: "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/forms/member-appeal-request-wa-en.pdf",
  },
  lifewise: {
    label: "LifeWise member appeal form (PDF)",
    url: "https://www.lifewisewa.com/documents/051364.pdf",
  },
  molina: {
    label: "Molina Marketplace appeal form (PDF)",
    instructions: "You can also call Member Services on your ID card to start an appeal or request a copy if the form won’t open.",
    url: "https://www.molinahealthcare.com/~/media/Molina/PublicWebsite/PDF/members/wa/en-US/Marketplace/member-grievance-form.pdf",
  },
  premera: {
    label: "Premera individual member appeal form (PDF)",
    url: "https://www.premera.com/documents/051362.pdf",
  },
  regence: {
    label: "Regence member sign-in",
    url: "https://www.regence.com/",
    instructions: "Sign in and select Appeals. For pediatric vision, follow the separate VSP instructions in your booklet.",
  },
  uhc: {
    label: "UnitedHealthcare member request form",
    url: "https://memberforms.uhc.com/Memberappealsandgrievances.html",
    instructions: "Use this form for medical or pharmacy services already received. For care you still need, follow the denial notice.",
  },
  wellpoint: {
    label: "Wellpoint complaints and appeals",
    url: "https://www.wellpoint.com/individual-family/complaints-grievances",
    instructions: "Choose Washington for the process and the complaint or appeal form.",
  },
};

export function appealRoute(plan, year) {
  const route = routes[plan.carrier];
  if (!route) return null;
  const booklet = regencePage(plan, year, "appeals");
  return booklet ? { ...route, booklet, deadlineDays: 180 } : route;
}

// A standardized Cascade design may cite a different insurer. Never use that
// example as the contract governing an appeal.
export function appealDocument(plan, year, design, marketplace) {
  if (!plan.drugs?.endsWith("@" + year)) return null;
  const policy = regencePage(plan, year, "appeals")?.split("#")[0] || plan.source;
  if (policy) return { url: policy, label: "Plan booklet" };
  if (plan.summary) return { url: plan.summary, label: "Plan summary" };
  const evidence = marketplace?.plans?.[year]?.[plan.id];
  const source = Number(year) === 2027 && evidence?.type && evidence.source;
  const ownSummary = plan.design === plan.id || design.source?.includes(plan.id)
    || (plan.carrier === "chpw" && design.source?.startsWith("https://individualandfamily.chpw.org/"));
  const url = source || (ownSummary && design.source);
  return url ? {url, label:"Benefit summary"} : null;
}

const notice = ["Washington denial notice rule · WAC 284-43-3070", "https://app.leg.wa.gov/wac/default.aspx?cite=284-43-3070"];
export const appealIssues = {
  medical: {
    label: "Medical necessity or unclear denial",
    evidence: "Ask for the exact policy section, clinical criteria and records used. Have your clinician address each unmet criterion with dated findings, prior treatments and outcomes. Washington’s notice rule covers the reasons and clinical explanation for a denial.",
    laws: [notice],
    request: "My clinician’s [dated note or letter] addresses [criterion] by documenting [specific finding]. Please explain how the clinical criteria apply to my circumstances and identify the policy provisions used, consistent with WAC 284-43-3070.",
  },
  cost: {
    label: "Wrong copay, deductible or coinsurance",
    evidence: "Attach the benefit page, explanation of benefits and payment history. Show your calculation with the allowed amount, remaining deductible and correct copay or percentage. Check whether the facility billed separately.",
    laws: [],
    request: "The explanation of benefits assigns me [amount]. Applying [benefit and deductible balance on the service date], I calculate [amount and math]. Please reprocess this claim, correct my deductible and out-of-pocket totals and issue a revised explanation of benefits.",
  },
  surprise: {
    label: "Surprise out-of-network charge",
    evidence: "For emergency care or certain out-of-network services at an in-network facility, attach the itemized bill, explanation of benefits and evidence of the facility’s network status. Send a billing dispute to the provider too. These protections generally don’t cover a routine visit you scheduled at an out-of-network office.",
    laws: [
      ["Washington Balance Billing Protection Act · RCW 48.49.020", "https://app.leg.wa.gov/RCW/default.aspx?cite=48.49.020"],
      ["Federal No Surprises Act", "https://www.cms.gov/initiatives/your-patient-rights/medical-bill-rights/know-your-rights/insurance"],
    ],
    request: "I received [emergency care or specific service at an in-network facility]. Please review the attached bill under Washington’s Balance Billing Protection Act (RCW 48.49.020) and the federal No Surprises Act. If protected, apply in-network cost sharing and send a corrected explanation of benefits.",
  },
  preventive: {
    label: "A preventive service was billed",
    evidence: "Check the recommendation, age, risk, screening interval and network. Ask the clinician to confirm why the test was ordered and how it was coded. Diagnostic follow-up or a separate office visit may have different charges.",
    laws: [
      ["Affordable Care Act preventive services rule · 45 CFR § 147.130", "https://www.law.cornell.edu/cfr/text/45/147.130"],
      ["USPSTF A and B recommendations", "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/uspstf-a-and-b-recommendations"],
    ],
    request: "The attached order describes [preventive purpose]. I meet [applicable recommendation and criteria]. Please review the in-network service under the Affordable Care Act preventive services rule (45 CFR § 147.130) and remove cost sharing if it qualifies. Please identify any separately billed services.",
  },
  drug: {
    label: "Required to try another medication first",
    evidence: "Ask the prescriber to request a step therapy exception. Include the exact medicine and strength, dates, outcomes and why the required alternative failed or would be unsafe. Check the exception form and preserve any separate appeal deadline.",
    laws: [["Washington prescription drug exceptions · RCW 48.43.420", "https://app.leg.wa.gov/RCW/default.aspx?cite=48.43.420"]],
    request: "Please review my prescriber’s request for an exception under RCW 48.43.420. The attached records show [prior medication, dates and outcome or documented contraindication]. Please explain how you evaluated this evidence against the exception criteria.",
  },
};

export function appealLetter(label, issue) {
  return `I request an internal review of the decision dated [date] for [service or medication] under ${label}. My claim or authorization number is [number]. The notice gives this reason for denial or payment adjustment — [reason].

My [policy title, effective year, section and page] states “[short quotation].” This applies because [facts tied to the policy requirements]. I have attached [denial notice, relevant plan pages and supporting records].

${appealIssues[issue].request}

Please [specific outcome requested]. Please confirm receipt and send a written decision explaining the basis for your determination and any further review rights.`;
}

// Use official document searches or member access when an exact file is missing.
export const documentAccess = {
  ambetter: ["Ambetter online member account", "https://www.ambetterhealth.com/en/wa/ambetter-online-member-account/"],
  bridgespan: ["BridgeSpan booklet instructions", "https://www.bridgespanhealth.com/member/know/member-faq"],
  kaiser: ["Kaiser Washington benefit summaries", "https://healthy.kaiserpermanente.org/washington/support/forms/health-plans/individual-family-summary-benefits-coverage"],
  molina: ["MyMolina document instructions", "https://www.molinahealthcare.com/marketplace/wa/en-us/FAQ"],
  uhc: ["UnitedHealthcare coverage document search", "https://www.uhc.com/agents-brokers/aca-marketplace-plans/sbc-coc-search-tool"],
  wellpoint: ["Wellpoint member sign-in", "https://www.wellpoint.com/account-login/"],
};
