"""Append reviewed regional product links to a new private participation package."""

import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_oscar_tx_illinois as il_oscar
from scripts import marketplace_oscar_tx_virginia as virginia
from scripts.broad_release import scanner
from scripts.marketplace_ambetter_ky_expand import (
    DUAL,
    EXTRA,
    SHARED,
    panel_label,
)
from scripts.marketplace_ambetter_ky_expand import PRELIMINARY as CENTENE_PRELIMINARY
from scripts.marketplace_ambetter_ky_rates import SOURCES
from scripts.marketplace_extensions import validate_files
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

INITIAL = "6bea78fe067ec061fabd22fb4f23636d7febb20013a8982e00f61357dc9bc069"
SPECS = {
    "PA": (
        "15983",
        "5cc65e100a13917a603aa58ba9ac398e9c877c6f7a607183c389ca7fd4e868a2",
        22720,
        982,
        8,
        288,
        3240,
    ),
    "NJ": (
        "17970",
        "6b3ae1017705d00b58b38d1a11ca6e67a5b599137b23ec145c3fcd80c9f0a18d",
        21248,
        1718,
        4,
        72,
        952,
    ),
    "NV": (
        "45142",
        "d176d964cdcda71c509aecdd65a2bbff9f90d6c87f5c1c21f3fef9f89e84af65",
        75,
        2,
        15,
        15,
        75,
    ),
    "MI": (
        "58594",
        "69e23eda4f7208b7955e693f0cbc55c51f1be5dc7aebfb0874a4f35cd2d25fad",
        122085,
        2610,
        15,
        435,
        7440,
    ),
    "AR": (
        "70525",
        "b0c56da7cf40ebc0b7397b8c09d80623c20fd3f6f8de6d04b2752d012a4b2a24",
        74295,
        1008,
        15,
        585,
        7080,
    ),
    "LA": (
        "90787",
        "ab4c36ed49ff2b45cf979b45f5e358a4c0849326c11fb1bcaf885a570abb034d",
        19893,
        406,
        19,
        304,
        3458,
    ),
}


SPECS.update(
    {
        "OH": [
            "41047",
            "ea84e859b05a95bfe43d14316a1d04ec5ee81a5824c2cfaf8b2f21eacf6684a0",
            105070,
            1627,
            19,
            969,
            13889,
        ],
        "IN": [
            "35065",
            "273d519c81b4c3aeadafa41fd0df03662d4d44a10217abcac5b052602ebb2dd6",
            88434,
            1652,
            18,
            990,
            14202,
        ],
        "TN": [
            "70111",
            "3fac2c5b438ca07a1578d4534fe816de8b40b8d2dc22a4e39c25449f411b7005",
            69388,
            1058,
            19,
            988,
            10982,
        ],
        "MO": [
            "99723",
            "c6202b6f575f16e9266a92cb44f79afc60383f2b28aba33325600da0546a1c0b",
            55964,
            1044,
            17,
            1020,
            10421,
        ],
        "MS": [
            "90714",
            "5c879de21c2643510ec6c06020234456b05aea124ffbdb15ff8c38a9f3649c24",
            51395,
            749,
            19,
            741,
            8702,
        ],
        "SC": [
            "79222",
            "309af0a444d022f6b4d0b724042bdddd33109b9c4634f6bba48dff622496c1d1",
            57766,
            885,
            34,
            595,
            8874,
        ],
        "AL": [
            "53932",
            "d8e474ea3a58e0e028059744359f4217dddc0719442e2fc033859e89c1efe776",
            45638,
            766,
            19,
            589,
            6232,
        ],
        "NC": [
            "77264",
            "02afa0f6b9b7bd757832d8ad3496a76cf298ed537b02b6a6ec7a1f8a23a76bd0",
            67930,
            1138,
            34,
            860,
            11685,
        ],
        "NE": [
            "13484",
            "448bae23ed91554cacfe8be482e44015385995212f6c9fa136fbca3e6b9885e5",
            43231,
            739,
            17,
            697,
            5304,
        ],
        "AZ": [
            "91450",
            "9bd1df11b2c1fe9e2866a367d990137ccd1db12f33cdf01e782ffabd9b997c1e",
            43290,
            1021,
            15,
            135,
            2625,
        ],
        "OK": [
            "62505",
            "da971db8f7cd12b1f549dc6ccb2a0dfb116601a27b31ae67857e9eb2bf58d4e2",
            57897,
            786,
            21,
            630,
            7623,
        ],
        "FL": [
            "49004",
            "7e222c28243c2b5a0c398c2c0d0366834a910849c27f7a9d8aee8969d81e5993",
            174268,
            2880,
            56,
            1004,
            16753,
        ],
        "TX": [
            "29418",
            "d9175296761c24b6dffd4eb215407b0344832ddb7af4cfd8174131b64c60628c",
            298860,
            4733,
            17,
            1428,
            19601,
        ],
    }
)


SPECS.update(
    {
        "GA-plus": [
            "70893",
            "c05d91a2bee6fee850951e96edac0077c0bd86169999121d60aa05a94802f3a6",
            4260,
            311,
            3,
            18,
            396,
        ],
        "GA-wellstar": [
            "70893",
            "1f56c0fd9c06b0f1f75d1fc5739027418346c6c4338afa602d51c5c0cf4fc69a",
            1617,
            142,
            3,
            15,
            207,
        ],
        "GA-candler": [
            "70893",
            "8fa4ea182435870eabdf8beeb91a5fef36e667f875e8d742c11fc050dcdba03b",
            1182,
            137,
            3,
            3,
            81,
        ],
        "GA-premier": [
            "70893",
            "922c5de31df3006b1472ae5b487cb8f44d1c22d086c6423bbff3abf92b5fa2ac",
            249028,
            2267,
            26,
            1820,
            26182,
        ],
        "TX-value": [
            "87226",
            "295014d8091c67989a9ed66d0110fa6d6e02826cbd70e4ae0badb563708f7504",
            36659,
            1390,
            21,
            70,
            1897,
        ],
    }
)


SPECS.update(
    {
        "IA": [
            "48286",
            "37a018e12b668a2b0a86cebffb045a3cd140cfea8da69faff9c3e1ddc86f88fd",
            31263,
            628,
            17,
            799,
            6613,
        ],
        "KS": [
            "34368",
            "503cadf777a7bee0c8c789d2431ffc19da403423df56a2045a9e4a73fc3dc744",
            45067,
            804,
            17,
            799,
            7599,
        ],
    }
)


PRELIMINARY = CENTENE_PRELIMINARY | {"VA", "IL"}
SPECS["VA"] = (
    "25922",
    "baf95c39ec2b8358374bc9a2d8a8f9d8bf37ff1cee564bda9ee5b8f7c31fbefe",
    3835,
    100,
    13,
    182,
    1729,
)


SPECS.update(
    {
        "AR-sites": [
            "70525",
            "0440c307543263439629916e5ef6e1c1fbd3b09ec1cce81935e836a1215409d1",
            74400,
            1010,
            15,
            600,
            7185,
        ],
        "LA-sites": [
            "90787",
            "abaa2747bce1dc3c533a1b7f5464bccbcb8c7cebf9a30f05f108a3c5cc5781b6",
            19931,
            407,
            19,
            323,
            3496,
        ],
        "MO-sites": [
            "99723",
            "9ad5fa66bf8b96346b164e9df085326bb11ae28651a0f55c54ae6d29d6b58e6c",
            56015,
            1045,
            17,
            1037,
            10472,
        ],
        "TX-sites": [
            "29418",
            "d371979797d4ff31b571d7dde5d4a76a2a0e2ce1ea71221eb794e2376b376c82",
            298945,
            4733,
            17,
            1445,
            19686,
        ],
    }
)


SPECS.update(
    {
        "IL": (
            "27833",
            "a2227d05e6654d4ae5e47120b7eb17200fe4ee8d113e30fc375946385c304d12",
            30215,
            966,
            25,
            350,
            3089,
        ),
        "IL-choice": (
            "11574",
            "e98e67763c2f620dd975bd721f548d445237e81898427f3f2abe965c6cf7f1ba",
            2422,
            130,
            7,
            42,
            581,
        ),
        "IL-select": (
            "11574",
            "035e6b6f4839e3c3a44877c489604db862a8ea855d922025840f23aeae1333dc",
            920,
            40,
            8,
            8,
            152,
        ),
    }
)


SPECS.update(
    {
        "AR-dac": [
            "70525",
            "972571a18ad350cdad89790873c743dc842259696b5bfca467733ec63d2978d1",
            74445,
            1010,
            15,
            615,
            7230,
        ],
        "AL-dac": [
            "53932",
            "d9cdf9c3f6188f55ba29b39fc94554350b98cbe48c964f0dd9d0904551ff4a1d",
            45695,
            767,
            19,
            608,
            6289,
        ],
        "TN-dac": [
            "70111",
            "fa3bfe3afac2cdc81f897c044f92d9e701515ae1f33e7f108d7425135b28151e",
            69464,
            1059,
            19,
            1007,
            11058,
        ],
        "OK-dac": [
            "62505",
            "719c267121c3f09c82f55d84ab36a1a63336fa08b9b6135a13d100562d64b729",
            57918,
            787,
            21,
            651,
            7644,
        ],
        "KS-dac": [
            "34368",
            "df093ee4dbfef15b5cd857ef4790130fa9d14594edc02771ff60eacfda4ac08f",
            45135,
            805,
            17,
            816,
            7667,
        ],
        "IL-dac": [
            "27833",
            "081b2226aa3bebcf43146fc5551e260a47a5ef1c4fec346273f95d2448a309b5",
            30254,
            967,
            25,
            363,
            3128,
        ],
    }
)


def inspect(d, db, folder):
    proof = folder / "evidence.json"
    info = json.loads(proof.read_bytes())
    state = info["state"]
    panel = info.get("panel", state)
    require(panel[:2] == state, "Panel state mismatch")
    issuer, digest, raw, npis, *totals = SPECS[panel]
    require(hashfile(proof) == digest, "Unexpected regional evidence")
    if panel in il_oscar.PANELS:
        product, local, _, _, _, sha, _ = il_oscar.PANELS[panel]
        require(
            info["directory_hash"] == il_oscar.DIRECTORIES
            and info["report"] == il_oscar.PIN
            and info["grid"] == il_oscar.OSCAR
            and info["sha256"] == sha
            and info["network"] == local,
            "Oscar Illinois source drift",
        )
    elif state == "VA":
        require(
            info["report"] == virginia.REPORT
            and info["directory_hash"] == virginia.DIR_SHA
            and info["sha256"] == virginia.DIGEST,
            "Oscar source drift",
        )
    else:
        require(
            info["directory_hash"] == SHARED and info["sha256"] == SOURCES[state][2],
            "Centene source drift",
        )
    validate_files(folder, info["files"])
    q = d.execute
    for name in ("catalog", "evidence", "identity_map", "units"):
        d.read_parquet(folder / (name + ".parquet")).create_view(name, replace=True)
    inventory = {
        (p, c): (n, b)
        for p, c, n, b in db.execute(
            "select plan,county,network,basis from offering where state=? and issuer=?",
            (state, issuer),
        )
    }
    network = info["network"]
    if panel in EXTRA:
        require(
            network == EXTRA[panel][2] and info["label"] == panel_label(panel),
            "Invalid panel scope",
        )
        require(
            not q(
                "select 1 from catalog where plan_id='70893GA0030076' limit 1"
            ).fetchone(),
            "Conflicting title",
        )
        allowed = {
            (
                network,
                "inferred product match"
                if panel == "GA-premier"
                else "network-name match",
            )
        }
    elif state in PRELIMINARY:
        require(
            network == (local if panel in il_oscar.PANELS else state + "N001"),
            "Unexpected historical network",
        )
        network = issuer + ":" + network + ":2027"
        allowed = {(None, None), (network, "inferred product match")}
    else:
        allowed = {(network, "network-name match")}
    keys = set(q("select distinct plan_id,county from catalog").fetchall())
    require(
        keys and all(inventory.get(k) in allowed for k in keys), "Inventory mismatch"
    )
    require(
        q("select count(*),count(distinct npi) from evidence").fetchone()
        == (raw, npis),
        "Unexpected clinician scope",
    )
    if state == "IL" and issuer == "27833":
        require(
            not q(
                "select 1 from evidence where network_labels is distinct from ['Exchange IL'] limit 1"
            ).fetchone(),
            "Mixed Illinois networks",
        )
    if state in DUAL:
        require(
            not q(
                "select 1 from evidence where network_labels is distinct from ? limit 1",
                [DUAL[state]],
            ).fetchone(),
            "Partial network group",
        )
        require(
            not q(
                """select 1 from evidence group by plan_id,county,provider_id,role,code,service_codes having count(distinct cents)>1 limit 1"""
            ).fetchone(),
            "Ambiguous terms",
        )
    if state == "NV":
        require(
            not q(
                """select 1 from evidence where network_labels!=['Exchange NV'] or left(plan_id,10) not in ('45142NV001','45142NV003') limit 1"""
            ).fetchall(),
            "BBSP conflict",
        )
    if panel in il_oscar.PANELS:
        virginia.read_oscar(
            d, state, network, local, sha, list(il_oscar.DIRECTORIES), product
        )
    elif state == "VA":
        virginia.read_matched(d, network)
    else:
        q(
            """create or replace temp table matched as select distinct ? as state,2027 as "year",e.county,e.plan_id,? as network,
             e.code,i.provider,i.city,e.negotiated_type as basis,e.role,e.modifiers as modifier,e.cents,e.snapshot,e.as_of as directory_date,
             e.source_sha,e.billing_class,e.setting,'product' as disclosure_level,e.expires as expiration_date,e.service_codes
             from evidence e join identity_map i using(county,provider_id) semi join basket using(code)
             where e.network=? and e.snapshot=? and e.as_of=date '2026-12-11' and e.expires=date '9999-12-31'
               and e.source_sha=? and e.billing_class='professional' and e.setting='outpatient' and e.negotiation_arrangement='ffs'
               and e.negotiated_type='negotiated' and e.modifiers='' and e.cents>0 and e.service_codes!=''
               and list_contains(e.network_labels,?)""",
            [
                state,
                network,
                info["network"],
                SOURCES[state][1],
                info["sha256"],
                panel_label(panel.removesuffix("-sites").removesuffix("-dac")),
            ],
        )
    require(
        set(q("select distinct plan_id,county from matched").fetchall()) <= keys,
        "Outside inventory",
    )
    require(
        not q("""(select distinct plan_id,county,code from matched except select plan_id,county,code from units)
      union all (select distinct plan_id,county,code from units except select plan_id,county,code from matched) limit 1""").fetchone(),
        "Unit mismatch",
    )
    scan = scanner()
    for row in q("select distinct provider,city,role from matched").fetchall():
        for field in row:
            scan.string(field)
    cur = q("""select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,
        count(distinct (plan_id,county)) offerings,count(distinct (plan_id,county,code)) services from matched group by all""")
    stats = [
        dict(zip([c[0] for c in cur.description], r, strict=True))
        for r in cur.fetchall()
    ]
    require(
        len(stats) == 1
        and [stats[0][k] for k in ("plans", "offerings", "services")] == totals,
        "Count drift",
    )
    print(state, stats, flush=True)
    return state, network, stats


def build(base, inventory, *folders):
    require(hashfile(base / "manifest.json") == INITIAL, "Wrong base")
    meta = json.loads((base / "manifest.json").read_bytes())
    require(meta["private"] and folders, "Expected private package and regional inputs")
    with (
        sqlite3.connect(inventory.resolve().as_uri() + "?mode=ro", uri=True) as db,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1500MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        db.execute("pragma query_only=on")
        db.execute("pragma temp_store=memory")
        d.read_parquet(Path(meta["inputs"][0]) / "basket.parquet").create_view("basket")
        results = {}
        for folder in folders:
            state, network, stats = inspect(d, db, folder)
            require(
                state not in results and state not in meta["states"], "State collision"
            )
            results[state] = stats
            meta.setdefault("regional_reviews", {})[state] = {
                "folder": str(folder),
                "network": network,
                "sha256": SPECS[state][1],
            }
            d.execute("create temp table " + state + "_links as from matched")
        with reservation(500_000_000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="participation-",
                    dir=data_directory(root / "staging/national-coverage"),
                )
            )
            for state, detail in meta["states"].items():
                dest = data_directory(out / state) / "participation.parquet"
                shutil.copyfile(base / state / dest.name, dest)
                require(hashfile(dest) == detail["sha256"], "Base state drift")
            for state, stats in sorted(results.items()):
                dest = data_directory(out / state) / "participation.parquet"
                d.execute(
                    "copy (from "
                    + state
                    + "_links order by code,network,county,plan_id,provider,city,role,cents) to ? (compression zstd)",
                    [str(dest)],
                )
                meta["states"][state] = {"stats": stats, "sha256": hashfile(dest)}
            (out / "manifest.json").write_text(json.dumps(meta, indent=2))
            print(out, hashfile(out / "manifest.json"), flush=True)
            return out


def site_delta(d, network):
    q = d.execute
    q("create temp table reviewed as from prior where network=?", [network])
    require(
        not q("(from reviewed except all from matched) limit 1").fetchone(),
        "Previous site missing",
    )
    require(
        not q(
            "select plan_id from matched anti join reviewed using(plan_id) limit 1"
        ).fetchone(),
        "New plan outside reviewed scope",
    )
    q(
        "create temp table additional as from matched anti join prior using(plan_id,county)"
    )
    require(
        q(
            "select (select count(*) from additional)+(select count(*) from reviewed)=(select count(*) from matched)"
        ).fetchone()[0],
        "Overlapping sites",
    )
    require(
        not q("""from additional anti join (select distinct code,plan_id,county from evidence semi join checked_sites
       using(npi,postal,city,county,plan_id,shard,as_of)) using(code,plan_id,county) limit 1""").fetchone(),
        "Unwitnessed site",
    )
    links, offerings, services = q(
        "select count(*),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from additional"
    ).fetchone()
    require(links > 0, "Missing additional site")
    return [
        {"plans": 0, "offerings": offerings, "services": services, "price_links": links}
    ]


def append(base, inventory, *folders):
    require(
        hashfile(base / "manifest.json")
        in {
            "92b112f58075c913a4bce4a6953ee3d2863924f45ff451bab7f154492a514ac7",
            "38fb3898123ef517e616cf641e8a167244f50cc712dacd2498612653ac238db6",
            "c4b43249371f275a73f2b85c6fd7a651444d95f5d7cb87abc98a635eee576346",
            "d3cf8f37da1ae20b9958006a65e20f5bfb33705a947678c48a179080c2196fb3",
            "cbcfb3637a877500fa20b547233d8bc2964e9e5af8893a8713d38797fe4a2156",
            "2546bf3e9d5c61ed03be3b0d06103ff17d9a5f9f50ebfccf99fe57fbf7c159c9",
            "d335e0a34d4f697ba30aa39c34779d9ea630b11eda75ed0040893427100895c4",
        },
        "Base drift",
    )
    meta = json.loads((base / "manifest.json").read_bytes())
    require(meta["private"] and folders, "Missing regional inputs")
    with reservation(500_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="participation-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for state, details in meta["states"].items():
            dst = data_directory(out / state) / "participation.parquet"
            shutil.copyfile(base / state / dst.name, dst)
            require(hashfile(dst) == details["sha256"], "Original package drift")
    with sqlite3.connect(inventory.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("pragma query_only=on")
        db.execute("pragma temp_store=memory")
        for folder in folders:
            with duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "1650MB",
                    "max_temp_directory_size": "0GB",
                }
            ) as d:
                q = d.execute
                d.read_parquet(Path(meta["inputs"][0]) / "basket.parquet").create_view(
                    "basket"
                )
                state, network, added = inspect(d, db, folder)
                panel = json.loads((folder / "evidence.json").read_bytes()).get(
                    "panel", state
                )
                require(
                    panel not in meta["regional_reviews"]
                    and state not in CENTENE_PRELIMINARY
                    and state != "KY",
                    "Panel collision",
                )
                old = meta["states"].get(state)
                if old:
                    d.read_parquet(out / state / "participation.parquet").create_view(
                        "prior"
                    )
                    if panel in (state + "-sites", state + "-dac"):
                        detail = json.loads((folder / "evidence.json").read_bytes())
                        prior_key = detail.get("prior_panel", state)
                        require(
                            prior_key in (state, state + "-sites"),
                            "Unexpected prior key",
                        )
                        original = meta["regional_reviews"].pop(prior_key)
                        require(
                            original["network"] == network
                            and original["sha256"]
                            == json.loads((folder / "evidence.json").read_bytes())[
                                "primary_sha"
                            ],
                            "Secondary scope drift",
                        )
                        d.read_parquet(folder / "secondary.parquet").create_view(
                            "checked_sites"
                        )
                        added = site_delta(d, network)
                    else:
                        require(
                            not q(
                                "select 1 from prior where network=? or plan_id in (select plan_id from matched) limit 1",
                                [network],
                            ).fetchall(),
                            "Overlapping panel",
                        )
                else:
                    q("create temp view prior as from matched limit 0")
                delta = (
                    "additional"
                    if panel in (state + "-sites", state + "-dac")
                    else "matched"
                )
                q(
                    f"create temp view merged as (from prior) union all (from {delta} order by code,network,county,plan_id,provider,city,role,cents)"
                )
                cur = q("""select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,
                     count(distinct (plan_id,county)) offerings,count(distinct (plan_id,county,code)) services
                     from merged group by all order by 1,2,3""")
                stats = [
                    dict(zip([c[0] for c in cur.description], r, strict=True))
                    for r in cur.fetchall()
                ]
                for k in ["plans", "offerings", "services", "price_links"]:
                    require(
                        sum(r[k] for r in stats)
                        == sum(r[k] for r in (old["stats"] if old else []) + added),
                        "Combined scope drift",
                    )
                with reservation(120_000_000):
                    dest = data_directory(out / state) / "participation.parquet"
                    tmp = dest.with_suffix(".partial")
                    q(
                        "copy (from merged) to ? (format parquet, compression zstd)",
                        [str(tmp)],
                    )
                    tmp.replace(dest)
                    require(
                        q(
                            "select count(*) from read_parquet(?)", [str(dest)]
                        ).fetchone()
                        == (sum(r["price_links"] for r in stats),),
                        "Incomplete output",
                    )
                    meta["states"][state] = {"stats": stats, "sha256": hashfile(dest)}
                    meta["regional_reviews"][panel] = {
                        "folder": str(folder),
                        "network": network,
                        "sha256": SPECS[panel][1],
                    }
    with reservation(2_000_000):
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
    print(out, hashfile(out / "manifest.json"), flush=True)
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--append":
        append(*map(Path, sys.argv[2:]))
    else:
        build(*map(Path, sys.argv[1:]))
