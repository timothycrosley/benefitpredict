// Fuzzy + synonym-aware search helpers for BenefitPredict care pickers.
// Pure functions so Node unit tests can verify typo tolerance and symptom lookup.

// Keep the strength and unit together, including decimal doses like 2.5 mg.
export function searchText(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/['’]/g, "")
    .replace(/&/g, " and ")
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

const ALPHA_WORD = /^[a-z]+$/;

/** Fuzzy match restricted to purely alphabetic words (never billing codes or numeric doses). */
export function fuzzyTokenMatch(queryWord, targetTokens) {
  if (queryWord.length < 4 || !ALPHA_WORD.test(queryWord)) return false;
  const maxDist = queryWord.length >= 7 ? 2 : 1;
  for (const tok of targetTokens) {
    if (tok.length < 4 || !ALPHA_WORD.test(tok)) continue;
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
  { phrases: ["skin", "rash", "dermatology", "dermatologist", "cyst"], ids: ["biopsy", "freeze", "mole", "allergy_test", "specialist"] },
  { phrases: ["sleep apnea", "snoring"], ids: ["cpap_kit", "cpap_machine", "bipap"] },
  { phrases: ["broken bone", "fracture", "sprain", "ankle", "foot pain", "hand pain", "wrist pain"], ids: ["xray_foot", "xray_hand", "boot", "crutches", "wrist_brace", "urgent"] },
  { phrases: ["std", "sti", "sexual health"], ids: ["sti", "urine", "pcp"] },
  { phrases: ["diabetes", "blood sugar"], ids: ["a1c", "cgm", "pcp"] },
  { phrases: ["thyroid", "fatigue", "tired", "anemia", "low iron"], ids: ["tsh", "ferritin", "vitd", "b12", "cbc", "panel"] },
  { phrases: ["sick visit", "flu", "sore throat", "ear infection", "uti", "fever"], ids: ["urgent", "virtual", "pcp", "urine"] },
];

function phraseMatchesTokens(qWords, phrase) {
  const pWords = phrase.split(" ");
  if (pWords.length === 1) {
    const pw = pWords[0];
    return qWords.some((qw) => qw === pw || (pw.length >= 5 && fuzzyTokenMatch(qw, [pw])));
  }
  if (qWords.length < pWords.length) return false;
  for (let i = 0; i <= qWords.length - pWords.length; i++) {
    let ok = true;
    for (let j = 0; j < pWords.length; j++) {
      const qw = qWords[i + j];
      const pw = pWords[j];
      if (qw !== pw && !(pw.length >= 4 && fuzzyTokenMatch(qw, [pw]))) {
        ok = false;
        break;
      }
    }
    if (ok) return true;
  }
  return false;
}

export function synonymIdsForQuery(query) {
  const norm = searchText(query).trim();
  const qWords = norm.split(/[^a-z0-9]+/).filter(Boolean);
  if (!qWords.length) return new Set();
  const hits = new Set();
  for (const entry of SYMPTOM_SYNONYMS) {
    if (entry.phrases.some((phrase) => phraseMatchesTokens(qWords, phrase))) {
      for (const id of entry.ids) hits.add(id);
    }
  }
  return hits;
}

const PREFIX_STOP_WORDS = new Set(["with", "from", "into", "over", "only", "most", "some", "less", "more"]);

export function extractContrastQualifier(normQuery) {
  const q = String(normQuery || "").replace(/\b(?:no|non)\s+contrast\b|\bnoncontrast\b/g, "without contrast");
  if (/\b(?:with and without|without and with)\s+contrast\b/.test(q)) return "with_and_without";
  if (/\bwithout\s+contrast\b/.test(q)) return "without";
  if (/\bwith\s+contrast\b/.test(q)) return "with";
  return "";
}

export function contrastCompatible(queryContrast, itemContrast) {
  if (!queryContrast) return true;
  if (queryContrast === "with") return itemContrast !== "without";
  if (queryContrast === "without") return itemContrast !== "with" && itemContrast !== "with_and_without";
  if (queryContrast === "with_and_without") return itemContrast === "with_and_without";
  return true;
}

export function inferTextContrast(text) {
  const norm = searchText(text).replace(/[^a-z0-9]+/g, " ").trim();
  return extractContrastQualifier(norm);
}

/** Progressive ranked scoring for curated services on the same scale as vocabulary search. */
export function scoreServices(query, group, itemList, groupNames = {}) {
  const normQuery = searchText(query)
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .replace(/\b(?:no|non)\s+contrast\b|\bnoncontrast\b/g, "without contrast");
  const words = normQuery.split(" ").filter(Boolean);
  const items = [...itemList];
  if (!words.length) {
    return items.filter((it) => !group || it.group === group).map((it) => ({ it, score: 0, related: false }));
  }
  const queryContrast = extractContrastQualifier(normQuery);
  const upperQuery = String(query || "").trim().toUpperCase();

  const direct = [];
  const prefixShort = [];
  const fuzzyHits = [];

  const hasLongPrefix = (w, tokens) => w.length >= 4 && !PREFIX_STOP_WORDS.has(w) && tokens.some((t) => t.startsWith(w));
  const hasShortPrefix = (w, tokens) => w.length >= 2 && w.length <= 3 && tokens.some((t) => t.startsWith(w));
  const hasStrictFuzzy = (w, tokens) => w.length >= 5 && fuzzyTokenMatch(w, tokens.filter((t) => t.length >= 5));

  for (const it of items) {
    const itemContrast = it.contrast || inferTextContrast(`${it.name || ""} ${it.words || ""}`);
    if (!contrastCompatible(queryContrast, itemContrast)) continue;

    const nameNorm = searchText(it.name).replace(/[^a-z0-9]+/g, " ").trim();
    const restNorm = searchText(`${it.words || ""} ${(it.codes || []).join(" ")} ${groupNames[it.group] || ""}`)
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
    const nameTokens = nameNorm.split(" ").filter(Boolean);
    const restTokens = restNorm.split(" ").filter(Boolean);
    const allTokens = [...nameTokens, ...restTokens];
    const nameSet = new Set(nameTokens);
    const allSet = new Set(allTokens);
    const itemCodes = (it.codes || []).map((c) => String(c).toUpperCase());

    let score = 0;
    let bucket = "direct";

    if (itemCodes.includes(upperQuery)) {
      score = 100;
    } else if (normQuery === nameNorm) {
      score = 92;
    } else if (words.every((w) => allSet.has(w))) {
      const nameHits = words.filter((w) => nameSet.has(w)).length;
      score = Math.min(84, 70 + nameHits * 3 + (nameNorm.startsWith(normQuery) ? 5 : 0));
    } else if (words.every((w) => allSet.has(w) || hasLongPrefix(w, allTokens))) {
      const nameHits = words.filter((w) => nameSet.has(w) || hasLongPrefix(w, nameTokens)).length;
      score = Math.min(65, 50 + nameHits * 3);
    } else if (words.every((w) => allSet.has(w) || hasLongPrefix(w, allTokens) || hasShortPrefix(w, allTokens))) {
      score = 15;
      bucket = "short_prefix";
    } else if (words.every((w) => allSet.has(w) || hasLongPrefix(w, allTokens) || hasStrictFuzzy(w, allTokens))) {
      score = 20;
      bucket = "fuzzy";
    }

    if (score > 0) {
      const entry = { it, score, related: false, fuzzy: bucket === "fuzzy" };
      if (bucket === "direct") direct.push(entry);
      else if (bucket === "short_prefix") prefixShort.push(entry);
      else fuzzyHits.push(entry);
    }
  }

  const seen = new Set(direct.map(({ it }) => it.id));
  const related = [];
  const synIds = synonymIdsForQuery(query);
  if (synIds.size) {
    for (const it of items) {
      if (!synIds.has(it.id) || seen.has(it.id)) continue;
      const itemContrast = it.contrast || inferTextContrast(`${it.name || ""} ${it.words || ""}`);
      if (!contrastCompatible(queryContrast, itemContrast)) continue;
      related.push({ it, score: 30, related: true });
      seen.add(it.id);
    }
  }

  const out = [...direct, ...related];
  if (direct.length < 2 && related.length === 0) {
    for (const entry of fuzzyHits) {
      if (!seen.has(entry.it.id)) {
        out.push(entry);
        seen.add(entry.it.id);
      }
    }
  }
  for (const entry of prefixShort) {
    if (!seen.has(entry.it.id)) {
      out.push(entry);
      seen.add(entry.it.id);
    }
  }

  return out.sort((a, b) => b.score - a.score);
}

export function searchServices(query, group, itemList, groupNames = {}) {
  return scoreServices(query, group, itemList, groupNames).map(({ it }) => it);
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
