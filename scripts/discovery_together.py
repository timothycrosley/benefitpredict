"""Check Highmark's stated six-county panel and hold differently labeled hospital rates."""

import csv
import json
from pathlib import Path

from scripts.discovery_rates import digest, require

FOLDER = Path("build/discovery-avera")
PRESS = "https://www.highmark.com/newsroom/press-releases/highmark-announces-2027-affordable-care-act-products-in-western-pennsylvania"
LISTING = (
    "https://www.heritagevalley.org/patient-visitor-resources/pricing-transparency/"
)
BASE = "https://www.heritagevalley.org/wp-content/uploads/2026/12/251801532_heritage-valley-"
PINS = {
    "pa.html": "fa1f3a538d7f148f77e49f820389cbc1169cf3d75b8606dde3002d15b2c75dc2",
    "hpt.html": "7c1350c44b48e52c50dd0f238e0fec98c38e8404dca9a1e77f7781400f1d029a",
    "beaver.prefix": "b119bb7ce6d8c94664ee2a3a5c873cea771abcf88390efb067cc627ae0c7333e",
    "sewickley.prefix": "95eb945a41834e15724df2aa2121758e5d8e9dd62fa0844d172c2555c27e3557",
}
ORIGINAL = "3a22a07f04a4b16e5ebbfd44bcba3cc0b1043f9ada38e16ec12031f2953012e6"
COUNTIES = {
    "42003": "Allegheny",
    "42007": "Beaver",
    "42019": "Butler",
    "42049": "Erie",
    "42125": "Washington",
    "42129": "Westmoreland",
}


def one(name, listing):
    url = BASE + name + "_standardcharges.csv"
    require(url in listing, "Unlisted hospital")
    b = (FOLDER / (name + ".prefix")).read_bytes()
    require(len(b) == 65536 and b"together" not in b.lower(), "Review hospital prefix")
    lines = b.decode("cp1252").splitlines()
    title, day, version = next(csv.reader([lines[1]]))[:3]
    require(
        title == "HERITAGE VALLEY " + name.upper()
        and day == "2026-03-27"
        and version == "3.0.0",
        "Different source",
    )
    plans = {
        r["plan_name"]
        for r in csv.DictReader(lines[2:-1])
        if r["payer_name"].startswith("HIGHMARK")
    }
    require("BLUE CROSS MY DIRECT BLUE (2U)" in plans, "Different product sample")
    return {
        "url": url,
        "sample": "HTTP 206 bytes 0-65535",
        "last_modified": "2026-12-10",
        "as_of": day,
        "highmark_products": sorted(plans),
    }


def links(rows):
    result = {}
    for pid, r in rows.items():
        if pid[:10] not in {"33709PA163", "33709PA164", "33709PA165"}:
            continue
        p = r["cms"]
        require(
            p["hios_id"] == pid
            and p["service_area"] == "PAS005"
            and p["network"] == "PAN006"
            and p["plan_type"] == "EPO"
            and p["exchange"] == "Both"
            and p["name"].startswith(
                (
                    "Together Blue with AHN EPO ",
                    "Together Blue with AHN Virtual Choice EPO ",
                    "Together Blue with AHN Major Events EPO ",
                )
            )
            and not r["index_schedules"],
            "Unexpected product",
        )
        result[pid] = p["name"]
    require(len(result) == 16, "Roster mismatch")
    return result


def run():
    source = Path("build/discovery-highmark/audit.json")
    require(
        digest(source) == ORIGINAL
        and all(digest(FOLDER / k) == v for k, v in PINS.items()),
        "Unreviewed document",
    )
    press = (FOLDER / "pa.html").read_text()
    names = json.loads(Path("site/us/data/PA.json").read_text())
    require(
        "Together Blue with AHN EPO will be offered for the first time ever in Beaver County"
        in press
        and "Allegheny, Butler, Erie, Washington, and Westmoreland Counties" in press
        and all(names[k][0] == v + " County" for k, v in COUNTIES.items()),
        "County changes",
    )
    listing = (FOLDER / "hpt.html").read_text()
    return {
        "year": 2027,
        "reviewed": "2026-12-25",
        "source": PRESS,
        "listing": LISTING,
        "hashes": PINS,
        "prior": ORIGINAL,
        "family_counties": COUNTIES,
        "plans": links(json.loads(source.read_bytes())["plans"]),
        "samples": {k: one(k, listing) for k in ["beaver", "sewickley"]},
        "prices_added": 0,
        "limits": "Family geography corroboration only. No street, NPI or contract transfer from affiliated hospitals. No Together label in prefixes. Remaining rows unexamined.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
