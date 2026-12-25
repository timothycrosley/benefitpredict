"""Compare 2027 Maine Anthem exchange certificates to the distinct off-exchange twins."""

import csv
import json
import re
from pathlib import Path

from scripts.discovery_me_anthem import NETWORK, PINS
from scripts.discovery_me_enrollment import text
from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

ON = ROOT / "reports/national-coordination/discovery/me-issuer-exchange-a4l0n6bf"
OFF = ROOT / "raw/national-coverage/me2027-anthem"
EARLIER = ROOT / "staging/national-coverage/me-anthem-contracts-qt92pk2b/review.json"
COUNTIES = Path("site/us/data/ME.json")
CMS = Path("build/discovery-ky/rbis/offerings.csv")
FIXED = {
    ON / "checks.json": PINS["checks.json"],
    EARLIER: "33fa6fe91fe6694c895f4e6ab8d57eedd70b4e728ffa83e629db3703d0dd497a",
    COUNTIES: "1f911fe65583e3b50f88b2bfcc5b3f6869f5f79d45b7caa9e8395f3e622df86a",
    CMS: PINS["offerings.csv"],
}


def triplet(body, suffix):
    found = re.findall(r"\b(\d{5}[A-Z]{2}\d{7})(-\d\d)\b", body)
    require(
        len(found) == 3
        and len(set(found)) == 3
        and all(p.startswith("48396ME071") and s == suffix for p, s in found),
        "Variant drift",
    )
    return [p for p, _ in found]


def geography(body, counties):
    clean = body.replace("Washington, D.C. 20201", "")
    require(
        not re.search(
            r"\b(?:count(?:y|ies)|zip codes?|MES\d{3}|" + "|".join(counties) + r")\b",
            clean,
            re.IGNORECASE,
        ),
        "Geography needs review",
    )


def certificate(src, on, counties):
    folder = ON if on else OFF
    path = folder / src["file"]
    code = path.stem.removeprefix("eoc-")
    url = src["source" if on else "url"]
    require(
        url == "https://eoc.anthem.com/eocdps/" + code + "IND01012027"
        and digest(path) == src["sha256"],
        "Certificate source",
    )
    pages = [" ".join(p.split()) for p in text(path).split("\f")]
    body = " ".join(pages)
    ids = triplet(body, "-01" if on else "-00")
    form = "ME_ONHIX_HMO_01-27" if on else "ME_OFFHIX_HMO_01-27"
    require(
        all(p in pages[10] for p in ids) and pages[10].endswith(form + " " + code),
        "Contract header",
    )
    require(
        NETWORK in pages[0]
        and "The Service Area for this plan includes the States of Maine, New Hampshire, Connecticut, Vermont, Massachusetts and Rhode Island."
        in pages[0],
        "Network drift",
    )
    geography(body, counties)
    ((page, elig),) = [
        (n, p) for n, p in enumerate(pages, 1) if "For purposes of eligibility," in p
    ]
    require("job commitment" in elig and "seeking employment" in elig, "Residence rule")
    if on:
        require(
            "Be determined by the Exchange to be a Qualified Individual" in elig
            and "Be a resident of the State of Maine" in elig
            and elig.count("Reside in the service area applicable to this Certificate.")
            == 2
            and "parent or caretaker" in elig
            and "multiple Exchange service areas" in elig,
            "Exchange eligibility",
        )
    else:
        require(
            "Be a legal resident of Maine" in elig and "Off MP Twin" in pages[0],
            "Twin eligibility",
        )
    return {
        "code": code,
        "url": url,
        "sha256": src["sha256"],
        "form": form,
        "base_order": ids,
        "eligibility_page": page,
    }


def review():
    require(all(digest(p) == h for p, h in FIXED.items()), "Source drift")
    names = [
        r[0].removesuffix(" County") for r in json.loads(COUNTIES.read_bytes()).values()
    ]
    require(len(names) == 16, "County controls")
    areas = {}
    with CMS.open() as f:
        for r in csv.DictReader(f):
            if r["state"] == "ME":
                require(
                    r["partial"] == "0" and r["network"] == "MEN002", "CMS restrictions"
                )
                areas.setdefault(r["hios_id"], set()).add(
                    (r["service_area"], r["county"])
                )
    docs = {}
    for row in json.loads(EARLIER.read_bytes())["contracts"]:
        off = certificate(row["eoc"], False, names)
        docs[frozenset(off["base_order"])] = off
    rows = {}
    shifted = 0
    for row in json.loads((ON / "checks.json").read_bytes()):
        on = certificate(row, True, names)
        off = docs.pop(frozenset(on["base_order"]))
        shifted += int(on["base_order"] != off["base_order"])
        for pid in on["base_order"]:
            require(pid not in rows, "Duplicate plan")
            (region,) = {area for area, c in areas[pid]}
            rows[pid] = {
                "exchange_id": pid + "-01",
                "off_id": pid + "-00",
                "on": on,
                "off": off,
                "order_differs": on["base_order"].index(pid)
                != off["base_order"].index(pid),
                "preliminary_area": region,
                "preliminary_counties": sorted(c for _, c in areas[pid]),
            }
    require(
        not docs
        and rows.keys() == areas.keys()
        and len(rows) == 24
        and sum(map(len, areas.values())) == 128,
        "Missing triplets",
    )
    changed = [r for r in rows.values() if r["order_differs"]]
    return {
        "inputs": {str(p): v for p, v in FIXED.items()},
        "reordered_triplets": shifted,
        "position_mismatches": len(changed),
        "affected_preliminary_rows": sum(
            len(r["preliminary_counties"]) for r in changed
        ),
        "plans": rows,
        "scope": "Exact variant identity only. Compare by base HIOS, never by order. Preliminary counties only, no verified sales or prices.",
    }


if __name__ == "__main__":
    Path("build/discovery-me/twins.json").write_text(
        json.dumps(review(), indent=2, sort_keys=True) + "\n"
    )
