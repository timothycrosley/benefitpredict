"""Retained Nevada Molina product-level pharmacy limitations. No drug attribution."""

import hashlib
import json
import subprocess
from pathlib import Path

from scripts.national_verify import require
from scripts.wa_storage import ROOT

PRODUCT = "79363NV002"
TARGETS = {
    PRODUCT + "0001": ("Gold", "NVF001", "G1V"),
    PRODUCT + "0002": ("Silver", "NVF002", "S1V"),
}
COUNTIES = {"32003", "32023", "32031"}
HOST = "https://www.molinahealthcare.com/-/media/project/pws/healthcare/pdf/pdf/ifp/"
EOC = (
    "https://di.nv.gov/hd/EC27-79363NV002.pdf",
    "sbc-74762ad4fa536f2d",
    "4bd546b54b7a84e407faea901c7f5462c505f4083242f0def0a1c69081a26828",
)
LINKS = (
    "https://di.nv.gov/hd/PR27-79363NV002.27.2026.pdf",
    "sbc-ce2d17cadbe44b2e",
    "81e4255bbab8e01fcfe9386cea876d338adc8f5f535c8ea1db5e05132d5d3bef",
)
STALE = "https://www.molinamarketplace.com/~/media/Molina/PublicWebsite/PDF/members/nv/en-US/Marketplace/2025/NVFormulary2026.pdf"
MISMATCH = HOST + "id/materials/formulary/2027/english/NVFormulary27.pdf"


def sources(pages, eoc_links, regulator_links):
    title, tiers, supply = (" ".join(pages[n - 1].split()) for n in (1, 55, 58))
    require(
        "Molina Healthcare of Nevada, Inc. Marketplace 2027 Agreement and Individual Certificate of Coverage"
        in title
        and "NV27EOCE" in title
        and PRODUCT not in "".join(pages),
        "Unexpected plan-specific or non-2027 certificate",
    )
    require(
        "six Cost Sharing levels" in tiers
        and "one-month supply" in tiers
        and "DME Coinsurance" in tiers
        and all(
            label in tiers
            for label in (
                "Preventive",
                "Preferred Generic",
                "Preferred Brand-Name",
                "Non-Preferred",
                "Specialty",
                "Durable Medical Equipment",
            )
        ),
        "Tier scope changed",
    )
    require(
        "90-day supply at network retail pharmacies" in supply
        and "Eligible drugs are marked “MAIL”" in supply
        and "Brand and Generic Specialty Drugs Tier drugs are not eligible for 90-day supply"
        in supply,
        "Supply conditions changed",
    )
    require(
        STALE in eoc_links and MISMATCH in regulator_links, "Recheck formulary links"
    )
    return {
        "product": PRODUCT,
        "year": 2027,
        "certificate": EOC[0],
        "certificate_sha": EOC[2],
        "links_source": LINKS[0],
        "links_sha": LINKS[2],
        "pages": [52, 55, 58],
        "formulary_links_held": {"prior_year": STALE, "idaho_path": MISMATCH},
        "drug_categories": [
            "Preventive",
            "Preferred generic",
            "Preferred brand",
            "Nonpreferred brand and generic",
            "Specialty",
        ],
        "equipment": "The sixth cost-sharing category covers durable medical equipment.",
        "supply": "Only eligible drugs marked MAIL in the first four categories may qualify for up to 90 days at network retail pharmacies or through mail order. Specialty drugs are excluded from this extended supply option.",
        "scope": "Nevada Marketplace contract only. Confirm the enrollment variant, formulary and benefit schedule separately. No drug, tier assignment, pharmacy participation or price is verified.",
        "credit": 0,
    }


def replay(directory=ROOT / "raw/parity20"):
    def document(info):
        raw = (Path(directory) / info[1]).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == info[2], "NV source digest changed")
        return raw

    eoc = document(EOC)
    pages = (
        subprocess.check_output(["pdftotext", "-layout", "-", "-"], input=eoc)
        .decode()
        .split(chr(12))
    )

    def links(raw):
        return (
            subprocess.check_output(["pdfinfo", "-url", "-"], input=raw)
            .decode()
            .split()
        )

    return sources(pages, links(eoc), links(document(LINKS)))


def roster(db):
    controls = {}
    for plan, raw in db.execute(
        "select plan,detail from design_check where plan like '79363NV002%'"
    ):
        row = json.loads(raw)
        metal, formulary, code = TARGETS[plan]
        require(
            plan not in controls
            and row["plan_id"] == plan
            and row["state"] == "NV"
            and row["metal"] == metal
            and row["candidate_2027"]
            and row["published"] == "Yes"
            and row["effective"] == "2027-01-01"
            and row["expires"] == "2027-12-31"
            and row["network_id"] == "NVN001"
            and row["formulary_id"] == formulary
            and row["sbc_url"]
            == HOST + f"nv/materials/sbc/english/NV27SBCE_{code}_1.pdf",
            "NV design mismatch",
        )
        controls[plan] = formulary
    require(controls.keys() == TARGETS.keys(), "Missing Nevada controls")
    listings = [
        tuple(row)
        for row in db.execute(
            "select plan,county from current_basket where state='NV' and plan like '79363NV002%'"
        )
    ]
    require(
        len(listings) == 6
        and set(listings) == {(p, c) for p in TARGETS for c in COUNTIES},
        "NV geography drift",
    )
    return controls


def audit(db):
    return {"formulary_ids": roster(db), **replay()}
