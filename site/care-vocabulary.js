import {getProcedureInfo} from './wa/king/procedure-vocab.js?v=aaef42116a';

const normalize = text => text.toLowerCase().replace(/[^a-z0-9]/g,'');
const aliases = {87880:'strep',99213:'doctor visit primary care pcp checkup', 90834:'counseling mental health',
  85025:'cbc blood test', 80061:'cholesterol', 83036:'diabetes', 73721:'knee scan'};

// Only indexed services have an actual range to open. A broader group label
// describes the kind of care, never a clinical equivalence between codes.
export function careVocabulary(catalog, labels) {
  const extra = labels?.codes || {};
  const entries = new Map();
  function info(code) {
    if (entries.has(code)) return entries.get(code);
    const concept = getProcedureInfo(code);
    const drug = labels?.drugs[code];
    const group = extra[code] && labels.groups[extra[code][0]];
    const legacy = catalog[code]?.[1]?.split(' · ')[0];
    const name = concept?.name || drug?.[0] || legacy || group || 'Medical service';
    const category = !concept && !drug && !legacy;
    const unit = concept?.unit || drug?.[1] || '';
    const summary = concept?.summary || (drug ? 'Drug product listed for this billing code by CMS.' :
      category ? 'This is a broad service category. Confirm the specific service with the provider.' : '');
    const sources = concept?.sources || (drug ? [labels.source] : []);
    const keywords = [name, code, legacy, concept?.cat, concept?.summary, ...(concept?.aliases || []),
      ...(concept?.related || []), group, drug?.[0], aliases[code]].filter(Boolean);
    const entry = {code, name, unit, summary, sources, caution:concept?.caution,
      category, title:name + ' · ' + code, terms:normalize(keywords.join(' '))};
    entries.set(code,entry);
    return entry;
  }
  const supported = new Set([...Object.keys(catalog).filter(c => /^[A-CE-Z0-9]\d{4}$|^992(03|13)-UC$|^(?:MS-DRG-\d+|\d{5})-(?:ASC|HOSP)$/.test(c)),
    ...Object.keys(extra)]);
  function search(value) {
    const parts = value.trim().split(/\s+/).map(normalize).filter(Boolean);
    const query = parts.join('');
    const matches = [];
    for (const code of supported) {
      const entry = info(code);
      if (!parts.every(q => entry.terms.includes(q))) continue;
      const score = normalize(code) === query ? 0 :
        aliases[code]?.startsWith(value.trim().toLowerCase()) ? 1 :
        normalize(entry.name).startsWith(query) ? 2 :
        normalize(code).startsWith(query) ? 3 : entry.category ? 5 : 4;
      matches.push({entry,score});
    }
    return matches.sort((a,b) => a.score-b.score).slice(0,8).map(m => m.entry);
  }
  return {info, search, supports:code => supported.has(code), bucket:code => extra[code]?.[1]};
}
