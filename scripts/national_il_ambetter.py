"""Illinois Ambetter comparison alongside 2027 Blue Cross quotes."""

import json
import re
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_ambetter_exchange import schedules
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_ambetter_exchange import schedules
    from national_sbc import fetch

AREA = "https://www.ambetterhealth.com/en/il/health-plans/coverage-map/"
DRUGS = "https://api.centene.com/ambetter/reference/drugs-AMB-IL.json"
HASHES = json.loads(
    Path(__file__).with_name("national_il_ambetter_sources.json").read_bytes()
)

# Map the shared Illinois quote editor to the corresponding service rows.
ALIASES = {
    "Diagnostic X-ray": "X-rays",
    "MRI or CT scan": "Imaging",
    "Outpatient surgery facility": "Ambulatory surgery center",
    "Hospital facility": "Inpatient hospital stay",
    "Hospital physician": "Inpatient physician and surgery fees",
    "Mental health office visit": "Outpatient mental health",
    "Non-preferred generic drugs": "Non-preferred brand or generic drugs",
    "Non-preferred brand drugs": "Non-preferred brand or generic drugs",
    "Preferred specialty drugs": "Specialty drugs",
    "Non-preferred specialty drugs": "Specialty drugs",
}


def combine(plans):
    grouped = {}
    for plan in plans:
        key = plan["name"], plan["variant"]
        if key in grouped:
            match = grouped[key]
            if any(
                plan[k] != match[k]
                for k in ("benefits", "ded", "max", "family", "dental", "drugList")
            ):
                raise ValueError("Review differing terms for " + plan["id"])
            match["also"].append([plan["id"], plan["source"]])
        else:
            grouped[key] = {**plan, "also": []}
    for p in grouped.values():
        p["benefits"].update(
            {alias: p["benefits"][original] for alias, original in ALIASES.items()}
        )
        p["name"] = "Ambetter " + p["name"]
    return list(grouped.values())


def build(cache, mr):
    directory = json.loads((SITE / "data/IL.json").read_bytes())
    html = fetch(cache / "counties.html", AREA).read_text()
    names = {
        s.strip().casefold()
        for s in re.findall(r"<li>([^<]+)(?:<br\s*/?>\s*)?</li>", html)
    }
    served = sorted(
        fips
        for fips, (name, *_) in directory.items()
        if name.removesuffix(" County").casefold() in names
    )
    if len(served) != 46:
        raise ValueError("Review Illinois Ambetter service area")
    plans, drugs = schedules(cache, "IL", HASHES, "27833IL015", DRUGS, mr)
    path = SITE / "standards/IL2027.json"
    blue = json.loads(path.read_bytes())
    if set(blue["counties"]) != directory.keys():
        raise ValueError("Review Illinois county list")
    for fips, area in blue["counties"].items():
        area["ambetter"] = fips in served
    save(
        SITE / "standards/IL2027-ambetter.json",
        {"plans": combine(plans), "source": AREA},
    )
    save(SITE / "standards/IL2027-ambetter-retail.json", drugs)
    save(path, blue)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
