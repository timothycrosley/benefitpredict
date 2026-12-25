"""Compare preliminary Virginia Sentara schedules to published area factors only."""

import json
import re
import sqlite3
import subprocess
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

import ijson

from scripts.discovery_rates import AGES, digest, require
from scripts.discovery_uhc import REPORT, ROOT

HERE = Path("build/discovery-va-consumer")
SENTARA = ROOT / "raw/national-coverage/va-sentara-public-h0h44k6r"
AUDIT = Path("build/discovery-va/audit.json")
VA = Path("site/us/data/VA.json")
PINS = {
    HERE
    / "carriers.pdf": "b4b51696f20996892aa5e55367d86ef46dec6dbd312600b6c678c75dc3f11868",
    HERE
    / "summary.pdf": "e7e0de189d40dde0de64ecf814ea3bf8f7cd064e6401028e90f9e60658190e63",
    SENTARA
    / "issuer.html": "b4de08c1cd2e6cea0d09c9671121417c479f82fb8df042af84d9e766c099d9ba",
    SENTARA
    / "exchange-formulary.json": "1d7e814c8afe879ae95fc94fa74868c6d3cc9d332211a699be420ddc28ad5973",
    AUDIT: "aa4af8418cafbfab0b127b252780edb0043ee3f6878494d328685d01948e78c0",
    VA: "ba38805ec1dc73154be7027f08eb4dedcdc0b5d197d9715aba941a959a0b5014",
}
SOURCES = {
    "marketplace": "https://www.marketplace.virginia.gov/sites/default/files/2026-10/27PYCarriers%20%282%29.pdf",
    "regulator": "https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/2027-rate-request-summaries.pdf",
    "exchange_index": "https://www.sentara.com/en/health-plans/vendor/machine-readable-data",
    "formulary": "https://shc-p-001.sitecorecontenthub.cloud/api/public/content/exchange-formulary-json?v=e443e770",
    "preliminary": "https://downloads.cms.gov/files/2026-10-20-synthesis.zip",
}


def page(f, p):
    return subprocess.check_output(
        ["pdftotext", "-layout", "-f", str(p), "-l", str(p), str(HERE / f), "-"],
        text=True,
    )


def factors():
    carrier = (
        page("carriers.pdf", 1)
        .split("Individual On Exchange Carriers:")[1]
        .split("Dental Plans")[0]
    )
    require("Sentara Health Plans" in carrier, "Exchange status")
    s = page("summary.pdf", 33)
    t = page("summary.pdf", 37)
    require(
        "Sentara Health Plans, 95281" in s
        and "OPHL-134951183" in s
        and "OPHL-134951183" in t
        and "Closed-Approved" in t
        and "9/11/2026" in t
        and "22.7%" in t
        and "$7,993.68" in t,
        "Rate review changed",
    )
    pairs = re.findall(r"Area (\d+) \([^)]*\)\s+(\d\.\d{3})", s)
    ratios = {k: int(v.replace(".", "")) for k, v in pairs}
    require(
        len(pairs) == len(ratios) == 12 and ratios["9"] == 1000, "Area factors changed"
    )
    return ratios


def roster():
    require(
        f'href="{SOURCES["formulary"]}" aria-label="Exchange Formulary (JSON)"'
        in (SENTARA / "issuer.html").read_text(),
        "Link drift",
    )
    ids = set()
    with (SENTARA / "exchange-formulary.json").open("rb") as f:
        for item in ijson.items(f, "item"):
            row = set()
            for p in item["plans"]:
                require(
                    p["plan_id_type"] == "HIOS-PLAN-ID"
                    and p["years"] == [2027]
                    and re.fullmatch(r"20507VA141\d{4}", p["plan_id"]),
                    "HIOS mismatch",
                )
                row.add(p["plan_id"])
            if not ids:
                ids = row
            require(len(ids) == 12 and row == ids, "Plan-scoped formulary change")
    return ids


def compare(cents, milli):
    require(
        cents.keys() == milli.keys() and all(v > 0 for v in cents.values()),
        "Incomplete areas",
    )
    # A single common unrounded rate must lie in each half-open cent interval.
    lower = max((Fraction((2 * c - 1) * 500, milli[k]), k) for k, c in cents.items())
    upper = min((Fraction((2 * c + 1) * 500, milli[k]), k) for k, c in cents.items())
    matches = sum(
        (2 * milli[k] - 1) * cents["9"] <= 2000 * c < (2 * milli[k] + 1) * cents["9"]
        for k, c in cents.items()
    )
    return matches, None if lower[0] < upper[0] else {
        "lower_area": lower[1],
        "upper_area": upper[1],
        "gap_cents": str(lower[0] - upper[0]),
        "observed_cents": cents,
    }


def run():
    require(all(digest(k) == v for k, v in PINS.items()), "Unreviewed file")
    ids = roster()
    f = factors()
    old = json.loads(AUDIT.read_bytes())
    require(
        old["issuers"]["20507"]["serff"] == "OPHL-134951183"
        and {k for k in old["plans"] if k.startswith("20507VA")} == ids,
        "Prior filing review drift",
    )
    counties = {k: v[1] for k, v in json.loads(VA.read_bytes()).items()}
    db = sqlite3.connect(f"file:{REPORT}/inventory.sqlite?mode=ro", uri=True, timeout=2)
    try:
        plans = {
            p: json.loads(detail)
            for p, detail in db.execute(
                "select plan,detail from preliminary_plan where plan glob '20507VA*'"
            )
        }
        require(
            plans.keys() == ids
            and all(
                p["network"] == "VAN001"
                and p["service_area"] == "VAS001"
                and p["year"] == "2027"
                and p["exchange"] == "Both"
                and p["hios_id"] == k
                for k, p in plans.items()
            ),
            "Preliminary identity drift",
        )
        pairs = db.execute(
            "select plan,county,rating_area,partial,zips,scheduled from preliminary_area where plan glob '20507VA*'"
        ).fetchall()
        require(
            len(pairs) == 1596
            and all(
                k in ids and counties[c] == a and not part and not z and ready
                for k, c, a, part, z, ready in pairs
            ),
            "Review areas",
        )
        sets = defaultdict(dict)
        for k, a, age, amt, tob, rule in db.execute(
            "select plan,area,band,cents,tobacco,rule from preliminary_rate where plan glob '20507VA*'"
        ):
            require(tob is None and rule == "No Preference", "Review tobacco")
            sets[k, "64 and over" if age == "64+" else age][a] = amt
    finally:
        db.close()
    require(set(sets) == {(p, b) for p in ids for b in AGES}, "Incomplete plan ages")
    checks = 0
    failures = []
    for (k, b), r in sorted(sets.items()):
        matches, conflict = compare(r, f)
        checks += matches
        if conflict:
            failures.append({"plan": k, "band": b, **conflict})
    require(
        checks == 7344
        and [(x["plan"], x["band"]) for x in failures]
        == [("20507VA1410068", "64 and over")],
        "Recheck exceptions",
    )
    return {
        "checked": "2026-12-25",
        "inputs": {str(k): v for k, v in PINS.items()},
        "urls": SOURCES,
        "serff": "OPHL-134951183",
        "approved": "2026-09-11",
        "naic": "95281",
        "factors_thousandths": f,
        "plans": plans,
        "county_to_area": counties,
        "preliminary_pairs": len(pairs),
        "ratio_cells_matching_thousandths": checks,
        "groups_matching_single_rounding": len(sets) - len(failures),
        "exceptions": failures,
        "prices_added": 0,
        "limitations": "Issuer filing and marketplace lists support carrier scope, not specific prices or HIOS eligibility by county. Exchange formulary proves roster only. Ratios cannot fix rate levels. Preserve the preliminary classification and exact-cent conflict.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
