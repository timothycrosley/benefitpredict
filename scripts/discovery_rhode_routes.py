"""Audit historical RI product routing and expiration, never emit prices."""

import hashlib
import json
import re
from collections import Counter
from compression import zstd

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_rhode import ROOT
from scripts.discovery_sc_tn import BASE, BASKET, LOCAL, PINS, RAW, csv_records

BLUE = "97e075f1b8bf06c5c050e13ca07dfdb9278f6a845ef2e5ba9d2ec6e055292585"
MEDICAL = "1c64be3ef7d5b3477674a86b3be35928dd8221a97b0fdf7ad758ee4612aaa6d2"
NETWORKS = {
    "BCD1": (
        "b6694cd5ca7056faf376",
        "e324ac04ee78c25d636be8a18e21108edd8491ef903d16e8b65588e39097c99a",
    ),
    "BDA1": (
        "2d5231436f35a29f8556",
        "31c5185ea69ff4bbf7ed60f9bced7277bcdc8710857135a017f45c6e93f06f36",
    ),
}
DEC = "https://files.nhpri.org/mrf/nhp/TOC/2026-12-22_Neighborhood-Health-Plan-Of-Rhode-Island_Index.json"
CHECKS = {
    ROOT
    / "audit.json": "e57531c40a7b63b54ddd0858093af4fadf5a5e1c20eeb3179e658741ba51221b",
    ROOT / "toc": "c4f2bedff255b9bbbc6d0b18841ad21bc9c1116d8fd8339095c2d9beb57be337",
    ROOT
    / "december": "dc9bbc62557a245a7a660917767348952ac98a6d70183067ce24e3aa04d3bd63",
    RAW
    / "77514RI-7ac8ccdf687e51e3": "d56467f2a285dcfc480367d3c464bd82bfbc28270befbde265294fae816dd46c",
    BASE
    / "RI/data.json": "540652a846643463317079a95bbf2f578036ef909c2aaa8574442b4b21cdbf91",
    LOCAL
    / "pricecheck19/supporting.csv": "6c1b70c83c1ef2402bc4bab2194f7c27f5cb93a7861f83ccff6ba870a97448ff",
    **{
        f: PINS[f]
        for f in [
            BASKET,
            LOCAL / "pricecheck19/sources.csv",
            LOCAL / "pricecheck19/rates.csv",
        ]
    },
}


def reviewed(filename, sha):
    (row,) = [
        v for v in csv_records(f"pricecheck19/{filename}.csv") if v["sha256"] == sha
    ]
    with zstd.open(row["path"], "rb") as file:
        b = file.read(9000000)
    require(hashlib.sha256(b).hexdigest() == sha, "Payload hash")
    return json.loads(b)


def url(sha):
    (link,) = [
        r["source_without_query"]
        for r in csv_records("pricecheck19/sources.csv")
        if r["sha256"] == sha and r["source_without_query"].startswith("https://")
    ]
    return link


def neighborhood():
    require(DEC.split("/")[-1] in (ROOT / "toc").read_text(), "Published directory")
    idx = json.loads((ROOT / "december").read_bytes())
    (medical, dental) = idx["reporting_structure"]
    individual = [
        p for p in medical["reporting_plans"] if p["plan_market_type"] == "INDIV"
    ]
    require(
        len(individual) == 48
        and {p["plan_id"] for p in individual} == {"77514RI001"}
        and not dental["reporting_plans"],
        "NHPRI product",
    )
    (target,) = medical["in_network_files"]
    require(
        "2026-06-14" in target["location"]
        and url(MEDICAL).split("/")[-1]
        in (RAW / "77514RI-7ac8ccdf687e51e3").read_text(),
        "Review stale URL",
    )
    f = reviewed("rates", MEDICAL)
    counts = Counter()
    for row in f["in_network"]:
        for rate in row["negotiated_rates"]:
            for price in rate["negotiated_prices"]:
                require(
                    price["billing_class"] == "institutional"
                    and price["negotiated_type"] == "negotiated"
                    and price["expiration_date"] == "2026-12-31",
                    "New service evidence",
                )
                counts[row["billing_code_type"]] += 1
    require(counts == {"MS-DRG": 7490, "APC": 7580}, "Unexpected facility schedule")
    return {
        "index": DEC,
        "product": "77514RI001",
        "individual_labels": len(individual),
        "indexed_medical": target["location"],
        "unlinked_facility": url(MEDICAL),
        "sha256": MEDICAL,
        "updated": f["last_updated_on"],
        "expiration": "2026-12-31",
        "expiring_institutional_entries": counts,
        "confirmed_2027": False,
    }


def blue():
    ref = json.loads((ROOT / "audit.json").read_bytes())["plans"]
    index = reviewed("supporting", BLUE)
    links = {}
    products = {}
    for r in index["reporting_structure"]:
        ids = {
            p["plan_id"]
            for p in r["reporting_plans"]
            if p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "HIOS"
            and re.fullmatch(r"15287RI\d{3}", p["plan_id"])
        }
        if not ids:
            continue
        (source,) = [
            v["location"]
            for v in r["in_network_files"]
            if v["location"].startswith(
                "https://api.bcbsri.com/public/price-transparency/"
            )
        ]
        group = re.search(r"370_(\w{4})_", source)[1]
        require(
            group not in links and not ids.intersection(products),
            "Ambiguous carrier group",
        )
        links[group] = {"url": source, "products": sorted(ids), "plans": {}}
        products.update(dict.fromkeys(ids, group))
    for cid, p in ref.items():
        if p["hios_id"].startswith("15287"):
            group = products[p["product"]]
            require(
                group
                == {
                    "National network": "DRP1",
                    "Rhode Island only": "BCD1",
                    "Narrow Rhode Island network": "BDA1",
                }[p["network_label"]],
                "Unexpected route",
            )
            links[group]["plans"][cid] = p["hios_id"]
    require(len(links["DRP1"]["plans"]) == 7, "PPO scope")
    links["DRP1"]["head_2026_12_25"] = 404
    f = BASE / "RI/prices.parquet"
    release = json.loads((BASE / "RI/data.json").read_bytes())
    require(digest(f) == release["sha256"][f.name], "Release mismatch")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "56MB", "temp_directory": ""}
    ) as db:
        for group, (network, key) in NETWORKS.items():
            require(url(key) == links[group]["url"], "File mismatch")
            r = db.execute(
                """select scope,count(*),count(distinct code),count(distinct county) from read_parquet(?)
    where network=? and len(sources)=1 and sources[1]=? and basis='negotiated' and modifier='' and code in (select code from read_parquet(?)) group by scope""",
                [str(f), network, key, str(BASKET)],
            ).fetchall()
            ((scope, n, codes, counties),) = r
            require(scope == "provider scope unverified", "Review provider scope")
            links[group].update(
                sha256=key,
                scope=scope,
                normalized_rows=n,
                codes=codes,
                counties=counties,
            )
    return {
        "index": url(BLUE),
        "sha256": BLUE,
        "routes": links,
        "scope": "Individual product references only. No current plan-specific or verified provider rates.",
    }


def main():
    for f, v in CHECKS.items():
        require(digest(f) == v, str(f))
    result = {
        "blue": blue(),
        "neighborhood": neighborhood(),
        "inputs": {str(f): v for f, v in CHECKS.items()},
    }
    f = ROOT / "routes.json"
    f.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(digest(f))


if __name__ == "__main__":
    main()
