"""Measure registry support without assuming that a group member delivered a service."""

import json
import tempfile
from pathlib import Path

from scripts.broad_roster import ROLES
from scripts.national_registry import REG
from tests.benchmark_marketplace_bft_parity import REGISTRY
from tests.benchmark_marketplace_bridge_roster import PIN, B, h

R = h.OUT / "bridge-roster-gw8z9pa7"
DIGEST = "4e04d208f4ea65b29ae6ef6871f51da8d6a07bb870579c35a719f2801e1fe648"


def audit(d):
    b = h.checked(B / "review.json", PIN)
    r = h.checked(R / "review.json", DIGEST)
    h.require(
        r["parent"] == PIN and h.hashfile(REG / "registry.parquet") == REGISTRY,
        "Parent drift",
    )
    for name, folder in [("bridge", B), ("sites", R)]:
        paths = []
        for k in r["panels"]:
            p = folder / (k + ".parquet")
            h.require(
                h.hashfile(p)
                == (r["panels"][k] if name == "sites" else b["panels"][k]["sha"]),
                "Panel drift",
            )
            paths.append(str(p))
        d.read_parquet(paths, filename=True).create_view("raw_" + name)
        d.execute(
            "create view "
            + name
            + " as select * exclude(filename),split_part(split_part(filename,'/',-1),'.',1) panel from raw_"
            + name
        )
    q = d.execute
    q("create table roles(role varchar,prefix varchar)")
    d.executemany(
        "insert into roles values(?,?)", [(r, p) for r, v in ROLES.items() for p in v]
    )
    q(
        """create table registry as select npi,state,county,upper(trim(city)) city,postal,kind,tax from read_parquet(?)
 semi join sites using(npi)""",
        [str(REG / "registry.parquet")],
    )

    q("""create table matches as
 with x as (select distinct s.*,b.role,b.code,b.cents,b.members from sites s join bridge b
 using(panel,plan_id,county,provider_id,org,provider_group_id) where not in_alt),
 y as (select *,left(panel,2) state from x),
 specialty as (select distinct npi,role from (select npi,unnest(string_split(tax,' ')) token from registry where kind='1') r join roles on starts_with(token,prefix))
 select y.*,r.kind,r.county registry_county,r.city registry_city,r.postal registry_zip,r.tax,
 coalesce(r.state=y.state and r.county=y.county and r.city=y.city and r.postal=y.postal,false) aligned,
 sp.role is not null compatible
 from y left join registry r using(npi) left join specialty sp on y.npi=sp.npi and y.role=sp.role""")
    return {
        label: q(
            """select count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),count(distinct npi),count(distinct org) from matches where """
            + where
        ).fetchone()
        for label, where in [
            ("all", "true"),
            ("individual", "kind='1'"),
            ("role", "compatible"),
            ("same_county", "compatible and county=registry_county"),
            ("same_city_zip", "compatible and aligned"),
            ("accepting", "compatible and aligned and accepting='accepting'"),
            (
                "single_member",
                "compatible and aligned and accepting='accepting' and members=1",
            ),
        ]
    }


def main():
    with (
        h.reservation(70_000_000),
        h.duckdb.connect(config={**h.CONFIG, "memory_limit": "380MB"}) as d,
    ):
        counts = audit(d)
        out = Path(
            tempfile.mkdtemp(prefix="bridge-registry-", dir=h.data_directory(h.OUT))
        )
        p = out / "matches.parquet"
        d.execute("copy matches to ? (format parquet,compression zstd)", [str(p)])
        report = {"parent": DIGEST, "sha": h.hashfile(p), "counts": counts, "credit": 0}
        (out / "review.json").write_text(json.dumps(report, indent=2))
        print(out, report)


if __name__ == "__main__":
    main()
