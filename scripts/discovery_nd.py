"""Bind the independent 2027 ND roster to the retained December HMHS index."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
from collections import Counter
from compression import zstd
from pathlib import Path

from scripts.discovery_ky import digest, require
from scripts.discovery_nd_terms import HEADER, ISSUER

URL = "https://mrfdata.hmhs.com/files/320/nd/inbound/local/2026-12-01_BlueCrossBlueShieldND_index.json"
PIN = "0240eaabe630a264d448bf633f0aed79705895bdc27df748ddbe566c95851d53"
PRODUCT = "37160ND241"
SOURCES = {
    "application.pdf": (
        "https://www.bcbsnd.com/content/dam/bcbsnd/documents/forms/Application-for-Individual-Plan-Health-Insurance-2027.pdf",
        "e47fd86db77dd4372a81bf6289d153b8f2d578e85270a1d5e58a6d6def9b72b8",
    ),
    "plans.json": (
        "https://www.pfpdata.com/cms-data/37160-nd/37160-plans.json",
        "c8ef61ccc493c8593b1fb61331141038735f3b9f0317b2626503d51858b9d021",
    ),
}


def titles(group):
    plans = [
        p for p in group["reporting_plans"] if p["plan_market_type"] == "individual"
    ]
    require(
        len(plans) == 10
        and all(
            p["issuer_name"] == ISSUER
            and p["plan_id_type"] == "hios"
            and p["plan_id"] == PRODUCT
            and p["plan_name"].endswith(":" + ISSUER + ":320000005202")
            for p in plans
        ),
        "Changed product association",
    )
    names = {p["plan_name"].split(":")[0] for p in plans}
    require(len(names) == 10, "Duplicate product title")
    return names


def roster(folder, names):
    for file, (_, sha) in SOURCES.items():
        require(digest(folder / file) == sha, "Updated " + file)
    text = " ".join(
        subprocess.check_output(
            [
                "pdftotext",
                "-raw",
                "-f",
                "6",
                "-l",
                "6",
                folder / "application.pdf",
                "-",
            ],
            text=True,
        ).split()
    )
    section = text.split(
        "Network: Preferred Blue PPO Counties available: statewide ", 1
    )[1].split("Network: DakotaBlue", 1)[0]
    statewide, restricted = section.split("Counties available: ")
    labels = {
        v[0].removesuffix(" County"): c
        for c, v in json.loads(Path("site/us/data/ND.json").read_bytes()).items()
    }
    narrower = sorted(
        labels[n] for n in restricted.split("", 1)[0].strip().split(", ")
    )
    require(len(narrower) == 31 and len(labels) == 53, "Changed service geography")
    vendor = {
        p["plan_id"]: p["marketing_name"]
        for p in json.loads((folder / "plans.json").read_bytes())
        if p["plan_id_type"] == "HIOS-PLAN-ID" and 2027 in p["years"]
    }
    plans = {}
    for county, values in sorted(
        json.loads(Path("site/us/data/ND.json").read_bytes()).items()
    ):
        source = Path("site/us/data/ND") / (values[2] + ".json")
        data = json.loads(source.read_bytes())
        require(int(data["year"]) == 2027, "Different year")
        for r in data["plans"]:
            pid = r["id"]
            if not pid.startswith(PRODUCT):
                continue
            (stem,) = [n for n in names if r["name"].startswith(n + " ")]
            sbc = r["links"]["Summary of benefits"]
            require(
                r["network"] == "Preferred Blue PPO-National"
                and sbc.startswith("https://www.bcbsnd.com/go/2027/SBC/ND/")
                and sbc.endswith("PreferredBluePPOEx.pdf"),
                "Check network and SBC",
            )
            entry = {
                "title": r["name"],
                "index_stem": stem,
                "sbc": sbc,
                "catalog": r["network"],
                "vendor_title": vendor[pid],
                "vendor_stem_match": vendor[pid].startswith(stem),
                "fips": [],
            }
            previous = plans.setdefault(pid, entry)
            require(
                {**previous, "fips": []} == entry and county not in previous["fips"],
                "Inconsistent listing",
            )
            previous["fips"].append(county)
    require(
        len(plans) == 10 and {r["index_stem"] for r in plans.values()} == names,
        "Plan count mismatch",
    )
    for p in plans.values():
        small = p["index_stem"] in {"BlueCare Silver", "BlueCare Gold"}
        area = restricted if small else statewide
        require(
            p["title"].replace(" ", "") in area.replace(" ", "")
            and p["fips"] == (narrower if small else sorted(labels.values())),
            "County or title conflict",
        )
    return plans


def review(root, folder):
    p = root / "archive/blobs" / PIN[:2] / (PIN + ".json.zst")
    with zstd.open(p, "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == PIN, "Changed index")
    index = json.loads(raw)
    require(index["reporting_entity_name"] == ISSUER, "Changed issuer")
    group = index["reporting_structure"][13]
    plans = roster(folder, titles(group))
    urls = sorted(x["location"] for x in group["in_network_files"])
    require(
        urls
        == [
            URL.rsplit("/", 1)[0]
            + f"/2026-11-25_000005202_in-network-rates_{i:02}_of_10.json.gz"
            for i in range(1, 11)
        ],
        "Incomplete schedule",
    )
    db = sqlite3.connect(
        (root / "reports/national-discovery/inventory.sqlite").as_uri()
        + "?mode=ro&immutable=1",
        uri=True,
    )
    parts = []
    for url in urls:
        ((sha, size),) = db.execute(
            "select sha,bytes from source join asset using(sha) where url=?", (url,)
        ).fetchall()
        parts.append({"url": url, "sha256": sha, "bytes": size})
    db.close()
    return {
        "state": "ND",
        "reviewed": "2026-12-25",
        "year": 2027,
        "product": PRODUCT,
        "schedule": "000005202",
        "network": HEADER,
        "index": [URL, PIN],
        "structure": 13,
        "updated": index["last_updated_on"],
        "plans": plans,
        "sources": SOURCES,
        "parts": parts,
        "individual_and_group_counts": Counter(
            p["plan_market_type"] for p in group["reporting_plans"]
        ),
        "listings": sum(len(p["fips"]) for p in plans.values()),
        "held_vendor_labels": [
            pid for pid, p in plans.items() if not p["vendor_stem_match"]
        ],
        "exclusions": [
            "000005200 shared participating",
            "000005232 Trinity",
            "000005233 Altru",
            "national reciprocity",
            "dental",
        ],
        "prices_added": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    print(json.dumps(review(**vars(parser.parse_args())), sort_keys=True, indent=2))
