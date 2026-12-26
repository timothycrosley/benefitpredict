"""Prepare Excellus private prices using unambiguous organization-only local rosters."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_release import load_units, scanner, screen
from scripts.marketplace_combine import remap, state_bundle
from scripts.marketplace_pnds import SHA
from scripts.marketplace_product import EVIDENCE, SCOPE
from scripts.national_prices import calculate
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def verified_labels(db):
    # Keep the complete reference set for the denominator. Every local member
    # must be an organization with the same name, city and directory evidence.
    db.execute("""create temp table eligible as
        select digest,county,org,min(city) city,min(organization) organization
        from members left join corroborated using(npi,postal,county)
        group by digest,county,org
        having count(distinct city)=1 and count(distinct organization)=1
        and count(organization)=count(*) and bool_and(kind='2') and count(hit)=count(*)""")
    db.execute("""create temp table qualified_labels as
        select r.* replace(e.organization as practice) from raw r
        join eligible e using(digest,county,org,city)
        where r.practice='No business name found' and regexp_full_match(org,'t[0-9]{9}')""")
    db.execute("drop table raw")
    db.execute("alter table qualified_labels rename to raw")


def common_units(db, norm, cache, digests):
    folder = data_directory(cache / "common")
    files = []
    for digest in digests:
        path = folder / (digest + ".parquet")
        if not path.exists():
            part = path.with_suffix(".part")
            calculate(db, "NY", norm / digest, part, False)
            part.rename(path)
        files.append(str(path))
    db.execute(
        """create temp table anchors as
         select *,(-dense_rank() over(order by digest,county,org))::int id
         from (select * exclude(filename),left(parse_filename(filename),64) digest
               from read_parquet(?,filename=true))""",
        [files],
    )


def include_common(db):
    db.execute(
        """insert into raw select distinct id,county,org,practice,city,size,digest from anchors"""
    )
    verified_labels(db)


def supplement(db, root, cache, details, dest):
    q = db.execute
    norm = root / "normalized/national-coverage/excellus" / details["normalized"]
    directory = root / "normalized/national-coverage/pnds" / SHA / "Ancillary.parquet"
    require(
        hashfile(directory)
        == json.loads(directory.with_suffix(".json").read_bytes())["sha256"],
        "Directory drift",
    )
    q(
        """create temp table corroborated as select distinct npi,postal,county,1 hit
        from read_parquet(?) where pnds='0038' and indicator='1'""",
        [str(directory)],
    )
    q(
        """create temp table members as select distinct split_part(a.filename,'/',-2) digest,
        't'||regexp_replace(tin,'[^0-9]','','g') org,npi,county,postal,city,kind,organization
        from read_parquet(?,filename=true) a join read_parquet(?) b using(npi)
        where state='NY' and county is not null""",
        [str(norm / "*/providers.parquet"), str(REG / "registry.parquet")],
    )
    q(
        "create temp table files(network varchar,digest varchar,snapshot date,scope varchar)"
    )
    q(
        "create temp table plans(county varchar, plan_id varchar,network varchar,evidence varchar)"
    )
    dates = {
        v["digest"]: v["updated"]
        for v in details["sources"].values()
        if v["exchange_group_ids"]
    }
    for route in details["routes"]:
        key = hashlib.sha256(
            ("NY/2027/NYN005/" + ",".join(route["files"])).encode()
        ).hexdigest()[:20]
        db.executemany(
            "insert into files values (?,?,?,?)",
            [(key, d, dates[d], SCOPE) for d in route["files"]],
        )
        db.executemany(
            "insert into plans values (?,?,?,?)",
            [
                (county, pid, key, EVIDENCE)
                for county, ids in route["counties"].items()
                for pid in ids
            ],
        )
    require(
        not q(
            "select county,plan_id from plans group by all having count(*)>1 limit 1"
        ).fetchone(),
        "Duplicate plan route",
    )
    q(
        "create temp table providers(county varchar,org varchar,provider_id int,provider varchar,city varchar)"
    )
    counts = {d: int((cache / "prices" / d / "count").read_text()) for d in dates}
    common_units(db, norm, cache, dates)
    scan = scanner()
    load_units(
        db,
        "NY",
        counts,
        scan,
        [cache / "prices" / d for d, n in counts.items() if n],
        prepare_labels=include_common,
    )
    q("""insert into units by name select sid,id,code,role,modifier,basis,cents
        from anchors join src using(digest) where cents between 20 and 1000000000""")
    screen(db)
    for provider, city in q("select distinct provider,city from directory").fetchall():
        scan.string(provider)
        scan.string(city)
    q(
        """copy (select code,network,county,provider_id,basis,role,modifier,
         list(distinct cents order by cents) cents,snapshot,'provider scope unverified' scope,
         list(distinct digest order by digest) sources from joined group by all
         order by code,network,county,provider_id,basis,role,modifier) to ? (format parquet,compression zstd)""",
        [str(dest / "prices.parquet")],
    )
    q(
        "copy directory to ? (format parquet,compression zstd)",
        [str(dest / "providers.parquet")],
    )
    q(
        "copy plans to ? (format parquet,compression zstd)",
        [str(dest / "plans.parquet")],
    )
    q(
        """copy (select d.*,l.org from directory d join additional a using(county,provider_id)
          join labels l using(county,oid)) to ? (format parquet,compression zstd)""",
        [str(dest / "NY-extra.parquet")],
    )
    print(
        q(
            """select count(*),count(distinct county),count(distinct code),count(distinct (county,provider_id))
       from read_parquet(?)""",
            [str(dest / "prices.parquet")],
        ).fetchone(),
        flush=True,
    )


def base_map(db, identity, prior, dest):
    for name in ("base", "extra"):
        file = identity / f"NY-{name}.parquet"
        require(
            hashfile(file) == json.loads(file.with_suffix(".json").read_bytes())["map"],
            "Mapping drift",
        )
        db.read_parquet(str(file)).create_view(name)
    require(remap(db) == 0, "Unexpected NY provider conflicts")
    db.execute(
        """copy (from base union all select m.county,m.provider_id,m.provider,m.city,e.org
        from mapping m join extra e on e.county=m.county and e.provider_id=m.old_id
        anti join base b on b.county=m.county and b.provider_id=m.provider_id)
        to ? (format parquet,compression zstd)""",
        [str(dest / "NY-base.parquet")],
    )
    for kind, path in (("base", prior / "NY"), ("extra", dest)):
        table = dest / f"NY-{kind}.parquet"
        source = path / "providers.parquet"
        a, b = str(table), str(source)
        require(
            not db.execute(
                """(select * exclude(org) from read_parquet(?) except all from read_parquet(?))
          union all (from read_parquet(?) except all select * exclude(org) from read_parquet(?)) limit 1""",
                [a, b, b, a],
            ).fetchone(),
            "Mapping mismatch",
        )
        table.with_suffix(".json").write_text(
            json.dumps({"source": hashfile(source), "map": hashfile(table)})
        )


def run(cache, prior, identity):
    details = json.loads((cache / "identity.json").read_bytes())
    require(
        hashlib.sha256(json.dumps(details, sort_keys=True).encode()).hexdigest()
        == cache.name,
        "Source identity",
    )
    with reservation(30_000_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="ny-exchange-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "private")
        print(out, flush=True)
        with tempfile.TemporaryDirectory(dir=out) as scratch:
            config = {
                "threads": 5,
                "memory_limit": "14GB",
                "temp_directory": scratch,
                "max_temp_directory_size": "20GB",
            }
            with duckdb.connect(config=config) as db:
                supplement(db, root, cache, details, dest)
            with duckdb.connect(config=config) as db:
                base_map(db, identity, prior, dest)
            with duckdb.connect(config=config) as db:
                receipt = state_bundle(db, "NY", dest, dest, out, prior=prior)
                require(receipt["counts"]["new_offerings"] > 0, "No new prices")
            (out / "manifest.json").write_text(json.dumps({"NY": receipt}, indent=2))
            (dest / "audit.json").write_text(
                json.dumps(
                    {
                        "prior": prior.name,
                        "cache": cache.name,
                        "historical_directory": SHA,
                        "registry": hashfile(REG / "registry.parquet"),
                        "increment": receipt["counts"],
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("cache", "prior", "identity"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
