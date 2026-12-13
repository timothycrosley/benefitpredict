// Links are for verification only. A finder is never evidence that a store participates.
// Keep year-specific links separate from the archived catalog with the same HIOS IDs.
const lookup = new Map();
function add(ids, label, href) {
  for (const id of ids.split(' ')) lookup.set(id, [label + ' ↗', href]);
}
add(
  '16481PA 52899PA',
  'Find a pharmacy with UPMC',
  'https://findcare.upmchealthplan.com/browse?caretype=Pharmacy',
);
add(
  '89364ND 31195SD',
  'Sanford pharmacy information',
  'https://www.sanfordhealthplan.com/members/pharmacy-information',
);
add(
  '56503FL',
  'FHCP pharmacy search instructions',
  'https://www.fhcp.com/individuals-families/faqs/pharmacy/',
);
add('37160ND', 'Find a pharmacy with BCBSND', 'https://www.bcbsnd.com/members/rx-tools/find-pharmacy');
add(
  '77969OR 22013UT 44648ID',
  'Find a pharmacy with Regence',
  'https://www.shop.regence.com/individual/pharmacy',
);
add(
  '40513CA 21032CO 94506DC 95185VA 89942GA 60612HI 90296MD 71287OR',
  'Find a Kaiser Permanente location',
  'https://healthy.kaiserpermanente.org/doctors-locations',
);
add(
  '55584CO 26002ID 84445NV 68781UT',
  'Find pharmacies with Select Health',
  'https://selecthealth.org/pharmacy/resources',
);
add(
  '28137MD 45532MD 94084MD 10207VA 86052DC DC27-CF',
  'CareFirst pharmacy finder',
  'https://member.carefirst.com/members/drug-pharmacy-information/drug-coverage-drug-tools.page',
);
add(
  '18350HI',
  'Find an HMSA retail pharmacy',
  'https://hmsa.com/help-center/find-an-hmsa-participating-retail-pharmacy/',
);
add('93689CA', 'Western Health pharmacy networks', 'https://www.westernhealth.com/pharmacy-information/');
add(
  '92499CA',
  'Sharp Health Plan pharmacy coverage',
  'https://www.sharphealthplan.com/members/pharmacy-and-prescription-drugs/understanding',
);
add(
  '33653ME',
  'Community Health Options pharmacy benefits',
  'https://www.healthoptions.org/members/pharmacy',
);
add(
  '79888MN 85654MN 20173WI',
  'Search HealthPartners pharmacy networks',
  'https://www.healthpartners.com/insurance/members/pharmacy/pharmacy-networks/',
);
add(
  '78124NY',
  'Excellus pharmacy finder · Sign in for plan results',
  'https://www.excellusbcbs.com/find-a-doctor/pharmacy',
);
add('11177NY', 'Find a MetroPlusHealth pharmacy', 'https://metroplus.org/members/pharmacy/');
add(
  '94788NY',
  'CDPHP Preferred Rx Network information',
  'https://www.cdphp.com/members/rx-corner/drug-coverage',
);
add(
  '18029NY',
  'Independent Health pharmacy search instructions',
  'https://www.independenthealth.com/switch-my-pharmacy',
);
add(
  '25303NY',
  'Fidelis Care pharmacy resources',
  'https://www.fideliscare.org/Member/Helpful-Tools/Member-Pharmacy',
);
add('91237NY', 'Find a Healthfirst pharmacy', 'https://healthfirst.org/find-a-pharmacy');
add('88582NY', 'EmblemHealth pharmacy finder', 'https://www.emblemhealth.com/resources/pharmacy');
add(
  '56184NY',
  'Find an MVP marketplace pharmacy',
  'https://www.mvphealthcare.com/members/resources/prescription-benefits',
);
add('15287RI', 'Find a pharmacy with BCBS Rhode Island', 'https://www.bcbsri.com/finddoctor');
add('13627VT', 'Vermont Blue Rx pharmacy finder', 'https://www.bluecrossvt.org/pharmacies-medications');
add('27603CA', 'Anthem pharmacy networks', 'https://www.anthem.com/ca/pharmacy-information/for-members');
add(
  '67138CA',
  'Health Net pharmacy finder',
  'https://www.ambetterhealth.com/en/ca/Pharmacy_Information/find_a_pharmacy/',
);

add('73836AK 39424OR 80588ID', 'Moda Health Find Care', 'https://www.modahealth.com/find-care/');
add(
  '76168DE',
  'Highmark Delaware pharmacy finder',
  'https://www.highmark.com/member/bcbsde/medical-drug-formulary',
);
add(
  '31274WV',
  'Highmark West Virginia pharmacy finder',
  'https://www.highmark.com/member/bcbswv/medical-drug-formulary',
);
add('30751MT', 'Blue Cross Montana pharmacies', 'https://www.bcbsmt.com/prescription-drugs/pharmacies');
add('13219NH', 'Find a pharmacy with WellSense', 'https://www.wellsense.org/find-a-provider');
add(
  '86545CT 36239KY 48396ME 41046NY 17575IN 29276OH 32753MO 45334GA 49046GA 79475WI 96751NH 11765NV 76680CO',
  'Anthem pharmacy networks',
  'https://www.anthem.com/pharmacy-information/for-members',
);
for (const issuer of '70893GA 72001KY 17970NJ 15983PA 53932AL 70525AR 91450AZ 49004FL 48286IA 35065IN 34368KS 90787LA 58594MI 99723MO 90714MS 77264NC 13484NE 41047OH 62505OK 79222SC 70111TN 29418TX 87226TX 45142NV'.split(
  ' ',
)) {
  add(
    issuer,
    'Ambetter pharmacy resources',
    'https://www.ambetterhealth.com/en/' + issuer.slice(5).toLowerCase() + '/resources/pharmacy-resources/',
  );
}

export function pharmacyLink(plan) {
  if (!plan) return;
  const issuer = plan.id.slice(0, 7);
  if (issuer === '70285CA' && plan.directoryId === plan.id + '@27')
    return [
      'Search 2027 Rx Ultra pharmacies ↗',
      'https://www.blueshieldca.com/memberwebapp/unauth-pharmacy-locator/rxultra?yr=2027',
    ];
  // The same issuer sells different regional networks. Use the 2027 guide in
  // Pennsylvania and the filed 2027 product codes in New York.
  let region;
  if (issuer === '33709PA' || issuer === '79962PA') {
    const guide = plan.links?.['Highmark plan guide'];
    const area = guide?.match(/\/(cpa|sepa|wpa|nepa)-2027-aca-product-brochure\.pdf/)?.[1];
    if (area) region = ['cpa', 'sepa'].includes(area) ? 'blueshield' : 'bcbs';
  }
  if (issuer === '40064NY' && plan.directoryId === plan.id + '@27') {
    const product = plan.id.slice(7, 10);
    if (['048', '049', '051', '052', '053', '054'].includes(product)) region = 'blueshieldneny';
    if (['055', '056', '058', '059', '060', '061'].includes(product)) region = 'bcbswny';
  }
  if (region)
    return ['Highmark pharmacy finder ↗', 'https://www.highmark.com/member/' + region + '/find-a-pharmacy'];
  if (lookup.has(issuer)) return lookup.get(issuer);
  if (plan.issuer === 'Regence BlueShield of Idaho') return lookup.get('44648ID');
  if (plan.issuer === 'Blue Cross & Blue Shield of Rhode Island') return lookup.get('15287RI');
  if (plan.issuer === 'Blue Cross and Blue Shield of Vermont') return lookup.get('13627VT');
  if (plan.id.startsWith('ID27-') && plan.issuer === 'Moda Health Plan, Inc.') return lookup.get('80588ID');
  if (issuer === '31779MA')
    return [
      'UnitedHealthcare Massachusetts pharmacy finder ↗',
      'https://welcome.optumrx.com/rxexternal/external-pharmacy-locator?clientCode=IEXNTMA&infoid=IEXNTMA&type=ClientPharmacy&var=IEXNTMA',
    ];
  if (plan.issuer?.startsWith('UnitedHealthcare') && !issuer.endsWith('NV'))
    return [
      'UnitedHealthcare marketplace pharmacies ↗',
      'https://welcome.optumrx.com/rxexternal/external-pharmacy-locator?infoid=IEXNTWK&type=ClientPharmacy&var=IEXNTWK',
    ];
  if (plan.links?.['Provider & RX Links'])
    return ['Provider and pharmacy resources ↗', plan.links['Provider & RX Links']];
}
