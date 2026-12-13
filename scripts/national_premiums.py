"""County reference premiums for markets without integrated 2027 savings estimates."""

import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

if __package__:
    from . import national_carriers, national_illinois
    from .national import SITE, save
    from .national_sbc import fetch
else:
    import national_carriers
    import national_illinois
    from national import SITE, save
    from national_sbc import fetch

CURVES = "https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/downloads/statespecagecrv053117.pdf"
DATA = "https://files.kff.org/subsidy-calculator/2027/production/data/"
STATES = ("CO", "DC", "OR", "CT", "IL", "KY", "MA", "ME", "MN", "NM", "VA")
PREFIXES = [
    "01",
    "02",
    "03",
    "04",
    "05",
    "06",
    "20",
    "22",
    "23",
    "24",
    "40",
    "41",
    "42",
    "55",
    "56",
    "60",
    "61",
    "62",
    "80",
    "81",
    "87",
    "88",
    "97",
]


def curves(cache):
    pdf = fetch(cache / "curves.pdf", CURVES)
    if (
        hashlib.sha256(pdf.read_bytes()).hexdigest()
        != "08b09f2824b04626b93cdcb5964a6ea068fcba5bce5e38a0f0ea9f92c7f28720"
    ):
        raise ValueError("Review revised CMS age bands")
    text = subprocess.check_output(["pdftotext", "-layout", pdf, "-"], text=True)
    table = [re.findall(r"\d\.\d{3}", line) for line in text.splitlines()]
    rows = [row for row in table if len(row) == 9]
    if len(rows) != 51:
        raise ValueError("Missing age bands")
    return {
        code: [
            int(Decimal(row[{"MN": 4, "MA": 3, "DC": 2, "OR": 7}.get(code, 0)]) * 1000)
            for row in rows
        ]
        for code in STATES
    }


def normalize(name):
    return re.sub(
        "[. ']",
        "",
        name.lower().removesuffix(" county").replace("saint", "st").replace("ñ", "n"),
    )


def prices(cache, names, prefixes=PREFIXES):
    result = {code: {} for code in names}
    for prefix in prefixes:
        path = fetch(cache / "zip" / (prefix + ".json"), DATA + prefix + ".json")
        raw = path.read_text().strip()
        if not raw.startswith("merge_zip_data(") or not raw.endswith(");"):
            raise ValueError(path)
        data = json.loads(
            raw.removeprefix("merge_zip_data(").removesuffix(");"), parse_float=Decimal
        )
        for zipcode, entries in data.items():
            if not re.fullmatch(prefix + r"\d{3}", zipcode):
                raise ValueError(zipcode)
            for silver, bronze, _, _, state, name, flag in (
                entries.values() if isinstance(entries, dict) else [entries]
            ):
                code = state.upper()
                if code not in names:
                    continue
                fips = names[code][normalize(name)]
                amounts = (bronze * 100, silver * 100)
                pair = tuple(map(int, amounts))
                matches = result[code].setdefault(fips, {})
                if (
                    flag is not None
                    or pair != amounts
                    or min(pair) <= 0
                    or matches.setdefault(zipcode, pair) != pair
                ):
                    raise ValueError((code, zipcode, name, amounts))
    return result


def new_york(cache):
    # Individual community rating. Do not apply an age curve to a household tier.
    index = json.loads((SITE / "data/NY.json").read_bytes())
    names = {normalize(row[0]): fips for fips, row in index.items()}
    areas = prices(cache, {"NY": names}, ["10", "11", "12", "13", "14"])["NY"]
    if areas.keys() != index.keys() or len(index) != 62:
        raise ValueError("Incomplete New York benchmark coverage")
    counties = {}
    for fips, matches in sorted(areas.items()):
        ((bronze, silver),) = set(matches.values())
        area = index[fips][1]
        catalog = json.loads((SITE / "data/NY27" / (fips + ".json")).read_bytes())
        lowest = min(
            p["rates"][area][0] for p in catalog["plans"] if p["metal"] == "Bronze"
        )
        if catalog["year"] != 2027 or bronze != lowest * 12 or silver % 12:
            raise ValueError("Review New York benchmark for " + fips)
        counties[fips] = {"singleAdult": True, "rates": [[bronze, silver]]}
    return {"counties": counties}


def build(cache):
    bands = curves(cache)
    names = {}
    regions = {}
    for code in STATES:
        index = json.loads((SITE / "data" / (code + ".json")).read_text())
        regions[code] = {fips: row[1] for fips, row in index.items()}
        names[code] = {normalize(row[0]): fips for fips, row in index.items()}
        if len(names[code]) != len(index):
            raise ValueError(code)
    output = {"NY": new_york(cache)}
    for code, areas in prices(cache, names).items():
        if areas.keys() != set(names[code].values()):
            raise ValueError("Incomplete county coverage for " + code)
        counties = {}
        output[code] = {"curve": bands[code], "counties": counties}
        if code == "IL":
            official = national_illinois.references(cache, names[code], regions[code])
            output[code]["source"] = national_illinois.SOURCE
        if code == "KY":
            output[code]["carrierSource"] = national_carriers.KY
            carriers = national_carriers.kentucky(names[code])
        if code == "VA":
            output[code]["carrierSource"] = national_carriers.VA
            carriers = national_carriers.virginia(cache, names[code])
        if code in ("CT", "MN", "ME"):
            guide = json.loads((SITE / "standards" / (code + "2027.json")).read_text())
            output[code]["source"] = guide["source"]
        for fips, matches in sorted(areas.items()):
            rates = sorted(set(matches.values()))
            row = counties[fips] = {"rates": rates}
            if code in ("KY", "VA"):
                row["carriers"] = carriers[fips]
            if len(rates) > 1:
                if code != "MA":
                    raise ValueError("Review ZIP pricing in " + fips)
                row["zips"] = {
                    key: rates.index(val) for key, val in sorted(matches.items())
                }
            bronze, silver = rates[0]
            if code == "IL":
                # IDOI quotes age 21. Compare Bronze and benchmark Silver at
                # age 40, allowing three cents monthly for source rounding.
                for a, b in zip(official[fips]["rates"][0][:2], rates[0], strict=True):
                    if abs(a * bands[code][26] - b * 1000) > 3 * 12 * 1000:
                        raise ValueError("Review Illinois price in " + fips)
                counties[fips] = official[fips]
            if code in ("CO", "OR"):
                catalog = json.loads(
                    (SITE / "data" / (code + "27") / (fips + ".json")).read_text()
                )
                if code == "CO":
                    low, _, benchmark = catalog["reference40"]
                else:
                    area = regions[code][fips]
                    plans = catalog["plans"]
                    low = min(
                        p["rates"][area][26] for p in plans if p["metal"] == "Bronze"
                    )
                    benchmark = sorted(
                        p["rates"][area][26] for p in plans if p["metal"] == "Silver"
                    )[1]
                if abs(bronze / 12 - low) > 100 or abs(silver / 12 - benchmark) > 100:
                    raise ValueError("Review county premiums for " + fips)
                row["rates"] = [[low * 12, benchmark * 12]]
            if code == "MN":
                mn = guide["counties"][fips]
                row["rates"] = [[bronze, mn["adult"] * 12]]
                row["family"] = mn["family"]
            if code == "ME":
                monthly = guide["counties"][fips]["prices"]
                if silver != monthly[1] * 12:
                    raise ValueError(fips)
                row["rates"] = [[price * 12 for price in monthly]]
            if (
                code == "CT"
                and abs(
                    silver / 12
                    - guide["counties"][fips]["silver21"] * bands[code][26] / 10
                )
                > 1
            ):
                raise ValueError(fips)
    for code, data in output.items():
        save(SITE / "premiums" / (code + "2027.json"), data)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
