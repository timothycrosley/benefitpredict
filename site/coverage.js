// Plan IDs repeat across years. Never carry booklet findings into a new year.
const booklets2026 = {
  "38498WA0320001": "049025", "38498WA0320003": "049040", "38498WA0320004": "049028",
  "38498WA0320010": "052232", "38498WA0320011": "052238", "38498WA0320012": "052243",
  "38498WA0320016": "068483",
  "49831WA1940001": "045605", "49831WA1940005": "052301", "49831WA1940006": "052303",
  "49831WA1940007": "052309", "49831WA1940009": "068523",
};

const chpw = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content";
export const directory = year => `${chpw}/member/directory/${year}/CHPW_CS_RX011_Pharmacy_Directory.pdf`;
export const isCascadeSelect = plan => plan.carrier === "chpw" && plan.name.startsWith("Cascade Select ");

function booklet(plan, year, page) {
  const doc = year === 2026 && booklets2026[plan.id];
  if (!doc) return null;
  const domain = plan.carrier === "lifewise" ? "lifewisewa" : "premera";
  return `https://www.${domain}.com/documents/${doc}_2026.pdf#page=${page}`;
}

export const breastLaw = "https://app6.leg.wa.gov/rcw/default.aspx?cite=48.43.076";
export const colonLaw = "https://apps.leg.wa.gov/rcw/default.aspx?cite=48.43.043";

// Assumes a covered, medically necessary in-network exam evaluating an abnormality.
// For HSA plans, only waive cost sharing if the plan booklet confirms it.
export function breastBenefit(plan) {
  const year = Number(plan.drugs?.split("@")[1]);
  const source = booklet(plan, year, 35);
  return { noCharge: !plan.hsa || Boolean(source), source: source || breastLaw };
}

export function preventiveBenefits(plan, year) {
  if (isCascadeSelect(plan) && [2026, 2027].includes(year)) {
    const url = `${chpw}/plan/${year}_Cascade_Select_Evidence_of_Coverage.pdf`;
    return {
      colon: "CHPW includes high-risk colorectal screening before age 45. Screening can include required consultation, prescribed bowel prep, anesthesia and polyp removal.",
      travel: "CHPW lists travel vaccines given by a pharmacist at a pharmacy under its prescription benefit. Confirm the specific vaccine and cost before booking.",
      colonUrl: url + "#page=41", travelUrl: url + "#page=49",
    };
  }
  const url = booklet(plan, year, 71);
  if (!url) return null;
  return {
    colon: "High-risk colorectal screening can qualify before age 45. The booklet includes screening colonoscopy, medically necessary anesthesia, and removal and testing of polyps found during screening.",
    travel: "The booklet lists travel immunizations at a travel clinic or county health department at no charge, in or out of network. Confirm the exact vaccine and any separate consultation fee.",
    colonUrl: url, travelUrl: url,
  };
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
