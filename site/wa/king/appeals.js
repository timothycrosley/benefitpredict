import { regencePage } from "./regence.js";

// Member routes for Washington individual coverage. Provider disputes use different forms.
const routes = {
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
