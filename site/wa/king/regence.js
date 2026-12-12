// PDF page numbers for each Washington individual policy.
const regence = {
  "2026:87718WA2170004": { code: "WMW30903", rewards: 89, appeals: 69, pharmacy: 39 },
  "2026:87718WA2170013": { code: "WMW30921", rewards: 90, appeals: 70, pharmacy: 40 },
  "2026:87718WA2170014": { code: "WMW30927", rewards: 91, appeals: 71, pharmacy: 41 },
  "2026:87718WA2170015": { code: "WMW30933", rewards: 90, appeals: 70, pharmacy: 40 },
  "2026:87718WA2170026": { code: "WMW30900", rewards: 91, appeals: 70, pharmacy: 41 },
  "2026:87718WA2170027": { code: "WMW30924", rewards: 90, appeals: 70, pharmacy: 40 },
  "2027:87718WA2170004": { code: "WMW30942", rewards: 89, appeals: 68, pharmacy: 38 },
  "2027:87718WA2170013": { code: "WMW30958", rewards: 89, appeals: 68, pharmacy: 38 },
  "2027:87718WA2170014": { code: "WMW30964", rewards: 90, appeals: 69, pharmacy: 39 },
  "2027:87718WA2170015": { code: "WMW30970", rewards: 89, appeals: 68, pharmacy: 38 },
  "2027:87718WA2170027": { code: "WMW30961", rewards: 89, appeals: 68, pharmacy: 38 },
  "2027:87718WA2170028": { code: "WMW30973", rewards: 89, appeals: 68, pharmacy: 38 },
};

export function regencePage(plan, year, section) {
  const policy = regence[year + ":" + plan.id];
  if (plan.carrier !== "regence" || !policy?.[section]) return null;
  return `https://apis.regence.com/v1/publicdocuments/sales/individual/productId/${policy.code}/docType/OM/pdf?brand=blu#page=${policy[section]}`;
}
