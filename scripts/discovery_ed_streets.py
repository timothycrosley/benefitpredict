"""Aggregate street leads only. No inference of ED participation, specialty, billing or prices."""

import csv
import hashlib
import io
import json
import os
import re
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import (
    CMS,
    CONFIG,
    DIRECTORY,
    keys,
    norm,
)
from scripts.discovery_centene_geography import PINS as geo
from scripts.discovery_rates import digest, require
from scripts.discovery_service_competition import PINS, REPORT


def panels(db):
    # Cache one compressed roster in memory while checking the hash and competing sites.
    with os.fdopen(os.memfd_create("directory"), "wb") as buf:
        buf.write((DIRECTORY / "addresses.parquet").read_bytes())
        buf.flush()
        yield from review(db, Path(f"/proc/self/fd/{buf.fileno()}"))


def review(db, roster, *, oh_only=False, subset=None):
    limited = oh_only or bool(subset)
    data = CMS.read_bytes()
    require(
        hashlib.sha256(data).hexdigest() == geo[CMS]
        and digest(DIRECTORY / "evidence.json") == geo[DIRECTORY / "evidence.json"],
        "Directory or CMS changed",
    )
    d = json.loads((DIRECTORY / "evidence.json").read_bytes())
    require(
        (d["tier"], d["year"], d["type"]) == ("PREFERRED", 2027, "INDIVIDUAL")
        and all(
            (
                roster.stat().st_size == 7547403
                if limited and k == "addresses.parquet"
                else digest(roster if k == "addresses.parquet" else DIRECTORY / k) == v
            )
            for k, v in d["files"].items()
        ),
        "Roster changed",
    )
    lookup = defaultdict(set)
    zips = set()
    with io.StringIO(data.decode("utf-8-sig"), newline="") as f:
        for r in csv.DictReader(f):
            for k in keys(r["State"], r["ZIP Code"], r["City/Town"], r["Address"]):
                lookup[k].add(
                    (r["Facility ID"], r["Emergency Services"], r["County/Parish"])
                )
                if r["Emergency Services"] == "Yes":
                    zips.add(
                        (
                            r["State"],
                            r["ZIP Code"],
                            k[2],
                            re.match("[0-9]+", r["Address"].strip()).group(),
                        )
                    )
    db.execute(
        "create table zipkeys(state varchar,postal varchar,place varchar,house varchar)"
    )
    db.executemany("insert into zipkeys values (?,?,?,?)", list(zips))
    if subset:
        require(set(subset) == {"AR", "AL"}, "Unsupported subset")
        db.execute(
            "create temp table addr as from read_parquet(?) where state between 'AL' and 'AR' and state in ('AR','AL')",
            [str(roster)],
        )
    elif oh_only:
        db.execute(
            "create temp table addr as from read_parquet(?) where state='OH'",
            [str(roster)],
        )
    else:
        db.read_parquet(str(roster)).create_view("addr")
    db.read_parquet(str(DIRECTORY / "memberships.parquet")).create_view("members")
    sites = []

    cur = db.execute(
        """select state,postal,city,street,npi,suite,plan_set,as_of,shard,accepting from addr a semi join zipkeys z on a.state=z.state and a.postal=z.postal and regexp_extract(trim(a.street),'^[0-9]+')=z.house"""
    )
    while chunk := cur.fetchmany(2000):
        for row in chunk:
            found = set().union(*(lookup[k] for k in keys(*row[:4])))
            if len(found) == 1 and next(iter(found))[1] == "Yes":
                sites.append((*row, *next(iter(found))[::2]))
    db.execute(
        "create table sites as select state,postal,city,street,npi,suite,plan_set,as_of,shard,accepting, '' ccn,'' hospital_county from addr where false"
    )
    db.executemany("insert into sites values (?,?,?,?,?,?,?,?,?,?,?,?)", sites)
    print(
        db.execute(
            "select state,count(distinct npi),count(distinct ccn), count(distinct npi) filter(where coalesce(trim(suite),'')='' and accepting='accepting') from sites group by all order by 4 desc"
        ).fetchall()
    )
    for panel, (folder, first, second, label) in (subset or PINS).items():
        if oh_only and panel != "OH":
            continue
        path = REPORT / folder
        require(digest(path / "evidence.json") == first, "Panel changed")
        src = Path(json.loads((path / "evidence.json").read_bytes())["source"])
        require(digest(src / "evidence.json") == second, "Typed source changed")
        for name, base in [
            ("rates", src),
            ("rate_providers", src),
            ("evidence", path),
            ("identity_map", path),
        ]:
            meta = json.loads((base / "evidence.json").read_bytes())
            p = base / (name + ".parquet")
            if limited:
                if name == "identity_map":
                    continue
                raw = p.read_bytes()
                require(
                    hashlib.sha256(raw).hexdigest()
                    == meta["files" if base == path else "hashes"][p.name],
                    "Changed input",
                )
                with os.fdopen(os.memfd_create("projected"), "wb") as buf:
                    buf.write(raw)
                    buf.flush()
                    db.execute(
                        f"create or replace temp table {name} as from read_parquet(?)",
                        [f"/proc/self/fd/{buf.fileno()}"],
                    )
                continue
            require(
                digest(p) == meta["files" if base == path else "hashes"][p.name],
                "Input changed",
            )
            db.read_parquet(str(p)).create_view(name, replace=True)
        st = panel[:2]

        db.execute(
            """create or replace temp table m as select distinct evidence.npi,evidence.postal,evidence.city,evidence.plan_id,evidence.county,evidence.shard,evidence.as_of,billing_code,provider_group_id,negotiated_rate from evidence join rate_providers r using(provider_group_id) join rates on rates.rate_group_id=r.rate_group_id where billing_code in ('99282','99283','99284','99285') and rates.modifiers='' and list_contains(string_split(rates.service_codes,','),'23') and rates.billing_class='professional' and rates.setting='outpatient' and rates.negotiated_type='negotiated' and rates.billing_code_type='CPT' and list_contains(evidence.network_labels,?)""",
            [label],
        )
        for j in ["npi", "npi,plan_id", "npi,plan_id,postal,city,as_of,shard"]:
            print(
                panel,
                j,
                db.execute(
                    f"""select count(distinct npi),count(distinct ccn), count(distinct npi) filter(where coalesce(trim(suite),'')='' and accepting='accepting') from m join (from sites join members using(plan_set)) using({j}) where state=?""",
                    [st],
                ).fetchall(),
            )
        db.execute(
            """create or replace temp table hits as select * from m join (from sites join members using(plan_set)) using(npi,plan_id,postal,city,as_of,shard) where state=? and coalesce(trim(suite),'')='' and accepting='accepting'""",
            [st],
        )
        print(
            db.execute(
                "select billing_code,count(distinct npi),count(distinct ccn),count(distinct (plan_id,county)),count(distinct provider_group_id) from hits group by all order by 1"
            ).fetchall()
        )
        print(
            db.execute(
                "select count(distinct (plan_id,county)),count(distinct county),count(distinct provider_group_id) from hits"
            ).fetchall()
        )

        codes = json.loads(Path("site/us/data", st + ".json").read_bytes())
        db.execute(
            "create or replace temp table county_map(county varchar,place varchar)"
        )
        db.executemany(
            "insert into county_map values (?,?)",
            [(k, norm(v[0].removesuffix(" County"))) for k, v in codes.items()],
        )
        db.execute(
            """create or replace temp table clean as
     with other as (
     select npi,plan_id,postal,city,count(distinct (street,suite)) n
     from addr join members using(plan_set) semi join hits using(npi,plan_id,postal,city)
     where state=? group by all)
     select h.* from hits h join county_map using(county) join other using(npi,plan_id,postal,city)
     where n=1 and regexp_replace(upper(hospital_county),'[^A-Z0-9]','','g')=place""",
            [st],
        )
        print(
            panel,
            "unique address + county",
            db.execute(
                "select count(distinct npi),count(distinct ccn),count(distinct county),count(distinct (plan_id,county)),count(distinct provider_group_id) from clean"
            ).fetchall(),
        )
        print(
            db.execute(
                "select billing_code,count(distinct npi),count(distinct ccn),count(distinct (plan_id,county)),count(distinct provider_group_id) from clean group by all order by 1"
            ).fetchall()
        )

        yield st


def main():
    with duckdb.connect(config=CONFIG) as db:
        for _ in panels(db):
            pass


if __name__ == "__main__":
    main()
