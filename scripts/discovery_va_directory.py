"""Private aggregate-only checks on Sentara's retained public directory sample."""

import csv
import hashlib
import html
import json
from zipfile import ZipFile

import ijson

from scripts.discovery_rates import digest, require
from scripts.discovery_va_sentara_consumer import HERE, PINS, SENTARA, SOURCES
from scripts.wa_storage import ROOT

LOG = SENTARA / "requests.jsonl"
FILE = SENTARA / "exchange-provider-directory-json.prefix"
REVIEW = HERE / "review.json"
PAGE = SENTARA / "issuer.html"
URL = "https://shc-p-001.sitecorecontenthub.cloud/api/public/content/exchange-provider-directory-json?v=b777a333"
ALT = "https://sentarahealthplans.healthsparq.com/healthsparq/public/#/one/insurerCode=SENTARA_I&brandCode=SENTARA&productCode=all&location=VA/machine-readable"
PRIOR = ROOT / "raw/parity20/virginiasbepuf2026.zip"
FIXED = {
    PAGE: PINS[PAGE],
    LOG: "beae97088efa79a43c3bbca71b8db5f89aed2224e0df504ae50227a6f9f59275",
    FILE: "6c1ea340eb135799fae7fa2c09dc31f8c4917deee74d68f4ee680981da01c591",
    REVIEW: "0157ef641a41162a26a7dff7252716822a0f03c7250a2cd4a6291dfa0f397c05",
}
MEMBERS = {
    "VAPlans05262026.csv": "89c150111cca2f2fdcf0f408d65ce74e2aa8babefa79f4e864c79bed22607f9a",
    "VANetworks05262026.csv": "b26ba8a4eabfdfaec95592962d8012cc291e5edc480d15e030e314fbb0e719cc",
}


def inspect(records, ids):
    npis = set()
    links = 0
    for r in records:
        require(
            r["type"] == "FACILITY"
            and r["last_updated_on"] == "2025-09-09"
            and r["npi"]
            and r["npi"] not in npis,
            "Facility scope drift",
        )
        npis.add(r["npi"])
        require(
            {p["plan_id"] for p in r["plans"]} == ids and len(r["plans"]) == len(ids),
            "Plan count drift",
        )
        for p in r["plans"]:
            require(
                p["plan_id_type"] == "HIOS-PLAN-ID"
                and p["network_tier"] == "PREFERRED"
                and p["years"] == [2025, 2026],
                "Plan year or tier drift",
            )
            links += 1
    return len(npis), links


def review():
    require(all(digest(p) == h for p, h in FIXED.items()), "Input drift")
    logs = [json.loads(line) for line in LOG.read_text().splitlines()]
    head, sample = [r for r in logs if r["url"] == URL]
    require(
        head["method"] == "HEAD"
        and head["status"] == 200
        and head["length"] == "174071865"
        and sample["sha256"] == FIXED[FILE]
        and sample["bytes"] == FILE.stat().st_size == 131072
        and sample["status"] == 206,
        "Receipt drift",
    )
    issuer = html.unescape(PAGE.read_text())
    require(all(f'href="{u}"' in issuer for u in [URL, ALT]), "Public links changed")
    ids = set(json.loads(REVIEW.read_bytes())["plans"])
    with ZipFile(PRIOR) as archive:

        def read(name):
            raw = archive.read(name)
            require(
                hashlib.sha256(raw).hexdigest() == MEMBERS[name], "Prior data drift"
            )
            return [
                r
                for r in csv.DictReader(raw.decode("cp1252").splitlines())
                if r["ISSUER ID"] == "20507" and r["BUSINESS YEAR"] == "2026"
            ]

        prior = read("VAPlans05262026.csv")
        (network,) = read("VANetworks05262026.csv")
    require(
        len(ids) == 12
        and {r["STANDARD COMPONENT ID"] for r in prior} == ids
        and {r["NETWORK ID"] for r in prior} == {network["NETWORK ID"]} == {"VAN001"}
        and not network["NETWORK URL"],
        "Historical roster drift",
    )
    records = []
    with FILE.open("rb") as f:
        try:
            records.extend(ijson.items(f, "item"))
        except ijson.IncompleteJSONError:
            pass
    extra = "20507VA1410075"
    require(inspect(records, ids | {extra}) == (43, 559), "Prefix scope drift")
    return {
        "inputs": {str(p): h for p, h in FIXED.items()},
        "historical_archive": str(PRIOR),
        "member_sha256": MEMBERS,
        "issuer": SOURCES["exchange_index"],
        "public_alternative": ALT,
        "head": head,
        "sample": sample,
        "complete_facilities": 43,
        "plan_links": 559,
        "tier": "PREFERRED",
        "years": [2025, 2026],
        "last_updated_on": "2025-09-09",
        "ids_shared_with_2026_and_2027_rosters": sorted(ids),
        "extra_id_in_sample": extra,
        "scope": "First 128 KiB only. Incomplete trailing record excluded. No 2027 participation in the complete sample. Remaining directory unexamined.",
    }


if __name__ == "__main__":
    (HERE / "directory-prefix.json").write_text(
        json.dumps(review(), sort_keys=True, indent=2) + "\n"
    )
