"""Cross-check Georgia agency service ZIPs without assigning exchange territories."""

import json
import os
from collections import Counter, defaultdict
from decimal import Decimal
from zipfile import ZipFile

from scripts.discovery_centene_sites import zipareas
from scripts.discovery_ga_refresh import (
    BASE,
    NETWORK,
    NEW,
    OLD,
    OUT,
    ROOT,
    ZIP,
    digest,
    ga,
    require,
)

PROJ = "df1d3c163dd3db1fb68d9efed94e8666693959712a7bedaeed469f385c236a8d"
PINS = [
    "75cdf244277b60b2a3b5db1737c2c7d01d1bdea6c4cb3234f860dfcabfa101c4",
    "fa8ce8f79fde34909109f46930dbf62312d65015b5a2427772780c76511ff70a",
    "acb98da85b2b026b6e250c2bfaa904ac98f8ebbd5e061550c35c7b232fdf8b2b",
    "31298e9251dd3a371fc71dace620b35805de29f16e6ded1c627503537156cefa",
    "32dbc3351d898293329c8bc02bee8aa0f198a320949e65f00a22f31c80c1b83e",
]


def territory():
    table = defaultdict(set)
    for i, h in enumerate(PINS):
        p = BASE / f"zips{i * 1000}.json"
        require(digest(p) == h, "CMS input")
        payload = json.loads(p.read_bytes())
        require(
            payload["count"] == 4596 and payload["query"]["offset"] == 1000 * i,
            "Pagination",
        )
        for r in payload["results"]:
            require(r["state"] == "GA", "State")
            table[r["cms_certification_number_ccn"]].add(r["zip_code"])
    require(sum(map(len, table.values())) == 4596, "CMS pairs")
    return table


def compare(path, sha, sites):
    require(digest(path) == sha, "Archive")
    data = defaultdict(set)
    names = defaultdict(set)
    with ZipFile(path) as z:
        (index,) = [p for p in z.namelist() if p.endswith("index.json")]
        info = json.loads(z.read(index))
        require(
            info["plan_id"] == ga.ANCHOR
            and info["last_updated_on"] == ga.DATES[ga.CARE]
            and len(info["in_network_files"]) == 10,
            "Index",
        )
        for part in info["in_network_files"]:
            k = part["location"]
            require(z.getinfo(k).file_size == part["json_bytes"] < 10000000, "Size")
            doc = json.loads(z.read(k), parse_float=Decimal)
            require(
                doc["plan_id"] == ga.ANCHOR
                and doc["plan_market_type"] == "Individual"
                and doc["last_updated_on"] == info["last_updated_on"]
                and len(doc["in_networks"]) == part["in_network_count"],
                "Scope",
            )
            groups = ga.references(doc["provider_references"], NETWORK, sites)
            for r in doc["provider_references"]:
                for g in r["provider_groups"]:
                    for raw in g["npi"]:
                        if str(raw) in sites:
                            names[str(raw)].add(g["tin"].get("business_name", ""))
            for e in doc["in_networks"]:
                code = e["billing_code"]
                if e["billing_code_type"] != "CPT" or code not in ga.SERVICES:
                    continue
                for ref in e["provider_references"]:
                    for n, bill in groups.get(ref, ()):
                        for p in e["negotiated_rates"]:
                            require(
                                e["negotiation_arrangement"] == "ffs"
                                and not e["bundled_codes"]
                                and not e["covered_services"]
                                and set(p)
                                == {
                                    "billing_class",
                                    "negotiated_rate",
                                    "negotiated_type",
                                    "setting",
                                    "expiration_date",
                                }
                                and ga.checked_price(p, ga.CARE)
                                and p["expiration_date"] == "9999-12-31",
                                "Review terms",
                            )
                            data[n, code].add((bill, ga.checked_price(p, ga.CARE)[0]))
            del doc
    return info["run_id"], data, names


def run():
    proj = OUT / "projection.json"
    require(digest(proj) == PROJ, "Projected roster")
    x = json.loads(proj.read_bytes())
    sites = {n: s for n, v in x["sites"].items() for s in v if s["ccn"]}
    require(len(sites) == len({s["ccn"] for s in sites.values()}) == 15, "Agencies")
    oldid, old, oldnames = compare(ROOT / f"archive/blobs/60/{OLD}.zip", OLD, sites)
    newid, new, newnames = compare(ZIP, NEW, sites)
    z = zipareas()
    table = territory()
    details = []
    for n, s in sites.items():
        c = s["ccn"]
        zips = sorted(table[c])
        single = {
            a: next(iter(z[a]))
            for a in zips
            if len(z[a]) == 1 and next(iter(z[a])).startswith("13")
        }
        same = [
            k
            for k in s["services"]
            if len(old.get((n, k), ())) == 1 and old[n, k] == new.get((n, k))
        ]
        details.append(
            {
                "npi": n,
                "ccn": c,
                "registered_county": s["county"],
                "office_zip_listed": s["postal"] in zips,
                "zips": zips,
                "single": single,
                "office_overlap": s["county"] in single.values(),
                "other_directory_address": len(x["sites"][n]) != 1,
                "consistent_codes": same,
                "business_name_match": {ga.token(a) for a in newnames[n] if a}
                == {ga.token(s["organization"])}
                and newnames[n] == oldnames[n],
            }
        )
    return {
        "checked": "2026-12-25",
        "archives": [OLD, NEW],
        "runs": [oldid, newid],
        "cms": PINS,
        "projection": PROJ,
        "rows": details,
        "old": len(old),
        "new": len(new),
        "different": sum(old.get(k) != new.get(k) for k in old.keys() | new.keys()),
        "limit": "CMS service ZIPs reflect Medicare agency history. No plan territory assignment. September institutional fee schedules only, blank setting, no POS, no modifiers, sentinel expiry, prior Gold variant. No 2027 prices.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    data = run()
    p = OUT / "territory.json"
    with p.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2)
    print(
        digest(p),
        data["old"],
        data["new"],
        data["different"],
        Counter((a["business_name_match"], a["office_overlap"]) for a in data["rows"]),
    )
