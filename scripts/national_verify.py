"""Independently read back a candidate before publishing website objects."""

import gzip
import json
from pathlib import Path

import duckdb

from scripts.national_catalog import VERSION, encode
from scripts.national_pipeline import groups
from scripts.national_prices import BASE, CODES
from scripts.national_release import CANDIDATES, SNAPSHOT, hashfile, link_tables
from scripts.wa_scan import Scan


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check(db, path, scan):
    state = path.name
    site = path / "web"
    idx = site / "index.json"
    index = json.loads(idx.read_bytes())
    scan.walk(index)
    require(
        index["state"] == state
        and index["catalog"] == VERSION
        and index["as_of"] == str(SNAPSHOT),
        "release identity",
    )
    require(hashfile(idx)[:16] == path.parent.name, "release hash")
    required = dict(groups())[state]
    missing = [
        digest
        for digest in required
        if not (BASE / state / (digest + ".parquet")).is_file()
    ]
    require(not missing, f"{len(missing)} inputs outstanding")
    q = db.execute
    link_tables(db, state)
    stats = {}
    for name in ("plans", "prices", "providers"):
        p = path / (name + ".parquet")
        compression, dictionary = q(
            """select bool_and(compression='ZSTD'),bool_or(contains(encodings,'DICTIONARY'))
         from parquet_metadata(?)""",
            [str(p)],
        ).fetchone()
        require(compression and dictionary, name + " encoding")
        q(f"create temp table published_{name} as from read_parquet(?)", [str(p)])
        stats[name] = q(f"select count(*) from published_{name}").fetchone()[0]
        require(stats[name] > 0, name + " empty")
    require(
        q("""select count(*) from ((from plans except all from published_plans)
           union all (from published_plans except all from plans))""").fetchone()[0]
        == 0,
        "plan drift",
    )
    require(
        q("""select count(*) from (select county,provider_id from published_providers
          group by all having count(*)!=1)""").fetchone()[0]
        == 0,
        "duplicate provider IDs",
    )
    require(
        q("""select count(*) from published_providers where regexp_matches(provider,
           '[0-9]{3}[^a-zA-Z]*[0-9]{2}[^a-zA-Z]*[0-9]{4}|@|https?://')""").fetchone()[0]
        == 0,
        "identifier in provider label",
    )
    if state == "CA":
        from scripts.national_release import KAISER_NC, KAISER_SC, SOUTH_CA

        require(
            q(
                """select count(*) from published_prices where
              (list_contains(sources,?) and county not in (from unnest(?))) or
              (list_contains(sources,?) and county in (from unnest(?)))""",
                [KAISER_SC, SOUTH_CA, KAISER_NC, [*SOUTH_CA, "06107"]],
            ).fetchone()[0]
            == 0,
            "ambiguous Kaiser region",
        )
    require(
        q("""select count(*) from published_prices anti join published_providers
         using(county,provider_id)""").fetchone()[0]
        == 0,
        "orphan provider",
    )
    require(
        q("""select count(*) from published_prices anti join published_plans
         using(county,network)""").fetchone()[0]
        == 0,
        "orphan network",
    )
    require(
        q("""select count(*) from (select network,snapshot,unnest(sources) digest from published_prices)
             anti join files using(network,snapshot,digest)""").fetchone()[0]
        == 0,
        "wrong source",
    )
    require(
        q("""select count(*) from published_prices where
       len(cents)=0 or list_min(cents)<20 or len(sources)=0 or basis not in ('negotiated','fee schedule','derived')
       or scope not in ('provider scope unverified','single network')""").fetchone()[0]
        == 0,
        "invalid rate",
    )
    require(
        q("""select count(*) from (select row(code,network,county) as key,
       lag(row(code,network,county)) over(order by rowid) as prev from published_prices)
       where key<prev""").fetchone()[0]
        == 0,
        "unsorted price records",
    )

    def retrieve(name, spec):
        file = site / (name + ".json.gz")
        require(hashfile(file) == spec[1], name + " checksum")
        rows = json.loads(gzip.decompress(file.read_bytes()))
        require(len(rows) == spec[0], name + " row count")
        return rows

    for table in ("plans", "providers"):
        rows = retrieve(table, index["tables"][table])
        scan.walk(rows)
        require(
            rows
            == [
                json.loads(x)
                for (x,) in q(
                    f"select to_json(t) from published_{table} t order by rowid"
                ).fetchall()
            ],
            table + " mismatch",
        )
    require(set(index["codes"]) <= set(CODES), "unknown code")
    count = 0
    for code, spec in index["codes"].items():
        rows = retrieve(code, spec)
        expected = q(
            """select network,county,provider_id,basis,role,modifier,cents,cast(snapshot as varchar),
                scope,sources from published_prices where code=? order by network,county,provider_id,basis,role,modifier""",
            [code],
        )
        require(
            [c[0] if i != 7 else "snapshot" for i, c in enumerate(expected.description)]
            == index["columns"],
            "unexpected columns",
        )
        require(encode(expected.fetchall()) == encode(rows), code + " data mismatch")
        count += len(rows)
    require(count == stats["prices"], "incomplete website")
    stats.update(
        codes=len(index["codes"]),
        counties=q("select count(distinct county) from published_prices").fetchone()[0],
    )
    stats["priced_plans"] = q(
        "select count(distinct plan_id) from published_plans semi join published_prices using(county,network)"
    ).fetchone()[0]
    stats["parquet_bytes"] = sum(
        (path / (n + ".parquet")).stat().st_size
        for n in ("plans", "providers", "prices")
    )
    return stats


def verify(path):
    require(
        path.resolve() == path and path.parent.parent == CANDIDATES, "unexpected path"
    )
    scan = Scan(
        set(json.loads(Path("build/hf-wa/deny.json").read_bytes())) - {"gold", "lab"}
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "6GB", "max_temp_directory_size": "0GB"}
    ) as db:
        return check(db, path, scan)
