"""Issuer-confirmed 2027 Kentucky Pathway SBCs, separate from off-exchange links."""

import csv
import json

from scripts import marketplace_anthem_sbc as shared
from scripts.marketplace_supply import attempts
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

RAW = ROOT / "raw/national-coverage/ky-pathway-k_05afch"
RECEIPTS = RAW / "requests.jsonl"
LOG = "72d31844bb393092761b7827b714fc8da0e748d1144abf1e4304b02810a801a8"
BASE = ROOT / "staging/national-coverage/rbis-benefits-x4mn7_zp/base.parquet"
MAPPING = (
    ROOT / "reports/national-coordination/discovery/ky-proof-v1-g7yrs3xt/mapping.csv"
)
PINS = {
    RAW
    / "plans.json": "4b3ad0b671e701ac9ad2db55a615cfcecea0bfc03fdbf17750cb66141467d9aa",
    MAPPING: "3f8425e783b0b682acd4ae1d0e803a5783085412bd8cd56494fe8f409a799a11",
    BASE: "1d7fdc8418f72bf2d4937045ad5843b5610c173d45a711a622e14a35b42ad812",
}


def match(row, contract, title):
    return shared.match(row, contract, title, "KY", "Pathway HMO")


def review():
    for path, pin in PINS.items():
        require(hashfile(path) == pin, "Kentucky source drift")
    with MAPPING.open() as f:
        targets = {
            r["hios_id"]: r
            for r in csv.DictReader(f)
            if r["issuer"] == "36239"
            and r["service_area"] == "KYS003"
            and r["exchange"] == "Both"
            and r["published"] == "Yes"
        }

    require(len(targets) == 14, "KY incomplete contract set")
    return shared.review(targets, RAW, RAW / "plans.json", LOG, "KY", "Pathway HMO")


def merge(db, records):
    shared.merge(db, records, "KY", "ky_anthem_benefits", LOG)


def apply(db):
    if not db.execute(
        "select 1 from official_supply where state='KY' and plan like '36239KY%' limit 1"
    ).fetchone():
        return
    records = review()
    require(
        all(len(set(r["counties"])) == 120 for r in records.values()),
        "Kentucky geography",
    )
    merge(db, records)
    with db:
        attempts(
            db,
            "ky_anthem_benefits",
            list(map(json.loads, RECEIPTS.read_text().splitlines())),
        )
