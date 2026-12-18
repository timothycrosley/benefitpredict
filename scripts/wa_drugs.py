"""Export only matching 2027 formulary rules. Never export regional prices or infer coverage for a related issuer."""
import argparse
import json
import hashlib
import tempfile

import httpx
from pathlib import Path

from benefitpredict.regions.wa.king.druglists import list_for, load_list, look_up, short_code
from benefitpredict.regions.wa.king.medicines import MEDICINES

LIFEWISE = "https://www.lifewisewa.com/documents/052167_2027.pdf"
# All ten Clark SBCs point to https://regence.com/go/2027/CC/4tier.
# The general Oregon list has a different digest. Verify both networks again
# when the issuer updates the PDF or a new plan ID enters the filing.
CLARK = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_RBO_Four_Tier_Drug_List_Metallic_CC.pdf"
CLARK_SHA = "e086c02acc086989ae1d3e8bed07653883970f5c755a957b7614612adca12b30"
CLARK_IDS = {
    "71281WA1360003", "71281WA1360005", "71281WA1360006", "71281WA1360007", "71281WA1360013",
    "71281WA1360014", "71281WA1360015", "71281WA1360019", "71281WA1360020", "71281WA1360021",
}
DIRECTORIES = {"kaiser_nw": "https://www.kp.org/waformulary"}


def clark(folder):
    pdf = folder / "regence_or.pdf"
    if not pdf.exists():
        response = httpx.get(CLARK, follow_redirects=True, timeout=60)
        response.raise_for_status()
        pdf.write_bytes(response.content)
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != CLARK_SHA:
        raise ValueError("Recheck the 2027 Clark County formulary and SBCs")
    table = load_list(pdf)
    if len(table["rows"]) < 2200 or "effective 01/2027" not in table["text"][:2000]:
        raise ValueError("Review Clark County drug list extraction")
    return {identifier: short_code(look_up(table, "regence_or", medicine, kind, version))
            for medicine in MEDICINES for identifier, kind, version in medicine.versions()}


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


def catalog(filings, data, extra, regence):
    year = str(filings["year"])
    lists = {k: v for k, v in data["lists"].items() if k.endswith("@" + year)}
    lists["lifewise@2027"] = LIFEWISE
    lists["regence_or@2027"] = CLARK
    plans = {}
    for name, county in filings["counties"].items():
        for plan in county:
            key = f"{list_for(plan)}@{year}"
            if key == "regence_or@2027" and (name != "Clark" or plan["id"] not in CLARK_IDS):
                raise ValueError(f"Review Clark County list for {plan['id']}")
            if key in lists:
                plans[plan["id"]] = key
    drugs = []
    for drug in data["drugs"]:
        if not drug.get("on"):
            continue
        rules = {k: v for k, v in drug["on"].items() if k in lists}
        if drug["id"] in extra:
            rules["lifewise@2027"] = extra[drug["id"]]
        if drug["id"] in regence:
            rules["regence_or@2027"] = regence[drug["id"]]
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
        regence = clark(folder)
    from benefitpredict.regions.wa import wa_data_root

    root = wa_data_root()
    result = catalog(json.loads((root / "data/filings.json").read_text()),
                     json.loads((root / "king/data/services.json").read_text()), extra, regence)
    (root / "data/drugs.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
