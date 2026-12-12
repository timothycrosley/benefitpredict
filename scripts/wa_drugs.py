"""Export only matching 2027 formulary rules. Never export regional prices or infer coverage for a related issuer."""
import argparse
import json
import tempfile

import httpx
from pathlib import Path

from benefitpredict.regions.wa.king.druglists import list_for, load_list, look_up, short_code
from benefitpredict.regions.wa.king.medicines import MEDICINES

LIFEWISE = "https://www.lifewisewa.com/documents/052167_2027.pdf"
# Manual review only. KP Northwest's public PDF is effective Jan 21, 2027.
# The Oregon metallic list does not establish Clark network participation.
DIRECTORIES = {
    "kaiser_nw": "https://www.kp.org/waformulary",
    "regence_or": "https://regence.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_RBO_Four_Tier_Drug_List_Metallic.pdf",
}


def lifewise(folder):
    pdf = folder / "lifewise.pdf"
    if not pdf.exists():
        response = httpx.get(LIFEWISE, follow_redirects=True, timeout=60)
        response.raise_for_status()
        pdf.write_bytes(response.content)
    table = load_list(pdf)
    if len(table["rows"]) < 1500 or "effective 01-01-2027" not in table["text"][:500]:
        raise ValueError("Review LifeWise metallic formulary before updating")
    return {identifier: short_code(look_up(table, "lifewise", medicine, kind, version))
            for medicine in MEDICINES for identifier, kind, version in medicine.versions()}


def catalog(filings, data, extra):
    year = str(filings["year"])
    lists = {k: v for k, v in data["lists"].items() if k.endswith("@" + year)}
    lists["lifewise@2027"] = LIFEWISE
    plans = {}
    for county in filings["counties"].values():
        for plan in county:
            key = f"{list_for(plan)}@{year}"
            if key in lists:
                plans[plan["id"]] = key
    drugs = []
    for drug in data["drugs"]:
        if not drug.get("on"):
            continue
        rules = {k: v for k, v in drug["on"].items() if k in lists}
        if drug["id"] in extra:
            rules["lifewise@2027"] = extra[drug["id"]]
        drugs.append(dict(name=drug["name"], id=drug["id"], preventive=drug.get("preventive", False),
                          on=rules))
    return dict(year=filings["year"], lists=lists, plans=plans, drugs=sorted(drugs, key=lambda d: d["name"].lower()), directories=DIRECTORIES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        folder = args.cache or Path(temp)
        folder.mkdir(exist_ok=True, parents=True)
        extra = lifewise(folder)
    root = Path("site/wa")
    result = catalog(json.loads((root / "data/filings.json").read_text()),
                     json.loads((root / "king/data/services.json").read_text()), extra)
    (root / "data/drugs.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
