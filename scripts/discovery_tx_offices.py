"""Verify TX 29418 office candidates against organization and RHC evidence."""

import html
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path

from scripts.discovery_centene_office import norm
from scripts.discovery_tx_ranges import DAC_PIN, LEADS, candidates, digest, require

DIR = Path("build/discovery-centene-texas-office")
RHC = "https://pfd.hhs.texas.gov/sites/default/files/documents/hospital-svcs/2026/2026-12-rhc-rates.pdf"
PINS = {
    "dec.pdf": "b090330a5a89cb6b1d451787851502f3be2b87083c5a10f7c976b84ff09a0ba0",
    "organizations.json": "76bbc5f570e25bc2114940779888807150c41d7d9398ad764b7dede3f091de7b",
    "practices.json": "dd5cda98fdc284d83b6f0a730cefa6a3c28e4caf2aab15fee3c67d96d58817a9",
    "secondary.json": "37f7ddf8630cabd88b942d6c12cba0f29cad1a1ad8cbd9e428ee24d1866a4403",
    "glen.html": "7ecdd7cc8b81e474055bc80387996fd7937db22c3cba6fd2c16867dc5dce262a",
    "memorial.html": "77a81306b86aad2adbf69e5bb5f612fd07e441ae6d97a377778da5332e477497",
    "cornerstone.html": "4b7d71a7556b206b43c321e2e681025b41a4068375638882ebd609a62809952f",
}
PAGES = {
    "yoakum": "https://www.yoakumhospital.org/services/yoakum-family-practice/",
    "memorial": "https://www.mmcportlavaca.com/getpage.php?name=memorial-medical-clinic",
    "glen": "https://glenrosemedicalcenter.com/physician-directory-2/",
    "cornerstone": "https://cornerstoneclinicfbg.com/contact-us/",
    "peterson": "https://www.petersonhealth.com/locations/peterson-medical-associates-fredericksburg/",
    "tru": "https://www.tru-skin.com/locations/hallettsville",
    "mycare": "https://www.mycare.us/clinics/raymondville",
}
SITES = {
    ("77995", "1200 CARL RAMERT DR", "D"): (
        "yoakum",
        "1619399128",
        "hold overlapping active rural clinic",
    ),
    ("77979", "1016 N VIRGINIA ST", ""): ("memorial", "1497153589", "hold state RHC"),
    ("79045", "540 W 15TH ST", ""): ("", "1811987027", "hold state RHC"),
    ("76043", "409 GLENWOOD ST", "500"): (
        "glen",
        "1568509586",
        "practice corroborated, age and capability review",
    ),
    ("78624", "514 W WINDCREST ST", ""): (
        "cornerstone",
        "1306917141",
        "practice corroborated, age and capability review",
    ),
    ("78624", "97 HITCHIN POST", ""): (
        "peterson",
        "",
        "hold missing street suffix and unconfirmed organization mapping",
    ),
    ("77964", "1400 E CEMETERY RD", ""): (
        "tru",
        "",
        "hold specialty mismatch with primary role",
    ),
    ("78580", "525 S 10TH ST", ""): (
        "mycare",
        "1689314189",
        "registered additional practice location, verify clinical scope",
    ),
}


def key(street, unit, z):
    s = " ".join((street + " " + unit).upper().split())
    match = re.fullmatch(r"(.+?)(?: (?:STE |SUITE )?([0-9]+|D))?", s)
    return z, match[1], match[2] or ""


def project_rhc(text):
    # Record only organization identities and source pages. Do not transfer encounter rates.
    found = {}
    for i, page in enumerate(text.split("\f"), 1):
        for line in page.splitlines():
            clean = " ".join(line.split())
            if not any(f" {z} " in clean for z, _, _ in SITES):
                continue
            npi = clean.split()[1]
            require(
                npi not in found and npi.isdecimal() and len(npi) == 10,
                "Unexpected state identifier",
            )
            found[npi] = (i, clean)
    return found


def run():
    require(all(digest(DIR / k) == h for k, h in PINS.items()), "Evidence changed")
    report = project_rhc(
        subprocess.check_output(["pdftotext", "-layout", DIR / "dec.pdf", "-"]).decode()
    )
    require(
        set(report)
        == {
            "1811987027",
            "1922564863",
            "1871555409",
            "1497153589",
            "1053964742",
            "1144262957",
        },
        "Reinspect ZIP entries",
    )
    records = {}
    for file in ("organizations.json", "practices.json"):
        for result in json.loads((DIR / file).read_bytes()):
            for r in result["records"]:
                records[r["organization_npi"]] = r
    secondary = {
        r["organization"]: r for r in json.loads((DIR / "secondary.json").read_bytes())
    }
    for page, street in (
        ("memorial", "1016 N. Virginia Street"),
        ("glen", "409 Glenwood Street, Suite 500"),
        ("cornerstone", "514 W. Windcrest St."),
    ):
        text = (DIR / (page + ".html")).read_text(errors="replace")
        require(
            street in " ".join(html.unescape(re.sub("<[^>]+>", " ", text)).split()),
            "Review practice address",
        )
    rows = {}
    for candidate in candidates():
        lead = candidate["lead"]
        k = key(lead["street"], lead["suite"], lead["postal"])
        page, npi, decision = SITES[k]
        org = lead["business_name"]
        if npi:
            r = records[npi]
            extra = secondary.get(npi, {})
            require(
                r["status"] == "A" and norm(r["organization"]) == norm(org),
                "Check Organization",
            )
            addresses = r["locations"] + extra.get("secondary", [])
            require(
                k in {key(a, b, z) for a, b, city, z in addresses}, "Wrong location"
            )
            if npi in report:
                require(
                    k[1] in report[npi][1]
                    and "261QR1300X" in extra.get("taxonomy", r["taxonomy"]),
                    "RHC identity mismatch",
                )
        if page == "yoakum":
            second = records["1134092950"]
            require(
                second["status"] == "A"
                and second["taxonomy"] == ["261QR1300X"]
                and k in {key(a, b, z) for a, b, city, z in second["locations"]},
                "RHC overlap changed",
            )
        rows.setdefault(
            k,
            {
                "postal": k[0],
                "street": k[1],
                "suite": k[2],
                "organization": org,
                "nppes": npi or None,
                "location_source": PAGES.get(page),
                "retained_html": page + ".html" in PINS,
                "registry_scope": ("additional" if page == "mycare" else "primary")
                if npi
                else None,
                "state_rhc_page": report[npi][0] if npi in report else None,
                "overlap": "1134092950" if page == "yoakum" else None,
                "review": decision,
                "raw_candidate_rows": Counter(),
            },
        )["raw_candidate_rows"][lead["code"]] += 1
        require(org == rows[k]["organization"], "Multiple billers for location")
    require(rows.keys() == SITES.keys(), "Candidate drift")
    return {
        "checked": "2026-12-25",
        "state": "TX",
        "issuer": "29418",
        "year": 2027,
        "sources": PINS,
        "rhc": RHC,
        "leads": LEADS,
        "dac": DAC_PIN,
        "scope": "Private practice corroboration only. No verified marketplace POS or price. RHC list tests site scope only. Counts precede county, age, service capability and conflicting schedule checks.",
        "rows": list(rows.values()),
    }


if __name__ == "__main__":
    os.umask(0o077)
    obj = run()
    path = DIR / "review.json"
    with path.open("x") as f:
        json.dump(obj, f, sort_keys=True, indent=2)
    print(digest(path))
