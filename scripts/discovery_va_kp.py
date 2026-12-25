"""Review Virginia Kaiser ZIP evidence and distinguish the Gold brochure conflict."""

import csv
import json
import re
import subprocess
from pathlib import Path

from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import ROOT

BASE = ROOT / "raw/national-coverage/va2027"
GUIDE = BASE / "kp.pdf"
GOLD = "95185VA0530001"
SBC = BASE / f"{GOLD}-01-en-2027.pdf"
SCC = ROOT / "raw/parity20/filing-c64fedcfdff7c6cb"
CMS = Path("build/discovery-ky/rbis")
PINS = {
    GUIDE: "afeab896f38725ee3053b5a81dadf259ae8bcf22f98e3aada900161e2d12ba24",
    SBC: "5221df035301fb856e84fc4075921abc0442e158c6a34a5044abe6d572880a5b",
    SCC: "b55bd149f7d433693f03cb10707521d7e96470fc70a02aa80069feda53fa3d85",
    CMS
    / "plans.csv": "571da8641c195d69f910c55c9d04ba8c1977c40a31cc4e080aa7dc355a5e5901",
    CMS
    / "offerings.csv": "90b98fa6225bbe402bb98dbb3a9d3f55a5ce408c5e44e9546b95512a03385962",
}
COUNTIES = {
    "51033": "Caroline",
    "51047": "Culpeper",
    "51061": "Fauquier",
    "51085": "Hanover",
    "51109": "Louisa",
    "51137": "Orange",
    "51193": "Westmoreland",
}
PARTIAL = {"20135", "22960", "23117"}


def pages(p):
    return subprocess.check_output(
        ["pdftotext", "-layout", str(p), "-"], text=True
    ).split("\f")


def postal(table):
    require(
        "Portions of ZIP code not in service area: 20135, 22960, and 23117" in table,
        "Changed restrictions",
    )
    codes = set()
    for start, end in re.findall(
        r"\b(2\d{4})(?:–(\d\d))?", table.split("Portions of ZIP")[0]
    ):
        codes.update(
            map(str, range(int(start), int(start[:3] + end if end else start) + 1))
        )
    return codes


def compare(row, scc, guide, fauquier):
    c = row["county"]
    zips = row["zips"].split()
    require(
        row["partial"] == "1"
        and len(zips) == len(set(zips))
        and set(zips) == scc[c]
        and set(zips) <= guide,
        "ZIP disagreement",
    )
    if c == "51061":
        require(set(zips) == fauquier, "Fauquier mismatch")
    return dict(
        row,
        address_required=sorted(PARTIAL.intersection(zips)),
        issuer_scope="county" if c == "51061" else "state",
        brochure_conflict=row["hios_id"] == GOLD,
    )


def gold(example, grid, sbc, name):
    require(
        name == "KP VA Gold 0 Ded/500 RxDed/Vision"
        and name + " $20 (waived for children $65 $15* (no deductible) under 5)"
        in " ".join(example.split()),
        "Gold example changed",
    )
    require(
        "KP MD Gold" in grid
        and "0 Ded/150 RxDed/Vision" in grid
        and "0 Ded/500 RxDed/Vision/" in grid
        and "Dental" in grid,
        "Review Gold grid",
    )
    require(
        all(
            x in sbc
            for x in (
                name,
                "$20 / visit",
                "Copayment waived for children under age 5.",
                "X-ray: $65 / visit",
                "$15 / prescription (retail)",
                "Tier 1 and Preferred Brand Tier 2 drugs): $500",
            )
        ),
        "Gold SBC changed",
    )


def rows(name):
    with (CMS / name).open() as f:
        return [
            r
            for r in csv.DictReader(f)
            if r["state"] == "VA" and r["issuer"] == "95185" and r["year"] == "2027"
        ]


def audit():
    require(all(digest(f) == sha for f, sha in PINS.items()), "Input drift")
    plans = rows("plans.csv")
    ids = {p["hios_id"]: p["name"] for p in plans}
    require(
        len(plans) == len(ids) == 13
        and all(
            (
                p["network"],
                p["service_area"],
                p["exchange"],
                p["validation"],
                p["published"],
            )
            == ("VAN001", "VAS002", "Both", "Issuer Validated", "Yes")
            for p in plans
        ),
        "Plan scope",
    )
    g = pages(GUIDE)
    gold(g[10], g[16], " ".join(pages(SBC)), ids[GOLD])
    guide = postal(g[20])
    fauquier = set(
        re.findall(
            r"\b\d{5}\b",
            g[21].split(
                "service area in Fauquier County includes the following ZIP codes:"
            )[1],
        )
    )
    require(len(guide) == 242 and len(fauquier) == 25, "Guide scope")
    s = pages(SCC)
    body = " ".join(
        (" ".join(s[1:3])).replace("Covers the", "").replace("following:", "").split()
    )
    scc = {
        c: set(
            re.findall(
                r"\b\d{5}\b",
                re.search(
                    n + r" County \(following zip codes only\): ([0-9, ]+)", body
                )[1],
            )
        )
        for c, n in COUNTIES.items()
    }
    out = [
        compare(r, scc, guide, fauquier)
        for r in rows("offerings.csv")
        if r["partial"] == "1"
    ]
    require(
        len(out) == 91
        and {(r["hios_id"], r["county"]) for r in out}
        == {(i, c) for i in ids for c in COUNTIES}
        and all(
            r["network"] == "VAN001" and r["service_area"] == "VAS002" for r in out
        ),
        "Area scope",
    )
    return {
        "sha256": {str(p): v for p, v in PINS.items()},
        "issuer_partial_zips": sorted(PARTIAL),
        "plans": ids,
        "partial_counties": out,
        "scope": "Issuer ZIP corroboration only. Gold p11 example matches Virginia SBC, p17 Maryland entry unresolved. No sale or price verified.",
    }


if __name__ == "__main__":
    Path("build/discovery-va-consumer/kp.json").write_text(
        json.dumps(audit(), indent=2, sort_keys=True) + "\n"
    )
