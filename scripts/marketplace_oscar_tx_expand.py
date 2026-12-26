"""Oscar multistate medical schedules and plan-specific participation.

Keep ambiguous product-to-network mappings under review separately.
"""

import hashlib
import json
import sys
import tempfile
from compression import zstd
from pathlib import Path

import duckdb

from scripts.broad_release import existing_practices, previous, scanner
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_floridablue_rates import cached_terms
from scripts.marketplace_floridablue_verify import ORG, match
from scripts.marketplace_oscar_tx import (
    PLAN_HASH,
    PLANS,
    RAW,
    listings,
    plans,
    settings,
)
from scripts.marketplace_oscar_tx_rates import BASE, INDEX, blob
from scripts.national_breadth import STAGE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

ISSUER = {
    "FL": "Oscar Health Maintenance Organization of Florida, Inc.",
    "GA": "Oscar Health Plan of Georgia",
}
IDENTITY = {
    "FL": ORG,
    "GA": "fd823fcd462b6af983922de4c3d33b1394df96ce4de5c0c190e738291fca9c3c",
}
NETWORKS = {
    "FL066": (
        "Individual Florida HMO",
        "Individual Florida Standard",
        "a6ca9cd3ea6a7bdd6204",
        ["21525FL001", "21525FL002"],
        "c8c68d3fc2cbf145980eb29ade1a7ed892fc3e4d9d33af92f4176468297f4a96",
        "provider-512886580b8f0d7f",
        "4",
        "d241d4927f5d2a1e859672d5cb5fefa8f87ee0a8fdbd3a144a5aeb61c18d186f",
    ),
    "FL070": (
        "Individual Florida HMO Broad",
        "Individual Florida HMO Broad",
        "3f11cbfab8ae5d33bec9",
        ["21525FL001"],
        "97742428f9725003a295efb670134a7a5af33fdd8bfc5cc9f94755bf5ff2b83e",
        "provider-f20355e7ee9c06d5",
        "5",
        "b3d02156ae7ff89ef41f3a8aa832fdeee85882be6714359bd4bea720f184092e",
    ),
    "GA063": (
        "Individual Georgia HMO",
        "Individual Georgia HMO Guided Care",
        "84f20e51e2cd925a458f",
        ["58081GA001"],
        "b2537d0afa28802e5891dff6dc45197af911dbc05055a10dbde796c7fbd97105",
        "provider-caa56a04f71203b5",
        "34",
        "e97ca717b274124e19005a08d7e7e603bca7be7aa02aea924d9bb8b8a8d52f5b",
    ),
    "GA065": (
        "Individual Georgia HMO Non-Gatekept",
        "Individual Georgia HMO Open Access",
        "4b0091428c342d909ffc",
        ["58081GA001"],
        "908d8000ae725812adb629f1c849c4caa918f9716fcbe0590bd0a3ba873224a4",
        "provider-f6ec1faef61590cf",
        "35",
        "e84abb3dedebea2ffc43c943c3baeb61405945ae11c8ef8ead30ad2e1fe924ba",
    ),
}


ISSUER.update(
    {
        "TN033": "Oscar Insurance Company",
        "IA072": "Oscar Insurance Company",
        "IA041": "Oscar Insurance Company",
        "OH020": "Oscar Buckeye State Insurance Corporation",
        "OH007": "Oscar Insurance Corporation of Ohio",
        "MO029": "Oscar Insurance Company",
        "NC043": "Oscar Health Plan of North Carolina, Inc.",
        "AZ018": "Oscar Health Plan, Inc",
        "NE057": "Oscar Insurance Company",
        "NE073": "Oscar Insurance Company",
    }
)
NETWORKS.update(
    {
        "TN033": [
            "Individual Tennessee",
            "Individual Tennessee",
            "c0696250d73fcf2b3bf1",
            ["23552TN002"],
            "611a48fd972f825f443c15a93f125ad9fbf6888331ee777ed3312277c4dc4f00",
            "provider-7b6b67fb199b8be6",
            "28",
            "11aa8a73c26b4aae618f7379d5d0782f3949170b1172a8722195bd52fcc858ee",
        ],
        "IA072": [
            "Individual Iowa Broad",
            "Individual Iowa Broad",
            "4f4e22ee8f9710e77e5e",
            ["45819IA001"],
            "7d311b427083bea205fbeec798931dcb9c022c3f8c73766a1b4e048fe6f05456",
            "provider-91e03b3dc96a9a9f",
            "9",
            "d643c8663fd91954ff30ac53fe53fe23471eb2c26e845f9a60ffeef6815be9b7",
        ],
        "IA041": [
            "Individual Iowa",
            "Individual Iowa",
            "e0786a70ca26afaf360a",
            ["45819IA001"],
            "9bdce7229906eecf32a379fa4ba1de8edf407804995110d55fe13b4254bb085a",
            "provider-e73e91a9e9b58a8a",
            "7",
            "3dc209c97385c148696dfa46eb7c3062f4b7431e73e0b3d2dfb3daa3c9cbedf1",
        ],
        "OH020": [
            "Individual Ohio Columbus",
            "Individual Ohio Buckeye",
            "13828ef559a84ae70afc",
            ["29341OH010"],
            "9f22d11cae76cd2d1d8bd784e4e605914bb39e7fef38b8eabb580f16251ad30f",
            "provider-d79b6faeaaa501af",
            "21",
            "b5aa999654a13a06f91f95e148811d72a00af7aee9797667449716ef1d31e8b9",
        ],
        "OH007": [
            "Individual Ohio Cleveland",
            "Individual Ohio with Cleveland Clinic",
            "61fbd65fa0c7640bea04",
            ["45845OH010"],
            "73ffabcc35cb936704c1719e88db19f51d24f6ac7b82e23cf766a74b7b91a033",
            "provider-31b29df323792f56",
            "20",
            "5904b416eb282734804577926bd2d07cfe13cdddd8310088211a13ee77202a88",
        ],
        "MO029": [
            "Individual Missouri",
            "Individual Missouri",
            "51315a520a27878d4e01",
            ["69512MO001"],
            "073fd1bb37796eefdb127ca6c1dc589ab11946514e99e02ee687dfbe5cab11df",
            "provider-5e4850fae1ff70d8",
            "14",
            "5c4948eb5dc0fa3f26b32eb6ef7f0adcafd3383150640e9f70aa98306cea672f",
        ],
        "NC043": [
            "Individual North Carolina",
            "Individual North Carolina",
            "a90579e32aad5f97fd7d",
            ["69803NC001"],
            "e888869f4cf02feb59c198f3a8d882cf54a03700cdfdb8e4eba95d04ed3a1705",
            "provider-d19ce9708af13316",
            "16",
            "916bbc0c13b85817d96aa0629b4e3aec302f0997a4b900cff1452f544939f5de",
        ],
        "AZ018": [
            "Individual Arizona",
            "Individual Arizona",
            "049d7657937232bfbfe7",
            ["13877AZ007"],
            "182cdab87cd85cdb2cb2dabd7589c0c42d7fd669cff506eadcbe5f6c2621cc7f",
            "provider-30179343fa87674f",
            "2",
            "fd4a354bd16a13d374310896bed95cecd33a72c8b5f4d4cbd86ceb5efb6753b3",
        ],
        "NE057": [
            "Individual Nebraska",
            "Individual Nebraska",
            "20caf85be6a2f06b3feb",
            ["57424NE001"],
            "c4907fa72ed78c34cfdf38179e108c81a3225469ed3d95c30a1aa65a317b79d4",
            "provider-9631f8328cf2b582",
            "17",
            "35129a7105132008829fcf30081505ae7bbafd5924a2ae067cbdd05b1841627b",
        ],
        "NE073": [
            "Individual Nebraska Narrow",
            "Individual Nebraska with Bryan Health",
            "b7215c701038c6b703aa",
            ["57424NE001"],
            "84fae28676c22ce6e5856b6dd3e9f7ee7dfd966f1f884557a5ecb61542a31b68",
            "provider-bd04bf09996177cc",
            "18",
            "55c33d680559ad3eddcda4c9f032ddde860c3041aa7f0e1205845d01cd5b4947",
        ],
    }
)
EXCLUDED = {"21525FL0010045"}
AZ_PLAN = "13877AZ0070086"
AZ_NAME = "Buena Salud Bronce Simple Para Diabetes con Dental + Vision para Adultos"


def title_matches(tag, plan, title, names, data):
    """One issuer-confirmed spelling difference for one HIOS ID."""
    if names.get(plan) == title:
        return True
    if tag != "AZ018" or plan != AZ_PLAN or title != AZ_NAME:
        return False
    return (
        names.get(plan) == AZ_NAME.replace("Vision", "Visión")
        and [k for k, v in names.items() if v.replace("Visión", "Vision") == title]
        == [plan]
        and [
            row.get("summary_url")
            for row in data
            if row["plan_id"] == plan and 2027 in row["years"]
        ]
        == ["https://www.hioscar.com/hx/sbc?state=az&year=2027&hios=" + plan + "-01"]
    )


def baseline(state):
    require(
        state in {k[:2] for k in NETWORKS} and state not in IDENTITY, "Unknown state"
    )
    stage = STAGE / state
    original = previous(state) / "providers.parquet"
    with duckdb.connect(
        config={
            "threads": 1,
            "preserve_insertion_order": False,
            "memory_limit": "1750MB",
            "max_temp_directory_size": "0GB",
        }
    ) as d:
        q = d.execute
        existing_practices(d, state, scanner())
        d.read_parquet(original).create_view("prior")
        d.read_parquet(stage / "providers.parquet").create_view("current_providers")
        require(
            not q("""(select * exclude(org) from providers except all from prior)
           union all (from prior except all select * exclude(org) from providers)
           union all (from prior except all from current_providers) limit 1""").fetchone(),
            "Provider id drift",
        )
        require(
            not q(
                """select 1 from providers group by county,provider_id having count(*)!=1 or coalesce(min(org),'')='' limit 1"""
            ).fetchone(),
            "Ambiguous ID",
        )
        with reservation(30_000_000):
            folder = Path(
                tempfile.mkdtemp(
                    prefix="oscar-identity-",
                    dir=data_directory(ROOT / "compact/national-coverage"),
                )
            )
            path = folder / (state + "-baseline.parquet")
            q(
                "copy (from providers order by county,provider_id) to ? (compression zstd)",
                [str(path)],
            )
            print(path, flush=True)
            return path, stage


def route(tag):
    state = tag[:2]
    header, name, _, products, *_ = NETWORKS[tag]
    url = BASE + "20261201-oscar-" + tag[2:] + "-in-network.json"
    with zstd.open(blob(INDEX), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index drift")
    index = json.loads(raw)
    require(
        index["reporting_entity_name"] == "oscar"
        and index["last_updated_on"] == "2026-12-01",
        "Index metadata",
    )
    hold = []
    for product in products:
        links = []
        for row in index["reporting_structure"]:
            if "in_network_files" not in row:
                continue
            for p in row["reporting_plans"]:
                if p["plan_id"] == product:
                    require(
                        p["issuer_name"]
                        == (ISSUER[tag] if tag in ISSUER else ISSUER[state])
                        and p["plan_market_type"] == "individual"
                        and p["plan_id_type"] == "hios",
                        "Mixed issuer",
                    )
                    links.extend(
                        (p["plan_name"], f["location"])
                        for f in row["in_network_files"]
                        if "/negotiated_rates/" in f["location"]
                    )
        require([u for h, u in links if h == header] == [url], "Ambiguous route")
        if name != header and len(links) > 1:
            hold.append(product)
    return url, hold


def review(d, tag, stage, identity, source, hold):
    state = tag[:2]
    _header, name, network, products, sha, filename, _, digest = NETWORKS[tag]
    require(hashfile(RAW / filename) == digest, "Directory drift")
    q = d.execute
    q(
        """create temp table catalog as select distinct plan_id,name,county,network,left(plan_id,10) in (from unnest(?::varchar[])) as held
       from read_parquet(?) where year=2027 and network=? and network_name=? and evidence='network-name match'
       and left(plan_id,10) in (from unnest(?)) and plan_id not in (from unnest(?))""",
        [hold, str(stage / "plans.parquet"), network, name, products, sorted(EXCLUDED)],
    )
    if state != "GA":
        data = json.loads(PLANS.read_bytes())
        names = {k: v for prod in products for k, v in plans(data, prod).items()}
        require(
            all(
                title_matches(tag, k, v, names, data)
                for k, v in q("select distinct plan_id,name from catalog").fetchall()
            ),
            "Name discrepancy",
        )
    for table in ["rates", "providers", "rate_providers"]:
        d.read_parquet(source / (table + ".parquet")).create_view(table)
    d.read_parquet(identity).create_view("identity_map")
    d.read_parquet(REG / "registry.parquet").create_view("registered")
    q(
        """create temp table target as select county,provider_id,role,code,cents[1] cents from read_parquet(?)
              semi join catalog using(county,network) where network=? and scope='single network' and basis='negotiated'
              and sources=[?] and len(cents)=1 and modifier='' and snapshot=date '2026-12-01' and code in (from unnest(?))""",
        [str(stage / "prices.parquet"), network, sha, codes()],
    )
    settings(d)
    q(
        """create temp table sought as select distinct npi from providers p join registered r using(npi)
       join identity_map i on i.org='t'||replace(p.tin,'-','') and i.county=r.county
          and upper(trim(i.city))=upper(trim(r.city))
       semi join target t on t.county=i.county and t.provider_id=i.provider_id
       where tin_type='ein' and r.kind='1' and r.state=?""",
        [state],
    )
    listings(d, RAW / filename, state)
    match(d, state)
    for table in ("supported", "units", "catalog", "listed"):
        q(
            f"create temp view review_{table} as from {table} where left(plan_id,10) in (from unnest({hold!r}::varchar[]))"
        )
        q(
            f"create temp view accepted_{table} as from {table} where left(plan_id,10) not in (from unnest({hold!r}::varchar[]))"
        )
    print(
        tag,
        q("""select held,count(distinct plan_id),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
       count(distinct (plan_id,county,code)) filter(practices>=3),count(distinct (plan_id,county)) filter(code='99213')
       from units join catalog using(plan_id,county,network) group by all""").fetchall(),
        flush=True,
    )


def run(state, identity=None, stage=None):
    if state not in IDENTITY:
        require(identity is None and stage is None, "Use baseline lookup")
        identity, stage = baseline(state)
    identity_hash = hashfile(identity)
    hashes = json.loads(
        (stage / ("snapshot.json" if state in IDENTITY else "data.json")).read_bytes()
    )["sha256"]
    require(
        (state not in IDENTITY or identity_hash == IDENTITY[state])
        and hashfile(PLANS) == PLAN_HASH
        and all(hashfile(stage / name) == sha for name, sha in hashes.items()),
        "Input drift",
    )
    registry = hashfile(REG / "registry.parquet")
    out = None
    for tag, config in NETWORKS.items():
        if not tag.startswith(state):
            continue
        header, _name, network, products, sha, *directory = config
        url, hold = route(tag)
        source = cached_terms("oscartx", header, sha, "Oscar Health", "2026-12-01")
        with duckdb.connect(
            config={
                "threads": 1,
                "preserve_insertion_order": False,
                "memory_limit": "1900MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            review(d, tag, stage, identity, source, hold)
            with reservation(240_000_000):
                if out is None:
                    out = Path(
                        tempfile.mkdtemp(
                            prefix="oscar-" + state.lower() + "-",
                            dir=data_directory(ROOT / "reports/national-discovery"),
                        )
                    )
                    print(out, flush=True)
                for group in ["accepted", "review"]:
                    folder = out if group == "accepted" else out / "hold"
                    folder.mkdir(exist_ok=True)
                    for table in ["catalog", "units", "supported", "listed"]:
                        d.execute(
                            "copy (from "
                            + group
                            + "_"
                            + table
                            + " order by all) to ? (compression zstd)",
                            [str(folder / (tag + "-" + table + ".parquet"))],
                        )
                    (folder / (tag + "-evidence.json")).write_text(
                        json.dumps(
                            {
                                "group": group,
                                "hold": hold,
                                "products": products,
                                "network": network,
                                "sha256": sha,
                                "source": str(source),
                                "url": url,
                                "index": INDEX,
                                "directory": directory,
                                "identity": identity_hash,
                                "identity_path": str(identity),
                                "registry": registry,
                                "stage": str(stage),
                                "candidate": hashes,
                                "plan_file": PLAN_HASH if state != "GA" else None,
                                "link": "product-level research, never direct HIOS plan rates",
                                "files": {
                                    p.name: hashfile(p)
                                    for p in folder.glob(tag + "-*.parquet")
                                },
                            },
                            indent=2,
                        )
                    )


if __name__ == "__main__":
    run(sys.argv[1], *map(Path, sys.argv[2:]))
