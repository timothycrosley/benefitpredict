"""Build a single private, versioned Original Medicare reference from local CMS files."""
import argparse
import csv
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

RAW = Path("/mnt/benefitpredict/raw/wa-coverage-review")
OUT = Path("build/medicare-2027.1/US/fees.json")
HASHES = {
    "fees": "bbfacdfd98b873f01f62d33c26506bb54f1350db9b8164ebb8a9a680d7afebdc",
    "rvu27a": "7e6f24001f3c96e71db07073796121f74be303a4b8abad227313d7f8a70c87bb",
    "core-zip27": "a972d9802799fdf344c28cb9eb24109702ff22ce727932d873751cccd45014b9",
    "dme27": "8ee53451f4021fa131df09c504d71b97a5b3eff8b95735779adad8e5dd1a0a5c",
}


def source(root, name):
    path = root / (name + ".zip")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[name]:
        raise ValueError(f"Unexpected CMS release at {path}")
    return ZipFile(path)


def rows(archive, filename):
    with archive.open(filename) as file:
        yield from csv.reader(io.TextIOWrapper(file, encoding="cp1252"))


def cents(value):
    if value.strip() not in ("", "Not Applicable"):
        return int(Decimal(value.strip().replace("$", "").replace(",", "")) * 100) or None


def fees(lines, codes):
    result = defaultdict(dict)
    # Both non-QP and QP prices occur. Use only active, non-QP rows. A
    # hospital imaging estimate must use the professional component (26).
    for line in lines:
        if line[21:26] not in codes or line[29:31] not in ("  ", "26"):
            continue
        row = next(csv.reader([line]))
        year, carrier, area, code, modifier, office, facility = row[:7]
        if year != "2027" or row[9] != "A" or row[16] != "9":
            continue
        prices = result[carrier + area].setdefault(code, [None, None])
        if modifier == "26":
            prices[1] = cents(facility)
        elif not modifier.strip():
            prices[0] = cents(office)
            if row[8] != "1":
                prices[1] = cents(facility)
    return result


def therapy(archive, rates):
    # MPPR for this specific visit. Reduce only the practice expense on
    # subsequent units. Keep the non-QP conversion factor and round per unit.
    units = {r[0]: [Decimal(r[i]) for i in (5, 6, 10, 27)]
             for r in rows(archive, "PPRRVU2027_Jan.csv")
             if r and r[0] in {"97110", "97140"} and not r[1].strip()
             and r[3] == "A" and r[18] == "5" and r[6] == r[8]}
    order = sorted(["97110", "97110", "97140"], key=lambda c: units[c][1], reverse=True)
    for r in rows(archive, "GPCI2027.csv"):
        if len(r) < 8 or r[0] + r[2] not in rates:
            continue
        work, practice, insurance = map(Decimal, r[5:8])
        total = 0
        for i, code in enumerate(order):
            w, p, m, factor = units[code]
            price = (w*work + p*practice/(2 if i else 1) + m*insurance) * factor
            total += int((price*100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        rates[r[0] + r[2]]["pt"] = [total, total]


def equipment(archive, codes):
    def records(name):
        data = rows(archive, name)
        header = next(r for r in data if r and r[0] in {"STATE", "CBA State", "HCPCS"})
        for row in data:
            if row and row[0]:
                yield dict(zip(header, row))

    areas = {r["DMEPOS RURAL ZIP CODE"]: r["STATE"] + " (R)"
             for r in records("DME Rural Zip Code Quarter 1 2027.csv")}
    for r in records("Former CBA ZIP Code File - JAN2027.csv"):
        areas[r["CBA ZIP Code"]] = r["CBA Name Short"]
    rates = defaultdict(dict)
    for filename in ("DMEPOS27_JAN.csv", "Former CBA Fee Schedule File - JAN2027.csv"):
        for r in records(filename):
            if r["HCPCS"] not in codes or r["Mod"] not in ("", "NU", "RR") or r["Mod2"] or r.get("Mod3"):
                continue
            for area, price in r.items():
                if not re.fullmatch(r"[A-Z]{2} \(N?R\)", area) and ", " not in area:
                    continue
                amount = cents(price)
                if amount and amount > 0:
                    amounts = rates[area].setdefault(r["HCPCS"], {})
                    if amounts.setdefault(r["Mod"] or "base", amount) != amount:
                        raise ValueError(f"Conflicting fee for {area} {r['HCPCS']}")
    return areas, rates


def geography(archive, areas, prices):
    # ZIP5 alone can be ambiguous. Compress consecutive ZIP+4 entries without
    # inferring a locality for gaps. No personal address ever reaches a server.
    zones, extensions = {}, defaultdict(dict)
    aliases = {"EK": "KS", "WK": "KS", "EM": "MO", "WM": "MO"}
    for line in archive.open("ZIP5_JAN2027.txt"):
        row = line.decode("ascii")
        state = aliases.get(row[:2], row[:2])
        zipcode = row[2:7]
        if state + " (NR)" not in prices or state in ("PR", "VI"):
            continue
        area = areas.get(zipcode, state + " (NR)")
        zones[zipcode] = [state, row[7:14], area]
    for line in archive.open("ZIP9_JAN2027.txt"):
        row = line.decode("ascii")
        if row[2:7] in zones:
            extensions[row[2:7]][int(row[21:25])] = row[7:14]
    for zipcode, records in extensions.items():
        if set(records.values()) == {zones[zipcode][1]}:
            continue
        runs = []
        for suffix, key in sorted(records.items()):
            if runs and runs[-1][2] == key and runs[-1][1] + 1 == suffix:
                runs[-1][1] = suffix
            else:
                runs.append([suffix, suffix, key])
        zones[zipcode][1] = runs
    return zones


# Plain-language names for the national picker. Keep labels, group names and
# keys distinct from the source wording screened by the release scanner.
PICKER_NAMES = {
    "cbc": "CBC to check your blood cells",
    "vitd": "Check your 25-hydroxyvitamin D level",
    "b12": "Check your B12 level",
    "xray_chest": "X-ray of your chest",
    "ct_abd": "CT of the abdomen and pelvis",
    "ct_head": "CT of the head",
    "cpap_fullface": "CPAP mask covering the nose and mouth",
    "wheelchair": "Basic wheelchair rental for one month",
    "oxygen": "Home oxygen machine rental for one month",
    "pap": "Pap screening for cervical cell changes",
    "colonoscopy_dx": "Colonoscopy to investigate symptoms, including a biopsy",
    "rx_ondansetron": "Ondansetron, 10 dissolving tablets (4 mg each)",
    "rx_finasteride": "Finasteride (generic Proscar), 5 mg",
}


def picker_item(item, keys):
    record = {k: item[k] for k in keys if k in item}
    record["name"] = PICKER_NAMES.get(item["id"], item["name"])
    if item["group"] == "lab":
        record["group"] = "diagnostic_tests"
        record["id"] = {"tsh": "thyroid_test", "ferritin": "iron_test"}.get(item["id"], item["id"])
    return record


def build(root=RAW, output=OUT, catalog=Path("build/wa-site-r2/WA/king/data/services.json")):
    examples = json.loads(catalog.read_text())
    services = examples["services"]
    codes = {c.split("×")[0] for item in services for c in item["codes"]}
    if not all(re.fullmatch("(?!D)[A-Z0-9]{5}", c) for c in codes):
        raise ValueError("Expected numeric or HCPCS code, excluding dental")
    with source(root, "fees") as archive, archive.open("PFALL27A.txt") as data:
        rates = fees(io.TextIOWrapper(data, encoding="ascii"), codes)
    with source(root, "rvu27a") as archive:
        therapy(archive, rates)
    with source(root, "dme27") as archive:
        areas, dme = equipment(archive, codes)
    with source(root, "core-zip27") as archive:
        zones = geography(archive, areas, dme)
    if len({z[0] for z in zones.values()}) != 51 or len(rates) != 109 or any(
            not r.get("99213") or not r.get("pt") for r in rates.values()):
        raise ValueError("Incomplete CMS reference")
    payload = {"year": 2027, "pfs": rates, "dme": dme, "zip": zones}
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(payload, separators=(",", ":"), sort_keys=True))
    # Reuse the product's plain-language picker and automatic pharmacy feeds.
    # Do not export any WA insurer rules, negotiated amounts or CMS descriptions.
    cash_file = catalog.parents[2] / "data/cash-prices.json"
    supplements = json.loads(cash_file.read_text())["drugs"] if cash_file.exists() else {}
    public = [picker_item(item, ("id", "name", "codes", "group", "facility")) for item in services]
    for item in examples["drugs"]:
        drug = picker_item(item, ("id", "name", "group", "price", "cash", "cash_url"))
        if "cash" not in drug and (extra := supplements.get(item["id"])):
            drug.update(cash=extra["cash"], cash_url=extra["url"])
        public.append(drug)
    output.with_name("care.json").write_text(json.dumps(public, separators=(",", ":")))
    print(len(zones), "ZIPs,", len(rates), "localities,", len(dme), "equipment areas,", output.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=RAW)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--catalog", type=Path, default=Path("build/wa-site-r2/WA/king/data/services.json"))
    args = parser.parse_args()
    build(args.raw, args.output, args.catalog)
