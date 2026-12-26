"""Check the Anthem Maine issuer contracts attached to preliminary exchange records."""

import json
import re
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from scripts.marketplace_illinois import digest, pdf
from scripts.marketplace_maine_anthem import VARIANTS, audit
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/me2027-anthem"
PIN = "b0575f92639f6d8543ccc0b411d67a4d603a453e1538a44a4d3b39d4cfef7ab2"


def inspect_contract(body, title, ids):
    flat = " ".join(body.split())
    found = re.findall(r"48396ME\d{7}-\d\d", flat)
    require(
        title.endswith(", Off MP Twin")
        and title in flat
        and "HIOS Plan ID:" in flat
        and sorted(found) == sorted(p + "-00" for p in ids),
        "Review contract variants",
    )
    require(
        "The Service Area for this plan includes the States of Maine, New Hampshire, Connecticut, Vermont, Massachusetts and Rhode Island."
        in flat
        and "legal resident of Maine" in flat
        and not re.search(r"\bcount(?:y|ies)\b", flat, re.IGNORECASE),
        "Review service area evidence",
    )
    return sorted(found)


def review():
    path = CACHE / "attempts.jsonl"
    require(digest(path) == PIN, "Changed Maine evidence")
    records = {r["url"]: r for r in map(json.loads, path.read_text().splitlines())}

    def read(url):
        record = records[url]
        f = CACHE / record["file"]
        require(
            record["status"] == 200 and digest(f) == record["sha256"],
            "Issuer evidence mismatch",
        )
        return pdf(f)

    plans = {p["hios_id"]: p for p in audit()}
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        links = db.execute(
            """select plan_id,sbc_url from read_parquet(?) where starts_with(plan_id,'48396ME') and variant='Exchange variant (no CSR)'""",
            [str(VARIANTS)],
        ).fetchall()
    groups = defaultdict(set)
    for pid, url in links:
        groups[url].add(pid)
    require(
        len(groups) == 8
        and len(links) == 24
        and set(plans) == {pid for pid, _ in links},
        "Issuer roster",
    )
    contracts = []
    for url, ids in sorted(groups.items()):
        (title,) = {plans[pid]["parent"] for pid in ids}
        require(
            len(ids) == 3
            and {plans[pid]["service_area"] for pid in ids}
            == {"MES003", "MES005", "MES006"},
            "Service area cohorts",
        )
        sbc = read(url)
        require(
            title in " ".join(sbc.split())
            and "01/01/2027" in sbc
            and "12/31/2027" in sbc
            and set(re.findall(r"48396ME\d{7}", sbc)) == ids,
            "SBC identity",
        )
        (eoc,) = set(
            re.findall(r"https://eoc\.anthem\.com/eocdps/[A-Z0-9]{4}IND01012027", sbc)
        )
        variants = inspect_contract(read(eoc), title, ids)
        contracts.append(
            {
                "parent": title,
                "sbc": records[url],
                "eoc": records[eoc],
                "off_exchange_ids": variants,
                "preliminary_regions": {
                    pid: plans[pid]["service_area"] for pid in sorted(ids)
                },
            }
        )
    return {
        "private": True,
        "checked": datetime.now(UTC).isoformat(),
        "year": 2027,
        "verified_offers_added": 0,
        "held_plan_county_pairs": sum(
            len(p["matching_counties"]) for p in plans.values()
        ),
        "reason": "Off-exchange contracts identify triplets but provide no on-exchange county scope",
        "contracts": contracts,
    }


def main():
    result = review()
    with reservation(10_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="me-anthem-contracts-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
        print(out, len(result["contracts"]), result["held_plan_county_pairs"])


if __name__ == "__main__":
    main()
