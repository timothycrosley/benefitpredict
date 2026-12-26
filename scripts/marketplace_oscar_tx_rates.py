"""Oscar Texas retained December exchange networks, strict product and medical file check."""

import hashlib
import json
from compression import zstd

from scripts.marketplace_floridablue_rates import cached_terms
from scripts.national_verify import require
from scripts.wa_storage import ROOT

INDEX = "6ce6e7e08f07a2ec32a079f2448dfd4a73b21df9699722ab63769cc4d7d7845b"
PANELS = {
    "HMO": (
        "20069TX051",
        "ee1789587e24c347e088",
        "059",
        "56de05891f21c1c9b9d2d1f1fb127efbfc9bfee3b6bdfbfbeb00cf319b2c2ea0",
    ),
    "EPO": (
        "20069TX010",
        "7b1136e889482434fff1",
        "064",
        "5b793fe846ac9ad264c8da8c1d57d7cbb267b5c8de60d8c1907dba5321756777",
    ),
}
BASE = "https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/negotiated_rates/20261201/oscar/"


def blob(digest):
    return ROOT / "archive/blobs" / digest[:2] / (digest + ".json.zst")


def routes(index):
    require(
        index["reporting_entity_name"] == "oscar"
        and index["last_updated_on"] == "2026-12-01",
        "Index mismatch",
    )
    found = {}
    for tag, (product, _, number, _) in PANELS.items():
        expected = BASE + "20261201-oscar-" + number + "-in-network.json"
        matched = [
            row
            for row in index["reporting_structure"]
            if "in_network_files" in row
            and any(plan["plan_id"] == product for plan in row["reporting_plans"])
        ]
        require(len(matched) == 1, "Ambiguous product")
        row = matched[0]
        require(
            any(
                p["plan_id"] == product
                and p["plan_name"] == "Individual Texas " + tag
                and p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "hios"
                and p["issuer_name"] == "Oscar Insurance Company"
                for p in row["reporting_plans"]
            ),
            "Wrong medical network",
        )
        require(
            [
                f["location"]
                for f in row["in_network_files"]
                if "/negotiated_rates/" in f["location"]
            ]
            == [expected],
            "Medical route drift",
        )
        found[tag] = expected
    return found


def cache(tag):
    with zstd.open(blob(INDEX), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index drift")
    url = routes(json.loads(raw))[tag]
    digest = PANELS[tag][-1]
    return cached_terms(
        "oscartx", "Individual Texas " + tag, digest, "Oscar Health", "2026-12-01"
    ), url


if __name__ == "__main__":
    for key in PANELS:
        print(cache(key), flush=True)
