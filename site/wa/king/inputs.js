/** Reject malformed entries as a whole so a family member is never silently dropped. */
export function parseAges(text) {
  const values = text.trim().split(/\s*,\s*|\s+/);
  if (values.length > 12 || values.some(a => !/^\d{1,3}$/.test(a) || Number(a) > 120)) return [];
  return values.map(Number);
}

export function householdError(ages, size, incomeValid) {
  if (!ages.length) return "Enter up to 12 whole ages from 0 to 120, separated by commas.";
  if (!Number.isInteger(Number(size)) || Number(size) < ages.length || Number(size) > 12)
    return "Household size must include everyone you’re covering, up to 12 people.";
  if (!incomeValid) return "Enter a nonnegative annual income or leave it blank.";
  return "";
}

/** Only the comparison inputs belong in a share URL, never the bill calculator or eligibility answers. */
export function comparisonData({ ages, income, size, care, keep, listedOnly, includeFinders, sort, metal, insurer, hsaOnly, level, byVideo, rewards, travel }, keepAll) {
  return { mode: "choose", ...(insurer ? { insurer } : {}), ...(hsaOnly ? { hsaOnly: true } : {}), ...(travel?.length ? { travel } : {}), ...(rewards ? { rewards: true } : {}), ...(listedOnly ? { listedOnly, includeFinders: Boolean(includeFinders) } : {}), ages, income, size, care, keep, sort, metal, level, byVideo, keepAll };
}
