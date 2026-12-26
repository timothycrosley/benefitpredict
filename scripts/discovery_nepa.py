"""Historical Highmark NEPA comparison, separating product, cost-share tiers and rates."""

import argparse
import gzip
import json
import re
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_ky import digest, require
from scripts.discovery_ok import CODES

PIN = "3a22a07f04a4b16e5ebbfd44bcba3cc0b1043f9ada38e16ec12031f2953012e6"
HEADERS = {"637": "FPLIC PPO", "8016": "ACA Select"}
CATALOG = (
    "https://www.highmark.com/content/dam/digital-marketing/en/highmark/highmarkdotcom/plans/individuals-and-families/2027-pdfs/nepa-2027-aca-product-brochure.pdf",
    "a0630c128a895640d67261c1b0460321d99cf310cd84da28592e4e598bb64336",
)
SBCS = {
    "79962PA0270005": (
        "https://shop.highmark.com/content/sbcs/2027/NEPA/Individual/I_79962PA0270005-00_20270101_SBC.pdf",
        "be196fc521c5d7f499a0f2d295f8fbe95cdd412d3553864acf278833575c443b",
    ),
    "79962PA0280001": (
        "https://shop.highmark.com/content/sbcs/2027/NEPA/Individual/I_79962PA0280001-00_20270101_SBC.pdf",
        "bbd314b63c867f435c75b83ae76e481e932e44dfa2053f4a72d87f74447b31cb",
    ),
    "79962PA0320001": (
        "https://shop.highmark.com/content/sbcs/2027/NEPA/Individual/I_79962PA0320001-00_20270101_SBC.pdf",
        "b398a1e78ce4da0670a6e15bc1969716d4ad740057573466fb8197ef0196603b",
    ),
}


def text(path, start, end):
    return " ".join(
        subprocess.check_output(
            ["pdftotext", "-raw", "-f", str(start), "-l", str(end), path, "-"],
            text=True,
        ).split()
    )


def geography(folder, source):
    require(digest(source) == PIN, "Changed original Highmark report")
    data = json.loads(source.read_bytes())
    plans = {
        pid: p
        for pid, p in data["plans"].items()
        if pid.startswith("79962PA") and p["zone"] == "U"
    }
    require(
        len(plans) == 16
        and all(
            p["cms"]["network"] == "PAN007"
            and p["cms"]["service_area"] == "PAS008"
            and p["index_schedules"] == ["637", "8016"]
            for p in plans.values()
        ),
        "Different plan schedules",
    )
    listings = {
        (r["hios_id"], r["county"])
        for r in data["links"]
        if r["hios_id"] in plans and r["partial"] == "0" and not r["zips"]
    }
    counties = sorted({fips for _, fips in listings})
    require(len(listings) == 208 and len(counties) == 13, "Changed geographic scope")
    catalog = folder / "nepa.pdf"
    require(digest(catalog) == CATALOG[1], "Catalog changed")
    title = text(catalog, 23, 24)
    area = json.loads(Path("site/us/data/PA.json").read_bytes())
    require(
        "Enhanced and Standard levels of benefits" in title
        and "HighmarkCatalog2027.com/NEPA" in title
        and all(area[c][0].split()[0].upper() in title for c in counties),
        "Catalog area or tier drift",
    )
    for pid, (url, sha) in SBCS.items():
        path = folder / (pid[7:10] + ".pdf")
        require(digest(path) == sha and pid + "-00" in url, "Different SBC")
        page = text(path, 1, 2)
        require(
            plans[pid]["name"] in page
            and "01/01/2027" in page
            and "12/31/2027" in page
            and "Enhanced Value Network" in page
            and "Standard Value Network" in page,
            "Unexpected SBC",
        )
    return sorted(plans), counties, data["parts"]


def cents(item, term):
    if (
        item["billing_code_type"] != "CPT"
        or item["negotiation_arrangement"] != "ffs"
        or len(term["negotiated_prices"]) != 1
    ):
        return
    (price,) = term["negotiated_prices"]
    if not (
        price["billing_class"] == "professional"
        and price["negotiated_type"] == "derived"
        and price["expiration_date"] == "2027-01-01"
        and price.get("setting") == "outpatient"
        and not price.get("billing_code_modifier")
        and price.get("service_code") == ["11"]
        and price.get("additional_information") in (None, "", "null")
    ):
        return
    amount = Decimal(price["negotiated_rate"]) * 100
    if amount.is_finite() and amount >= 20 and amount == int(amount):
        return int(amount)


def load(db, root, label, part):
    src = part["363"]
    sha = src["sha256"]
    path = root / "archive/blobs" / sha[:2] / (sha + ".gz")
    require(
        digest(path) == sha
        and part["header"] == HEADERS[label]
        and part["updated"] == "2026-11-16",
        "Different disclosure",
    )
    ids = defaultdict(set)
    signatures = Counter()
    with gzip.open(path) as f:
        for item in ijson.items(f, "in_network.item"):
            code = item["billing_code"]
            for term in item["negotiated_rates"]:
                for price in term["negotiated_prices"]:
                    signatures[
                        (
                            price["billing_class"],
                            price["negotiated_type"],
                            price["expiration_date"],
                        )
                    ] += 1
                if code in CODES and (amount := cents(item, term)):
                    for gid in term["provider_references"]:
                        ids[gid].add((code, amount))
    require(
        set(signatures)
        == {
            (
                "professional" if src["part"] == 1 else "institutional",
                "derived",
                "2027-01-01",
            )
        },
        "Recheck historical scope",
    )
    seen = set()
    members = set()
    with gzip.open(path) as f:
        for g in ijson.items(f, "provider_references.item"):
            gid = g["provider_group_id"]
            require(
                gid not in seen and g["network_name"] == [HEADERS[label]],
                "Mixed reference",
            )
            seen.add(gid)
            if gid not in ids:
                continue
            for p in g["provider_groups"]:
                tin = p["tin"]
                if tin["type"] != "ein" or not re.fullmatch(
                    r"[0-9]{2}-[0-9]{7}", tin["value"]
                ):
                    continue
                for npi in p["npi"]:
                    for code, amount in ids[gid]:
                        members.add((gid, str(npi), tin["value"], code, amount))
    require(
        len(seen) == part["references"] and ids.keys() <= seen, "Missing references"
    )
    if members:
        db.execute(
            """insert into observed select ?,?,unnest(?),unnest(?),unnest(?),unnest(?),unnest(?)""",
            [label, src["part"], *zip(*members)],
        )
    return {
        "source": src,
        "references": len(seen),
        "price_rows": signatures.total(),
        "class": next(iter(signatures))[0],
        "target_groups": len(ids),
        "typed_links": len(members),
    }


def run(root, folder, source):
    plans, counties, parts = geography(folder, source)
    reg = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(reg) == REGISTRY_SHA, "Changed registry")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "120MB",
            "temp_directory": "",
            "preserve_insertion_order": "false",
        }
    ) as db:
        q = db.execute
        q("create temp table roles(code varchar,role varchar,prefix varchar)")
        db.executemany(
            "insert into roles values(?,?,?)",
            [
                (code, role, p)
                for code in CODES
                for role, m, places in wa.rules("CPT", code)
                if not m and "11" in places
                for p in ROLES[role]
            ],
        )
        q(
            "create temp table observed(panel varchar,part integer,gid bigint,npi varchar,org varchar,code varchar,cents bigint)"
        )
        evidence = {k: [load(db, root, k, p) for p in parts[k]] for k in HEADERS}
        q("""create temp table unique_terms as select * from observed
            qualify min(cents) over(partition by panel,org,code)=max(cents) over(partition by panel,org,code)""")
        q(
            """create temp table geo as select distinct panel,part,gid,npi,org,code,cents,role,county,county in (from unnest(?)) as inside
            from (select u.*,county,unnest(string_split(tax,' ')) spec from unique_terms u
            join read_parquet(?) r using(npi) where r.kind='1' and r.state='PA' and starts_with(county,'42'))
            join roles using(code) where starts_with(spec,prefix)""",
            [counties, str(reg)],
        )
        summary = [
            {
                "network": k,
                "inside_zone_u": inside,
                "code": code,
                "role": role,
                "county_count": c,
                "npis": n,
                "billing_ids": o,
            }
            for k, inside, code, role, c, n, o in q("""select panel,inside,code,role,count(distinct county),count(distinct npi),count(distinct org)
            from geo group by all order by 1,2,3,4""").fetchall()
        ]
        detail = [
            {
                "network": k,
                "county": fips,
                "code": code,
                "role": role,
                "npis": n,
                "billing_ids": o,
            }
            for k, fips, code, role, n, o in q(
                """select panel,county,code,role,count(distinct npi),count(distinct org) from geo where inside group by all order by 1,2,3,4"""
            ).fetchall()
        ]
    return {
        "year": 2027,
        "issuer": "79962",
        "zone": "U",
        "network": "PAN007",
        "plans": plans,
        "counties": counties,
        "summary": summary,
        "county_leads": detail,
        "sources": evidence,
        "audit": PIN,
        "registry": REGISTRY_SHA,
        "catalog": CATALOG,
        "supporting_variant_00": SBCS,
        "status": "historical_derived_expire_2027_01_01_hold_tiers_and_current_panel",
        "prices_added": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "source"):
        parser.add_argument(name, type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True, indent=2))
