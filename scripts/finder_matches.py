"""Match public pharmacy finder exports to stores without inferring plan coverage."""

import argparse
import json
import re
import subprocess
from collections import Counter
from datetime import date, datetime
from pathlib import Path


def normalize(text):
    text = text.upper().replace("SOUTH ", "S ").replace("NORTHEAST ", "NE ")
    return re.sub("[^A-Z0-9]", "", text)


def match(rows, zipcode, street, npi=None):
    # Never match by chain, ZIP or street number alone. Skip ambiguous sites.
    local = [s for s in rows if s["zip"] == zipcode[:5]]
    if npi:
        same = [s for s in local if npi in s.get("npi", "").split(", ")
                and s["street"].split()[0] == street.split()[0]]
        if len(same) == 1:
            return same[0]
    same = [s for s in local if normalize(s["street"]) == normalize(street)]
    if len(same) == 1 and not (npi and same[0].get("npi")):
        return same[0]


def wellpoint(pdf, statewide=False):
    def pages(*args):
        return subprocess.check_output(["pdftotext", "-layout", *args, pdf, "-"], text=True).split("\f")

    text = pages()
    heading = "COUNTY, WA" if statewide else "KING COUNTY, WA"
    numbers = [i for i, page in enumerate(text, 1) if heading in page.partition("\n")[0]]
    first, last = min(numbers), max(numbers)
    header = text[first - 1]
    if "BASE NETWORK PHARMACY - WEST REGION" not in header:
        raise ValueError("Check Wellpoint directory layout")
    published = re.search(r"COMPILED AS OF (\w+ \d+, \d{4})", header)[1]
    locations = []
    # Six columns. A pharmacy name can span multiple addresses.
    for col in range(6):
        column = pages("-f", str(first), "-l", str(last), "-x", str(round(35 + col * 91.24)),
                       "-y", "64", "-W", "91", "-H", "600")
        for page, part in enumerate(column, first):
            lines = [line.strip() for line in part.splitlines() if line.strip()]
            for i, line in enumerate(lines):
                city = re.search(r", WA (9[89]\d{3})$", line)
                if city:
                    for j in range(i - 1, max(-1, i - 4), -1):
                        if re.match(r"^\d+ ", lines[j]):
                            locations.append((city[1], " ".join(lines[j:i]), page))
                            break
    return datetime.strptime(published, "%B %d, %Y").date().isoformat(), locations


def regence_matches(folder, rows):
    results = {}
    for path in sorted(folder.glob("reg-*.json")):
        for item in json.loads(path.read_text()):
            address = item["address"]
            if address["state"] == "WA":
                store = match(rows, address["postalCode"], address["line"][0], item["id"])
                if not store:
                    continue
                key = "|".join((store["name"], store["street"], store["zip"]))
                query = path.stem.removeprefix("reg-")
                # Prefer a search for this store's ZIP. Preserve weaker hits as leads only.
                exact = (item["id"] in store.get("npi", "").split(", ")
                         and normalize(store["street"]) == normalize(address["line"][0]))
                if exact and re.fullmatch(r"\d{5}", query) and item.get("name"):
                    if query == store["zip"] or not isinstance(results.get(key), dict):
                        results[key] = {"name": item["name"], "npi": item["id"], "zipSearch": query}
                        if item.get("longitude") and item.get("latitude"):
                            results[key]["point"] = [float(item["longitude"]), float(item["latitude"])]
                else:
                    results.setdefault(key, True)
    return results


def compile_matches(folder, rows, checked, statewide=False):
    matches = {}

    def add(store, carrier, value=True):
        if store:
            key = "|".join((store["name"], store["street"], store["zip"]))
            matches.setdefault(key, {})[carrier] = value

    published, locations = wellpoint(folder / "wp.pdf", statewide=statewide)
    for zipcode, street, page in locations:
        add(match(rows, zipcode, street), "wellpoint", page)
    for key, evidence in regence_matches(folder, rows).items():
        matches.setdefault(key, {})["regence"] = evidence
    for path in sorted(folder.glob("uhc*.json")):
        for item in json.loads(path.read_text()):
            add(match(rows, item["zip"], item["addressLine1"], item["npi"]), "uhc")
    for path in sorted(folder.glob("bridge-*.json")):
        for item in json.loads(path.read_text())["data"]["pharmacy"]:
            address = item["address"]
            if address["stateProvinceCode"] == "WA":
                add(match(rows, address["postalCode"], address["addressLine1"]), "bridgespan")
    counts = Counter(carrier for found in matches.values() for carrier in found)
    if set(counts) != {"wellpoint", "regence", "uhc", "bridgespan"}:
        raise ValueError(f"Missing finder results: {counts}")
    print(counts)
    return {"checked": checked.isoformat(), "wellpointPublished": published, "matches": matches}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--checked", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    from benefitpredict.regions.wa import wa_data_root

    data = wa_data_root() / "king/data"
    result = compile_matches(args.folder, json.loads((data / "pharmacies.json").read_text())["rows"], args.checked)
    target = data / "pharmacy-finders.json"
    if target.exists():
        previous = json.loads(target.read_text())
        if previous["wellpointPublished"] > result["wellpointPublished"] or previous["checked"] > result["checked"]:
            raise ValueError("Review older finder dates")
        for carrier in ("regence", "bridgespan", "wellpoint", "uhc"):
            before = sum(carrier in hits for hits in previous["matches"].values())
            after = sum(carrier in hits for hits in result["matches"].values())
            if after < 0.9 * before:
                raise ValueError(f"Review {carrier} finder results: {before} to {after}")
    target.write_text(json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n")
