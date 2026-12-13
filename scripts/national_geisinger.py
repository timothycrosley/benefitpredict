"""2027 Pennsylvania Geisinger Marketplace plans and six-tier pharmacy benefits."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from zipfile import ZipFile

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

FORMULARY = "https://www.geisinger.org/-/media/onegeisinger/files/pdfs/shared-pdfs/formulary-updates/marketplace-formulary-2027.pdf?sc_lang=en&hash=1B2FF3F3E239CA0DC11392D16DF61B69"
SOURCE = "https://www.geisinger.org/health-plan/find/covered-drug-pharmacy/marketplace"
DIGEST = "595df53a61837527a35707a6a34b781fe5a6d150fdd583de0753972d494f2696"

# The individual plan guide (hash checked in national_pa) groups products by
# medical deductible. Confirm the separate drug balance and medical maximum
# against the state filing before attaching anything.
COMBINED = ["No Charge after deductible"] * 5
GOLD = [
    "$3",
    "$20",
    "$45 after deductible",
    "$80 after deductible",
    "50% after deductible",
]
# Guide page, self-only deductible(s), medical maximum, hospital, drug tiers 2–6.
SCHEDULES = {
    0: ((10,), [0, 0], 12000, "$1600", ["$3", "$20", "$50", "$85", "50% up to $150"]),
    500: ((10,), [500, 500], 8700, "20% after deductible", GOLD),
    3250: (
        (10, 11),
        [3250, 0],
        8700,
        "30% after deductible",
        ["$3", "$15", "$35", "$55", "40% up to $150"],
    ),
    250: ((11,), [250, 500], 11500, "20% after deductible", GOLD),
    2500: ((11,), [2500, 500], 6500, "20% after deductible", GOLD),
    4000: ((11,), [4000, 500], 7450, "20% after deductible", GOLD),
    4900: (
        (13,),
        [4900, 500],
        11000,
        "30% after deductible",
        [
            "$3",
            "$20",
            "$50 after deductible",
            "$85 after deductible",
            "50% after deductible",
        ],
    ),
    8000: ((14,), [8000], 8000, COMBINED[0], COMBINED),
    8400: ((14,), [8400], 11000, COMBINED[0], COMBINED),
    8500: ((14,), [8500], 9000, COMBINED[0], ["$10", "$25", "50%", "50%", COMBINED[0]]),
    10500: ((14,), [10500], 12000, COMBINED[0], COMBINED),
    12000: ((15,), [12000], 12000, COMBINED[0], COMBINED),
}


def attach(plan, page):
    pages, balances, maximum, hospital, tiers = SCHEDULES[plan["ded"][0]]
    if (
        page not in pages
        or plan["ded"] != balances
        or plan["max"] != [maximum]
        or not plan["name"].startswith("Geisinger Marketplace")
        or ("Pharmacy First" in plan["name"]) != (balances[0] == 8500)
    ):
        raise ValueError(plan["id"])
    # The guide gives single and whole-family thresholds. It doesn't identify
    # per-person thresholds under a family policy.
    family_ded = {
        0: 0,
        500: 1000,
        3250: 6500,
        250: 500,
        2500: 5000,
        4000: 8000,
        4900: 9800,
        8000: 16000,
        8400: 16800,
        8500: 17000,
        10500: 21000,
        12000: 24000,
    }
    family_max = {
        0: 24000,
        500: 17400,
        3250: 17400,
        250: 23000,
        2500: 13000,
        4000: 14900,
        4900: 22000,
        8000: 16000,
        8400: 22000,
        8500: 18000,
        10500: 24000,
        12000: 24000,
    }
    plan["family"] = {
        "ded": [[None, family_ded[balances[0]]]],
        "max": [[None, family_max[balances[0]]]],
    }
    if len(balances) == 2:
        plan["family"]["ded"].append([None, {0: 0, 500: 1000}[balances[1]]])
    plan["links"]["Drug list"] = SOURCE
    b = plan["benefits"]
    b["Inpatient hospital stay"] = hospital
    b["Outpatient hospital services"] = hospital
    b.setdefault("Emergency room", COMBINED[0])
    for i, price in enumerate(["No Charge", *tiers], 1):
        b[f"Tier {i} drugs"] = price


def labels(rxnorm, prices):
    # A generic must match one exact RxNorm product by its full name or a
    # structured product label. Do not remove salts or guess release duration.
    result = defaultdict(set)
    for code, (name, _, unit) in prices["products"].items():
        if unit in ("tablet", "capsule") and "[" not in name:
            result[name.lower()].add(code)
    with ZipFile(rxnorm) as book:
        if prices["rxnorm"] not in book.namelist():
            raise ValueError("Rebuild CMS prices using the current RxNorm release")
        with book.open("rrf/RXNCONSO.RRF") as source:
            for line in source:
                if b"|MTHSPL|DP|" not in line:
                    continue
                f = line.decode().split("|")
                if f[16] != "N":
                    continue
                name = f[14].lower()
                if "[" in name:
                    continue
                name = re.sub(
                    r"oral (tablet|capsule), delayed release$",
                    r"delayed release oral \1",
                    name,
                )
                result[name].add(f[0])
    return {
        name: code
        for name, codes in result.items()
        if len(codes) == 1
        and (code := next(iter(codes))) in prices["products"]
        and "[" not in prices["products"][code][0]
    }


def products(name, ids):
    # Only distribute the common ingredient across a list of explicit doses.
    group = re.fullmatch(r"([a-z]+(?: [a-z]+)*) \(([^()]+)\)", name)
    entries = [name]
    if (
        group
        and all(re.match(r"\d", dose) for dose in group[2].split(", "))
        and ", " in group[2]
    ):
        entries = [group[1] + " " + dose for dose in group[2].split(", ")]
    for entry in entries:
        m = re.fullmatch(
            r"([a-z]+(?: [a-z]+)*) (\d+(?:\.\d+)? (?:mcg|mg)) (tab|cap)( dr)?", entry
        )
        if not m:
            yield entry, ""
            continue
        ingredient, dose, form, dr = m.groups()
        form = "tablet" if form == "tab" else "capsule"
        release = "delayed release " if dr else ""
        label = f"{ingredient} {dose} {release}oral {form}"
        yield entry, ids.get(label, "")


def rule(name, tier, note):
    codes = set(re.findall(r"(?:^|, )([A-Z-]+)(?= |,|$)", note))
    if codes - {"PA", "PA-NSO", "ST", "QL", "PN", "SP", "AL", "LA"}:
        raise ValueError(note)
    extra = []
    if not re.search(r"\d+(?:\.\d+)?\s*(?:mcg|mg|gm|ml|%|units?)", name, re.IGNORECASE):
        extra.append("Strength unspecified")
    prior = "1" if "PA" in codes else "0"
    if "PA-NSO" in codes:
        prior = "?"
        extra.append("Preapproval required for new starts")
    elif "prior authorization" in note.lower() and prior == "0":
        prior = "?"
        extra.append("Preapproval depends on eligibility")
    if re.search(
        r"(?:sumatriptan|rizatriptan|naratriptan|almotriptan|frovatriptan|eletriptan|zolmitriptan|imitrex|zomig|maxalt|relpax|amerge|axert|frova|treximet)\b",
        name,
        re.IGNORECASE,
    ):
        codes.add("QL")
        extra.append(
            "Triptans share a limit of 16 units per 28 days across products and forms"
        )
    if tier == "6" or "SP" in codes:
        extra.append("Up to a 34-day supply unless a shorter limit applies")
    flags = prior + ("1" if "ST" in codes else "0") + ("1" if "QL" in codes else "0")
    descriptions = {
        "QL": "Quantity limit",
        "PN": "Plan note",
        "AL": "Age limit",
        "SP": "Specialty vendor",
        "LA": "Limited pharmacy access",
    }
    for part in re.split(r", (?=(?:PA-NSO|PA|ST|QL|AL|SP|LA|PN)\b)", note):
        token = part.split(" ")[0]
        if token in descriptions:
            extra.append(descriptions[token] + part[len(token) :])
        elif token not in ("", "ST", "PA", "PA-NSO"):
            raise ValueError(part)
    return "Tier " + tier, flags, " · ".join(extra)


def parse(path, ids):
    rules = {}
    rows = []
    counts = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[15:189]:
            (table,) = page.extract_tables()
            if table[0] != ["Drug Name", "Drug Tier", "Requirements/Limits"]:
                raise ValueError(page.page_number)
            for name, tier, note in table[1:]:
                if tier is None and note is None:
                    continue
                counts[tier] += 1
                name = " ".join(name.replace("-\n", "-").split())
                note = " ".join(note.split())
                for label, code in products(name, ids):
                    entry = rule(label, tier, note)
                    rows.append([label, rules.setdefault(entry, len(rules)), code])
            page.close()
    if [counts[str(t)] for t in range(1, 7)] != [695, 76, 972, 1327, 126, 639]:
        raise ValueError(counts)
    return {
        "year": 2027,
        "sources": [SOURCE, FORMULARY],
        "rows": sorted(rows),
        "rules": list(rules),
    }


def add(cache, out, us, mapping):
    plans = set()
    for path in (us / "data/PA27").glob("*.json"):
        for p in json.loads(path.read_bytes())["plans"]:
            if not p["id"].startswith(("22444PA", "75729PA")):
                continue
            if (
                p["links"].get("Drug list") != SOURCE
                or "Tier 6 drugs" not in p["benefits"]
            ):
                raise ValueError(p["id"])
            plans.add(p["id"])
    if len(plans) != 66 or plans.intersection(mapping):
        raise ValueError("Review Geisinger marketplace plans")
    path = fetch(cache / "geisinger.pdf", FORMULARY)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review revised Geisinger Marketplace formulary")
    data = parse(
        path,
        labels(
            cache.parent / "rxnorm.zip",
            json.loads((us / "rx/products.json").read_bytes()),
        ),
    )
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(plans), key))
    return {key}
