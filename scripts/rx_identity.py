"""Cross-check catalog identities against public product files, never user inputs."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import tempfile
import time
import zipfile
from collections import defaultdict
from pathlib import Path

import httpx
import ijson

from benefitpredict.regions.wa import wa_data_root
from benefitpredict.regions.wa.king.medicines import MEDICINES
from benefitpredict.warehouse import get_raw_dir

DATA = wa_data_root() / "king/data"
NDC = "https://download.open.fda.gov/drug/ndc/drug-ndc-0001-of-0001.json.zip"
ORANGE = "https://www.fda.gov/media/76860/download"
RXNAV = "https://rxnav.nlm.nih.gov/REST/ndcstatus.json"


def ndc11(code):
    """Convert labeled 4-4-2, 5-3-2 or 5-4-1 package numbers to billing format."""
    parts = code.split("-")
    if tuple(map(len, parts)) not in {(4, 4, 2), (5, 3, 2), (5, 4, 1), (5, 4, 2)} or not all(p.isdigit() for p in parts):
        return None
    return "".join(p.zfill(n) for p, n in zip(parts, (5, 4, 2)))


def surveyed(path):
    names = {v.nadac: key for m in MEDICINES for key, _, v in m.versions()}
    rows = defaultdict(dict)
    with path.open(encoding="utf8", errors="replace") as f:
        for r in csv.DictReader(f):
            if key := names.get(r["NDC Description"]):
                stamp = dt.datetime.strptime(r["As of Date"], "%m/%d/%Y").date().isoformat()
                ndc = r["NDC"].zfill(11)
                rows[key][ndc] = max(rows[key].get(ndc, ("", "")), (stamp, r["Pricing Unit"]))
    return rows


def directory(path, wanted):
    out = {}
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as f:
            meta = next(ijson.items(f, "meta"))
        stamp = meta["last_updated"]
        today = stamp.replace("-", "")
        with z.open(z.namelist()[0]) as f:
            for product in ijson.items(f, "results.item"):
                if not product.get("finished"):
                    continue
                for pkg in product.get("packaging", []):
                    code = ndc11(pkg["package_ndc"])
                    if code not in wanted or pkg.get("sample"):
                        continue
                    if any(x.get("marketing_start_date", "") > today or x.get("marketing_end_date", "99999999") < today for x in (product, pkg)):
                        continue
                    out[code] = (product, pkg)
    return stamp, out


def fetch(client, folder, name, url):
    p = folder / name
    if not p.exists():
        p.write_bytes(client.get(url).raise_for_status().content)
    return p


def rxnorm(client, folder, ndc):
    p = folder / f"rx-{ndc}.json"
    if not p.exists():
        for delay in (0.22, 2, 12):
            time.sleep(delay)
            try:
                response = client.get(RXNAV, params={"ndc": ndc}).raise_for_status()
                if "ndcStatus" not in response.json():
                    raise ValueError("Invalid RxNorm response")
                p.write_bytes(response.content)
                break
            except (httpx.HTTPError, ValueError):
                if delay == 12:
                    raise
    r = json.loads(p.read_bytes())["ndcStatus"]
    if r.get("ndc11") == ndc and r.get("active") == "YES" and r.get("conceptStatus") == "ACTIVE" and r.get("rxnormNdc") == "YES":
        return {"rxcui": r["rxcui"], "concept": r["conceptName"]}
    return {}


def build(client, folder, nadac):
    survey = surveyed(nadac)
    stamp, packages = directory(fetch(client, folder, "ndc.zip", NDC), {n for drug in survey.values() for n in drug})
    evidence = {}
    for key, samples in survey.items():
        codes = samples.keys() & packages.keys()
        if not codes:
            continue
        code = max(codes, key=lambda n: (samples[n][0], n))
        product, pkg = packages[code]
        record = {"ndc": pkg["package_ndc"], "package": pkg["description"], "surveyDate": samples[code][0],
                  "unit": samples[code][1], "application": product.get("application_number", ""),
                  "matched": len(codes), "surveyed": len(samples)}
        record.update(rxnorm(client, folder, code))
        evidence[key] = record
    return stamp, evidence


def orange_book(path):
    products = defaultdict(list)
    with zipfile.ZipFile(path) as archive:
        date = dt.date(*archive.getinfo("products.txt").date_time[:3]).isoformat()
        with archive.open("products.txt") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="cp1252"), delimiter="~"):
                if row["Type"] == "RX" and row["TE_Code"].startswith("A"):
                    prefix = {"A": "ANDA", "N": "NDA"}[row["Appl_Type"]]
                    products[prefix + row["Appl_No"]].append(row)
    return date, products


def match_pair(med, generic, brand, products):
    """Only allow simple single-strength oral products with positive evidence on both sides."""
    if med.form not in ("tab", "cap") or not med.strength or "mcg" in med.dose.lower():
        return None
    if not (generic.get("application", "").startswith("ANDA") and brand.get("application", "").startswith("NDA")):
        return None
    left, right = (r.get("concept", "").split(" [")[0] for r in (generic, brand))
    form = "Tablet" if med.form == "tab" else "Capsule"
    if (not left or left != right or not left.endswith("Oral " + form) or " / " in left
            or not re.search(rf"\b{re.escape(str(med.strength))} MG ", left)
            or ("Extended Release" in left) != (med.release == "er")):
        return None

    def identities(record):
        found = set()
        for row in products.get(record["application"], []):
            if not row["DF;Route"].startswith(form.upper()) or not row["DF;Route"].endswith(";ORAL"):
                continue
            dose = re.fullmatch(r"(?:EQ )?([.\d]+)MG(?: BASE)?", row["Strength"])
            if not dose or float(dose[1]) != med.strength or ";" in row["Ingredient"]:
                continue
            found.add(tuple(row[key] for key in ("Ingredient", "DF;Route", "Strength", "TE_Code")))
        return found

    common = identities(generic) & identities(brand)
    if len(common) == 1:
        ingredient, route, strength, code = common.pop()
        return dict(ingredient=ingredient, form=route, strength=strength, code=code)
    return None


def package_check(medicine, record):
    """Fail closed on unfamiliar packaging. Outer packages can contain several fills."""
    description, unit = record["package"], record["unit"]
    if medicine.form in {"cap", "tab"}:
        form = {"tab": "tablet", "cap": "capsule"}[medicine.form]
        if unit != "EA" or form not in record.get("concept", "").lower():
            return "review"
        return "count" if re.search(rf"\b\d+ {form}\b", description, re.I) else "review"
    if unit in {"ML", "GM"} and "*" not in description:
        # Example: four syringes per carton, each with 0.5 mL.
        measure = "mL" if unit == "ML" else "g"
        pieces = description.split("/")
        amount = re.match(rf"\s*([.\d]+) {measure} in ", pieces[-1])
        if amount and len(pieces) <= 2:
            multiple = re.match(r"(\d+) ", pieces[0])
            if len(pieces) == 1 or multiple:
                size = float(amount[1]) * (int(multiple[1]) if len(pieces) > 1 else 1)
                record["packageQuantity"] = size
                if size == medicine.qty:
                    return "exact"
    return "review"


def finalize(stamp, evidence, orange_path):
    ob_date, products = orange_book(orange_path)
    for medicine in MEDICINES:
        variants = {kind: key for key, kind, _ in medicine.versions()}
        for key in variants.values():
            if key in evidence:
                evidence[key]["quantity"] = medicine.qty
                evidence[key]["check"] = package_check(medicine, evidence[key])
        g, b = variants.get("generic"), variants.get("brand")
        if any(key not in evidence or evidence[key]["check"] != "count" for key in (g, b)):
            continue
        match = match_pair(medicine, evidence[g], evidence[b], products)
        if match:
            evidence[g].update(equivalent=b, orange=match)
            evidence[b].update(equivalent=g, orange=match)
    if len(evidence) < 180 or sum(bool(d.get("equivalent")) for d in evidence.values()) < 30:
        raise ValueError("Identity coverage unexpectedly low. Inspect FDA and RxNorm source formats.")
    return {"ndcDate": stamp, "orangeFileDate": ob_date, "drugs": evidence}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Optional private working directory for this run")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(timeout=90, follow_redirects=True) as client:
        folder = args.cache or Path(tmp)
        folder.mkdir(exist_ok=True, parents=True)
        stamp, evidence = build(client, folder, get_raw_dir() / "reference" / "nadac.csv")
        output = finalize(stamp, evidence, fetch(client, folder, "ob.zip", ORANGE))
        (DATA / "rx-identity.json").write_text(json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
