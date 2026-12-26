"""Independent Oscar Illinois Choice and Select product review."""

import hashlib
import json
import tempfile
from compression import zstd
from pathlib import Path

import duckdb

from scripts.marketplace_extensions import validate_files
from scripts.marketplace_floridablue_rates import cached_terms
from scripts.marketplace_il_areas import AREAS, OSCAR, PIN, eligible
from scripts.marketplace_oscar_tx import RAW
from scripts.marketplace_oscar_tx_rates import BASE, INDEX, blob
from scripts.marketplace_oscar_tx_virginia import review_product
from scripts.national_prices import BASE as PRACTICE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CATALOG = ROOT / "staging/national-coverage/il-issuer-areas-_sph55x2/review.json"
DIRECTORIES = {
    "provider-a5456aa08e54a1d1": "f64894b64078bbaa689a52e0a101f6ded8eeabbc4d57f809f1b27da875923e88",
    "provider-6bb993b73e1c6287": "5820e5da057a2fa6b236b98cb6d2a6271934ed61a414046db4464325629870a2",
}
PANELS = {
    "IL-choice": (
        "11574IL001",
        "ILN001",
        "Choice",
        "056",
        42,
        "22d0d3f291b04a5ddc13fe4cdbb64907a1415bb827fe52a1871a9a8ff020048f",
        "c0e0704fd70ebffaa55f51d872884c1dcff1b367f632b8e8bcb33201dfe5dac7",
    ),
    "IL-select": (
        "11574IL002",
        "ILN002",
        "Select",
        "042",
        8,
        "f9dd37bb3728ea1e75e0037ee072c595f4e47f7e2252c4f66d00869613bbb2f7",
        "a8b82f1b08552e21ccacc3102032b198637475515bef015546b0245552d5092c",
    ),
}


def check_route(index, product, header, url):
    require(
        index["reporting_entity_name"] == "oscar"
        and index["last_updated_on"] == "2026-12-01",
        "Index header",
    )
    links = []
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if p["plan_id"] != product:
                continue
            require(
                p["plan_name"] == header
                and p["issuer_name"] == "Oscar Health Plan, Inc."
                and p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "hios",
                "Wrong Oscar schedule",
            )
            links.extend(
                r["location"]
                for r in row.get("in_network_files", [])
                if "/negotiated_rates/" in r["location"]
            )
    require(links == [url], "Ambiguous schedule")


def areas(panel):
    product, network, label, _, size, *_ = PANELS[panel]
    require(
        hashfile(CATALOG) == PIN and hashfile(AREAS / "illinois.json") == OSCAR,
        "Illinois reports",
    )
    grid = json.loads((AREAS / "illinois.json").read_bytes())
    records = []
    for r in json.loads(CATALOG.read_bytes())["pairs"]:
        key = r["hios_id"]
        if not key.startswith(product):
            continue
        ok, name = eligible(r, grid)
        if not ok:
            continue
        require(
            r["year"] == 2027
            and r["state"] == "IL"
            and r["issuer"] == "11574"
            and name == "Oscar Chicago " + label
            and network == r["network"]
            and r["name"].endswith("(" + label + ")"),
            "Network mismatch",
        )
        records.append((key, r["county"], network, name))
    require(len(records) == len(set(records)) == size, "Illinois plan geography")
    return records


def run():
    with zstd.open(blob(INDEX), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Oscar index changed")
    index = json.loads(raw)
    validate_files(RAW, DIRECTORIES)
    registry = hashfile(REG / "registry.parquet")
    for panel, (product, network, label, num, _, sha, expected) in PANELS.items():
        header = "Individual Illinois " + label
        url = BASE + f"20261201-oscar-{num}-in-network.json"
        check_route(index, product, header, url)
        records = areas(panel)
        practice = PRACTICE / "IL" / (sha + ".parquet")
        require(hashfile(practice) == expected, "Practice drift")
        source = cached_terms("oscartx", header, sha, "Oscar Health", "2026-12-01")
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "950MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            counts = review_product(
                d,
                "IL",
                network,
                records,
                sha,
                practice,
                source,
                [RAW / name for name in DIRECTORIES],
            )
            print(panel, counts, flush=True)
            require(
                counts[0] and counts[5] == counts[6] == "2026-12-19",
                "Missing issuer proof",
            )
            with reservation(35000000):
                out = Path(
                    tempfile.mkdtemp(
                        prefix="oscar-" + panel.lower() + "-",
                        dir=data_directory(ROOT / "reports/national-discovery"),
                    )
                )
                for name in ["catalog", "units", "identity_map", "evidence"]:
                    d.execute(
                        "copy (from " + name + " order by all) to ? (compression zstd)",
                        [str(out / (name + ".parquet"))],
                    )
                proof = out / "evidence.json"
                proof.write_text(
                    json.dumps(
                        {
                            "state": "IL",
                            "panel": panel,
                            "network": network,
                            "source": str(source),
                            "url": url,
                            "index": INDEX,
                            "sha256": sha,
                            "registry": registry,
                            "directory_hash": DIRECTORIES,
                            "practice": expected,
                            "report": PIN,
                            "grid": OSCAR,
                            "counts": counts,
                            "scope": "Preliminary product-only professional prices",
                            "files": {
                                p.name: hashfile(p) for p in out.glob("*.parquet")
                            },
                        },
                        indent=2,
                    )
                )
                print(out, hashfile(proof), flush=True)


if __name__ == "__main__":
    run()
