// One consent boundary for every county, including legacy comparisons and
// independent installed copies. Storage can be disabled by browser policy.
export const OPT_OUT = 'benefitpredict.no_remember';
export const comparisonKey = 'benefitpredict.us.comparison.v1';

export function savingAllowed() {
  try { return localStorage.getItem(OPT_OUT) !== '1'; } catch { return false; }
}

export function removeHouseholds() {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (/^benefitpredict\.wa\..+\.v2\.update$/.test(key) || key === 'benefitpredict.reopen')
        sessionStorage.removeItem(key);
    }
  } catch { /* Session storage may be unavailable. */ }
  for (const key of Object.keys(localStorage)) {
    if (key === comparisonKey || key === 'benefitpredict.v2' || key === 'benefitpredict.workplace.v1' ||
        /^benefitpredict\.(wa\..+\.v2|household\.[A-Z]{2}\.\d{5}(?:\.selected)?)$/.test(key))
      localStorage.removeItem(key);
  }
}

export function setRemember(enabled) {
  if (enabled) localStorage.removeItem(OPT_OUT);
  else {
    localStorage.setItem(OPT_OUT, '1');
    removeHouseholds();
  }
}

export function writeHousehold(key, value) {
  if (!savingAllowed()) return false;
  localStorage.setItem(key, JSON.stringify(value, (name, field) => name === 'noFederal' ? undefined : field));
  return true;
}
