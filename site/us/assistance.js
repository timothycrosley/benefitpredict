// State program checks are separate from the CMS estimates. The amounts are
// household income limits for screening, never amounts to subtract from a plan.
const programs = {
  MD: [
    'Maryland Premium Assistance',
    400,
    'Eligible households can get help after federal credits. Ages 18–37 may qualify for additional savings.',
    'https://www.marylandhealthconnection.gov/maryland-premium-assistance/',
  ],
  VT: [
    'Vermont Premium Assistance',
    300,
    'Eligible households can receive up to 1.5% of annual income toward the premium remaining after federal credits.',
    'https://info.healthconnect.vermont.gov/sites/vhc/files/documents/Applicable-Percentages-2027.pdf',
  ],
  CA: [
    'California Premium Subsidy',
    200,
    'The state may help pay monthly premiums for eligible Covered California customers.',
    'https://hbex.coveredca.com/toolkit/downloads/California_Premium_Subsidy_Guide.pdf',
  ],
  CT: [
    'Covered Connecticut',
    175,
    'Check eligibility if your income is above the Medicaid limit. The program requires an eligible Silver plan and use of available federal savings.',
    'https://help.accesshealthct.com/programa-covered-connecticut',
  ],
  NJ: [
    'New Jersey Health Plan Savings',
    600,
    'Check whether state assistance can lower your premium through Get Covered New Jersey.',
    'https://www.nj.gov/getcoverednj/financialhelp/premiums/',
  ],
  OR: [
    'OHP Bridge',
    200,
    'Adults under 65 just above Oregon Health Plan income limits may qualify. Check eligibility, including access to other affordable insurance. Oregon’s current income chart runs through February 2027.',
    'https://www.oregon.gov/oha/HSD/OHP/Pages/Bridge.aspx',
  ],
  RI: [
    'Rhode Island Marketplace Affordability Program',
    null,
    'For 2027, RIMAP may help below 200% of the poverty level or above 400% if income alone rules out federal credits. Check other assistance for parents of children on Medicaid.',
    'https://healthsourceri.com/stayconnected/',
  ],
  CO: [
    'Colorado Premium Assistance',
    null,
    'Check current program rules and amounts with Connect for Health Colorado.',
    'https://connectforhealthco.com/new-customers/tips-for-choosing-a-plan/colorado-premium-assistance/',
  ],
};
export function showStateHelp(box, code) {
  box.hidden = true;
  box.replaceChildren();
  if (!programs[code]) return;
  const [name, percent, note, url] = programs[code];
  const summary = document.createElement('summary');
  summary.textContent = 'Check state savings · ' + name;
  const info = document.createElement('p');
  info.textContent =
    note +
    (['CA', 'RI', 'VT', 'MD'].includes(code)
      ? ' Choose the 2027 comparison and turn on household savings to include estimated assistance.'
      : ' These estimates exclude state assistance.');
  box.append(summary, info);
  if (percent) {
    const label = document.createElement('label');
    label.textContent = 'Household size';
    const size = document.createElement('input');
    Object.assign(size, { type: 'number', min: '1', max: '99', step: '1', value: '1', required: true });
    const result = document.createElement('p');
    result.setAttribute('role', 'status');
    const update = () => {
      const amount = ((15960 + 5680 * (size.valueAsNumber - 1)) * percent) / 100;
      result.textContent = size.validity.valid
        ? 'For ' +
          size.value +
          ' ' +
          (size.value === '1' ? 'person' : 'people') +
          ', ' +
          percent +
          '% of the federal poverty level is $' +
          amount.toLocaleString('en-US') +
          ' a year. This is an upper income guideline. Other eligibility rules apply.'
        : 'Enter a whole number from 1 to 99.';
    };
    size.oninput = update;
    update();
    label.append(size);
    box.append(label, result);
  }
  const link = document.createElement('a');
  link.href = url;
  link.textContent = name + ' requirements ↗';
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  box.append(link);
  box.open = false;
  box.hidden = false;
}
