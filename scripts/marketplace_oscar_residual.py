"""Remove conflicting professional Oscar rates in an isolated participation copy.

All parent plan, year, date, geography, directory and role restrictions survive.
Different billing IDs are separate organizations for comparison only when the
released display identifies exactly one of them. Never infer ownership.
"""

import json
import shutil
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_oscar_overlap import checked, load, screen
from scripts.marketplace_oscar_tx_expand import NETWORKS
from scripts.marketplace_rate_subset import subtract
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PARENT = ROOT / "staging/national-coverage/participation-dbehz9oj"
PIN = "9ae2a2674008f892ec292057ddaf86153544c4c0f87d40317b37426208b32206"
PINS = {
    "AZ018": [
        "e2b2ac722d2d420dc26aa353b98d60a3500b15758e2b8930f916582505ebd092",
        "16990f8ffe77861afc976bf9838e502fbcf36673dba2c6f64f4a1aa9a8835661",
    ],
    "FL066": [
        "4637fa46a8298e41badb3ee6004b86f33222e08b8739785f6e1eead31df390ea",
        "2f9b3558c1452ef0154d8158801fe0df1be589e6708cb4189ee0b4a172d7b8ac",
    ],
    "FL070": [
        "02012e847463b7cf5462dc1e0e0636693219867d45504bbc4d79de86a86668cb",
        "0c50bde97de156bd6076b77fda1a331acbf4e2a059ae71511f3acbbf80d781e9",
    ],
    "IA041": [
        "cd05cc7dc0acfc493de5e13330fa9e05d3ac3f67c0af6e0f864941cdc8c97c24",
        "8dec6398f1a46ee26d7dc796c5bd8e3f09d01ba86cc7ed3123466fcedeebce95",
    ],
    "IA072": [
        "e9f8e811557b7832e8bda83ddd97b5fee27d4dd8f358e2a19d3dd76b7a53503c",
        "c176d4be10e08145293f257681fffa574e9d8bfd400fb27e59ac3a1ad4fdf53e",
    ],
    "MO029": [
        "02853928cd75180a92398a40048d39ab60079824d5330d34c472cf88a40db47f",
        "5aaee892700a35475a0749cd9422e4b5040a38be14cb864b030b0fa1f8ee96f3",
    ],
    "NC043": [
        "c5816447b9d36e20b7c78a779bd6ee010e60bf9974faca00bfef73b75000442a",
        "8eb390060f395491959a8caf51c1f6f249355e707fe7c80dfa55980a1ae7e7be",
    ],
    "NE057": [
        "825c5878d319bfdf0d63463671aaac6513ad350cb8eec9b2d773f4c8c98b06dd",
        "39e869be87084397b7e0f76560384b7f756586a5b372a8f5c8dddac05fa6e901",
    ],
    "OH007": [
        "eea1bd25b0b404fd372e19d74bcd5e01710071c6e0525f41ebfc355c856f0be3",
        "14d95c5a1038e60fcd6de701b4fe47e9f32a6f92fda9ad9dcbbc62c9229230ba",
    ],
    "OH020": [
        "1502a01a22d6a58bc342641bc0875e18dd3b00515c38157d41a73d962f655643",
        "eb8b60a6d57dd39c212103a6d690b7275645e183ede484ff82e9e8dc41b5c8a3",
    ],
    "TN033": [
        "c2d8517bb6033bf2800c9cfbf87cc7b1cee5b55072560719dc3ae783ac98679a",
        "9fd526072360c31f9f042de48f43230a6c5d7c7d54d4ca74cae4775ba3e3709c",
    ],
}
KEY = "county,plan_id,provider,city,code,role,cents,service_codes,expiration_date,directory_date"


def isolate(d):
    """Reject the whole ambiguous display scope, even if one witness matches."""
    d.execute("""create or replace temp table screened as
      select distinct county,plan_id,provider,b.city,code,role,cents,service_codes,
       expires expiration_date,as_of::date directory_date,ein,
       bool_and(coalesce(agrees and org='t'||ein and cents>0,false)) over w
       and count(distinct ein) over w=1 and count(distinct cents) over w=1 safe
      from reviewed join billing b using(county,provider_id)
      window w as (partition by county,provider,b.city,code,role)""")
    require(
        not d.execute(f"from panel anti join screened using({KEY}) limit 1").fetchall(),
        "Unreproduced original link",
    )
    d.execute(
        f"create or replace temp table retained as from panel semi join (from screened where safe) using({KEY})"
    )
    d.execute(
        f"create or replace temp table rejected as from panel anti join retained using({KEY})"
    )


def choices(d):
    # Custom POS participates in conflict detection but cannot establish
    # a positive office identifier. Count only explicit common places.
    rows = [
        (code, role, pos)
        for code in codes()
        for role, mod, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if not mod
        for pos in places
    ]
    d.execute(
        "create or replace temp table applicable as select unnest(?) code,unnest(?) role,unnest(?) pos",
        list(zip(*rows)),
    )
    return d.execute(f"""with scoped as (
         select plan_id,county,code,role,ein,cents,unnest(string_split(service_codes,',')) pos
         from screened semi join retained using({KEY})
         where safe and regexp_full_match(ein,'[0-9]{{9}}') and ein<>'000000000'),
        identified as (select plan_id,county,code,role,pos,ein from scoped semi join applicable using(code,role,pos)
         group by all having count(distinct cents)=1)
        select distinct plan_id,county,code from (select plan_id,county,code,role,pos from identified group by all having count(*)>=3)
        order by all""").fetchall()


def replay(d, tag, folder):
    parent, normalized = PINS[tag]
    meta = json.loads(checked(folder / (tag + "-evidence.json"), parent))
    src = Path(meta["source"])
    inputs = json.loads(checked(src / "evidence.json", normalized))
    _, _, net, products, sha, *_ = NETWORKS[tag]
    allowed = set(products) - set(meta["hold"])
    require(
        meta["group"] == "accepted"
        and meta["products"] == list(products)
        and len(allowed) == 1
        and meta["network"] == net
        and sha == src.name == meta["sha256"] == inputs["inputs"]["digest"],
        "Panel scope",
    )
    for name in ("providers", "rates", "rate_providers"):
        file = name + ".parquet"
        load(d, name, src / file, inputs["hashes"][file])
    file = tag + "-supported.parquet"
    load(d, "evidence", folder / file, meta["files"][file])
    identity = Path(
        meta.get(
            "identity_path",
            ROOT / "compact/national-coverage/identity-32k4lt4n/FL-base.parquet",
        )
    )
    load(d, "billing", identity, meta["identity"])
    original, disputed = screen(d)
    q = d.execute
    q("create or replace temp table panel as from previous where network=?", [net])
    require(
        not q(
            """from panel where not coalesce(state=? and source_sha=? and year=2027 and starts_with(plan_id,?)
      and basis='negotiated' and billing_class='professional' and disclosure_level='product'
      and setting='both' and modifier='' and snapshot=date '2026-12-01' and cents>0
      and directory_date between date '2025-12-25' and date '2026-12-25'
      and expiration_date>=date '2027-01-01',false) limit 1""",
            [tag[:2], sha, next(iter(allowed))],
        ).fetchall(),
        "Wrong original scope",
    )
    isolate(d)
    counts = {}
    for name in ("panel", "rejected", "retained"):
        counts[name] = q(
            f"select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from {name}"
        ).fetchone()
    require(
        counts["panel"][0] == counts["retained"][0] + counts["rejected"][0]
        and 0 < counts["retained"][0] <= original,
        "Partition changed",
    )
    return {
        "network": net,
        "digest": sha,
        "witnesses": original,
        "disputed": disputed,
        **counts,
    }


def build():
    m = json.loads(checked(PARENT / "manifest.json", PIN))
    paths = {
        p.name[6:8].upper(): p
        for p in map(Path, [m["oscar_florida"], *m["oscar_states"]])
    }
    require(set(paths) == {k[:2] for k in PINS}, "Market scope")
    report = {
        "parent": PIN,
        "scope": "Historical product subset only. Three-ID summaries require the same negotiated role and explicit POS, independent ownership unknown.",
        "columns": ["links", "services", "listings"],
        "panels": {},
    }
    with reservation(100_000_000) as root:
        audit = Path(
            tempfile.mkdtemp(
                prefix="oscar-residual-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        out = Path(
            tempfile.mkdtemp(
                prefix="participation-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for state, info in m["states"].items():
            original = PARENT / state / "participation.parquet"
            dest = data_directory(out / state) / original.name
            require(hashfile(original) == info["sha256"], "Parent drift")
            blocks = []
            for tag in sorted(k for k in PINS if k[:2] == state):
                with duckdb.connect(
                    config={
                        "threads": 1,
                        "temp_directory": "",
                        "memory_limit": "1100MB",
                        "preserve_insertion_order": False,
                    }
                ) as d:
                    d.read_parquet(original).create_view("previous")
                    stats = replay(d, tag, paths[state])
                    print(tag, stats, flush=True)
                    report["panels"][tag] = stats
                    if stats["rejected"][0]:
                        stats["three"] = choices(d)
                        block = audit / (tag + "-rejected.parquet")
                        d.execute(
                            "copy (from rejected order by all) to ? (format parquet,compression zstd)",
                            [str(block)],
                        )
                        stats["blocked_sha256"] = hashfile(block)
                        blocks.append(block)
                        key = state + "-" + stats["network"]
                        require(key not in m["overlap_review"], "Repeated network")
                        m["overlap_review"][key] = {
                            "network": stats["network"],
                            "withheld_links": stats["rejected"][0],
                        }
            if blocks:
                with duckdb.connect(
                    config={
                        "threads": 1,
                        "temp_directory": "",
                        "memory_limit": "1100MB",
                        "preserve_insertion_order": False,
                    }
                ) as d:
                    results = subtract(d, original, blocks, dest)
                    info.update(sha256=hashfile(dest), stats=results)
                    m["rejections"].setdefault(state, []).extend(
                        [
                            [
                                str(p.relative_to(root / "reports/national-discovery")),
                                hashfile(p),
                            ]
                            for p in blocks
                        ]
                    )
            else:
                shutil.copyfile(original, dest)
                require(hashfile(dest) == info["sha256"], "Copy drift")
        require(set(report["panels"]) == set(PINS), "Partial replay")
        proof = audit / "summary.json"
        proof.write_text(json.dumps(report, separators=(",", ":")))
        m["oscar_residual"] = {
            "parent": PIN,
            "summary": str(proof),
            "sha256": hashfile(proof),
        }
        path = out / "manifest.json"
        path.write_text(json.dumps(m, indent=2) + "\n")
        print(proof, hashfile(proof), path, hashfile(path))


if __name__ == "__main__":
    build()
