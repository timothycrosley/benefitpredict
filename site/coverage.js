// Match the plan and year together. HIOS IDs can be reused with different benefits.
const chpw = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content";
export const directory = year => `${chpw}/member/directory/${year}/CHPW_CS_RX011_Pharmacy_Directory.pdf`;
export const isCascadeSelect = plan => plan.carrier === "chpw" && plan.name.startsWith("Cascade Select ");
export const breastLaw = "https://app6.leg.wa.gov/rcw/default.aspx?cite=48.43.076";
export const colonLaw = "https://apps.leg.wa.gov/rcw/default.aspx?cite=48.43.043";
const regence = {
  // Product document, expanded immunization coinsurance, definition page, diagnostic breast exam page.
  "2026:87718WA2170004": ["WMW30903", 10, 24, 25],
  "2026:87718WA2170026": ["WMW30900", 50, 25, 26],
  "2027:87718WA2170004": ["WMW30942", 10, 23, 31],
  "2027:87718WA2170028": ["WMW30973", 50, 23, 31],
};
const policy = code => `https://apis.regence.com/v1/publicdocuments/sales/individual/productId/${code}/docType/OM/pdf?brand=blu`;
const matchesYear = (plan, year) => [2026, 2027].includes(year) && plan.drugs?.endsWith("@" + year);
const hasBooklet = plan => ["lifewise", "premera"].includes(plan.carrier) && plan.source;

// Assumes a covered, medically necessary in-network exam evaluating an abnormality.
export function breastBenefit(plan) {
  const year = Number(plan.drugs?.split("@")[1]);
  const product = regence[`${year}:${plan.id}`];
  let source;
  if (product) source = policy(product[0]) + "#page=" + product[3];
  else if (matchesYear(plan, year) && hasBooklet(plan)) source = plan.source + "#page=" + (year === 2026 ? 35 : 79);
  return { noCharge: !plan.hsa || Boolean(source), source: source || breastLaw };
}

export function preventiveBenefits(plan, year) {
  if (!matchesYear(plan, year)) return null;
  if (isCascadeSelect(plan)) {
    const url = `${chpw}/plan/${year}_Cascade_Select_Evidence_of_Coverage.pdf`;
    return {
      colon: "CHPW includes high-risk colorectal screening before age 45. Screening can include required consultation, prescribed bowel prep, anesthesia and polyp removal.",
      travelLabel: "Travel vaccines at pharmacies",
      travel: "CHPW lists travel vaccines given by a pharmacist at a pharmacy under its prescription benefit. Confirm the specific vaccine and cost before booking.",
      colonUrl: url + "#page=41", travelUrl: url + "#page=49",
    };
  }
  const product = regence[`${year}:${plan.id}`];
  if (product) {
    const [code, rate, page] = product;
    return {
      travelLabel: `Travel vaccines · ${rate}% after deductible`,
      travel: `For covered travel vaccines under expanded immunizations, you pay ${rate}% in network after your deductible. Confirm the vaccine with Regence.`,
      travelUrl: policy(code) + "#page=7", definitionUrl: policy(code) + "#page=" + page,
    };
  }
  if (!hasBooklet(plan)) return null;
  return {
    colon: "High-risk colorectal screening can qualify before age 45. The booklet includes screening colonoscopy, medically necessary anesthesia, and removal and testing of polyps found during screening.",
    travelLabel: "$0 travel vaccines",
    travel: "Travel immunizations cost $0 at a travel clinic or county health department, in or out of network. Confirm your vaccine and any separate consultation fee.",
    colonUrl: plan.source + "#page=" + (year === 2026 ? 71 : 81),
    travelUrl: plan.source + "#page=" + (year === 2026 ? 71 : 80),
  };
}

/** Sourced highlights are informational. They do not discount the annual estimate. */
export function planHighlights(plan, year) {
  if (!matchesYear(plan, year)) return [];
  const highlights = [];
  const add = (label, detail, source, topic, extra) => highlights.push({ label, detail, source, topic, extra });
  const info = preventiveBenefits(plan, year);
  if (info) add(info.travelLabel, info.travel, info.travelUrl, "vaccine", info.definitionUrl);
  if (info?.colon) add("High-risk colon screening under 45", info.colon, info.colonUrl, "colonoscopy");
  if (plan.id === "38498WA0320010" && year === 2026) {
    add("$15 acupuncture visits", "Covered in-network office and clinic visits have a $15 copay with no deductible or visit limit. Other outpatient services can cost more.", plan.source + "#page=21");
  }
  const virtual = plan.virtual;
  if (plan.carrier === "regence" && plan.id === "87718WA2170004" && virtual?.free?.includes("mental")) {
    add("$0 telehealth", "Covered in-network telehealth visits have no deductible or coinsurance. Confirm your provider offers the visit virtually.", virtual.source + "#page=9");
    add("Four $60 visits", "The first four eligible primary, specialist or urgent care visits share one annual limit. Virtual visits don’t use it.", virtual.source + "#page=7");
  }
  if (plan.carrier === "premera" && ["49831WA1940001", "49831WA1940003", "49831WA1940004"].includes(plan.id)) {
    add("First two PCP visits $1 each", "The discount applies to visits with your designated primary care provider. Other providers may cost more.", plan.source + "#page=" + (year === 2026 ? 73 : 83));
  }
  if (plan.carrier === "kaiser" && virtual?.free?.includes("pcp")) {
    add("$0 phone and video visits", "Kaiser lists no charge for covered phone and video visits. Separate tests or prescriptions may cost extra.", virtual.source + "#page=" + ({ Bronze: 12, Silver: plan.id === "80473WA1000001" ? 14 : 13, Gold: plan.name.includes("Vital") ? 14 : 15 }[plan.metal]));
  }
  if (plan.carrier === "ambetter") {
    if (plan.id === "61836WA0050008") add("$3 preferred generics", "The retail copay applies to preferred generics only. Other generic drugs have a $15 retail copay.", `https://api.centene.com/SBC/${year}/61836WA0050008-01.pdf#page=3`);
    add("$0 Virtual 24/7 Care", "Use Ambetter’s Virtual 24/7 Care service for eligible urgent visits.", virtual.source);
    add("My Health Pays rewards", "Qualifying activities such as wellness visits can earn rewards. Eligibility and redemption rules apply.", "https://www.ambetterhealth.com/en/wa/programs-savings/my-health-pays/");
  }
  if (isCascadeSelect(plan)) {
    add("$0 virtual urgent care", "Use CHPW Virtual Care through MDLive. Other virtual services can have cost sharing.", virtual.source);
    if (year === 2027) add("Screening rewards", "MemberFirst offers gift cards for completing qualifying preventive screenings.", chpw + "/navigator/CS_MK328_OEP_Renewal_Guide_Flyer_2027.pdf#page=2", "screening");
  }
  if (plan.carrier === "molina" && year === 2026) {
    add("$0 Teladoc virtual care", "Molina lists Teladoc virtual care at no extra cost. Check which visit types qualify.", "https://www.molinahealthcare.com/~/media/Molina/PublicWebsite/PDF/members/wa/en-US/Marketplace/2026/wabrochure2026.pdf#page=1");
  }
  return highlights;
}

// These are lookup routes, not proof that a particular store participates.
export const pharmacyRoutes = {
  ambetter: ["https://www.ambetterhealth.com/en/wa/resources/pharmacy-resources/", "Use Find a Provider for the exact Ambetter network. Express Scripts Pharmacy offers home delivery for eligible medicines."],
  bridgespan: ["https://www.bridgespanhealth.com/provider/programs/pharmacy", "BridgeSpan uses Prime. Check the pharmacy search with your network selected."],
  chpw: ["https://individualandfamily.chpw.org/member-center/member-resources/prescription-drug-coverage/", "Cascade Select lists participating locations below. Express Scripts Pharmacy also offers mail delivery. Some specialty drugs require a designated pharmacy."],
  kaiser: ["https://healthy.kaiserpermanente.org/learn/pharmacy/", "Choose Washington and Pharmacy locations. Confirm your plan accepts the location before transferring a prescription."],
  lifewise: ["https://www.lifewise.com/about-pharmacy/", "Use Find an in-network pharmacy or sign in for Express Scripts. For specialty medicines check Accredo or Walgreens Specialty Pharmacy separately from retail stores.", "https://www.lifewise.com/specialty-pharmacy/"],
  molina: ["https://molina.sapphirethreesixtyfive.com/", "Choose Washington and Marketplace coverage, then search for a pharmacy."],
  premera: ["https://www.premera.com/wa/provider/pharmacy/pharmacy-services/mail-order-prescriptions/", "Use the participating pharmacy directory or the locator number on your member card. Ask about Express Scripts mail delivery."],
  regence: ["https://www.shop.regence.com/individual/pharmacy", "Search by location. Check whether the store is preferred or simply in network, since prices can differ."],
  uhc: ["https://www.uhc.com/individuals-families/aca-marketplace", "UnitedHealthcare gives Walgreens and Walmart as examples for Marketplace plans nationally. Confirm the Washington plan and store in the UHC app or myuhc.com/exchange."],
  wellpoint: ["https://www.wellpoint.com/pharmacy", "Choose Individual and Family Members, then find a pharmacy for your plan."],
};

export function pharmacyMatches(rows, query, extended) {
  const words = query.toUpperCase().split(/\s+/).filter(Boolean);
  return rows.filter(([name, address, city, zip, , ninety]) => {
    if (extended && !ninety) return false;
    const text = [name, address, city, zip].join(" ");
    return words.every(word => text.includes(word));
  });
}

const adults = "https://www.healthcare.gov/preventive-care-adults/";
const women = "https://www.healthcare.gov/preventive-care-women/";
const children = "https://www.healthcare.gov/preventive-care-children/";
const stool = "https://www.cms.gov/cciio/resources/fact-sheets-and-faqs/downloads/faqs-part-51.pdf#page=11";

export const topics = [
  ["Checkups", "Annual wellness visits and well-child checks can include screenings and counseling.", "Evaluating new symptoms or adjusting treatment for an existing condition can add a separate visit charge.", adults, "physical pcp pcp_new"],
  ["Blood tests", "Cholesterol and diabetes screening can qualify based on age and risk.", "A routine lab panel isn’t automatically free. A1C for ongoing diabetes management and labs ordered for symptoms are usually billed as medical care.", adults, "panel lipid a1c cbc cmp tsh vitd b12 ferritin"],
  ["Colonoscopy", "Colorectal screening generally qualifies at ages 45–75. A colonoscopy to complete screening after a positive stool test can also qualify.", "A procedure to investigate symptoms may be diagnostic. Ask about surveillance after prior polyps and earlier screening for high risk.", stool, "colonoscopy colonoscopy_dx"],
  ["Breast and cervical screening", "Screening mammograms and Pap or HPV tests can qualify at recommended intervals.", "Testing a new lump is diagnostic. Washington generally prohibits cost sharing for covered, medically necessary diagnostic breast exams. HSA rules may affect your cost.", women, "mammo mammo_dx pap"],
  ["Vaccines", "Recommended routine immunizations such as flu, tetanus and shingles shots can qualify based on age and risk.", "Travel vaccines can have separate rules. Check whether the pharmacy, clinic or health department can bill the plan and whether a visit fee applies.", adults, "vaccine travel immunization shots"],
  ["Children’s care", "Well-child visits, recommended vaccines, and certain vision, hearing and developmental screenings can qualify.", "A sick visit, treatment or extra testing may have a separate cost even on the day of a checkup.", children, "pediatric"],
  ["Sexual and reproductive health", "Certain STI screenings, contraceptive services and breastfeeding supplies can qualify.", "Testing for symptoms or treating an infection may be billed separately. Confirm the covered product, provider and supplier.", women, "sti implant iud breast_pump"],
  ["Scans and procedures", "Some targeted screenings, such as lung cancer screening for eligible people with a smoking history, can qualify.", "An MRI for knee pain, an X-ray for an injury, or a biopsy to investigate symptoms usually follows regular benefit rules.", adults, "biopsy mri_knee xray_foot endoscopy"],
];

// Insurer examples are leads for verification, never store-level confirmations.
export function pharmacyLeads(plans, query) {
  const names = {
    lifewise: ["Accredo", "Walgreens Specialty Pharmacy", "Express Scripts"],
    premera: ["Express Scripts"],
    ambetter: ["Express Scripts"],
    chpw: ["Express Scripts"],
    uhc: ["Walgreens", "Walmart"],
  };
  const words = query.trim().toLowerCase().split(/\s+/);
  if (words.join("").length < 3) return [];
  return [...new Set(plans.map(p => p.carrier))].filter(id =>
    names[id]?.some(name => words.every(word => name.toLowerCase().includes(word))));
}
