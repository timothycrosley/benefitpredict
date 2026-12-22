// Reviewed 2027 marketplace issuers. A carrier name alone cannot qualify a new market.
const ambetter = new Set(
  '13484NE 35065IN 48286IA 49004FL 90714MS 99723MO 15983PA 79222SC 91450AZ 70525AR 41047OH 90787LA 58594MI 45142NV 34368KS 29418TX 87226TX 17970NJ 53932AL 77264NC 62505OK 70111TN 70893GA 67138CA'.split(
    ' ',
  ),
);
const oscar = new Set(
  '23818NJ 29341OH 21525FL 58081GA 69803NC 98517PA 13877AZ 20635MS 59798SC 17091AL 20069TX 23552TN 43490KS 45819IA 57424NE 69512MO 77739MI 91908OK 45845OH'.split(
    ' ',
  ),
);
const uhc = new Set(
  '32343AZ 33764SC 33931OH 40220TX 40702AZ 45480OK 49714WY 54332NC 56610IA 68398FL 69443TN 69461AL 69842LA 70754TX 71667MI 72375MD 72850IN 73102NE 80180WI 94968KS 95426MO 97560MS'.split(
    ' ',
  ),
);
const nj = new Set(['NJ27-127775', 'NJ27-128936', 'NJ27-72960', 'NJ27-73868', 'NJ27-58628', 'NJ27-60358']);

export function program(plan, state, year) {
  if (year !== 2027) return null;
  const key = plan.id.slice(0, 7);
  if (key.slice(5) !== state && !(state === 'NJ' && nj.has(plan.id))) return null;
  if (ambetter.has(key) && /\bAmbetter\b/i.test(plan.issuer + ' ' + plan.name))
    return {
      name: 'My Health Pays',
      value: state === 'CA' ? 100 : 500,
      estimated: true,
      detail:
        state === 'CA'
          ? 'Ambetter lists California for My Health Pays. We use a $100 estimate per adult because we could not verify a California maximum for 2027. Confirm eligibility and value with Health Net.'
          : 'Ambetter describes $500 or more for members who qualify for and complete all activities. We use $500 per adult. Activities vary by age and state. Funds expire when coverage ends.' +
            (['AZ', 'NV'].includes(state) ? ' Funds cannot pay premiums in this state.' : ''),
      source:
        state === 'CA'
          ? 'https://www.ambetterhealth.com/en/programs-savings/my-health-pays/'
          : 'https://www.ambetterhealth.com/en/' + state.toLowerCase() + '/programs-savings/my-health-pays/',
    };
  if (oscar.has(key) && /^Oscar\b/i.test(plan.issuer))
    return {
      name: 'Oscar Unlocks',
      value: 375,
      detail:
        'Eligible adults earn points for activities such as setting up an account, taking a health assessment and completing preventive visits. The account must be current. Activities and limits vary.' +
        (state === 'NJ' ? ' New Jersey members cannot apply points to premiums.' : ''),
      source: 'https://www.hioscar.com/blog/unlock-your-best-health-and-some-cool-perks-with-oscar-unlocks',
      terms: 'https://www.hioscar.com/get-coverage/oscar-unlocks/oscar-unlocks-terms-and-conditions/',
    };
  if ((uhc.has(key) || nj.has(plan.id)) && plan.issuer === 'UnitedHealthcare') {
    const partner =
      state === 'TX' &&
      /Kelsey[ -]Seybold/i.test(plan.name + ' ' + plan.network) &&
      /Copay Focus/i.test(plan.name);
    const exception =
      state === 'NJ'
        ? ' We exclude $50 for account setup in New Jersey.'
        : partner
          ? ' We exclude $50 for the health assessment on Kelsey-Seybold Copay Focus plans.'
          : '';
    return {
      name: 'Health Perks',
      value: exception ? 225 : 275,
      detail:
        'UnitedHealthcare offers prepaid card rewards for eligible activities including a primary care visit, videos and a flu shot. Check account setup, payment and timing requirements.' +
        exception,
      source: 'https://www.uhc.com/individuals-families/aca-marketplace',
    };
  }
  return null;
}

export function withRewards(row, state, year, ages, enabled, cap = Infinity) {
  const offer = program(row.plan, state, year);
  if (!offer) return row;
  const adults = ages.filter((age) => age >= 18).length;
  const potential = Math.min(adults * offer.value, cap);
  const credit = enabled && row.total != null ? Math.min(row.total, Math.round(potential * 100)) : 0;
  return {
    ...row,
    reward: { ...offer, potential, adults, credit },
    total: row.total == null ? null : row.total - credit,
  };
}
