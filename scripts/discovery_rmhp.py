"""Colorado RMHP exchange networks, exact document roles and held shared links."""

import argparse
import gzip
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_ky import digest, require

GUIDE = "https://www.uhc.com/individuals-families/aca-marketplace/aca-plan-navigators-assisters"
ENTITY = "Rocky-Mountain-Health-Maintenance-Organization-Incorporated"
BASE = (
    "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_"
    + ENTITY
)
INDEX = BASE + "_index.json"
SHA = "a9c65254f4fa83534e1d8f490329f202e8883e3170c4924b952297f5255b839c"
ROLES = {
    "National-Ancillary-Network": (
        "NANETWORKEXGN",
        "8533b14d450ba0f2d8627c4b063f0838bab5177820994af16adae332786043f7",
    ),
    "Amwell-Provider-Network": (
        "AWNETWORKEXGN",
        "c8302275d0191aa02a844f060276f798278bb8a2a15a4eb512afd25cac23d4bc",
    ),
    "Colorado-Provider-Network": (
        "CONETWORKEXGN",
        "c64b1f7b5db239279e1f7b0a2844ef46e3aa14a2c74ac753fc0de265b262b483",
    ),
}
CATALOG = "03d1ec6fc9f2e98b996e646191f572a1ff0005f5d38f9c84d72dffab4b41055f"
AUDIT = "8d4811b0d7b7916706638499d10a918e98fb748442907cce072aeeb9f3314f12"
SETTINGS = "4aa7ee4ba8a9a7a4d84d502c4edf4aef61e3fcb8d8b6e248787b81f09f1a4cf5"
# County sets checked manually against the issuer's Colorado network table.
WEST = "Delta,Mesa,Moffat,Rio Blanco"
VALLEY = "Alamosa,Archuleta,Chaffee,Conejos,Costilla,Custer,Dolores,Eagle,Fremont,Garfield,Grand,Gunnison,Hinsdale,Huerfano,La Plata,Lake,Mineral,Montezuma,Montrose,Ouray,Pitkin,Pueblo,Rio Grande,Routt,Saguache,San Juan,San Miguel,Summit"
DOCTORS = "Adams,Arapahoe,Boulder,Broomfield,Clear Creek,Denver,Douglas,Elbert,El Paso,Gilpin,Jefferson,Larimer,Logan,Morgan,Park,Phillips,Sedgwick,Weld"
GROUPS = {
    "97879CO035": ("Monument Health HMO Network", "mh", WEST),
    "97879CO038": ("Monument ONE HMO Network", "mo", WEST),
    "97879CO042": ("Colorado Doctors Plan HMO Network", "cdp", DOCTORS),
    "97879CO044": ("Rocky Mountain Valley HMO Network", "rmv", VALLEY),
}


def role_url(name):
    return f"{BASE}_Insurer_{name}_{ROLES[name][0]}_in-network-rates.json.gz"


def links(index):
    require(index["reporting_entity_name"] == ENTITY, "Wrong entity")
    result = defaultdict(dict)
    for group in index["reporting_structure"]:
        files = [i["location"] for i in group.get("in_network_files", [])]
        for r in group["reporting_plans"]:
            pid, role = r["plan_id"], r["plan_name"]
            if role not in ROLES or not pid.startswith("97879CO"):
                continue
            require(
                r["plan_market_type"] == "individual"
                and r["plan_id_type"] == "HIOS"
                and r["issuer_name"] == ENTITY
                and role not in result[pid],
                "Review identity",
            )
            require(files in ([], [role_url(role)]), "Unreviewed file")
            result[pid][role] = "linked" if files else "empty"
    return result


def finder(pid, text):
    _, key, _ = GROUPS[pid[:10]]
    found = re.findall(r"uhc\.com/xcodocfind[a-z]+2027", text)
    require(
        found == [f"uhc.com/xcodocfind{key}2027"]
        and "01/01/2027" in text
        and "12/31/2027" in text
        and ("Designated Network" in text) == (key == "mh"),
        "Wrong directory or plan year",
    )
    return "https://" + found[0]


def scope(root, db):
    report = {}
    for name, (_, sha) in ROLES.items():
        if name == "Colorado-Provider-Network":
            folder = root / "normalized/national-coverage/settings" / SETTINGS / sha
            require(digest(folder / "audit.json") == AUDIT, "New audit")
            proof = json.loads((folder / "audit.json").read_bytes())
            require(
                proof["url"] == role_url(name)
                and proof["digest"] == sha
                and digest(folder / "rates.parquet")
                == proof["hashes"]["rates.parquet"],
                "Changed rates",
            )
            groups = db.execute(
                "select setting,billing_class,count(*) from read_parquet(?) group by 1,2",
                [str(folder / "rates.parquet")],
            ).fetchall()
        else:
            blob = root / "raw/marketplace-dec19/blobs" / sha[:2] / (sha + ".gz")
            require(digest(blob) == sha, "Changed file")
            with gzip.open(blob) as f:
                counts = Counter(
                    (p["setting"], p["billing_class"])
                    for row in ijson.items(f, "in_network.item")
                    for nr in row["negotiated_rates"]
                    for p in nr["negotiated_prices"]
                )
            groups = [(*k, n) for k, n in counts.items()]
        require(
            len(groups) == 1 and groups[0][:2] == ("inpatient", "institutional"),
            "Check new billing scope",
        )
        report[name] = {
            "inpatient_institutional_rows": groups[0][2],
            "sha256": sha,
            "url": role_url(name),
        }
    return report


def review(root, cache):
    idx = root / "raw/parity20/97879CO-d27dde92ee756ec9"
    catalog = root / "staging/broad-20261223/release/CO/plans.parquet"
    require(digest(idx) == SHA and digest(catalog) == CATALOG, "Changed inputs")
    rolemap = links(json.loads(idx.read_bytes()))
    pins = json.loads(
        Path(__file__).with_name("national_colorado_retail.json").read_bytes()
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "110MB", "temp_directory": ""}
    ) as db:
        roles = scope(root, db)
        rows = db.execute(
            """select plan_id,network_name,list(county order by county),list(county_name)
           from read_parquet(?) where year=2027 and plan_id like '97879CO%' group by 1,2""",
            [str(catalog)],
        ).fetchall()
    out = {}
    for pid, network, fips, county_names in rows:
        name, _, expected = GROUPS[pid[:10]]
        require(
            pid not in out
            and network == name
            and len(fips) == len(set(fips))
            and set(expected.split(","))
            == {s.removesuffix(" County") for s in county_names},
            "Guide mismatch",
        )
        path = cache / (pid + "-01.pdf")
        h = digest(path)
        require(h == pins[pid]["sha256"], "SBC changed")
        text = subprocess.check_output(
            ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
        )
        links_for = {name: rolemap[pid].get(name, "absent") for name in ROLES}
        require(
            links_for["Amwell-Provider-Network"]
            == links_for["National-Ancillary-Network"]
            == "linked"
            and (links_for["Colorado-Provider-Network"] == "linked")
            == pid.startswith("97879CO042"),
            "Role assignment changed",
        )
        out[pid] = {
            "network": network,
            "fips": fips,
            "finder": finder(pid, text),
            "designated_tier": pid.startswith("97879CO035"),
            "sbc": f"https://www.uhc.com/ifp/sbc.{pid}-01.en.2027.pdf",
            "sbc_sha256": h,
            "links": links_for,
        }
    require(
        len(out) == 38 and sum(len(r["fips"]) for r in out.values()) == 608,
        "Changed plan coverage",
    )
    return {
        "year": 2027,
        "issuer": "97879",
        "plans": out,
        "roles": roles,
        "guide": GUIDE,
        "catalog_sha256": CATALOG,
        "index": INDEX,
        "index_sha256": SHA,
        "outpatient_prices": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("cache", type=Path)
    print(json.dumps(review(**vars(parser.parse_args())), sort_keys=True, indent=2))
