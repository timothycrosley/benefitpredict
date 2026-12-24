import {getProcedureInfo} from './wa/king/procedure-vocab.js?v=aaef42116a';

const normalize = text => text.toLowerCase().replace(/[^a-z0-9]/g,'');
const aliases = {87880:'strep',99213:'doctor visit primary care pcp checkup', 90834:'counseling mental health',
  85025:'blood test blood count cbc complete blood count', 80061:'cholesterol', 83036:'diabetes', 73721:'knee scan'};

// The single-product CMS crosswalk omits some multi-product codes. Keep
// each provider billing code distinct, including manufacturer-specific ones.
const cmsQ1 = 'https://www.cms.gov/files/document/2024-hcpcs-application-summary-quarter-1-2024-drugs-and-biologicals-posted-04/02/2024-updated-04/19.pdf#page=48';
const cmsQ3 = 'https://www.cms.gov/files/document/2024-hcpcs-application-summary-quarter-3-2024-drugs-and-biologicals.pdf#page=27';
const injections = {
  J2470:['Pantoprazole injection',cmsQ1],
  J2471:['Pantoprazole injection (Hikma)',cmsQ1],
  J2472:['Pantoprazole injection (Baxter)',cmsQ3],
};

// Only indexed services have an actual range to open. A broader group label
// describes the kind of care, never a clinical equivalence between codes.
export function careVocabulary(catalog, labels) {
  const extra = labels?.codes || {};
  const entries = new Map();
  function info(code) {
    if (entries.has(code)) return entries.get(code);
    const concept = getProcedureInfo(code);
    const injection = injections[code];
    const drug = injection ? [injection[0], 'per 40 mg'] : labels?.drugs[code];
    const group = labels?.groups[extra[code]];
    const legacy = catalog[code]?.[1]?.split(' · ')[0];
    const name = concept?.name || drug?.[0] || legacy || group || 'Medical service';
    const category = !concept && !drug && !legacy;
    const unit = concept?.unit || drug?.[1] || '';
    const summary = injection ? 'Provider-administered drug only. Administration may be billed separately.' :
      concept?.summary || (drug ? 'Drug product listed for this billing code by CMS.' :
      category ? 'This is a broad service category. Confirm the specific service with the provider.' : '');
    const sources = concept?.sources || (drug ? [injection?.[1] || labels.source] : []);
    const keywords = [name, code, legacy, concept?.cat, concept?.summary, ...(concept?.aliases || []),
      ...(concept?.related || []), group, drug?.[0], injection && unit, aliases[code]].filter(Boolean);
    const entry = {code, name, unit, summary, sources, providerDrug:Boolean(drug), caution:concept?.caution,
      category, title:name + ' · ' + code, terms:normalize(keywords.join(' '))};
    entries.set(code,entry);
    return entry;
  }
  const supported = new Set(labels ? Object.keys(extra) :
    Object.keys(catalog).filter(c => /^[A-CE-Z0-9]\d{4}$/.test(c)));
  function search(value) {
    const parts = value.trim().split(/\s+/).map(normalize).filter(Boolean);
    const query = parts.join('');
    if (!query) return [];
    const matches = [];
    for (const code of supported) {
      const entry = info(code);
      if (!parts.every(q => entry.terms.includes(q))) continue;
      const score = normalize(code) === query ? 0 :
        aliases[code] && normalize(aliases[code]).startsWith(query) ? 1 :
        normalize(entry.name).startsWith(query) ? (entry.category ? 4 : 2) :
        normalize(code).startsWith(query) ? 3 : entry.category ? 6 : 5;
      matches.push({entry,score});
    }
    // Give distinct service names a turn before repeating a billing family.
    const names = new Set(), results = [], repeats = [];
    for (const {entry} of matches.sort((a,b) => a.score-b.score)) {
      if (names.has(entry.name)) repeats.push(entry);
      else results.push(entry);
      names.add(entry.name);
      if (results.length === 8) break;
    }
    return results.concat(repeats).slice(0,8);
  }
  return {info, search, supports:code => supported.has(code)};
}
