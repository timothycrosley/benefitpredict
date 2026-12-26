"""Independent VT hospital identity evidence, separate from participation."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

from scripts.discovery_rates import digest, require
from scripts.discovery_renewals import BC, pinned
from scripts.discovery_vt_0020 import SOURCE, rosters

COPLEY = "https://www.copleyvt.org/"
NMC = "https://gmcboard.vermont.gov/sites/gmcb/files/documents/PUBLIC_Northwestern_Medical_Center_2022_Form_990.pdf"
PUBLIC = {
    "prefixes.pdf": (
        "https://www.bluecrossvt.org/documents/prefix-listing",
        "c535bb5fabe1157207b92bc60f3e3a60060fd5b14358aed0343bf70b7691c69a",
    ),
    "copley.txt": (
        COPLEY + "cms-hpt.txt",
        "993098daef9f29b8fc911e8ad25f1286f135e47f6af775d30b14d16253123ca7",
    ),
    "copley.html": (
        COPLEY + "for-patients-and-visitors/billing-and-insurance/",
        "0bf00bf1010c8b11fc160f77d065ece23fa4d814c5375f6fcacc1617063ca275",
    ),
    "copley.bin": (
        COPLEY + "03-0179423_Copley-Hospital_standardcharges.csv",
        "b1095f214dc0f2ae6ef49770bbe373ea0ea5535938511312ef631dce4670d3fc",
    ),
}
MANIFEST = "fb5c99924b1603dffa32485c9c4e7d86ead3f22d4b44b70e0d74ffb13ed337ad"


def verify_prefixes(body):
    for code, market in [("ZII", "Individual"), ("ZIG", "Small Group")]:
        matches = [
            s.strip() for s in body.splitlines() if s.strip().startswith(code + " ")
        ]
        require(
            len(matches) == 1
            and matches[0].endswith(f"Qualified Health Plan, {market} (EPO)"),
            "Changed market label",
        )


def run(public, review):
    report = pinned(review / "manifest.json", MANIFEST)
    require(
        digest(review / "terms.csv") == report["terms_sha256"] and digest(SOURCE) == BC,
        "Input changed",
    )
    for path, (_, sha) in PUBLIC.items():
        require(digest(public / path) == sha, "Changed " + path)
    verify_prefixes(
        subprocess.check_output(
            ["pdftotext", "-layout", str(public / "prefixes.pdf"), "-"], text=True
        )
    )
    _, tins = rosters()
    url = PUBLIC["copley.bin"][0]
    require(
        url in (public / "copley.txt").read_text()
        and url.split("/")[-1].split("_")[0].encode() == tins[41519543],
        "Copley EIN",
    )
    site = report["sites"]["41519543"]
    with (public / "copley.bin").open(encoding="cp1252") as f:
        reader = csv.reader(f)
        next(reader)
        h = next(reader)
        cols = next(reader)
    require(
        h[:4] == ["Copley Hospital", "6/5/2026", "3.0.0", "Copley Hospital"]
        and h[4].upper() == f"{site['street']} {site['city']}, VT {site['postal']}"
        and site["npi"] in h[6].split("|")
        and len(h[6].split("|")) == 4,
        "Copley hospital identity",
    )
    labels = [
        x.split("|")[1:3]
        for x in cols
        if x.startswith("standard_charge|BCBS") and x.endswith("negotiated_dollar")
    ]
    require(
        labels == [["BCBS", "Medicare Advantage"], ["BCBSVT", "Non Managed Care"]],
        "Check new label",
    )
    wording = (public / "copley.html").read_text()
    require(
        all(
            x in wording
            for x in [
                "<li>Blue Cross Blue Shield</li>",
                "Copley Hospital participates",
                "may or may not be considered",
                "528 Washington Highway",
            ]
        ),
        "Check Copley participation text",
    )
    nmc = report["sites"]["41552058"]
    # Independently transcribed from Form 990 Part I header, boxes C and D.
    require(
        (nmc["street"], nmc["postal"], nmc["city"])
        == ("133 FAIRFIELD ST", "05478", "SAINT ALBANS")
        and re.sub("[^A-Z]", "", nmc["organization"]).removesuffix("INC")
        == "NORTHWESTERNMEDICALCENTER"
        and hashlib.sha256(tins[41552058].replace(b"-", b"")).hexdigest()
        == "c1df92ab24b63a3a6fdbeb42bf4c8a55cc9e2db5800811cabc4762c414344c23",
        "State 990 linkage",
    )
    return {
        "as_of": "2026-12-25",
        "reference": MANIFEST,
        "public": PUBLIC,
        "public_990": NMC,
        "990_scope": "2022 name, street, city, ZIP, EIN checked manually in public web copy. Local download 403. No NPI in evidence.",
        "copley_hpt": "6/5/26 bytes 0-16383, exact EIN, address and NPI among four. General BCBS participation only.",
        "labels_excluded": labels,
        "directory": "https://bcbsvt.sapphirecareselect.com/",
        "instructions": "https://www.bluecrossvt.org/health-community/blog/listing/explore-our-enhanced-find-doctor-tool",
        "result": "Individual EPO ZII distinct from small-group ZIG. Public directory 403 before search. No verified plan participation.",
        "direct_added": 0,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("public", type=Path)
    cli.add_argument("review", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.public, args.review), indent=2, sort_keys=True))
