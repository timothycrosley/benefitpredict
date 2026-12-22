// Fuzzy + synonym-aware search helpers for BenefitPredict care pickers.
// Pure functions so Node unit tests can verify typo tolerance and symptom lookup.

// Keep the strength and unit together, including decimal doses like 2.5 mg.
export function searchText(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/['’]/g, "")
    .replace(/(\d+(?:\.\d+)?)\s*(mcg|mg|ml|g)\b/g, (_, dose, unit) => dose.replace(".", "point") + unit);
}

/** Bounded Damerau-Levenshtein edit distance (stops early once distance > max). */
export function editDistance(a, b, max = 2) {
  if (a === b) return 0;
  const la = a.length;
  const lb = b.length;
  if (Math.abs(la - lb) > max) return max + 1;
  let prev2 = null;
  let prev = new Array(lb + 1);
  for (let j = 0; j <= lb; j++) prev[j] = j;
  for (let i = 1; i <= la; i++) {
    const cur = [i];
    let rowMin = i;
    const ca = a.charCodeAt(i - 1);
    for (let j = 1; j <= lb; j++) {
      const cb = b.charCodeAt(j - 1);
      const cost = ca === cb ? 0 : 1;
      let val = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      if (prev2 && i > 1 && j > 1 && ca === b.charCodeAt(j - 2) && a.charCodeAt(i - 2) === cb) {
        val = Math.min(val, prev2[j - 2] + 1);
      }
      cur[j] = val;
      if (val < rowMin) rowMin = val;
    }
    if (rowMin > max) return max + 1;
    prev2 = prev;
    prev = cur;
  }
  return prev[lb];
}

export function fuzzyTokenMatch(queryWord, targetTokens) {
  if (queryWord.length < 4) return false;
  const maxDist = queryWord.length >= 7 ? 2 : 1;
  for (const tok of targetTokens) {
    if (tok.length < 4) continue;
    if (Math.abs(tok.length - queryWord.length) > maxDist) continue;
    // Require matching first letter or adjacent transposition of first two letters to avoid noisy hits.
    const sameStart =
      tok[0] === queryWord[0] ||
      (tok.length > 1 && queryWord.length > 1 && tok[0] === queryWord[1] && tok[1] === queryWord[0]);
    if (!sameStart) continue;
    if (editDistance(queryWord, tok, maxDist) <= maxDist) return true;
  }
  return false;
}

// Plain-English symptom and consumer-phrase synonyms mapped to curated service IDs.
// Uses BenefitPredict's own service IDs and everyday words (never AMA CPT text).
const SYMPTOM_SYNONYMS = [
  { phrases: ["back pain", "lower back", "low back", "sciatica", "lumbar", "spine pain"], ids: ["mri_back", "xray_back", "pt", "pt_new", "chiro", "acupuncture", "pcp"] },
  { phrases: ["knee pain", "bad knee", "knee injury", "torn meniscus", "acl"], ids: ["mri_knee", "knee_brace", "pt", "pt_new", "pcp"] },
  { phrases: ["shoulder pain", "rotator cuff", "shoulder injury"], ids: ["mri_shoulder", "pt", "pt_new", "pcp"] },
  { phrases: ["headache", "migraine", "concussion", "head injury"], ids: ["mri_brain", "ct_head", "pcp", "specialist"] },
  { phrases: ["stomach pain", "belly pain", "abdominal pain", "digestive", "gi", "gut"], ids: ["us_abd", "ct_abd", "colonoscopy", "pcp", "specialist"] },
  { phrases: ["chest pain", "palpitations", "heart check", "shortness of breath"], ids: ["echo", "xray_chest", "er", "specialist"] },
  { phrases: ["checkup", "check up", "annual exam", "wellness visit", "yearly physical"], ids: ["physical", "pcp", "panel"] },
  { phrases: ["bloodwork", "blood work", "blood test", "labs", "lab work"], ids: ["panel", "cbc", "cmp", "lipid", "a1c", "tsh", "vitd", "b12", "ferritin"] },
  { phrases: ["mental health", "counseling", "counselor", "psychologist", "depression", "anxiety", "adhd"], ids: ["therapy", "therapy60", "therapy_new", "psych", "psych_new"] },
  { phrases: ["pregnant", "pregnancy", "prenatal", "maternity", "obgyn", "baby"], ids: ["birth", "csection", "us_early", "us_20wk", "breast_pump"] },
  { phrases: ["skin", "rash", "dermatology", "dermatologist", "wart", "cyst"], ids: ["biopsy", "freeze", "mole", "allergy_test", "specialist"] },
  { phrases: ["sleep apnea", "snoring"], ids: ["cpap_kit", "cpap_machine", "bipap"] },
  { phrases: ["broken bone", "fracture", "sprain", "ankle", "foot pain", "hand pain", "wrist pain"], ids: ["xray_foot", "xray_hand", "boot", "crutches", "wrist_brace", "urgent"] },
  { phrases: ["std", "sti", "sexual health"], ids: ["sti", "urine", "pcp"] },
  { phrases: ["diabetes", "blood sugar"], ids: ["a1c", "cgm", "pcp"] },
  { phrases: ["thyroid", "fatigue", "tired", "anemia", "low iron"], ids: ["tsh", "ferritin", "vitd", "b12", "cbc", "panel"] },
  { phrases: ["sick visit", "flu", "sore throat", "ear infection", "uti", "fever"], ids: ["urgent", "virtual", "pcp", "urine"] },
];

export function synonymIdsForQuery(query) {
  const norm = searchText(query).trim();
  if (norm.length < 2) return new Set();
  const qWords = norm.split(/[^a-z0-9]+/).filter(Boolean);
  const hits = new Set();
  for (const entry of SYMPTOM_SYNONYMS) {
    for (const phrase of entry.phrases) {
      if (norm === phrase || norm.includes(phrase) || (norm.length >= 4 && phrase.startsWith(norm))) {
        for (const id of entry.ids) hits.add(id);
        break;
      }
      const pWords = phrase.split(" ");
      if (qWords.length === pWords.length && qWords.every((w, i) => w === pWords[i] || fuzzyTokenMatch(w, [pWords[i]]))) {
        for (const id of entry.ids) hits.add(id);
        break;
      }
    }
  }
  return hits;
}

export function searchServices(query, group, itemList, groupNames = {}) {
  const words = searchText(query).split(/[^a-z0-9]+/).filter(Boolean);
  const synIds = words.length ? synonymIdsForQuery(query) : new Set();
  return [...itemList]
    .filter((it) => (words.length ? true : !group || it.group === group))
    .map((it) => {
      if (!words.length) return { it, score: 1 };
      const name = searchText(it.name);
      const rest = searchText(`${it.words || ""} ${(it.codes || []).join(" ")} ${groupNames[it.group] || ""}`);
      const nameTokens = name.split(/[^a-z0-9]+/).filter(Boolean);
      const restTokens = rest.split(/[^a-z0-9]+/).filter(Boolean);
      let score = 0;
      let matchedAll = true;
      for (const w of words) {
        const at = new RegExp(`(^|[^a-z0-9])${w}`);
        if (at.test(name)) score += 3;
        else if (at.test(rest)) score += 1;
        else if (fuzzyTokenMatch(w, nameTokens)) score += 2;
        else if (fuzzyTokenMatch(w, restTokens)) score += 0.7;
        else {
          matchedAll = false;
          break;
        }
      }
      if (!matchedAll) {
        if (synIds.has(it.id)) return { it, score: 1.5 };
        return null;
      }
      if (synIds.has(it.id)) score += 0.5;
      return { it, score };
    })
    .filter(Boolean)
    .sort((a, b) => b.score - a.score)
    .map(({ it }) => it);
}

/** True when a query looks like a billing code or code prefix (CPT/HCPCS/MS-DRG). */
export function looksLikeCodeQuery(query) {
  const clean = String(query || "").trim();
  return /^(?:ms-drg-)?(?:\d{2,5}|[a-ce-z]\d{1,4})$/i.test(clean);
}

/** Remove internal single-letter bucket suffixes like " · E" from R2 group labels. */
export function cleanCodeGroupLabel(name) {
  return String(name || "").replace(/\s*·\s*[A-Z]\b/g, "").trim();
}
