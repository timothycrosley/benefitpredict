"""Check standard HCSC schedules against the insurer index and pinned 2026 SBCs."""

import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

SOURCES = json.loads(
    Path(__file__).with_name("national_hcsc_sources.json").read_bytes()
)
# Reviewed in-network schedules, SBC pages 2–4. Plain dollars waive the
# deductible. Percentages follow the deductible, as do amounts ending in d.
# Diagnostics assume freestanding facilities. Mental health is office-only.
MEDICAL = (
    "Primary care",
    "Specialist",
    "Lab tests",
    "X-rays",
    "Imaging",
    "Urgent care",
    "Emergency room",
    "Outpatient mental health",
)
SIX = (
    "Preferred generic drugs",
    "Non-preferred generic drugs",
    "Preferred brand drugs",
    "Non-preferred brand drugs",
    "Preferred specialty drugs",
    "Non-preferred specialty drugs",
)
FOUR = (
    "Generic drugs",
    "Preferred brand drugs",
    "Non-preferred brand drugs",
    "Specialty drugs",
)
# Standard retail fills at a participating, non-preferred pharmacy when
# pharmacy tiers differ. Do not conflate drug tiers with pharmacy tiers.
SCHEDULES = {
    "bhsa34bav": "50 120 250 250 450 120 50% 50 | 15 150 35% 40% 45% 50%",
    "bhsh31bav": "65 105 100 150 300 105 50% 65 | 10% 15% 20% 30% 40% 50%",
    "bosd74blf": "20 50% 50% 50% 50% 60 50% 50% | 0d 10% 20% 35% 45% 50%",
    "bosd90blf": "30 140 250 250 450 150 50% 30 | 40 150 35% 40% 45% 50%",
    "bpsa31bce": "50% 50% 40% 40% 40% 50% 50% 50% | 35 175 30% 40% 45% 50%",
    "bpsh31bce": "45 50% 40% 40% 40% 60 50% 50% | 20 30 35% 40% 45% 50%",
    "cpsh30bce": "0d 0d 0d 0d 0d 0d 0d 0d | 0d 0d 0d 0d 0d 0d",
    "ghsa32bav": "15 60 30 30 250 60 30% 15 | 0 20 20% 30% 40% 50%",
    "ghsh30bav": "20 40 40 40 250 40 30% 20 | 10% 15% 20% 30% 40% 50%",
    "gosd86blf": "20% 40% 40% 40% 40% 40% 40% 20% | 10% 20% 30% 35% 45% 50%",
    "gose02blf": "10 60 30 30 250 60 30% 10 | 0 20 20% 30% 40% 50%",
    "gpsd70bce": "5 45 20% 20% 20% 45 30% 5 | 10 20 60 40% 45% 50%",
    "gpsh30bce": "20 30% 20% 20% 20% 25 30% 30% | 0 20 30% 40% 45% 50%",
    "shsa33bav": "65 90 90 90 250 90 50% 65 | 5 15 35% 40% 45% 50%",
    "shsh30bav": "35 90 40 40 350 90 50% 35 | 0d 10% 20% 30% 40% 50%",
    "sosd79blf": "30 85 40% 40% 40% 45 40% 30 | 0d 10% 20% 30% 40% 50%",
    "sosd94blf": "65 90 90 90 250 100 50% 65 | 5 15 15% 40% 45% 50%",
    "spsb44bce": "30 40 30% 30% 30% 40 40% 30 | 10 65 30% 35% 45% 50%",
    "spsh30bce": "5 50% 30% 30% 30% 15 50% 50% | 10 25 35% 40% 45% 50%",
    "bhsa19cnn": "45 50% 40% 40% 40% 50% - 0 | 25% 30% 35% 40% 45% 50%",
    "bhsh31cnn": "40 160 75 150 50% 80 - 0 | 20 30 35% 40% 45% 50%",
    "ghsa43cnn": "35 50 10 20 20% 50 - 0 | 10 20 25% 40% 45% 50%",
    "ghsh30cnn": "35 50 10 20 20% 50 - 0 | 10 20 25% 40% 45% 50%",
    "shsh31cnn": "30% 40% 35% 35% 35% 40% - 0 | 25% 30% 35% 40% 45% 50%",
    "shsh43cnn": "70 80 20% 20% 10% 60 - 0 | 10 20 70 20% 25% 30%",
    "ghsd01cnn": "20 60 60 60 60 60 150d 0 | 20 30 100d 75 190",
    "shsd05cnn": "50 100 100 100 100 100 300d 0 | 35 50 250d 100 250",
}
for codes, terms in [
    (
        "bhsa82bav bhsb81bhd bose17blf bpsa81bce",
        "50 100 50% 50% 50% 75 50% 50 | 25 50d 100d 500d",
    ),
    (
        "ghsa47bav ghsb70bhd gose06blf gpsa44bce",
        "30 60 25% 25% 25% 45 25% 30 | 15 30 60 250",
    ),
    (
        "shsa48bav shsb74bhd sose10blf spsa45bce",
        "40 80 40% 40% 40% 60 40% 40 | 20 40 80d 350d",
    ),
]:
    for code in codes.split():
        SCHEDULES[code] = terms

# Durable equipment and office-based rehabilitative PT/OT (SBC pages 4–5).
EQUIPMENT_AND_PT = {
    "bhsa19cnn": "50% 45",
    "bhsa34bav": "0 50",
    "bhsh31bav": "0 65",
    "bhsh31cnn": "50% 40",
    "bosd74blf": "50% 50%",
    "bosd90blf": "50% 50%",
    "bpsa31bce": "50% 50%",
    "bpsh31bce": "50% 50%",
    "cpsh30bce": "0d 0d",
    "ghsa32bav": "0 15",
    "ghsa43cnn": "20% 35",
    "ghsd01cnn": "60 20",
    "ghsh30bav": "0 20",
    "ghsh30cnn": "20% 35",
    "gosd86blf": "40% 40%",
    "gose02blf": "30% 30%",
    "gpsd70bce": "30% 30%",
    "gpsh30bce": "30% 30%",
    "shsa33bav": "0 65",
    "shsd05cnn": "100 50",
    "shsh30bav": "0 35",
    "shsh31cnn": "40% 30%",
    "shsh43cnn": "10% 70",
    "sosd79blf": "40% 30",
    "sosd94blf": "50% 50%",
    "spsb44bce": "40% 40%",
    "spsh30bce": "50% 50%",
}
for codes, terms in [
    ("bhsa82bav bhsb81bhd", "0 50"),
    ("bose17blf bpsa81bce", "50% 50"),
    ("ghsa47bav ghsb70bhd", "0 30"),
    ("gose06blf gpsa44bce", "25% 30"),
    ("shsa48bav shsb74bhd", "0 40"),
    ("sose10blf spsa45bce", "40% 40"),
]:
    for code in codes.split():
        EQUIPMENT_AND_PT[code] = terms


def benefits(code):
    visits, drugs = [part.split() for part in SCHEDULES[code].split("|")]
    names = {4: FOUR, 5: ("Generic drugs", *SIX[2:]), 6: SIX}[len(drugs)]
    result = {"Eligible preventive care": "No Charge"}
    for service, value in zip(
        MEDICAL + names + ("Medical equipment", "Rehabilitative PT and OT"),
        visits + drugs + EQUIPMENT_AND_PT[code].split(),
        strict=True,
    ):
        if value == "-":
            continue
        if not re.fullmatch(r"\d+(?:d|%)?", value):
            raise ValueError(value)
        amount = value.removesuffix("d")
        result[service] = (
            "No Charge"
            if amount == "0"
            else amount
            if amount.endswith("%")
            else "$" + amount
        ) + (" after deductible" if value.endswith(("%", "d")) else "")
    return result


def normalized(name):
    return re.sub("[^a-z0-9]", "", name.lower().split(" - on exchange")[0])


def verify(cache, filename):
    state = filename.split("-")[-2]
    url = f"https://www.bcbs{state}.com/sbc/ind/{filename}"
    path = fetch(cache / "documents" / filename, url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCES[filename]["sha256"]:
        raise ValueError(f"Review updated schedule: {url}")
    page = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
    )
    if "01/01/2026" not in page or "12/31/2026" not in page:
        raise ValueError(url)
    pattern = (
        r"Individual: Participating +\$([\d,]+)"
        if state == "il"
        else r"\$([\d,]+) Individual"
    )
    ded, limit = [int(n.replace(",", "")) for n in re.findall(pattern, page)]
    return url, (
        ded,
        limit,
        normalized(page.split("The Summary of Benefits")[0]),
        benefits(filename[4:13]),
    )


def build(cache):
    with ThreadPoolExecutor(4) as pool:
        docs = dict(pool.map(lambda name: verify(cache, name), SOURCES))
    for state, issuer in [("IL", "36096"), ("NM", "75605")]:
        code = state.lower()
        index = fetch(
            cache / f"{code}-plans.json",
            f"https://www.bcbs{code}.com/aca-json/{code}/plan_{code}-1.json",
        )
        plans = {
            p["id"]: p
            for path in (SITE / "data" / state).glob("*.json")
            for p in json.loads(path.read_bytes())["plans"]
            if p["id"].startswith(issuer)
        }
        mapping = {}
        designs = {}
        for row in json.loads(index.read_bytes()):
            pid = row["plan_id"]
            url = row["summary_url"]
            if pid not in plans or 2026 not in row["years"] or url not in docs:
                continue
            p = plans[pid]
            ded, limit, title, rules = docs[url]
            name = normalized(p["name"])
            if (
                name != normalized(row["marketing_name"])
                or name not in title
                or p["ded"] != [ded]
                or p["max"] != [limit]
            ):
                raise ValueError(
                    (pid, name, normalized(row["marketing_name"]), title, ded, limit)
                )
            key = url.split("/")[-1][4:13]
            if mapping.setdefault(pid, key) != key:
                raise ValueError(pid)
            designs[key] = {"url": url, "benefits": rules, "ded": ded, "max": limit}
        if mapping.keys() != plans.keys() or not mapping:
            raise ValueError(plans.keys() - mapping.keys())
        save(
            SITE / "standards" / f"{state}2026.json",
            {"year": 2026, "plans": mapping, "designs": designs},
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
