import { STATES } from "./data.mjs";

const str = (description, maxLength = 150) => ({ type: "string", description, minLength: 1, maxLength });
const integer = (minimum, maximum) => ({ type: "integer", minimum, maximum });
const bool = { type: "boolean" };
const money = { type: "number", minimum: 0, maximum: 100000000 };
const choice = (...values) => ({ type: "string", enum: values });
const age = integer(0, 120);
const ages = {
  type: "array",
  minItems: 1,
  maxItems: 12,
  items: age,
  description: "Ages of Marketplace shoppers, in member order.",
};
const object = (properties, required) => ({
  type: "object",
  properties,
  required,
  additionalProperties: false,
});
const state = { ...choice(...STATES), description: "US postal abbreviation or DC." };
const zip = str("Five-digit ZIP. Required for split rating areas or ZIP-restricted plans.", 5);
const county = str("County name, slug or five-digit FIPS from list_counties.");
const year = {
  type: "integer",
  enum: [2026, 2027],
  description: "Defaults to latest published year for this market.",
};
const where = { state, county, zip, year };
const household = {
  ages,
  income: money,
  household_size: integer(1, 99),
  employer_offer: bool,
  no_federal: bool,
  pregnant_age: age,
  pregnancy_ended: bool,
  medicare_clear: bool,
};
const plan_id = str("Exact published ID returned by list_plans.", 80);
const code = str("CPT number, non-dental HCPCS or MS-DRG, including leading zeros.", 16);
const csr = choice("73", "87", "94");
const drug = str("Drug name, strength or exact ID.");
const carrier = str("Carrier name or identifier.");
const metal = choice("Bronze", "Expanded Bronze", "Silver", "Gold", "Platinum", "Catastrophic");
const progress = { paid_so_far: money, deductible_met: money };
const benefit_row = str("Confirm the benefit category, e.g. pcp, specialist, imaging, lab, inpatient.");
const basket = (ranking) => ({
  type: "array",
  minItems: ranking ? 0 : 1,
  maxItems: 50,
  items: object(
    {
      id: str("Service or drug ID returned by search_care_and_drugs.", 120),
      qty: integer(1, 365),
      ...(ranking ? { person: { ...integer(0, 11), description: "Zero-based index into ages." } } : {}),
      allowed: { ...money, description: "Confirmed allowed USD per unit. Overrides the example." },
      units: {
        type: "number",
        minimum: 0.001,
        maximum: 9999,
        description: "Units per fill for a priced Rx product.",
      },
      benefit_row,
    },
    ["id"],
  ),
});
export const legacyNames = {
  list_counties: "list_wa_counties",
  list_plans: "list_wa_plans",
  rank_plans: "rank_wa_plans",
  compare_medicaid: "compare_apple_health",
};
const workplace = { state, payer:choice("uhc","bcbs","aetna","cigna"), limit:integer(1,25), offset:integer(0,1000000) };
const definitions = [
  ["workplace_networks", "Find workplace network names by insurer and optional search words. National labels can cover multiple contracts.",
    {...workplace,query:str("Network name fragment")}, ["payer"]],
  ["workplace_prices", "Look up provider prices in cents for an exact workplace network, state and code. Returns the lowest amounts first, including unusual rates. Check filing and setting.",
    {...workplace,network:str("Exact name from workplace_networks",500),code:str("CPT, HCPCS or MS-DRG number",10),provider:str("Billing group or city"),zip,file_id:integer(1,6272)}, ["payer","network","code"]],
  [
    "list_counties",
    "List local counties, plan years and FIPS codes. ZIP results may span counties.",
    { state, zip },
    [],
  ],
  [
    "check_financial_help",
    "Estimate applicable Marketplace savings and review public program screening information.",
    { ...where, ...household },
    ["county", "ages", "income"],
  ],
  [
    "list_plans",
    "List local offers and premiums before and after supported savings. Ages default to 40.",
    {
      ...where,
      ...household,
      metal,
      carrier,
      cascade_only: bool,
      include_off_exchange: bool,
      limit: integer(1, 100),
    },
  ],
  [
    "rank_plans",
    "Rank available offers by premium plus modeled care for the selected months. Confirm inputs before comparing.",
    {
      ...where,
      ...household,
      metal,
      carrier,
      months: integer(1, 12),
      care: basket(true),
      video: bool,
      hospital: bool,
      allow_substitutions: bool,
      limit: integer(1, 30),
    },
    ["county", "ages"],
  ],
  [
    "get_plan_details",
    "Read benefits, cost-sharing terms and available plan documents.",
    { ...where, plan_id, csr, ages },
    ["county", "plan_id"],
  ],
  [
    "check_drug_coverage",
    "Check listed products, restrictions and tiers. Missing evidence leaves coverage unknown.",
    { ...where, drug, plan_id },
    ["county", "drug"],
  ],
  [
    "compare_medicaid",
    "Compare local Medicaid and CHIP options, including Apple Health in Washington. Check source dates.",
    {
      state,
      county,
      drug,
      service: str("Service to check for prior authorization."),
      town: str("Town or city if the program uses town boundaries."),
    },
  ],
  [
    "search_care_and_drugs",
    "Find editable care IDs, drugs and published billing codes. Code availability varies by local plan.",
    {
      ...where,
      query: str("Service, drug, billing code or plain-language query."),
      include_codes_index: bool,
      include_drugs: bool,
      limit: integer(1, 40),
    },
    ["county", "query"],
  ],
  [
    "estimate_care_cost",
    "Estimate the patient's share under a plan, with optional deductible and out-of-pocket progress.",
    {
      ...where,
      plan_id,
      items: basket(false),
      csr,
      age,
      ...progress,
      setting: choice("office", "hospital", "video"),
      level: choice("low", "mid", "high"),
      allow_substitutions: bool,
    },
    ["county", "plan_id", "items"],
  ],
  [
    "lookup_billing_code",
    "Compare practice rates for a billing unit. Pass a plan ID to restrict the network and estimate cost sharing.",
    { ...where, code, plan_id, benefit_row, ...progress, limit_providers: integer(1, 50) },
    ["county", "code"],
  ],
  [
    "find_clinic_prices",
    "Compare local practices by service ID or code. Verify participation and billing units.",
    {
      ...where,
      plan_id,
      service_id: str("Published service ID or billing code."),
      carrier,
      city: str("Practice city."),
      sort: choice("cheapest", "highest"),
      limit: integer(1, 50),
    },
    ["county", "service_id"],
  ],
  [
    "compare_hospital_prices",
    "Check separate hospital disclosures and, for an inpatient code, insurer practice rates. Cash and insurance prices remain separate.",
    {
      ...where,
      code,
      hospital: str("Hospital name."),
      payer: str("Payer name or cash."),
      limit: integer(1, 50),
    },
  ],
];

export function contracts(legacy = false) {
  return definitions.filter(([id]) => !legacy || !id.startsWith("workplace_")).map(([id, description, fields, required = ["county"]]) => {
    const properties = { ...fields };
    if (legacy && id === "check_financial_help") properties.year = { type: "integer", enum: [2027] };
    const keys = legacy ? (id === "search_care_and_drugs" ? ["query"] : required) : ["state", ...required];
    return {
      id,
      name: legacy ? legacyNames[id] || id : id,
      description,
      inputSchema: object(properties, keys),
    };
  });
}
