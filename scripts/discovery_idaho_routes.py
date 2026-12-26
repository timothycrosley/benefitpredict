"""Trace Idaho 2027 catalog IDs to older medical disclosures, keeping all prices private."""

import hashlib
import json
import re
from collections import defaultdict
from compression import zstd
from zipfile import ZipFile

import duckdb

from scripts.discovery_cdphp import ARCHIVE, MEMBERS
from scripts.discovery_continuity import unique
from scripts.discovery_idaho import BCI, ROOT
from scripts.discovery_ky import plans, rows
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import BASE, BASKET, LOCAL, PINS, RAW, csv_records

FOLDER = BASE / "ID"
MODA = RAW / "73836AK-276aab8323f88354"
PROOF = ROOT / "audit.json"
INVENTORY = LOCAL / "pricecheck19"
CHECKS = {
    PROOF: "966c96cf198e010e02126b1c84f3b01c371dcd40f28ce3f08359a1b2a255ed09",
    FOLDER
    / "data.json": "02e914490035a3cad6f6845e5984d55078c580f62cb9f45c1634712efaff8331",
    INVENTORY
    / "supporting.csv": "6c1b70c83c1ef2402bc4bab2194f7c27f5cb93a7861f83ccff6ba870a97448ff",
    MODA: "c3b9f0a0f815aa3f7c3efe730b2e2e405a7bfe2ddfc79e2d4380684b2403d218",
    **{
        p: PINS[p]
        for p in (
            BASKET,
            INVENTORY / "rates.csv",
            INVENTORY / "sources.csv",
            LOCAL / "parity20/manifest.csv",
        )
    },
}
INDEXES = {
    "91278": "b339dc47b37d30685c732830ecd5a2c8b3e8361c3c3cb6e78a74121ecfaf635a",
    "44648": "daf01b0b648f7d7f2fa2446b69f8a03701300bcd684b01fec2c8d90fa6ea5433",
    "61589": "e165cb3c423970f59d256510d238140ffc8d2f7cf7d03dd64ba2ff39db2d1f78",
    "80588": CHECKS[MODA],
}
ROUTES = {
    "IDCN": (
        "7bcc27492a6fa1bfa9f6",
        "44648",
        "IDN001",
        "IDS001",
        "e350788206e86af578ddde7e03b466becf19593fae0d6eac1caac4c35fd88cb5",
    ),
    "IPPO": (
        "f51370ab166dac0845c0",
        "44648",
        "IDN002",
        "IDS002",
        "64805571c50a3ce9097f19a20bbda796dba242a77201c512970933481a71b304",
    ),
    "Hometown": (
        "64c0fa675532b8b44677",
        "61589",
        "IDN011",
        "IDS016",
        "1f00a82796d59a2c95df25c755dd2fc78d9422c335c71105f1f777b61cb68e4b",
    ),
    "0292": (
        None,
        "80588",
        "IDN002",
        "IDS002",
        "92d16dc9672734c97defbd6aea726d6a11e40e7b242f623ef63bcc14098cfce7",
    ),
}


def index_sources():
    records = list(csv_records("pricecheck19/sources.csv"))
    manifest = {
        v["sha256"]: v
        for v in csv_records("pricecheck19/supporting.csv")
        if v["sha256"] in INDEXES.values()
    }
    references = {}
    index = {}
    for issuer, key in INDEXES.items():
        if issuer == "80588":
            body = MODA.read_bytes()
            (url,) = [
                r["source"]
                for r in csv_records("parity20/manifest.csv")
                if r["name"] == MODA.name
            ]
        else:
            (url,) = [r["source_without_query"] for r in records if r["sha256"] == key]
            with zstd.open(manifest[key]["path"], "rb") as fp:
                body = fp.read(9200000)
        require(hashlib.sha256(body).hexdigest() == key, "Index checksum")
        t = json.loads(body)
        references[issuer] = {
            "url": url,
            "sha256": key,
            "updated": t["last_updated_on"],
            "reporting_entity": t["reporting_entity_name"],
        }
        index[issuer] = t["reporting_structure"]
    hashes = {v[4] for v in ROUTES.values()}
    urls = unique(
        (
            r
            for r in records
            if r["sha256"] in hashes or "/263574/ID/INN/" in r["source_without_query"]
        ),
        lambda r: r["source_without_query"],
    )
    digests = {r["sha256"] for r in urls.values()}
    rates = unique(
        (v for v in csv_records("pricecheck19/rates.csv") if v["sha256"] in digests),
        lambda r: r["sha256"],
    )
    require(
        len(rates) == 52
        and len(urls) == 52
        and all(r["checksum"] == "ok" for r in rates.values()),
        "Source ambiguity",
    )
    return references, index, {k: v["sha256"] for k, v in urls.items()}, rates


def individual(row):
    return {
        p["plan_id"]: p["plan_name"]
        for p in row["reporting_plans"]
        if p.get("plan_market_type", "").lower() == "individual"
        and p["plan_id_type"].lower() == "hios"
        and re.fullmatch(r"\d{5}ID\d{7}", p["plan_id"])
    }


def evidence(row, label, source):
    files = [
        f
        for f in row.get("in_network_files", [])
        if f["location"].split("?")[0] == source
    ]
    if not files:
        return {}
    require(len(files) == 1, "Multiple source links")
    if label == "0292":
        return unique(
            (
                p
                for p in row["reporting_plans"]
                if p["plan_name"].startswith("Idaho Individual YHI:")
                and p["plan_market_type"].lower() == "individual"
                and p["plan_id_type"].lower() == "hios"
                and re.fullmatch(r"80588ID\d{7}", p["plan_id"])
                and not any(kind in p["plan_name"] for kind in ["OOA", "AI/AN", "CSR"])
            ),
            lambda p: p["plan_id"],
        )
    if label == "Hometown":
        return {
            pid: name
            for pid, name in individual(row).items()
            if name.endswith("QHP Hometown Southwest")
        }
    expected = {"IDCN": "Idaho - Individual Connect", "IPPO": "Preferred - Idaho"}[
        label
    ]
    if not files[0]["description"].startswith(expected):
        return {}
    return individual(row)


def header(b):
    require(
        b.startswith(b'{"reporting_entity_name":"Molina-Healthcare-of-Idaho"')
        and b'"last_updated_on":"2026-11-19"' in b,
        "Molina identity",
    )
    aliases = sorted(
        {
            name
            for s in re.findall(rb'"network_name":(\[[^\]]*\])', b)
            for name in json.loads(s)
        }
    )
    return {
        "labels": aliases,
        "sample_bytes": len(b),
        "sample_sha256": hashlib.sha256(b).hexdigest(),
        "open_end_seen": b'"expiration_date":"9999-12-31"' in b,
    }


def molina(groups, urls, rates):
    result = {}
    labels = set()
    for r in groups:
        members = r["reporting_plans"]
        require(
            len(members) == 13
            and all(
                v["plan_id"] == "91278" and v["plan_market_type"] == "individual"
                for v in members
            ),
            "Unexpected Molina scope",
        )
        names = {v["plan_name"] for v in members}
        require(
            len(names) == 13 and (not labels or names == labels), "Mixed Molina aliases"
        )
        labels = names
        (part,) = r["in_network_files"]
        url = part["location"]
        key = urls[url]
        v = rates[key]
        require(key not in result and v["header_dates"] == "2026-11-19", "Molina date")
        metadata = {"url": url, "finding": v["finding"]}
        if v["finding"] == "price found":
            with zstd.open(v["path"], "rb") as fp:
                metadata.update(header(fp.read(16384)))
        result[key] = metadata
    require(len(result) == 48, "Incomplete Molina files")
    return {
        "aliases": sorted(labels),
        "files": result,
        "status": "Issuer-only aliases, header fragments only. No HIOS-level service match.",
    }


def current_peers():
    hashes = {}
    with (
        ZipFile(ARCHIVE) as outer,
        outer.open("2026-10-20-RBIS.zip") as z,
        ZipFile(z) as archive,
    ):
        cms, held = plans(
            (
                v
                for v in rows(archive, "INSURANCE_PLAN", hashes)
                if v["HIOS Plan ID"][:5] in {"61589", "44648", "80588"}
            ),
            {"ID"},
        )
    require(not held and hashes.items() <= MEMBERS.items(), "CMS coverage")
    return cms


def quantities(db, network, key, allowed):
    result = defaultdict(dict)
    if network is None:
        return {}
    for county, code, n in db.execute(
        """select county,code,count(distinct provider_id) from prices
 where network=? and len(sources)=1 and sources[1]=? and modifier=''
 and basis='negotiated' and scope='single network' and len(cents)=1 and cents[1]>0
 and code in (select code from basket) group by county,code""",
        [network, key],
    ).fetchall():
        if county in allowed:
            result[county][code] = n
    return result


def practice(db, keys, allowed):
    files = {}
    for k in keys:
        path = (
            BASE.parents[2]
            / "compact/national-practices-20261220-both/ID"
            / f"{k}.parquet"
        )
        require(path.stat().st_size < 500000, "Review large compact")
        files[str(path)] = digest(path)
    if not files:
        return {}, {}
    sql = """select county, code,count(*),countif(npis=1) from (
  select county,code,org,max(size) npis from read_parquet(?) where basis='negotiated' and modifier='' and cents>0 and not supplier
  and persons>0 and size<=10 and code in(select code from basket)
  group by county,code,org having count(distinct cents)=1
 ) group by county,code"""
    matched = defaultdict(dict)
    for county, code, n, solo in db.execute(sql, [list(files)]).fetchall():
        if county in allowed:
            matched[county][code] = {"organizations": n, "singleton": solo}
    return files, matched


def audit():
    for f, sha in CHECKS.items():
        require(digest(f) == sha, str(f))
    release = json.loads((FOLDER / "data.json").read_bytes())["sha256"]
    for name in ["plans.parquet", "prices.parquet"]:
        require(digest(FOLDER / name) == release[name], "Release checksum")
    proof = json.loads(PROOF.read_bytes())["plans"]
    target = unique(proof.values(), lambda p: p["hios_id"])
    cms = current_peers()
    indexes, groups, urls, rates = index_sources()
    routes = {}
    mol = molina(groups["91278"], urls, rates)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "84MB", "temp_directory": ""}
    ) as db:
        for name, path in {
            "prices": FOLDER / "prices.parquet",
            "plans": FOLDER / "plans.parquet",
            "basket": BASKET,
        }.items():
            db.execute(f"create view {name} as from read_parquet('{path}')")
        for label, (network, issuer, nid, sid, key) in ROUTES.items():
            (url,) = [k for k, v in urls.items() if v == key]
            peers = {
                k
                for k, v in cms.items()
                if k.startswith(issuer)
                and v["network"] == nid
                and v["service_area"] == sid
                and v["exchange"] == "Both"
            }
            targets = target.keys() & peers
            direct = defaultdict(set)
            for row in groups[issuer]:
                selected = evidence(row, label, url)
                for pid, plan in selected.items():
                    if pid in peers:
                        direct[pid].add(
                            plan["plan_name"] if isinstance(plan, dict) else plan
                        )
            require(
                targets and direct and (label != "Hometown" or BCI not in direct),
                "Review route",
            )
            accepted = next(iter(target[k]["counties"] for k in sorted(targets))).keys()
            require(
                all(target[k]["counties"].keys() == accepted for k in targets),
                "Unequal counties",
            )
            if network:
                legacy = defaultdict(set)
                for pid, c in db.execute(
                    "select plan_id,county from plans where year=2026 and network=? and evidence='exact'",
                    [network],
                ).fetchall():
                    if pid in direct:
                        legacy[pid].add(c)
                require(
                    legacy.keys() == direct.keys()
                    and all(x == accepted for x in legacy.values()),
                    "Retained ID or county mismatch",
                )
            service = quantities(db, network, key, accepted)
            files, compact = practice(db, [key], accepted)
            if label == "0292":
                other = (
                    BASE.parents[2]
                    / "compact/national-practices-20261220-both/ID/69f0a224c37fd17707a331060752e9ba1747a7a0f7f6efec6da750b0e8383880.parquet"
                )
                require(
                    digest(other) == next(iter(files.values())),
                    "Changed conditional variant table",
                )
                files[str(other)] = digest(other)
            routes[label] = {
                "targets": sorted(targets),
                "ids_in_both_index_and_cms": {k: sorted(v) for k, v in direct.items()},
                "peer_only": sorted(targets - direct.keys()),
                "network": nid,
                "service_area": sid,
                "normalized_network": network,
                "county_scope": sorted(accepted),
                "url": url,
                "source_sha256": key,
                "source_updated": rates[key]["header_dates"],
                "single_network_negotiated": service,
                "compact_inputs": files,
                "compact_research": compact,
            }
        require(
            20 == sum(len(v["targets"]) for v in routes.values()),
            "Incomplete CMS scope",
        )
        keys = [
            key for key, v in mol["files"].items() if v.get("labels") == ["ID NETWORK"]
        ]
        allowed = next(
            p["counties"].keys() for pid, p in target.items() if pid.startswith("91278")
        )
        mol["compact_inputs"], mol["compact_research"] = practice(db, keys, allowed)
    return {
        "indexes": indexes,
        "routes": routes,
        "molina": mol,
        "checksums": {str(k): v for k, v in CHECKS.items()},
        "release": release,
        "status": "Historic reference only. Compact figures are practice medians, without expiration, billing class, individual practitioner attribution, or network-scope verification. Never add the two tables together.",
    }


def main():
    result = audit()
    f = ROOT / "routes.json"
    f.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(digest(f))
    for key, r in result["routes"].items():
        print(
            key,
            len(r["ids_in_both_index_and_cms"]),
            r["peer_only"],
            len(r["single_network_negotiated"]),
            len(r["compact_research"]),
        )
    print("Molina", len(result["molina"]["compact_research"]))


if __name__ == "__main__":
    main()
