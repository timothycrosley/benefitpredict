"""Join BCBSNM retail listings to the 2027 SBC products, excluding other years."""

import hashlib
import json
import re
from collections import defaultdict

import ijson
import pdfplumber

if __package__:
    from .national import SITE, save
    from .national_drug_labels import labels
    from .national_rx import normalize
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_drug_labels import labels
    from national_rx import normalize
    from national_sbc import fetch

BASE = "https://www.bcbsnm.com/aca-json/nm/"
DRUGS = BASE + "drugs_nm-1.json"
STORES = BASE + "pharmacy_provider_nm-1.json"


def matches(item, products):
    for row in item["plans"]:
        if (
            row["plan_id_type"] == "HIOS-PLAN-ID"
            and row["plan_id"] in products
            and 2027 in row["years"]
        ):
            yield row


def formulary(records, products):
    result = []
    for drug in records:
        groups = defaultdict(set)
        for p in matches(drug, products):
            name, tier, flags, code = normalize(drug, p)
            groups[tier, flags].add(p["plan_id"])
        if groups:
            if not code:
                raise ValueError("BCBSNM drug missing RxNorm")
            result.append(
                [
                    name,
                    code,
                    [
                        [tier, flags, sorted(ids)]
                        for (tier, flags), ids in sorted(groups.items())
                    ],
                ]
            )
    return sorted(result)


def directory(records, products):
    results = {}
    for store in records:
        if store["type"] != "FACILITY":
            continue
        for addr in store["addresses"]:
            if addr["state"] != "NM":
                continue
            tiers = {
                (p["plan_id"], p["network_tier"]) for p in matches(store, products)
            }
            if not tiers:
                continue
            # Apply one selected tier only when the whole comparison agrees.
            levels = {tier for _, tier in tiers}
            if (
                {pid for pid, _ in tiers} != products
                or len(levels) != 1
                or not levels <= {"PREFERRED", "NON-PREFERRED"}
            ):
                raise ValueError("Review plan-specific BCBSNM pharmacy tiers")
            street = " ".join(x for x in [addr["address"], addr.get("address1")] if x)
            label = ", ".join(
                (store["facility_name"], street, addr["city"], addr["zip"][:5])
            )
            preferred = "PREFERRED" in levels
            if results.setdefault(label, preferred) != preferred:
                results[label] = None
    return sorted(results.items())


CLEAR = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_NM_5T_HIE.pdf"
CLEAR_DIGEST = "2548cbf1d676dfeb0e7a1b0af9ed289e84ccb4f9b11a957b73e123f750c3a3ab"
TIERS = (
    "GENERIC",
    "PREFERRED-BRAND",
    "NON-PREFERRED-BRAND",
    "PREFERRED-SPECIALTY",
    "NON-PREFERRED-SPECIALTY",
)


def clear_rows(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != CLEAR_DIGEST:
        raise ValueError("Review the 2027 five-tier BCBSNM drug list")
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[9:97]:
            for table in page.extract_tables():
                for row in table:
                    if len(row) == 3 and row[1] in ("1", "2", "3", "4", "5") and row[0]:
                        yield (
                            " ".join(row[0].split()),
                            row[1],
                            " ".join((row[2] or "").split()),
                            page.page_number,
                        )
            page.close()


def clear_matches(entries, ids, products):
    # Lowercase generic oral products only. Match the full ingredient, dose,
    # form and release to a unique structured label, never just a name.
    candidates = defaultdict(set)
    for name, tier, note, page in entries:
        name = re.sub(r" \([A-Z][^()]*\)$", "", name).replace(" (base equiv)", "")
        match = re.fullmatch(
            r"([a-z]+(?: [a-z]+)*?) (ec tab|tab dr|tab delayed release|tab|cap|cap dr|cap delayed release) (.+)",
            name,
        )
        if not match:
            continue
        ingredient, form, doses = match.groups()
        unit = "tablet" if "tab" in form else "capsule"
        release = "delayed release " if " " in form else ""
        for dose in doses.split(", "):
            if not re.fullmatch(r"\d+(?:\.\d+)? (?:mg|mcg)", dose):
                continue
            suffix = f"{dose} {release}oral {unit}"
            code = ids.get(ingredient + " " + suffix)
            if code and products[code][0].lower().endswith(" " + suffix):
                candidates[code].add((tier, note, page))
    return {
        key: next(iter(values))
        for key, values in candidates.items()
        if len(values) == 1
    }


def add_clear(rules, match, clear_ids):
    if not match:
        return None
    tier, note, page = match
    # Leave special-benefit exceptions and conflicting restrictions unpriced.
    if re.sub(r"\([^)]*\)|\b(?:QL|PA|ST)\b|[, ]", "", note):
        return None
    flags = "".join(
        "1" if re.search(r"\b" + key + r"\b", note) else "0"
        for key in ("PA", "ST", "QL")
    )
    found = False
    for entry in rules:
        if (
            entry[0] == "Tier unknown"
            and set(entry[2]) <= clear_ids
            and entry[1] == flags
        ):
            entry[0] = TIERS[int(tier) - 1]
            found = True
    return page if found else None


def build_retail(cache, plans):
    products = {p["id"].split("-")[0] for p in plans}
    sources = json.loads(fetch(cache / "index", BASE + "index_nm.json").read_bytes())
    if (
        DRUGS not in sources["formulary_urls"]
        or STORES not in sources["provider_urls"]
        or len(products) != 8
    ):
        raise ValueError("Review BCBSNM directory URLs and products")
    drugs = formulary(json.loads(fetch(cache / "drugs", DRUGS).read_bytes()), products)
    with fetch(cache / "pharmacy_provider", STORES).open("rb") as f:
        stores = directory(ijson.items(f, "item"), products)
    clear_ids = {
        p["id"].split("-")[0] for p in plans if p["name"].startswith("Clear Cost")
    }
    prices = json.loads((SITE / "rx/products.json").read_bytes())
    ids = labels(cache.parent.parent / "rxnorm.zip", prices)
    entries = list(clear_rows(fetch(cache / "clear.pdf", CLEAR)))
    if len(entries) != 2997 or len(clear_ids) != 2:
        raise ValueError("Check five-tier New Mexico plans and listings")
    matches_by_id = clear_matches(entries, ids, prices["products"])
    pages = {}
    # Store identical rule sets once. The group IDs retain exact plan matches.
    groups = {}
    rows = []
    for name, code, rules in drugs:
        page = add_clear(rules, matches_by_id.get(code), clear_ids)
        if page:
            pages[code] = page
        key = json.dumps(rules)
        if key not in groups:
            groups[key] = len(groups)
        rows.append([name, code, groups[key]])
    covered = {pid for _, _, rules in drugs for _, _, ids in rules for pid in ids}
    if covered != products or len(stores) < 300 or len(rows) < 3500:
        raise ValueError("Incomplete BCBSNM retail data")
    save(
        SITE / "standards/NM2027-retail.json",
        {
            "stores": stores,
            "drugs": rows,
            "rules": [json.loads(k) for k in groups],
            "formulary": DRUGS,
            "directory": STORES,
            "clearSource": CLEAR,
            "pages": pages,
        },
    )
