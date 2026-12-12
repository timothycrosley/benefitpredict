"""Read insurers' drug lists (formularies) from their PDFs.

Every list is a ruled table of drug name, tier, and notes, in one or two columns per page. Rows are found from
the printed rules and columns from the header, which copes with names and notes that wrap over several lines.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from benefitpredict.regions.wa.king.medicines import MEDICINES

PRIME = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/{y}/Formularies/HIM/{y}_{c}_Four_Tier_Drug_List_Metallic.pdf"
AMBETTER = "https://www.ambetterhealth.com/content/dam/centene/Coordinated%20Care/ambetter/PDFs/{}"
CHPW = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/pharmacy/CS_RX010_Formulary_{}.pdf"
UHC = "https://www.uhc.com/content/dam/uhcdotcom/en/ifp/pdls/{}.pdf"
WELLPOINT = "https://fm.formularynavigator.com/FBO/143/{}_Select_4_Tier_WA_IND.pdf"
MOLINA = "https://www.molinahealthcare.com/-/media/Project/PWS/Healthcare/PDF/PDF/IFP/WA/MHWA-MARKETPLACE-FORMULARY-EN-508.pdf"
KAISER = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/formularies/wa/if-sg-drug-formulary-wa-en.pdf"

# list id -> year -> PDF.
LISTS: dict[str, dict[int, str]] = {
    "ambetter-cascade": {2026: AMBETTER.format("2026-wa-cascade-formulary.pdf"), 2027: AMBETTER.format("2027-wa-cascade-formulary.pdf")},
    "ambetter": {2026: AMBETTER.format("2026-wa-formulary.pdf"), 2027: AMBETTER.format("2027-wa-formulary.pdf")},
    "bridgespan": {y: PRIME.format(y=y, c="BSH") for y in (2026, 2027)},
    "chpw": {y: CHPW.format(y) for y in (2026, 2027)},
    "kaiser": {2026: KAISER, 2027: KAISER},  # one list, November 2026 through 2027
    "lifewise": {2026: "https://www.lifewisewa.com/documents/052167_2026.pdf"},
    "molina": {2026: MOLINA, 2027: "https://www.molinahealthcare.com/-/media/project/pws/healthcare/pdf/pdf/ifp/wa/materials/formulary/2027/english/WAFormulary27.pdf"},
    "premera": {y: f"https://www.premera.com/documents/062278_{y}.pdf" for y in (2026, 2027)},
    "premera-hsa": {y: f"https://www.premera.com/documents/052145_{y}.pdf" for y in (2026, 2027)},
    "regence": {y: PRIME.format(y=y, c="RBW") for y in (2026, 2027)},
    "uhc": {2026: UHC.format("IFP2895550-WA_UHC_IFP_PY26"), 2027: UHC.format("IFP_M58661-WA_UHC_IFP_PY27_PDL_v2")},
    "wellpoint": {y: WELLPOINT.format(y) for y in (2026, 2027)},
}

_TIER = re.compile(r"^(?:tier\s*)?(\$0|[0-6][ab+]?|nf|nc|mb?|be|p|prev|c|dme)$", re.I)


def _cluster(values: list[float], gap: float) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > gap:
            out.append(v)
    return out


def _columns(words: list[dict]) -> list[tuple[float, float, float]]:
    """``(top of table, centre of the tier column, left edge of the half)`` for each half of the page."""
    heads = []
    for w in words:
        if w["text"].strip(":") not in ("Tier", "Status") or w["top"] > 190:
            continue
        # "Drug Name" starts each half, on the same line or just above or below.
        starts = [d for d in words if d["text"] in ("Drug", "Community", "Coverage", "Prescription") and abs(d["top"] - w["top"]) < 22 and d["x0"] < w["x0"] - 40]
        left = max((d["x0"] for d in starts), default=None)
        if left is not None:
            heads.append((w["bottom"], (w["x0"] + w["x1"]) / 2, left))
    # The word "Tier" also appears in the rows below; the header is the topmost.
    top = min((h[0] for h in heads), default=0)
    return sorted((h for h in heads if h[0] < top + 15), key=lambda h: h[1])


def read_page(page, previous: list | None = None) -> tuple[list[tuple[str, str, str]], int, list]:
    """Rows of ``(name, tier, notes)``, how many bands held more than one tier (a misread), and the columns.

    A page without its own header continues the table from the ``previous`` page's columns.
    """
    words = page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False)
    heads = _columns(words) or [(20, centre, left) for _, centre, left in previous or []]
    if not heads:
        return [], 0, []
    edges_h = [e for e in page.edges if e["orientation"] == "h"]
    edges_v = [e for e in page.edges if e["orientation"] == "v"]
    rows, odd = [], 0
    lefts = [h[2] if h[2] is not None else 0 for h in heads]
    for i, (bottom, centre, _) in enumerate(heads):
        start = lefts[i] - 4 if lefts[i] else (0 if i == 0 else centre - 170)
        end = lefts[i + 1] - 4 if i + 1 < len(heads) else page.width
        near = [e["x0"] for e in edges_v if e["bottom"] > bottom]
        left = max((x for x in near if centre - 60 < x < centre - 4), default=centre - 18)
        right = min((x for x in near if centre + 4 < x < centre + 60), default=centre + 18)
        # Rules under the drug name mark the rows. Some lists also box each tier, which would split a row.
        under = lambda x: _cluster([e["top"] for e in edges_h if e["x0"] <= x <= e["x1"] and e["top"] > bottom - 4], 2.5)  # noqa: B023, E731
        lines = under((start + left) / 2)
        if len(lines) < 0.6 * len(under(centre)) / (2 if len(lines) > 8 else 1):
            lines = under(centre)
        lines = [bottom - 1, *[y for y in lines if y > bottom + 3], page.height]
        bands = list(zip(lines, lines[1:]))
        while bands:
            top, low = bands.pop(0)
            band = [w for w in words if top - 1 <= (w["top"] + w["bottom"]) / 2 < low and start <= (w["x0"] + w["x1"]) / 2 < end]
            cells = [w for w in band if left <= (w["x0"] + w["x1"]) / 2 < right]
            name = " ".join(w["text"] for w in band if (w["x0"] + w["x1"]) / 2 < left)
            if not cells:
                # A wrapped strength list, like "10 mg, 20 mg," then "40 mg" below a rule.
                if rows and name and re.match(r"(mg|mcg|unit|%|\(|[\d.,]+)(?![a-z])", name) and re.search(r"[\d,]$|-$", rows[-1][0]):
                    rows[-1] = (f"{rows[-1][0]} {name}", *rows[-1][1:])
                continue
            hit = _TIER.match(" ".join(w["text"] for w in cells))
            if not hit:
                split = [y for y in under(centre) if top + 3 < y < low - 3]
                several = len(re.findall(r"\b(?:[0-6][AB]?|NF)\b", " ".join(w["text"] for w in cells))) > 1
                if several and split:
                    edges = [top, *split, low]
                    bands = list(zip(edges, edges[1:])) + bands
                odd += several and not split
                continue
            notes = " ".join(w["text"] for w in band if (w["x0"] + w["x1"]) / 2 >= right)
            if name:
                rows.append((name, hit[1].upper(), notes))
    return rows, odd, heads


def read_boxes(page) -> list[tuple[str, str, str]]:
    """The same rows by pdfplumber's own table finder, which needs fully drawn boxes but keeps wrapped names whole."""
    rows = []
    for table in page.extract_tables():
        for cells in table:
            cells = [(c or "").replace("\n", " ").strip() for c in cells]
            if len(cells) == 3 and cells[0] and (hit := _TIER.match(cells[1])):
                rows.append((cells[0], hit[1].upper(), cells[2]))
    return rows


def read_list(pdf: Path) -> dict:
    """Everything in one drug list: its rows, and the full text to double-check anything that seems missing."""
    import pdfplumber  # only needed to refresh the lists

    rows, odd, text, heads = [], 0, [], []
    with pdfplumber.open(pdf) as doc:
        for page in doc.pages:
            found, bad, heads = read_page(page, heads)
            boxed = read_boxes(page)
            rows += boxed if len(boxed) >= len(found) else found
            odd += bad
            text.append(page.extract_text() or "")
            page.close()
    return {"rows": rows, "odd": odd, "text": re.sub(r"\s+", " ", " ".join(text)).lower()}


def load_list(pdf: Path) -> dict:
    """``read_list`` with a cache beside the PDF, since reading takes a minute or so."""
    cache = pdf.with_suffix(".json")
    if not cache.exists() or cache.stat().st_mtime < pdf.stat().st_mtime:
        cache.write_text(json.dumps(read_list(pdf)), encoding="utf-8")
    return json.loads(cache.read_text(encoding="utf-8"))


# How each list's own labels line up with a plan's four drug copays. 0 is free preventive care.
_SHIFTED = {"1": 0, "2": 1, "3": 2, "4": 3, "5": 4}
_TIERS: dict[str, dict[str, int]] = {
    "uhc": _SHIFTED,
    "molina": {"PREV": 0, **_SHIFTED},
    "premera-hsa": {"1": 1, "2": 4},  # two tiers: everything else, and specialty
}
_PLAIN = {"$0": 0, "0": 0, "P": 0, "PREV": 0, "1": 1, "1A": 1, "1B": 1, "2": 2, "2+": 2, "3": 3, "4": 4}
_MEDICAL, _EXCLUDED = {"M", "MB"}, {"NF", "NC", "BE"}

_FORMS = {
    "tab": r"\btab|caplet|\btb(24|12|dp|cr|ec)\b|\btbcr\b|\btbec\b|\btbdp\b",
    "cap": r"\bcap|\bcp(24|12|ep|dr|cr)\b|\bcpep\b|\bcpdr\b|\bcp24\b|pulvule",
    "inj": r"\binj|subcut|intramus|\bpen\b|syringe|autoinj|auto-inj|\bsoln?\b|solution|\bsopn\b|\bsoaj\b|\bsosy\b|\bsoct\b|\bvial|\bkit\b|\bajkt\b|\bpskt\b|\bpnkt\b",
    "inhaler": r"inhal|\baer|\baepb\b|\baers\b|\bhfa\b|diskus|inhub|ellipta|\bact\b",
    "nasal": r"nasal|\bsusp\b|\bsoln\b|spray|\bna\b",
    "patch": r"patch|\bpt(24|72|tw|wk)\b|\bpttw\b|\bptwk\b|transderm|\btd\b",
    "cream": r"cream|\bcrea\b|\bgel\b|topical|external|\bex\b",
    "film": r"film",
}
_ANY_FORM = re.compile("|".join(f"(?:{p})" for p in _FORMS.values()) + r"|\bsusr\b|\bsusp|\bconc\b|\bsyrp\b|\boint|lotion|\bsupp|powder|packet|elixir|\bodt\b|chew|\bchew\b")
_NOT_ORAL = {"inj", "inhaler", "nasal", "patch", "cream", "film"}
_EXTENDED = re.compile(r"\b(er|xr|xl|sr|la|cd|tb24|tb12|tbcr|cp24|cp12|cpcr|24 ?hr?|12 ?hr?)\b|extended|sustained|modified|osm")
_DOSES = re.compile(r"\d[\d,]*(?:\.\d+)?|\.\d+")


def _doses(name: str) -> set[float]:
    if not re.search(r"\d ?(mg|mcg|unit|%|gm)|%", name):
        return set()
    return {float(x.replace(",", "")) for x in _DOSES.findall(re.sub(r"(\d) \.(\d)", r"\1.\2", name))}


def _is_version(name: str, kind: str, pattern: str, whole: bool = False) -> bool:
    """Whether a list row is this medicine and not a combination that merely starts with it."""
    hit = re.match(rf"(?:{pattern})", name)
    if not hit:
        return False
    if whole:
        return True
    rest = name[hit.end():]
    if kind == "brand":
        return not re.match(r"[a-z]|-[a-z]", rest)
    # "lisinopril-hydrochlorothiazide" and "amlodipine besylate & benazepril" are different medicines.
    return not re.match(r"[a-z]|( (hcl|hbr|sodium|besylate|calcium|potassium|succinate|tartrate|maleate|fumarate|hydrochloride|magnesium))* ?[-/&] ?[a-z]", rest)


def look_up(drug_list: dict, source: str, medicine, kind: str, version) -> dict:
    """How one list covers one version of a medicine.

    ``{"tier": 0-4, "pa", "st", "ql"}`` if covered, ``{"medical": True}`` if the medical benefit covers it,
    ``{"out": True}`` if it isn't on the list, or ``{"unsure": True}`` when the document mentions it somewhere
    this parser can't interpret. Never guesses: a wrong "not covered" is as harmful as a wrong "covered".
    """
    rows = []
    for name, tier, notes in drug_list["rows"]:
        low = re.sub(r"(?<=[a-z])- (?=[a-z])", "-", re.sub(r"\s+", " ", name.lower())).replace("*", "").strip()
        if _is_version(low, kind, version.pattern, version.combined):
            rows.append((low, tier, notes))
    total = len(rows)
    if medicine.form:
        form = re.compile(_FORMS[medicine.form])
        rows = [r for r in rows if form.search(r[0]) or not (_ANY_FORM.search(r[0]) or (medicine.form in _NOT_ORAL and re.search(r"\boral\b", r[0])))]
        rows = [r for r in rows if medicine.form not in ("tab", "cap") or medicine.release == "any" or bool(_EXTENDED.search(r[0])) == (medicine.release == "er") or not _ANY_FORM.search(r[0])]
    if medicine.form == "inhaler":
        rows = [r for r in rows if not re.search(r"nebul|inhalation solution", r[0])]
    if medicine.strength:
        rows = [r for r in rows if not _doses(r[0]) or medicine.strength in _doses(r[0])]
    tiers = _TIERS.get(source, _PLAIN)
    covered = [(tiers[t], n) for _, t, n in rows if t in tiers]
    if covered:
        flags = [(tier, {f: bool(re.search(rf"\b{f}\b", n)) for f in ("PA", "ST", "QL")}, n) for tier, n in covered]
        tier, best, note = min(flags, key=lambda f: (f[1]["PA"], f[1]["ST"], f[0], f[1]["QL"]))
        out = {"tier": tier, **{k.lower(): True for k, v in best.items() if v}}
        # Cost-sharing exceptions are not a substitute for the ordinary tier.
        # Only apply age alone when the restriction is stated in full.
        age = re.search(r"(?:PREV for ages |\$0 copay for members (?:between )?ages (?:of )?)(\d+)(?:-| to )(\d+)(?: years)?[ .]*$", note, re.I)
        if age:
            out["conditional"] = f"{age[1]}-{age[2]}"
        elif "$0" in note or "PREV " in note:
            if "$0" in note and all(x.strip() in {"DO", "$0", "QL", "PA", "ST"} for x in note.split(";")):
                out["tier"] = 0
            else:
                out["conditional"] = "prep" if re.search(r"\b(?:PrEP|HIV)\b|pre-exposure", note, re.I) else "verify"
        if re.search(r"\bAGE\s*\(", note):
            out["age_limit"] = True
        limit = re.search(r"QL ?\(([^()]{3,40})\)", note)
        return out | ({"limit": re.sub(r"\s+", " ", limit[1]).strip()} if limit else {})
    if any(t in _MEDICAL for _, t, _ in rows):
        return {"medical": True}
    if any(t in _EXCLUDED for _, t, _ in rows):
        return {"out": True}
    if total:
        return {"other": True}  # listed, but only in other strengths or forms
    # Brand names also appear in parentheses after their generic, which isn't coverage.
    text = re.sub(r"\([^()]*\)", " ", drug_list["text"])
    mention = re.search(rf"(?<![a-z-])(?:{version.pattern})", text)
    return {"unsure": True} if mention else {"out": True}


def list_for(plan: dict) -> str:
    """Which drug list a plan uses."""
    if plan["carrier"] == "ambetter":
        return "ambetter-cascade" if plan["standard"] else "ambetter"
    if plan["id"] == "49831WA1940008":  # Preferred Bronze HSA
        return "premera-hsa"
    return plan["carrier"]


def short_code(found: dict) -> str:
    """``look_up``'s answer in a few characters for the website: tier and restrictions, then optional quantity and preventive conditions."""
    for key, mark in (("out", "-"), ("unsure", "?"), ("other", "o"), ("medical", "m")):
        if key in found:
            return mark
    flags = "".join(mark for key, mark in (("pa", "p"), ("st", "s"), ("ql", "q"), ("age_limit", "a")) if found.get(key))
    return "|".join([f"{found['tier']}{flags}", found.get("limit", ""), found.get("conditional", "")]).rstrip("|")


def list_pdf(folder: Path, source: str, year: int) -> Path:
    # The old molina_2027.pdf cache entry contains a 2026 placeholder.
    suffix = "_jan" if (source, year) == ("molina", 2027) else ""
    return folder / f"{source}_{year}{suffix}.pdf"


def list_version(text: str, year: int) -> str:
    """Only quote explicit dates. A 2027 formulary may be current as of 2026."""
    match = re.search(
        r"\b(effective(?: as of)?|as of) ((?:[a-z]{3,9}\.? (?:\d{1,2},? )?|\d{1,2}[/-](?:\d{1,2}[/-])?)20\d{2})\b",
        text[:8000], re.I,
    )
    return f"{match[1].lower()} {match[2].title()}" if match else f"{year} edition"


def list_dates(folder: Path) -> dict[str, str]:
    return {f"{source}@{year}": list_version(load_list(list_pdf(folder, source, year))["text"], year)
            for source, years in LISTS.items() for year in years}


def drug_coverage(folder: Path) -> dict[str, dict[str, str]]:
    """``{drug id: {list@year: code}}`` for every medicine and list."""
    out: dict[str, dict[str, str]] = {}
    for source, years in LISTS.items():
        for year in years:
            drug_list = load_list(list_pdf(folder, source, year))
            if (source, year) == ("molina", 2027) and "2027" not in drug_list["text"][:2000]:
                raise ValueError("Unexpected Molina 2027 formulary. Check the document year before publishing.")
            for medicine in MEDICINES:
                for id_, kind, version in medicine.versions():
                    out.setdefault(id_, {})[f"{source}@{year}"] = short_code(look_up(drug_list, source, medicine, kind, version))
    return out
