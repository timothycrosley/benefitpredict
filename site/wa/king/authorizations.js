import { isCascadeSelect } from "./coverage.js?v=dc51857fbe";

// Member-specific eligibility and the service date matter. These links are
// starting points for the office, never evidence of approval or an exclusion.
const routes = {
  kaiser_nw: ["Ask Kaiser Northwest member support", "https://healthy.kaiserpermanente.org/oregon-washington/support"],
  regence_or: ["Regence preauthorization", "https://www.regence.com/provider/pre-authorization"],
  ambetter: ["Ambetter Washington preapproval lookup", "https://www.ambetterhealth.com/en/wa/provider-resources/manuals-and-forms/pre-auth/"],
  bridgespan: ["BridgeSpan preauthorization", "https://www.bridgespanhealth.com/provider/pre-authorization"],
  chpw: ["CHPW Individual & Family authorization lists", "https://individualandfamily.chpw.org/provider-center/prior-authorization/"],
  kaiser: ["Kaiser Washington prior authorization reviews", "https://wa-provider.kaiserpermanente.org/provider-manual/clinical-review/preauthreview"],
  lifewise: ["LifeWise individual medical review codes (PDF)", "https://www.lifewisewa.com/documents/050239.pdf"],
  molina: ["Molina Washington prior authorization", "https://www.molinahealthcare.com/en/providers/wa/prior-auth"],
  premera: ["Premera Washington prior authorization", "https://www.premera.com/wa/provider/utilization-review/about-prior-authorization/"],
  regence: ["Regence preauthorization", "https://www.regence.com/provider/pre-authorization"],
  uhc: ["UnitedHealthcare prior authorization and notification", "https://www.uhcprovider.com/en/prior-auth-advance-notification.html"],
  wellpoint: ["Wellpoint Washington individual & commercial prior authorization", "https://www.wellpoint.com/wa/provider/individual-commercial/prior-authorization"],
};

const chpwList = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/provider/prior-authorization/2026/Prior-Authorization-List-and-Utilization-Guidelines-Medical-Surgical.pdf";

export function chpwApproval(plan, year, item) {
  if (Number(year) !== 2026 || !item || !plan.name || !isCascadeSelect(plan)) return "";
  const mri = item.id?.startsWith("mri_");
  const therapy = ["pt", "pt_new"].includes(item.id);
  if (!mri && !therapy && !["sleep_home", "sleep_lab", "cpap_machine", "bipap"].includes(item.id)) return "";
  return therapy ? "after-12" : "required";
}

function chpwRule(plan, year, item) {
  const rule = chpwApproval(plan, year, item);
  if (!rule) return "";
  const mri = item.id.startsWith("mri_");
  return `<p class="note"><strong>${rule === "after-12"
    ? "CHPW lists preapproval after the first 12 physical therapy visits in a calendar year."
    : "CHPW lists this type of care for preapproval."}</strong>
    Check the exact code and date against the
    <a href="${chpwList}#page=${mri ? 2 : 1}" target="_blank" rel="noopener noreferrer">April 2026 Cascade Select rules ↗</a>
    and any later updates.</p>`;
}

export function authorizationGuide(plan, year, item) {
  if (!plan || item?.group === "rx") return "";
  const route = routes[plan.carrier === "ambetter-select" ? "ambetter" : plan.carrier];
  if (!route) return "";
  const codes = (item?.codes || []).map(code => String(code).split("×")[0]).filter(code => /^[A-Z0-9]{5}$/.test(code));
  const rule = chpwRule(plan, year, item);
  return `<details class="topic"${rule ? " open" : ""}><summary>${rule ? "Check medical preapproval before booking" : "Does this need medical preapproval?"}</summary>
    ${rule}
    <p>Prior authorization depends on the exact plan, service date, provider and location. This estimate assumes covered care.</p>
    ${codes.length ? `<p>Example billing ${codes.length === 1 ? "code" : "codes"} for this estimate <b>${codes.join(", ")}</b>. Confirm the actual codes with the office.</p>` : ""}
    <p><a href="${route[1]}" target="_blank" rel="noopener noreferrer">${route[0]} ↗</a></p>
    <p class="small">Use the ${Number(year)} individual Marketplace rules. Some tools require provider sign-in. Referral requirements, approval dates and visit limits may differ. Approval alone doesn’t guarantee payment.</p>
  </details>`;
}
